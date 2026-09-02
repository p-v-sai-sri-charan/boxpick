const SHELL = (title, inner) => `<!doctype html><meta charset="utf-8">
<title>BoxPick — ${title}</title>
<body style="font-family:system-ui,sans-serif;background:#f6ecdd;color:#241d15;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
  <div style="text-align:center;max-width:420px;padding:24px;">${inner}</div>
</body>`;

export const SUCCESS_PAGE = SHELL(
  'Subscribed',
  `<h1 style="color:#e85f22;">You're all set</h1>
   <p>Your BoxPick subscription is active. Go back to the app and click <b>Activate</b>, entering the same email you subscribed with.</p>
   <p style="font-size:13px;opacity:0.7;">You can close this tab now.</p>`,
);

export const CANCEL_PAGE = SHELL(
  'Checkout canceled',
  `<h1>Checkout canceled</h1>
   <p>No charge was made. Close this tab and try again from BoxPick whenever you're ready.</p>`,
);
