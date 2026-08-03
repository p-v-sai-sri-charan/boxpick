/**
 * BoxPick licensing service -- the one piece of custom server infrastructure
 * the app needs. Deliberately tiny: "have we seen this device's trial
 * before, and when" plus a thin Stripe checkout/webhook relay so the app
 * never needs Stripe's secret key. No accounts, no dashboard, no business
 * logic beyond that.
 *
 * Routes:
 *   POST /trial/register        {device_id}            -> {trial_start}  (idempotent)
 *   GET  /trial/status          ?device_id=...          -> {trial_start} | 404
 *   POST /checkout              {email, plan}           -> {url}  (Stripe Checkout Session)
 *   GET  /checkout/success                              -> tiny static HTML page
 *   GET  /checkout/cancel                                -> tiny static HTML page
 *   POST /stripe/webhook                                 -> Stripe webhook receiver
 *   GET  /license/status        ?email=...               -> {status, plan, current_period_end} | {status: "none"}
 */

const PLAN_PRICE_ENV = { monthly: 'STRIPE_PRICE_MONTHLY', annual: 'STRIPE_PRICE_ANNUAL' };

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function html(body, status = 200) {
  return new Response(body, { status, headers: { 'content-type': 'text/html; charset=utf-8' } });
}

const SUCCESS_PAGE = `<!doctype html><meta charset="utf-8">
<title>BoxPick -- Subscribed</title>
<body style="font-family:system-ui,sans-serif;background:#f6ecdd;color:#241d15;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
  <div style="text-align:center;max-width:420px;">
    <h1 style="color:#e85f22;">You're all set</h1>
    <p>Your BoxPick subscription is active. Go back to the app and click <b>Activate</b>, entering the same email you just checked out with.</p>
    <p style="font-size:13px;opacity:0.7;">You can close this tab now.</p>
  </div>
</body>`;

const CANCEL_PAGE = `<!doctype html><meta charset="utf-8">
<title>BoxPick -- Checkout canceled</title>
<body style="font-family:system-ui,sans-serif;background:#f6ecdd;color:#241d15;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
  <div style="text-align:center;max-width:420px;">
    <h1>Checkout canceled</h1>
    <p>No charge was made. Close this tab and try again from BoxPick whenever you're ready.</p>
  </div>
</body>`;

async function stripeApi(env, path, params) {
  const res = await fetch(`https://api.stripe.com/v1/${path}`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${env.STRIPE_SECRET_KEY}`,
      'Content-Type': 'application/x-www-form-urlencoded',
    },
    body: params.toString(),
  });
  const body = await res.json();
  if (!res.ok) throw new Error(`Stripe API error (${path}): ${body.error?.message || res.status}`);
  return body;
}

async function stripeGet(env, path) {
  const res = await fetch(`https://api.stripe.com/v1/${path}`, {
    headers: { Authorization: `Bearer ${env.STRIPE_SECRET_KEY}` },
  });
  const body = await res.json();
  if (!res.ok) throw new Error(`Stripe API error (${path}): ${body.error?.message || res.status}`);
  return body;
}

// Stripe signs webhooks as HMAC-SHA256 over "{timestamp}.{raw body}" using
// the webhook secret -- verified manually via Web Crypto since the
// stripe-node SDK's helper isn't usable in the Workers runtime.
async function verifyStripeSignature(rawBody, sigHeader, secret) {
  if (!sigHeader) return false;
  const parts = Object.fromEntries(sigHeader.split(',').map((p) => p.split('=')));
  if (!parts.t || !parts.v1) return false;
  const key = await crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(secret),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  );
  const sigBuffer = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(`${parts.t}.${rawBody}`));
  const expected = Array.from(new Uint8Array(sigBuffer))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('');
  return expected === parts.v1;
}

async function upsertSubscription(env, sub) {
  const email = sub.metadata?.email || sub.customer_email;
  if (!email) return; // nothing to key on -- shouldn't happen, client_reference_id/metadata always sets it
  const plan =
    sub.items?.data?.[0]?.price?.id === env.STRIPE_PRICE_ANNUAL
      ? 'annual'
      : sub.items?.data?.[0]?.price?.id === env.STRIPE_PRICE_MONTHLY
        ? 'monthly'
        : null;
  await env.DB.prepare(
    `INSERT INTO subscriptions (email, stripe_customer_id, stripe_subscription_id, status, plan, current_period_end, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?)
     ON CONFLICT(email) DO UPDATE SET
       stripe_customer_id=excluded.stripe_customer_id,
       stripe_subscription_id=excluded.stripe_subscription_id,
       status=excluded.status,
       plan=excluded.plan,
       current_period_end=excluded.current_period_end,
       updated_at=excluded.updated_at`
  )
    .bind(
      email,
      sub.customer,
      sub.id,
      sub.status,
      plan,
      sub.current_period_end ? new Date(sub.current_period_end * 1000).toISOString() : null,
      new Date().toISOString()
    )
    .run();
}

