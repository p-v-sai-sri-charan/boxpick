import * as stripe from '../providers/stripe.js';
import * as razorpay from '../providers/razorpay.js';

export const PROVIDERS = { stripe, razorpay };

export function providerAvailability(env) {
  return {
    stripe: stripe.isConfigured(env),
    razorpay: razorpay.isConfigured(env),
  };
}

/**
 * Decide which payment provider a checkout should go through.
 *
 *   - explicit override wins, but only if that provider is actually configured
 *   - if only one provider is configured, everyone uses it
 *       (this is the "Stripe creds absent -> Razorpay only" fallback)
 *   - if both are configured: India -> Razorpay, everywhere else -> Stripe
 *       (India detected from Cloudflare's edge geo, request.cf.country)
 *   - if neither: null (caller returns a "billing not configured" error;
 *     the app itself still fails open when it can't reach a working service)
 *
 * `countryOverride` exists only so tests can exercise the geo branch without
 * a real Cloudflare request context.
 */
export function resolveProvider(env, request, { override, countryOverride } = {}) {
  const have = providerAvailability(env);

  if (override && have[override]) return override;
  if (!have.stripe && !have.razorpay) return null;
  if (!have.stripe) return 'razorpay';
  if (!have.razorpay) return 'stripe';

  const country = countryOverride ?? request?.cf?.country ?? null;
  return country === 'IN' ? 'razorpay' : 'stripe';
}
