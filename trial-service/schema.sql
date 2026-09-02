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
-- by the Stripe / Razorpay webhook handlers; the app polls this table's
-- state rather than reading the provider live on every check.
--
-- `status` is NORMALISED across providers (see src/lib/status.js):
--   active | past_due | canceled | pending
-- Only "active" unlocks the app.
CREATE TABLE IF NOT EXISTS subscriptions (
    email TEXT PRIMARY KEY,
    provider TEXT NOT NULL,               -- 'stripe' | 'razorpay'
    provider_customer_id TEXT,
    provider_subscription_id TEXT,
    status TEXT NOT NULL,
    plan TEXT,                            -- monthly | annual
    current_period_end TEXT,
    confirmation_sent_at TEXT,            -- set once the "subscription active" email goes out
    updated_at TEXT NOT NULL
);

-- One row per install: the name / email / (optional) phone collected by the
-- app's first-run modal, plus app version + OS. Keyed by the same hashed
-- device_id as `trials`. This is how many people have installed and a way to
-- reach them (subscription confirmation email, etc.). Synced best-effort by
-- the backend after the modal is submitted and again on startup.
CREATE TABLE IF NOT EXISTS installs (
    device_id TEXT PRIMARY KEY,
    name TEXT,
    email TEXT,
    phone TEXT,
    app_version TEXT,
    platform TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_installs_email ON installs(email);
