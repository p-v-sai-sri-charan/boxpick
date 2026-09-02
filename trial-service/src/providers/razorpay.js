import { hmacSha256Hex, timingSafeEqualHex } from '../lib/http.js';
import { normalizeStatus } from '../lib/status.js';

const PLAN_ID_ENV = { monthly: 'RAZORPAY_PLAN_MONTHLY', annual: 'RAZORPAY_PLAN_ANNUAL' };

// "Until cancelled" — Razorpay requires a finite billing-cycle count, so use
// a very large one. 1200 monthly cycles / 100 annual cycles = 100 years.
const TOTAL_COUNT = { monthly: 1200, annual: 100 };

export function isConfigured(env) {
  return Boolean(
    env.RAZORPAY_KEY_ID && env.RAZORPAY_KEY_SECRET && env.RAZORPAY_PLAN_MONTHLY && env.RAZORPAY_PLAN_ANNUAL,
  );
}

function authHeader(env) {
  return `Basic ${btoa(`${env.RAZORPAY_KEY_ID}:${env.RAZORPAY_KEY_SECRET}`)}`;
}

async function api(env, path, body) {
  const res = await fetch(`https://api.razorpay.com/v1/${path}`, {
    method: body ? 'POST' : 'GET',
    headers: {
      Authorization: authHeader(env),
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(`Razorpay API error (${path}): ${data.error?.description || res.status}`);
  return data;
}

export async function createCheckout(env, { email, plan }) {
  const planEnv = PLAN_ID_ENV[plan];
  if (!planEnv) throw new Error('plan must be "monthly" or "annual"');

  // Razorpay's hosted subscription page (short_url) handles the payment UI
  // and its own success screen; the app tells the user to return and click
  // Activate, same as the Stripe flow.
  const sub = await api(env, 'subscriptions', {
    plan_id: env[planEnv],
    total_count: TOTAL_COUNT[plan],
    customer_notify: 1,
    notes: { email },
  });
  return { url: sub.short_url };
}

export async function getPricing(env) {
  const [m, a] = await Promise.all([
    api(env, `plans/${env.RAZORPAY_PLAN_MONTHLY}`),
    api(env, `plans/${env.RAZORPAY_PLAN_ANNUAL}`),
  ]);
  return {
    currency: (m.item?.currency || 'INR').toUpperCase(),
    monthly: (m.item?.amount ?? 0) / 100, // paise -> rupees
    annual: (a.item?.amount ?? 0) / 100,
  };
}

// Razorpay signs webhooks as HMAC-SHA256(rawBody) hex in X-Razorpay-Signature
// (no timestamp component, unlike Stripe).
export async function verifyWebhook(env, rawBody, headers) {
  const sig = headers.get('x-razorpay-signature');
  if (!sig || !env.RAZORPAY_WEBHOOK_SECRET) return false;
  const expected = await hmacSha256Hex(env.RAZORPAY_WEBHOOK_SECRET, rawBody);
  return timingSafeEqualHex(expected, sig);
}

export async function parseWebhookEvent(env, rawBody) {
  const event = JSON.parse(rawBody);
  const entity = event.payload?.subscription?.entity;
  const acted = new Set([
    'subscription.activated',
    'subscription.charged',
    'subscription.pending',
    'subscription.halted',
    'subscription.cancelled',
    'subscription.completed',
    'subscription.updated',
  ]);
  if (!entity || !acted.has(event.event)) return { handled: false };

  const plan =
    entity.plan_id === env.RAZORPAY_PLAN_ANNUAL
      ? 'annual'
      : entity.plan_id === env.RAZORPAY_PLAN_MONTHLY
        ? 'monthly'
        : null;

  return {
    handled: true,
    subscription: {
      email: entity.notes?.email || null,
      provider: 'razorpay',
      providerCustomerId: entity.customer_id || null,
      providerSubscriptionId: entity.id || null,
      status: normalizeStatus('razorpay', entity.status),
      plan,
      currentPeriodEnd: entity.current_end ? new Date(entity.current_end * 1000).toISOString() : null,
    },
  };
}
