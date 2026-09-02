import { hmacSha256Hex, timingSafeEqualHex } from '../lib/http.js';
import { normalizeStatus } from '../lib/status.js';

const PLAN_PRICE_ENV = { monthly: 'STRIPE_PRICE_MONTHLY', annual: 'STRIPE_PRICE_ANNUAL' };

export function isConfigured(env) {
  return Boolean(env.STRIPE_SECRET_KEY && env.STRIPE_PRICE_MONTHLY && env.STRIPE_PRICE_ANNUAL);
}

async function api(env, path, params) {
  const res = await fetch(`https://api.stripe.com/v1/${path}`, {
    method: params ? 'POST' : 'GET',
    headers: {
      Authorization: `Bearer ${env.STRIPE_SECRET_KEY}`,
      ...(params ? { 'Content-Type': 'application/x-www-form-urlencoded' } : {}),
    },
    body: params ? params.toString() : undefined,
  });
  const body = await res.json();
  if (!res.ok) throw new Error(`Stripe API error (${path}): ${body.error?.message || res.status}`);
  return body;
}

export async function createCheckout(env, { email, plan, originUrl }) {
  const priceEnv = PLAN_PRICE_ENV[plan];
  if (!priceEnv) throw new Error('plan must be "monthly" or "annual"');
  const origin = new URL(originUrl).origin;

  const params = new URLSearchParams({
    mode: 'subscription',
    'line_items[0][price]': env[priceEnv],
    'line_items[0][quantity]': '1',
    customer_email: email,
    client_reference_id: email,
    success_url: `${origin}/checkout/success`,
    cancel_url: `${origin}/checkout/cancel`,
    'subscription_data[metadata][email]': email,
  });
  const session = await api(env, 'checkout/sessions', params);
  return { url: session.url };
}

export async function getPricing(env) {
  const [m, a] = await Promise.all([
    api(env, `prices/${env.STRIPE_PRICE_MONTHLY}`),
    api(env, `prices/${env.STRIPE_PRICE_ANNUAL}`),
  ]);
  return {
    currency: (m.currency || 'usd').toUpperCase(),
    monthly: (m.unit_amount ?? 0) / 100,
    annual: (a.unit_amount ?? 0) / 100,
  };
}

// Stripe signs webhooks as HMAC-SHA256 over "{t}.{rawBody}"; the stripe-node
// helper isn't usable in the Workers runtime so it's verified by hand.
export async function verifyWebhook(env, rawBody, headers) {
  const sigHeader = headers.get('stripe-signature');
  if (!sigHeader || !env.STRIPE_WEBHOOK_SECRET) return false;
  const parts = Object.fromEntries(sigHeader.split(',').map((p) => p.split('=')));
  if (!parts.t || !parts.v1) return false;
  const expected = await hmacSha256Hex(env.STRIPE_WEBHOOK_SECRET, `${parts.t}.${rawBody}`);
  return timingSafeEqualHex(expected, parts.v1);
}

/**
 * Turn a raw Stripe webhook body into a normalised subscription record, or
 * {handled:false} for events we don't act on. May need a follow-up API call
 * (checkout.session.completed only references the subscription by id).
 */
export async function parseWebhookEvent(env, rawBody) {
  const event = JSON.parse(rawBody);

  if (event.type === 'checkout.session.completed') {
    const session = event.data.object;
    if (session.mode !== 'subscription' || !session.subscription) return { handled: false };
    const sub = await api(env, `subscriptions/${session.subscription}`);
    const email =
      sub.metadata?.email || session.customer_details?.email || session.customer_email;
    return { handled: true, subscription: toRecord(env, sub, email) };
  }

  if (event.type === 'customer.subscription.updated' || event.type === 'customer.subscription.deleted') {
    const sub = event.data.object;
    return { handled: true, subscription: toRecord(env, sub, sub.metadata?.email) };
  }

  return { handled: false };
}

function toRecord(env, sub, email) {
  const priceId = sub.items?.data?.[0]?.price?.id;
  const plan =
    priceId === env.STRIPE_PRICE_ANNUAL ? 'annual' : priceId === env.STRIPE_PRICE_MONTHLY ? 'monthly' : null;
  return {
    email: email || null,
    provider: 'stripe',
    providerCustomerId: sub.customer || null,
    providerSubscriptionId: sub.id || null,
    status: normalizeStatus('stripe', sub.status),
    plan,
    currentPeriodEnd: sub.current_period_end ? new Date(sub.current_period_end * 1000).toISOString() : null,
  };
}
