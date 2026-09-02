import { test } from 'node:test';
import assert from 'node:assert/strict';

import { resolveProvider, providerAvailability } from '../src/lib/provider.js';
import { normalizeStatus } from '../src/lib/status.js';
import { hmacSha256Hex } from '../src/lib/http.js';
import * as stripe from '../src/providers/stripe.js';
import * as razorpay from '../src/providers/razorpay.js';

const STRIPE_ENV = {
  STRIPE_SECRET_KEY: 'sk_test_x',
  STRIPE_WEBHOOK_SECRET: 'whsec_test',
  STRIPE_PRICE_MONTHLY: 'price_m',
  STRIPE_PRICE_ANNUAL: 'price_a',
};
const RZP_ENV = {
  RAZORPAY_KEY_ID: 'rzp_test_x',
  RAZORPAY_KEY_SECRET: 'secret',
  RAZORPAY_WEBHOOK_SECRET: 'wh_rzp',
  RAZORPAY_PLAN_MONTHLY: 'plan_m',
  RAZORPAY_PLAN_ANNUAL: 'plan_a',
};

test('provider availability reflects which secrets are set', () => {
  assert.deepEqual(providerAvailability({ ...STRIPE_ENV }), { stripe: true, razorpay: false });
  assert.deepEqual(providerAvailability({ ...RZP_ENV }), { stripe: false, razorpay: true });
  assert.deepEqual(providerAvailability({ ...STRIPE_ENV, ...RZP_ENV }), { stripe: true, razorpay: true });
  assert.deepEqual(providerAvailability({}), { stripe: false, razorpay: false });
});

test('resolveProvider: both configured -> India gets Razorpay, others Stripe', () => {
  const env = { ...STRIPE_ENV, ...RZP_ENV };
  assert.equal(resolveProvider(env, null, { countryOverride: 'IN' }), 'razorpay');
  assert.equal(resolveProvider(env, null, { countryOverride: 'US' }), 'stripe');
  assert.equal(resolveProvider(env, null, { countryOverride: null }), 'stripe'); // unknown geo -> default
  assert.equal(resolveProvider(env, { cf: { country: 'IN' } }), 'razorpay');
});

test('resolveProvider: only one provider configured -> everyone uses it (the fallback)', () => {
  assert.equal(resolveProvider({ ...RZP_ENV }, null, { countryOverride: 'US' }), 'razorpay');
  assert.equal(resolveProvider({ ...STRIPE_ENV }, null, { countryOverride: 'IN' }), 'stripe');
});

test('resolveProvider: neither configured -> null', () => {
  assert.equal(resolveProvider({}, null, { countryOverride: 'IN' }), null);
});

test('resolveProvider: explicit override honoured only when that provider is configured', () => {
  const both = { ...STRIPE_ENV, ...RZP_ENV };
  assert.equal(resolveProvider(both, null, { override: 'stripe', countryOverride: 'IN' }), 'stripe');
  assert.equal(resolveProvider(both, null, { override: 'razorpay', countryOverride: 'US' }), 'razorpay');
  // override to an unconfigured provider is ignored, normal rules apply
  assert.equal(resolveProvider({ ...STRIPE_ENV }, null, { override: 'razorpay', countryOverride: 'US' }), 'stripe');
});

test('normalizeStatus maps each provider vocabulary to the 4 app states', () => {
  assert.equal(normalizeStatus('stripe', 'active'), 'active');
  assert.equal(normalizeStatus('stripe', 'trialing'), 'active');
  assert.equal(normalizeStatus('stripe', 'past_due'), 'past_due');
  assert.equal(normalizeStatus('stripe', 'canceled'), 'canceled');
  assert.equal(normalizeStatus('stripe', 'incomplete'), 'pending');

  assert.equal(normalizeStatus('razorpay', 'active'), 'active');
  assert.equal(normalizeStatus('razorpay', 'authenticated'), 'active');
  assert.equal(normalizeStatus('razorpay', 'halted'), 'past_due');
  assert.equal(normalizeStatus('razorpay', 'cancelled'), 'canceled');
  assert.equal(normalizeStatus('razorpay', 'completed'), 'canceled');
  assert.equal(normalizeStatus('razorpay', 'created'), 'pending');
});

