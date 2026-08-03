-- One row per device that has ever started a trial. device_id is a hashed
-- per-machine fingerprint (see backend/app/licensing/device_id.py) -- never
-- anything identifying beyond "have we seen this device before, and when."
CREATE TABLE IF NOT EXISTS trials (
    device_id TEXT PRIMARY KEY,
    trial_start TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- One row per paying customer, keyed by email (not device_id) so a
-- legitimate subscriber can activate on more than one machine. Kept in sync
-- by the Stripe webhook handler, not read live from Stripe on every check --
-- the app polls this table's state, which is why it needs to stay current.
CREATE TABLE IF NOT EXISTS subscriptions (
    email TEXT PRIMARY KEY,
    stripe_customer_id TEXT,
    stripe_subscription_id TEXT,
    status TEXT NOT NULL,  -- active | past_due | canceled | incomplete | unpaid
    plan TEXT,             -- monthly | annual
    current_period_end TEXT,
    updated_at TEXT NOT NULL
);
