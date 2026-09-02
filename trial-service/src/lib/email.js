// Transactional email via Resend (https://resend.com) — a single REST call,
// works cleanly in the Workers runtime. Entirely optional: with EMAIL_API_KEY
// / EMAIL_FROM unset, every send is a silent no-op (mirrors how the rest of
// the service fails open when a provider isn't configured).

export function emailConfigured(env) {
  return Boolean(env.EMAIL_API_KEY && env.EMAIL_FROM);
}

async function send(env, { to, subject, html }) {
  if (!emailConfigured(env)) return { sent: false, reason: 'email not configured' };
  const res = await fetch('https://api.resend.com/emails', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${env.EMAIL_API_KEY}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ from: env.EMAIL_FROM, to, subject, html }),
  });
  if (!res.ok) {
    const body = await res.text();
    return { sent: false, reason: `resend ${res.status}: ${body.slice(0, 200)}` };
  }
  return { sent: true };
}

function firstName(name) {
  const n = String(name || '').trim().split(/\s+/)[0];
  return n || 'there';
}

export async function sendSubscriptionConfirmation(env, { to, name, plan, provider, currentPeriodEnd }) {
  const planLabel = plan === 'annual' ? 'annual' : 'monthly';
  const renews = currentPeriodEnd
    ? new Date(currentPeriodEnd).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })
    : null;
  const html = `
<div style="font-family:-apple-system,Segoe UI,sans-serif;color:#241d15;max-width:520px;margin:0 auto;">
  <h1 style="color:#e85f22;font-size:22px;">Your BoxPick subscription is active</h1>
  <p>Hi ${firstName(name)},</p>
  <p>Thanks for subscribing to BoxPick — your <strong>${planLabel}</strong> plan is now active${
    renews ? ` and renews on <strong>${renews}</strong>` : ''
  }.</p>
  <p>Open BoxPick, click <strong>Activate</strong>, and enter this email address (<strong>${to}</strong>)
     to unlock unlimited search and indexing.</p>
  <p style="color:#6b5f4f;font-size:13px;">Billed via ${provider === 'razorpay' ? 'Razorpay' : 'Stripe'}.
     Manage or cancel anytime from your ${provider === 'razorpay' ? 'Razorpay' : 'Stripe'} account.</p>
  <p style="color:#6b5f4f;font-size:13px;">— The BoxPick team</p>
</div>`;
  return send(env, { to, subject: 'Your BoxPick subscription is active', html });
}
