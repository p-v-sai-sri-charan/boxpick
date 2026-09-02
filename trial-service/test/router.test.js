import { test } from 'node:test';
import assert from 'node:assert/strict';

import worker from '../src/index.js';
import { hmacSha256Hex } from '../src/lib/http.js';

// Minimal in-memory stand-in for a D1 binding: enough of the
// prepare().bind().first()/run()/all() surface for this worker's tables.
function fakeDB() {
  const rows = { trials: new Map(), subscriptions: new Map(), installs: new Map() };
  return {
    _rows: rows,
    prepare(sql) {
      const stmt = { sql, args: [] };
      stmt.bind = (...a) => ((stmt.args = a), stmt);

      stmt.first = async () => {
        if (/COUNT\(\*\) AS n FROM installs WHERE email IS NOT NULL/.test(sql))
          return { n: [...rows.installs.values()].filter((r) => r.email).length };
        if (/COUNT\(\*\) AS n FROM installs/.test(sql)) return { n: rows.installs.size };
        if (/COUNT\(\*\) AS n FROM trials/.test(sql)) return { n: rows.trials.size };
        if (/FROM trials/.test(sql)) {
          const r = rows.trials.get(stmt.args[0]);
          return r ? { trial_start: r.trial_start } : null;
        }
        if (/SELECT name FROM installs WHERE email/.test(sql)) {
          const r = [...rows.installs.values()].find((x) => x.email === stmt.args[0]);
          return r ? { name: r.name } : null;
        }
        if (/FROM subscriptions/.test(sql)) return rows.subscriptions.get(stmt.args[0]) || null;
        return null;
      };

      stmt.all = async () => {
        if (/GROUP BY provider, status/.test(sql)) {
          const g = new Map();
          for (const r of rows.subscriptions.values()) {
            const k = `${r.provider}|${r.status}`;
            g.set(k, (g.get(k) || 0) + 1);
          }
          return {
            results: [...g].map(([k, n]) => {
              const [provider, status] = k.split('|');
              return { provider, status, n };
            }),
          };
        }
        return { results: [] };
      };

      stmt.run = async () => {
        if (/INSERT INTO trials/.test(sql)) {
          const [device_id, trial_start, created_at] = stmt.args;
          rows.trials.set(device_id, { device_id, trial_start, created_at });
        } else if (/INSERT INTO installs/.test(sql)) {
          const [device_id, name, email, phone, app_version, platform] = stmt.args;
          rows.installs.set(device_id, { device_id, name, email, phone, app_version, platform });
        } else if (/INSERT INTO subscriptions/.test(sql)) {
          const [email, provider, pc, ps, status, plan, cpe] = stmt.args;
          const prev = rows.subscriptions.get(email);
          rows.subscriptions.set(email, {
            email, provider, provider_customer_id: pc, provider_subscription_id: ps,
            status, plan, current_period_end: cpe,
            // real ON CONFLICT DO UPDATE doesn't touch confirmation_sent_at
            confirmation_sent_at: prev ? prev.confirmation_sent_at : null,
          });
        } else if (/UPDATE subscriptions SET confirmation_sent_at/.test(sql)) {
          const [ts, email] = stmt.args;
          const r = rows.subscriptions.get(email);
          if (r) r.confirmation_sent_at = ts;
        }
        return { success: true };
      };
      return stmt;
    },
  };
}

const req = (method, path, { body, headers, cf } = {}) =>
  new Request(`https://svc.example.dev${path}`, {
    method,
    headers: { 'content-type': 'application/json', ...(headers || {}) },
    body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body),
    cf,
  });

test('/providers reports configured providers', async () => {
  const env = { DB: fakeDB(), RAZORPAY_KEY_ID: 'k', RAZORPAY_KEY_SECRET: 's', RAZORPAY_PLAN_MONTHLY: 'p', RAZORPAY_PLAN_ANNUAL: 'p2' };
  const res = await worker.fetch(req('GET', '/providers'), env);
  assert.deepEqual(await res.json(), { stripe: false, razorpay: true });
});

test('/checkout with no provider configured -> 503', async () => {
  const res = await worker.fetch(req('POST', '/checkout', { body: { email: 'a@b.com', plan: 'monthly' } }), { DB: fakeDB() });
  assert.equal(res.status, 503);
});

test('/trial/register is idempotent', async () => {
  const env = { DB: fakeDB() };
  const first = await (await worker.fetch(req('POST', '/trial/register', { body: { device_id: 'a'.repeat(64) } }), env)).json();
  const again = await (await worker.fetch(req('POST', '/trial/register', { body: { device_id: 'a'.repeat(64) } }), env)).json();
  assert.equal(first.trial_start, again.trial_start);
});

