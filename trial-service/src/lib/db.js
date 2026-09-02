/**
 * Upsert a normalised subscription record (from either provider's
 * parseWebhookEvent) into D1, keyed by email so a subscriber can activate on
 * more than one machine.
 */
export async function upsertInstall(env, i) {
  if (!i || !i.device_id) return;
  const now = new Date().toISOString();
  await env.DB.prepare(
    `INSERT INTO installs (device_id, name, email, phone, app_version, platform, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?)
     ON CONFLICT(device_id) DO UPDATE SET
       name=excluded.name, email=excluded.email, phone=excluded.phone,
       app_version=excluded.app_version, platform=excluded.platform,
       updated_at=excluded.updated_at`,
  )
    .bind(
      i.device_id,
      i.name || null,
      i.email ? String(i.email).trim().toLowerCase() : null,
      i.phone || null,
      i.app_version || null,
      i.platform || null,
      now,
      now,
    )
    .run();
}

export async function upsertSubscription(env, sub) {
  if (!sub || !sub.email) return; // nothing to key on
  await env.DB.prepare(
    `INSERT INTO subscriptions
       (email, provider, provider_customer_id, provider_subscription_id, status, plan, current_period_end, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?)
     ON CONFLICT(email) DO UPDATE SET
       provider=excluded.provider,
       provider_customer_id=excluded.provider_customer_id,
       provider_subscription_id=excluded.provider_subscription_id,
       status=excluded.status,
       plan=excluded.plan,
       current_period_end=excluded.current_period_end,
       updated_at=excluded.updated_at`,
  )
    .bind(
      sub.email,
      sub.provider,
      sub.providerCustomerId,
      sub.providerSubscriptionId,
      sub.status,
      sub.plan,
      sub.currentPeriodEnd,
      new Date().toISOString(),
    )
    .run();
}