async function handleWebhook(request, env) {
  const rawBody = await request.text();
  const sigHeader = request.headers.get('stripe-signature');
  const valid = await verifyStripeSignature(rawBody, sigHeader, env.STRIPE_WEBHOOK_SECRET);
  if (!valid) return json({ error: 'invalid signature' }, 400);

  const event = JSON.parse(rawBody);

  if (event.type === 'checkout.session.completed') {
    const session = event.data.object;
    if (session.mode === 'subscription' && session.subscription) {
      const sub = await stripeGet(env, `subscriptions/${session.subscription}`);
      // client_reference_id/customer_email set at checkout creation time;
      // metadata.email is the more reliable of the two once set on the sub.
      if (!sub.metadata?.email) sub.metadata = { ...sub.metadata, email: session.customer_details?.email || session.customer_email };
      await upsertSubscription(env, sub);
    }
  } else if (event.type === 'customer.subscription.updated' || event.type === 'customer.subscription.deleted') {
    await upsertSubscription(env, event.data.object);
  }

  return json({ received: true });
}

async function handleCheckout(request, env) {
  const { email, plan } = await request.json();
  if (!email || !PLAN_PRICE_ENV[plan]) return json({ error: 'email and plan ("monthly"|"annual") are required' }, 400);
  const priceId = env[PLAN_PRICE_ENV[plan]];
  const origin = new URL(request.url).origin;

  const params = new URLSearchParams({
    mode: 'subscription',
    'line_items[0][price]': priceId,
    'line_items[0][quantity]': '1',
    customer_email: email,
    client_reference_id: email,
    success_url: `${origin}/checkout/success`,
    cancel_url: `${origin}/checkout/cancel`,
    'subscription_data[metadata][email]': email,
  });

  const session = await stripeApi(env, 'checkout/sessions', params);
  return json({ url: session.url });
}

async function handleTrialRegister(request, env) {
  const { device_id: deviceId } = await request.json();
  if (!deviceId) return json({ error: 'device_id is required' }, 400);

  const existing = await env.DB.prepare('SELECT trial_start FROM trials WHERE device_id = ?').bind(deviceId).first();
  if (existing) return json({ trial_start: existing.trial_start });

  const now = new Date().toISOString();
  await env.DB.prepare('INSERT INTO trials (device_id, trial_start, created_at) VALUES (?, ?, ?)')
    .bind(deviceId, now, now)
    .run();
  return json({ trial_start: now });
}

async function handleTrialStatus(request, env) {
  const deviceId = new URL(request.url).searchParams.get('device_id');
  if (!deviceId) return json({ error: 'device_id query param is required' }, 400);
  const row = await env.DB.prepare('SELECT trial_start FROM trials WHERE device_id = ?').bind(deviceId).first();
  if (!row) return json({ error: 'not registered' }, 404);
  return json({ trial_start: row.trial_start });
}

async function handleLicenseStatus(request, env) {
  const email = new URL(request.url).searchParams.get('email');
  if (!email) return json({ error: 'email query param is required' }, 400);
  const row = await env.DB.prepare(
    'SELECT status, plan, current_period_end FROM subscriptions WHERE email = ?'
  )
    .bind(email)
    .first();
  if (!row) return json({ status: 'none' });
  return json(row);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    try {
      if (request.method === 'POST' && url.pathname === '/trial/register') return await handleTrialRegister(request, env);
      if (request.method === 'GET' && url.pathname === '/trial/status') return await handleTrialStatus(request, env);
      if (request.method === 'POST' && url.pathname === '/checkout') return await handleCheckout(request, env);
      if (request.method === 'GET' && url.pathname === '/checkout/success') return html(SUCCESS_PAGE);
      if (request.method === 'GET' && url.pathname === '/checkout/cancel') return html(CANCEL_PAGE);
      if (request.method === 'POST' && url.pathname === '/stripe/webhook') return await handleWebhook(request, env);
      if (request.method === 'GET' && url.pathname === '/license/status') return await handleLicenseStatus(request, env);
      if (url.pathname === '/health') return json({ status: 'ok' });
      return json({ error: 'not found' }, 404);
    } catch (e) {
      return json({ error: String(e && e.message ? e.message : e) }, 500);
    }
  },
};