test('razorpay webhook -> upsert -> /license/status returns active', async () => {
  const env = {
    DB: fakeDB(),
    RAZORPAY_KEY_ID: 'k', RAZORPAY_KEY_SECRET: 's',
    RAZORPAY_PLAN_MONTHLY: 'plan_m', RAZORPAY_PLAN_ANNUAL: 'plan_a',
    RAZORPAY_WEBHOOK_SECRET: 'whsec',
  };
  const body = JSON.stringify({
    event: 'subscription.activated',
    payload: { subscription: { entity: {
      id: 'sub_x', customer_id: 'cust_x', plan_id: 'plan_m', status: 'active',
      current_end: 1893456000, notes: { email: 'buyer@x.com' },
    } } },
  });
  const sig = await hmacSha256Hex('whsec', body);

  const wh = await worker.fetch(req('POST', '/razorpay/webhook', { body, headers: { 'x-razorpay-signature': sig } }), env);
  assert.equal(wh.status, 200);

  const status = await (await worker.fetch(req('GET', '/license/status?email=buyer@x.com'), env)).json();
  assert.equal(status.status, 'active');
  assert.equal(status.provider, 'razorpay');
  assert.equal(status.plan, 'monthly');

  const none = await (await worker.fetch(req('GET', '/license/status?email=nobody@x.com'), env)).json();
  assert.deepEqual(none, { status: 'none' });
});

test('/install/register upserts, /stats counts it (with admin token)', async () => {
  const env = { DB: fakeDB(), ADMIN_TOKEN: 'sekret' };
  await worker.fetch(
    req('POST', '/install/register', {
      body: { device_id: 'b'.repeat(64), name: 'Charan P', email: 'CHARAN@x.com', phone: '+91999', app_version: '0.1.0', platform: 'Windows' },
    }),
    env,
  );
  // second call from same device updates, doesn't duplicate
  await worker.fetch(req('POST', '/install/register', { body: { device_id: 'b'.repeat(64), name: 'Charan P', email: 'charan2@x.com' } }), env);
  assert.equal(env.DB._rows.installs.size, 1);
  assert.equal(env.DB._rows.installs.get('b'.repeat(64)).email, 'charan2@x.com'); // lowercased, updated

  const noAuth = await worker.fetch(req('GET', '/stats'), env);
  assert.equal(noAuth.status, 401);
  const stats = await (await worker.fetch(req('GET', '/stats', { headers: { 'x-admin-token': 'sekret' } }), env)).json();
  assert.equal(stats.installs, 1);
  assert.equal(stats.installs_with_email, 1);
});

test('confirmation email fires once when EMAIL is configured', async () => {
  const sent = [];
  const origFetch = globalThis.fetch;
  globalThis.fetch = async (url, opts) => {
    if (String(url).includes('api.resend.com')) {
      sent.push(JSON.parse(opts.body));
      return new Response('{"id":"e1"}', { status: 200 });
    }
    return origFetch(url, opts);
  };
  try {
    const env = {
      DB: fakeDB(),
      RAZORPAY_KEY_ID: 'k', RAZORPAY_KEY_SECRET: 's',
      RAZORPAY_PLAN_MONTHLY: 'plan_m', RAZORPAY_PLAN_ANNUAL: 'plan_a', RAZORPAY_WEBHOOK_SECRET: 'wh',
      EMAIL_API_KEY: 're_x', EMAIL_FROM: 'BoxPick <hi@boxpick.app>',
    };
    await worker.fetch(req('POST', '/install/register', { body: { device_id: 'c'.repeat(64), name: 'Charan P', email: 'buyer@x.com' } }), env);

    const body = JSON.stringify({
      event: 'subscription.charged',
      payload: { subscription: { entity: {
        id: 's1', customer_id: 'c1', plan_id: 'plan_a', status: 'active',
        current_end: 1893456000, notes: { email: 'buyer@x.com' },
      } } },
    });
    const sig = await hmacSha256Hex('wh', body);
    await worker.fetch(req('POST', '/razorpay/webhook', { body, headers: { 'x-razorpay-signature': sig } }), env);
    // a duplicate webhook must NOT send a second email
    await worker.fetch(req('POST', '/razorpay/webhook', { body, headers: { 'x-razorpay-signature': sig } }), env);

    assert.equal(sent.length, 1);
    assert.equal(sent[0].to, 'buyer@x.com');
    assert.match(sent[0].html, /Charan/);
    assert.match(sent[0].html, /annual/);
  } finally {
    globalThis.fetch = origFetch;
  }
});

test('razorpay webhook with bad signature -> 400, no write', async () => {
  const env = { DB: fakeDB(), RAZORPAY_KEY_ID: 'k', RAZORPAY_KEY_SECRET: 's', RAZORPAY_PLAN_MONTHLY: 'm', RAZORPAY_PLAN_ANNUAL: 'a', RAZORPAY_WEBHOOK_SECRET: 'whsec' };
  const body = JSON.stringify({ event: 'subscription.activated', payload: { subscription: { entity: { notes: { email: 'x@x.com' }, status: 'active' } } } });
  const res = await worker.fetch(req('POST', '/razorpay/webhook', { body, headers: { 'x-razorpay-signature': 'nope' } }), env);
  assert.equal(res.status, 400);
  assert.equal(env.DB._rows.subscriptions.size, 0);
});