test('stripe.verifyWebhook accepts a correctly-signed body and rejects tampering', async () => {
  const body = JSON.stringify({ type: 'customer.subscription.updated', data: { object: {} } });
  const t = '1700000000';
  const v1 = await hmacSha256Hex(STRIPE_ENV.STRIPE_WEBHOOK_SECRET, `${t}.${body}`);
  const good = new Headers({ 'stripe-signature': `t=${t},v1=${v1}` });
  const bad = new Headers({ 'stripe-signature': `t=${t},v1=${'0'.repeat(v1.length)}` });
  assert.equal(await stripe.verifyWebhook(STRIPE_ENV, body, good), true);
  assert.equal(await stripe.verifyWebhook(STRIPE_ENV, body, bad), false);
  assert.equal(await stripe.verifyWebhook(STRIPE_ENV, body + ' ', good), false);
});

test('razorpay.verifyWebhook accepts a correctly-signed body and rejects tampering', async () => {
  const body = JSON.stringify({ event: 'subscription.activated', payload: {} });
  const sig = await hmacSha256Hex(RZP_ENV.RAZORPAY_WEBHOOK_SECRET, body);
  assert.equal(await razorpay.verifyWebhook(RZP_ENV, body, new Headers({ 'x-razorpay-signature': sig })), true);
  assert.equal(
    await razorpay.verifyWebhook(RZP_ENV, body, new Headers({ 'x-razorpay-signature': 'deadbeef' })),
    false,
  );
});

test('stripe.parseWebhookEvent normalises a subscription.updated event', async () => {
  const body = JSON.stringify({
    type: 'customer.subscription.updated',
    data: {
      object: {
        id: 'sub_1',
        customer: 'cus_1',
        status: 'active',
        current_period_end: 1893456000,
        metadata: { email: 'a@b.com' },
        items: { data: [{ price: { id: 'price_a' } }] },
      },
    },
  });
  const r = await stripe.parseWebhookEvent(STRIPE_ENV, body);
  assert.equal(r.handled, true);
  assert.deepEqual(r.subscription, {
    email: 'a@b.com',
    provider: 'stripe',
    providerCustomerId: 'cus_1',
    providerSubscriptionId: 'sub_1',
    status: 'active',
    plan: 'annual',
    currentPeriodEnd: '2030-01-01T00:00:00.000Z',
  });
});

test('stripe.parseWebhookEvent ignores unrelated events', async () => {
  const r = await stripe.parseWebhookEvent(STRIPE_ENV, JSON.stringify({ type: 'invoice.paid', data: { object: {} } }));
  assert.equal(r.handled, false);
});

test('razorpay.parseWebhookEvent normalises a subscription.charged event', async () => {
  const body = JSON.stringify({
    event: 'subscription.charged',
    payload: {
      subscription: {
        entity: {
          id: 'sub_rzp1',
          customer_id: 'cust_rzp1',
          plan_id: 'plan_m',
          status: 'active',
          current_end: 1893456000,
          notes: { email: 'c@d.com' },
        },
      },
    },
  });
  const r = await razorpay.parseWebhookEvent(RZP_ENV, body);
  assert.equal(r.handled, true);
  assert.deepEqual(r.subscription, {
    email: 'c@d.com',
    provider: 'razorpay',
    providerCustomerId: 'cust_rzp1',
    providerSubscriptionId: 'sub_rzp1',
    status: 'active',
    plan: 'monthly',
    currentPeriodEnd: '2030-01-01T00:00:00.000Z',
  });
});

test('razorpay.parseWebhookEvent ignores unrelated events', async () => {
  const r = await razorpay.parseWebhookEvent(RZP_ENV, JSON.stringify({ event: 'payment.captured', payload: {} }));
  assert.equal(r.handled, false);
});
