/**
 * Normalise each provider's subscription status vocabulary into the four
 * states the desktop app cares about. `service.py` only ever checks for
 * exactly "active", so the important job is deciding which raw statuses
 * count as "still paying".
 *
 *   active    -> app is unlocked
 *   past_due  -> paid before, payment currently failing; treat as NOT active
 *   canceled  -> ended; NOT active
 *   pending   -> checkout started, first payment not confirmed; NOT active
 */
export function normalizeStatus(provider, raw) {
  const s = String(raw || '').toLowerCase();
  if (provider === 'stripe') {
    if (s === 'active' || s === 'trialing') return 'active';
    if (s === 'past_due' || s === 'unpaid') return 'past_due';
    if (s === 'canceled' || s === 'incomplete_expired') return 'canceled';
    return 'pending'; // incomplete
  }
  if (provider === 'razorpay') {
    // Razorpay subscription lifecycle: created -> authenticated -> active
    //   -> (pending | halted) -> (cancelled | completed | expired)
    if (s === 'active' || s === 'authenticated') return 'active';
    if (s === 'pending' || s === 'halted') return 'past_due';
    if (s === 'cancelled' || s === 'completed' || s === 'expired') return 'canceled';
    return 'pending'; // created
  }
  return 'pending';
}
