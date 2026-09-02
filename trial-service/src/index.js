/**
 * BoxPick licensing service — trial-start tracking (survives reinstall) plus
 * a multi-provider checkout/webhook relay so the desktop app never holds a
 * payment secret key.
 *
 * Payment providers:
 *   - Stripe    for non-India customers (USD)
 *   - Razorpay  for India customers (INR), detected via Cloudflare edge geo
 *   - If only one provider's secrets are set, everyone uses that one
 *     ("Stripe creds absent -> Razorpay only"). If neither, checkout 503s
 *     and the app stays fail-open.
 *   See src/lib/provider.js::resolveProvider.
 *
 * Routes:
 *   POST /trial/register     {device_id}                  -> {trial_start}   (idempotent)
 *   GET  /trial/status       ?device_id=                  -> {trial_start} | 404
 *   POST /install/register   {device_id, name?, email?, phone?, app_version?, platform?} -> {ok}
 *   GET  /stats              (x-admin-token header)        -> install / trial / subscription counts
 *   GET  /pricing            [?provider=]                  -> {provider, currency, monthly, annual}
 *   POST /checkout           {email, plan, provider?}      -> {url, provider}
 *   GET  /checkout/success | /checkout/cancel             -> static HTML
 *   POST /stripe/webhook                                   -> Stripe webhook receiver
 *   POST /razorpay/webhook                                 -> Razorpay webhook receiver (also fires the confirmation email)
 *   GET  /license/status     ?email=                       -> {status, plan, current_period_end} | {status:"none"}
 *   GET  /providers                                        -> {stripe, razorpay} availability (debug)
 *
 * Optional secrets: EMAIL_API_KEY + EMAIL_FROM (Resend) enable the
 * "subscription active" confirmation email; ADMIN_TOKEN guards /stats.
 */

import { json, html } from './lib/http.js';
import { PROVIDERS, providerAvailability, resolveProvider } from './lib/provider.js';
import { upsertSubscription, upsertInstall } from './lib/db.js';
import { sendSubscriptionConfirmation, emailConfigured } from './lib/email.js';
import { SUCCESS_PAGE, CANCEL_PAGE } from './pages.js';

const VALID_PLANS = new Set(['monthly', 'annual']);

// SHA-256 hex (the app's hashed device id). Reject anything else outright.
const DEVICE_ID_RE = /^[0-9a-f]{64}$/i;

// Trial length is server-controlled: change TRIAL_DAYS on the worker and
// redeploy -- no app rebuild, applies to every install (they read it back
// from /trial/register and /trial/status).
function trialDays(env) {
  const n = parseInt(env.TRIAL_DAYS, 10);
  return Number.isFinite(n) && n > 0 && n <= 365 ? n : 14;
}

async function handleTrialRegister(request, env) {
  const { device_id: deviceId } = await request.json();
  if (!DEVICE_ID_RE.test(deviceId || '')) return json({ error: 'invalid device_id' }, 400);

  const existing = await env.DB.prepare('SELECT trial_start FROM trials WHERE device_id = ?')
    .bind(deviceId)
    .first();
  if (existing) return json({ trial_start: existing.trial_start, trial_days: trialDays(env) });

  const now = new Date().toISOString();
  await env.DB.prepare('INSERT INTO trials (device_id, trial_start, created_at) VALUES (?, ?, ?)')
    .bind(deviceId, now, now)
    .run();
  return json({ trial_start: now, trial_days: trialDays(env) });
}

async function handleTrialStatus(request, env) {
  const deviceId = new URL(request.url).searchParams.get('device_id');
  if (!DEVICE_ID_RE.test(deviceId || '')) return json({ error: 'invalid device_id' }, 400);
  const row = await env.DB.prepare('SELECT trial_start FROM trials WHERE device_id = ?')
    .bind(deviceId)
    .first();
  if (!row) return json({ error: 'not registered' }, 404);
  return json({ trial_start: row.trial_start, trial_days: trialDays(env) });
}

async function handlePricing(request, env) {
  const override = new URL(request.url).searchParams.get('provider') || undefined;
  const provider = resolveProvider(env, request, { override });
  if (!provider) return json({ error: 'no payment provider configured' }, 503);
  const pricing = await PROVIDERS[provider].getPricing(env);
  return json({ provider, ...pricing });
}

async function handleCheckout(request, env) {
  const { email, plan, provider: override } = await request.json();
  if (!email || !email.includes('@')) return json({ error: 'a valid email is required' }, 400);
  if (!VALID_PLANS.has(plan)) return json({ error: 'plan must be "monthly" or "annual"' }, 400);

  const provider = resolveProvider(env, request, { override });
  if (!provider) return json({ error: 'no payment provider configured' }, 503);

  const { url } = await PROVIDERS[provider].createCheckout(env, {
    email,
    plan,
    originUrl: request.url,
  });
  return json({ url, provider });
}

const clip = (s, n) => (typeof s === 'string' ? s.slice(0, n) : null);

async function handleInstallRegister(request, env) {
  // Weak gate: a fixed header the app sends. Trivially extractable from the
  // binary, but keeps drive-by internet POSTs out of the installs table.
  if (env.CLIENT_TOKEN && request.headers.get('x-boxpick-client') !== env.CLIENT_TOKEN) {
    return json({ error: 'unauthorized' }, 401);
  }
  const body = await request.json();
  if (!DEVICE_ID_RE.test(body?.device_id || '')) return json({ error: 'invalid device_id' }, 400);
  await upsertInstall(env, {
    device_id: body.device_id,
    name: clip(body.name, 120),
    email: clip(body.email, 254),
    phone: clip(body.phone, 40),
    app_version: clip(body.app_version, 40),
    platform: clip(body.platform, 40),
  });
  return json({ ok: true });
}

function timingSafeEqStr(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

async function handleStats(request, env) {
  if (!env.ADMIN_TOKEN || !timingSafeEqStr(request.headers.get('x-admin-token') || '', env.ADMIN_TOKEN)) {
    return json({ error: 'unauthorized' }, 401);
  }
  const one = async (sql) => (await env.DB.prepare(sql).first())?.n ?? 0;
  const subs = await env.DB.prepare(
    'SELECT provider, status, COUNT(*) AS n FROM subscriptions GROUP BY provider, status',
  ).all();
  return json({
    installs: await one('SELECT COUNT(*) AS n FROM installs'),
    installs_with_email: await one("SELECT COUNT(*) AS n FROM installs WHERE email IS NOT NULL"),
    trials: await one('SELECT COUNT(*) AS n FROM trials'),
    subscriptions: subs.results || [],
  });
}

/** Fire the "subscription active" email once, keyed by subscriptions.email. */
async function maybeSendConfirmation(env, sub) {
  if (!sub || !sub.email || sub.status !== 'active' || !emailConfigured(env)) return;
  const row = await env.DB.prepare('SELECT confirmation_sent_at FROM subscriptions WHERE email = ?')
    .bind(sub.email)
    .first();
  if (row && row.confirmation_sent_at) return;
  const who = await env.DB.prepare(
    'SELECT name FROM installs WHERE email = ? ORDER BY updated_at DESC LIMIT 1',
  )
    .bind(sub.email)
    .first();
  const res = await sendSubscriptionConfirmation(env, {
    to: sub.email,
    name: who?.name,
    plan: sub.plan,
    provider: sub.provider,
    currentPeriodEnd: sub.currentPeriodEnd,
  });
  if (res.sent) {
    await env.DB.prepare('UPDATE subscriptions SET confirmation_sent_at = ? WHERE email = ?')
      .bind(new Date().toISOString(), sub.email)
      .run();
  }
}

async function handleWebhook(request, env, providerName) {
  const provider = PROVIDERS[providerName];
  if (!provider.isConfigured(env)) return json({ error: `${providerName} not configured` }, 503);

  const rawBody = await request.text();
  const ok = await provider.verifyWebhook(env, rawBody, request.headers);
  if (!ok) return json({ error: 'invalid signature' }, 400);

  const result = await provider.parseWebhookEvent(env, rawBody);
  if (result.handled) {
    await upsertSubscription(env, result.subscription);
    await maybeSendConfirmation(env, result.subscription);
  }
  return json({ received: true });
}

async function handleLicenseStatus(request, env) {
  const email = new URL(request.url).searchParams.get('email');
  if (!email) return json({ error: 'email query param is required' }, 400);
  const row = await env.DB.prepare(
    'SELECT status, plan, current_period_end, provider FROM subscriptions WHERE email = ?',
  )
    .bind(email)
    .first();
  if (!row) return json({ status: 'none' });
  return json(row);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const { pathname } = url;
    const post = request.method === 'POST';
    const get = request.method === 'GET';
    try {
      if (post && pathname === '/trial/register') return await handleTrialRegister(request, env);
      if (get && pathname === '/trial/status') return await handleTrialStatus(request, env);
      if (post && pathname === '/install/register') return await handleInstallRegister(request, env);
      if (get && pathname === '/stats') return await handleStats(request, env);
      if (get && pathname === '/pricing') return await handlePricing(request, env);
      if (post && pathname === '/checkout') return await handleCheckout(request, env);
      if (get && pathname === '/checkout/success') return html(SUCCESS_PAGE);
      if (get && pathname === '/checkout/cancel') return html(CANCEL_PAGE);
      if (post && pathname === '/stripe/webhook') return await handleWebhook(request, env, 'stripe');
      if (post && pathname === '/razorpay/webhook') return await handleWebhook(request, env, 'razorpay');
      if (get && pathname === '/license/status') return await handleLicenseStatus(request, env);
      if (get && pathname === '/providers') return json(providerAvailability(env));
      if (pathname === '/health') return json({ status: 'ok' });
      return json({ error: 'not found' }, 404);
    } catch (e) {
      return json({ error: String(e && e.message ? e.message : e) }, 500);
    }
  },
};
