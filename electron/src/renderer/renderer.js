const statusEl = document.getElementById('status');
const progressRowEl = document.getElementById('progress-row');
const progressBarFillEl = document.getElementById('progress-bar-fill');
const progressTextEl = document.getElementById('progress-text');
const pauseResumeBtn = document.getElementById('pause-resume-btn');
const gridEl = document.getElementById('grid');
const emptyEl = document.getElementById('empty');
const emptyMessageEl = document.getElementById('empty-message');
const DEFAULT_EMPTY_MESSAGE = 'No results yet -- add a folder and try a search.';
const foldersBtn = document.getElementById('folders-btn');
const providerSelect = document.getElementById('provider-select');
const queryInput = document.getElementById('query');
const filtersToggleBtn = document.getElementById('filters-toggle-btn');
const filtersRowEl = document.getElementById('filters-row');
const dateFromInput = document.getElementById('date-from');
const dateToInput = document.getElementById('date-to');
const placeSelect = document.getElementById('place-select');
const clearFiltersBtn = document.getElementById('clear-filters-btn');

const searchPanelEl = document.getElementById('search-panel');
const detailHeaderEl = document.getElementById('detail-header');
const detailNameEl = document.getElementById('detail-name');
const detailCountEl = document.getElementById('detail-count');
const backBtn = document.getElementById('back-btn');
const deleteCollectionBtn = document.getElementById('delete-collection-btn');

const gridToolbarEl = document.getElementById('grid-toolbar');
const selectToggleBtn = document.getElementById('select-toggle-btn');
const bulkBarEl = document.getElementById('bulk-bar');
const bulkCountEl = document.getElementById('bulk-count');
const bulkKindSelect = document.getElementById('bulk-kind-select');
const bulkCollectionSelect = document.getElementById('bulk-collection-select');
const bulkNewNameInput = document.getElementById('bulk-new-name');
const bulkCopyBtn = document.getElementById('bulk-copy-btn');
const bulkMoveBtn = document.getElementById('bulk-move-btn');
const bulkRemoveBtn = document.getElementById('bulk-remove-btn');
const bulkCancelBtn = document.getElementById('bulk-cancel-btn');

const nameModalOverlay = document.getElementById('name-modal-overlay');
const nameModalTitle = document.getElementById('name-modal-title');
const nameModalInput = document.getElementById('name-modal-input');
const nameModalCancel = document.getElementById('name-modal-cancel');
const nameModalCreate = document.getElementById('name-modal-create');

const foldersModalOverlay = document.getElementById('folders-modal-overlay');
const foldersListEl = document.getElementById('folders-list');
const foldersAddBtn = document.getElementById('folders-add-btn');
const foldersCloseBtn = document.getElementById('folders-close-btn');

const shareAppBtn = document.getElementById('share-app-btn');
const diagnosticsBtn = document.getElementById('diagnostics-btn');
const onboardingHintEl = document.getElementById('onboarding-hint');
const onboardingHintDismissBtn = document.getElementById('onboarding-hint-dismiss');

const onthisdayToolbarEl = document.getElementById('onthisday-toolbar');
const duplicatesToolbarEl = document.getElementById('duplicates-toolbar');
const duplicatesViewEl = document.getElementById('duplicates-view');
const duplicatesEmptyEl = document.getElementById('duplicates-empty');

// People merge/delete selection
const peopleBulkBarEl = document.getElementById('people-bulk-bar');
const peopleBulkCountEl = document.getElementById('people-bulk-count');
const peopleMergeBtn = document.getElementById('people-merge-btn');
const peopleDeleteBtn = document.getElementById('people-delete-btn');
const peopleBulkCancelBtn = document.getElementById('people-bulk-cancel-btn');
const selectedPeople = new Map(); // id -> person object

const bulkShareBtn = document.getElementById('bulk-share-btn');

const profileModalOverlay = document.getElementById('profile-modal-overlay');
const profileNameInput = document.getElementById('profile-name-input');
const profileEmailInput = document.getElementById('profile-email-input');
const profilePhoneInput = document.getElementById('profile-phone-input');
const profileModalError = document.getElementById('profile-modal-error');
const profileModalSubmit = document.getElementById('profile-modal-submit');

const diagnosticsModalOverlay = document.getElementById('diagnostics-modal-overlay');
const diagnosticsBody = document.getElementById('diagnostics-body');
const diagnosticsOpenLogsBtn = document.getElementById('diagnostics-open-logs-btn');
const diagnosticsCopyBtn = document.getElementById('diagnostics-copy-btn');
const diagnosticsCloseBtn = document.getElementById('diagnostics-close-btn');

const lightboxOverlay = document.getElementById('lightbox-overlay');
const lightboxImg = document.getElementById('lightbox-img');
const lightboxCaption = document.getElementById('lightbox-caption');
const lightboxCloseBtn = document.getElementById('lightbox-close-btn');
const lightboxPrevBtn = document.getElementById('lightbox-prev-btn');
const lightboxNextBtn = document.getElementById('lightbox-next-btn');
const lightboxShowBtn = document.getElementById('lightbox-show-btn');

const contextMenuEl = document.getElementById('context-menu');
const contextMenuShowBtn = document.getElementById('context-menu-show');

const startupErrorOverlay = document.getElementById('startup-error-overlay');
const startupErrorDetail = document.getElementById('startup-error-detail');
const startupErrorCopyBtn = document.getElementById('startup-error-copy-btn');
const startupErrorEmailBtn = document.getElementById('startup-error-email-btn');
const startupErrorQuitBtn = document.getElementById('startup-error-quit-btn');

const trialBannerEl = document.getElementById('trial-banner');
const trialBannerText = document.getElementById('trial-banner-text');
const trialBannerSubscribeBtn = document.getElementById('trial-banner-subscribe-btn');

const paywallOverlay = document.getElementById('paywall-overlay');
const paywallEmailInput = document.getElementById('paywall-email-input');
const paywallMonthlyBtn = document.getElementById('paywall-monthly-btn');
const paywallAnnualBtn = document.getElementById('paywall-annual-btn');
const paywallActivateBtn = document.getElementById('paywall-activate-btn');
const paywallCloseBtn = document.getElementById('paywall-close-btn');
const paywallErrorEl = document.getElementById('paywall-error');

const MOOD_EMOJI = {
  happy: '😄', sad: '😢', calm: '😌', exciting: '🤩',
  romantic: '💕', tense: '😬', festive: '🎉', neutral: '😐',
};

const PLACEHOLDER_THUMB = 'data:image/svg+xml;utf8,' + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200">' +
  '<rect width="200" height="200" fill="#e8dcc8"/>' +
  '<text x="50%" y="53%" font-size="72" text-anchor="middle" dominant-baseline="middle" fill="#c2ac86" font-family="sans-serif">+</text>' +
  '</svg>'
);

// Each non-search tab: its toolbar/grid elements and how to (re)load them.
// 'onthisday' is handled like 'search' (no dedicated grid -- it populates
// the shared #grid directly) so it's excluded from the generic show/hide
// loop in showTab() the same way 'search' is.
const TABS = {
  search: { toolbar: null, grid: null },
  people: { toolbar: document.getElementById('people-toolbar'), grid: document.getElementById('people-grid'), load: loadPeopleGrid },
  places: { toolbar: document.getElementById('places-toolbar'), grid: document.getElementById('places-grid'), load: loadPlacesGrid },
  documents: { toolbar: document.getElementById('documents-toolbar'), grid: document.getElementById('documents-grid'), load: loadDocumentsGrid },
  moods: { toolbar: document.getElementById('moods-toolbar'), grid: document.getElementById('moods-grid'), load: loadMoodsGrid },
  onthisday: { toolbar: null, grid: null, load: runOnThisDay },
  duplicates: { toolbar: duplicatesToolbarEl, grid: duplicatesViewEl, load: loadDuplicatesView },
};

let sidecarReady = false;
let pollHandle = null;
let activeTab = 'search';
let detailReturnTab = null;
let searchDebounceHandle = null;
const SEARCH_DEBOUNCE_MS = 350;
const MIN_QUERY_LENGTH = 2;

// Selection / collections state
let selectionMode = false;
const selectedPhotoIds = new Set();
let currentDetailCollectionId = null; // non-null only when viewing a *custom* collection's photos
let lastDetailReopen = null; // () => Promise, re-fetches whatever the current detail view shows

// window.prompt() doesn't show a real dialog in Electron's renderer by
// default (it just returns null silently) -- discovered while testing the
// "+ New collection" flow, which failed with no visible error since the
// falsy return took the same path as a real user cancelling. This in-page
// modal replaces it everywhere a collection name is needed.
let nameModalResolve = null;

function showNamePrompt(title) {
  nameModalTitle.textContent = title;
  nameModalInput.value = '';
  nameModalOverlay.classList.add('visible');
  nameModalInput.focus();
  return new Promise((resolve) => { nameModalResolve = resolve; });
}

function closeNamePrompt(value) {
  nameModalOverlay.classList.remove('visible');
  if (nameModalResolve) {
    nameModalResolve(value);
    nameModalResolve = null;
  }
}

nameModalCreate.addEventListener('click', () => closeNamePrompt(nameModalInput.value.trim() || null));
nameModalCancel.addEventListener('click', () => closeNamePrompt(null));
nameModalInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') closeNamePrompt(nameModalInput.value.trim() || null);
  if (e.key === 'Escape') closeNamePrompt(null);
});

function toFileUrl(winPath) {
  return 'file:///' + winPath.replace(/\\/g, '/');
}

function setStatus(text) {
  statusEl.textContent = text;
}

async function refreshPlaces() {
  try {
    const { places } = await window.api.places();
    const current = placeSelect.value;
    const names = places.map((p) => p.place_name);
    placeSelect.innerHTML = '<option value="">Any</option>';
    for (const name of names) {
      const opt = document.createElement('option');
      opt.value = name;
      opt.textContent = name;
      placeSelect.appendChild(opt);
    }
    if (names.includes(current)) placeSelect.value = current;
  } catch (e) {
    // non-fatal -- place filter just stays empty
  }
}

// The main status indicator deliberately only ever shows one of three
// words -- Initializing / Ready / Error -- instead of internal-sounding
// "sidecar" language or verbose provider details. The full provider
// picture (including a GPU-partially-available state) still lives in the
// Diagnostics panel; the status dot just turns amber as a hint to go look.
function applySystemInfo(info) {
  statusEl.classList.toggle('warning', info.gpu_fallback);
  statusEl.title = info.gpu_fallback
    ? 'Some AI features are running on CPU instead of GPU -- see Diagnostics for details.'
    : '';
  setStatus('Ready');
  providerSelect.value = info.requested_mode;
}

async function showStartupError(message) {
  startupErrorOverlay.classList.add('visible');
  let basics = {};
  try {
    basics = await window.api.basicDiagnostics();
  } catch (e) { /* main process itself is in trouble -- report what we have */ }
  const report = [
    'BoxPick startup error report',
    `Time: ${new Date().toISOString()}`,
    `App version: ${basics.appVersion || 'unknown'}`,
    `Platform: ${basics.platform || 'unknown'}`,
    `Electron: ${basics.electronVersion || 'unknown'}  Node: ${basics.nodeVersion || 'unknown'}`,
    `Packaged build: ${basics.isPackaged ? 'yes' : 'no (dev mode)'}`,
    `Logs folder: ${basics.logsDir || 'unknown'}`,
    '',
    'Error:',
    message,
    '',
    'Background service log (tail):',
    basics.sidecarLogTail ? basics.sidecarLogTail.trim() : '(no sidecar.log found)',
  ].join('\n');
  startupErrorDetail.textContent = report;
  startupErrorDetail.dataset.report = report;
}

startupErrorCopyBtn.addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(startupErrorDetail.dataset.report || '');
    const original = startupErrorCopyBtn.textContent;
    startupErrorCopyBtn.textContent = 'Copied!';
    setTimeout(() => { startupErrorCopyBtn.textContent = original; }, 1200);
  } catch (e) {
    alert(`Couldn't copy: ${e}`);
  }
});
startupErrorEmailBtn.addEventListener('click', async () => {
  const report = startupErrorDetail.dataset.report || '';
  const hint = document.getElementById('startup-error-hint');
  // Clipboard is the one channel we can count on -- do it first.
  let copied = false;
  try { await navigator.clipboard.writeText(report); copied = true; } catch { /* not fatal */ }

  let res = {};
  try { res = await window.api.sendDiagnosticReport(report); } catch { /* handler reports via return value */ }

  const email = res.supportEmail || 'hello@getboxpick.com';
  const parts = [`Email ${email}` + (res.mailOpened ? ' (your mail app should have opened).' : '.')];
  if (res.savedTo) parts.push(`Report saved to ${res.savedTo} — attach it.`);
  if (copied) parts.push('It’s also on your clipboard.');
  hint.textContent = parts.join(' ');
});
startupErrorQuitBtn.addEventListener('click', () => window.api.quitApp());

const modelSetupOverlay = document.getElementById('model-setup-overlay');
const modelSetupBar = document.getElementById('model-setup-bar');
const modelSetupText = document.getElementById('model-setup-text');

function fmtMB(bytes) {
  return `${(bytes / 1e6).toFixed(0)} MB`;
}

window.api.onModelsProgress((p) => {
  if (!p || p.phase === 'done') {
    modelSetupOverlay.classList.remove('visible');
    return;
  }
  modelSetupOverlay.classList.add('visible');
  const pct = p.totalBytes ? Math.round((p.receivedBytes / p.totalBytes) * 100) : 0;
  modelSetupBar.style.width = `${pct}%`;
  modelSetupText.textContent =
    p.phase === 'verify'
      ? 'Checking existing model files…'
      : `${fmtMB(p.receivedBytes)} of ${fmtMB(p.totalBytes)}  ·  ${pct}%`;
});

window.api.onUpdateReady((info) => {
  const v = info && info.version ? ` (v${info.version})` : '';
  setStatus(`Update downloaded${v} — it installs the next time you restart BoxPick.`);
});

window.api.onSidecarStatus((state, message) => {
  if (state === 'starting') setStatus('Initializing...');
  if (state === 'ready' || state === 'error') {
    modelSetupOverlay.classList.remove('visible');
  }
  if (state === 'ready') {
    sidecarReady = true;
    foldersBtn.disabled = false;
    providerSelect.disabled = false;
    diagnosticsBtn.disabled = false;
    window.api.systemInfo().then(applySystemInfo).catch(() => setStatus('Ready'));
    refreshPlaces();
    refreshBulkCollectionOptions();
    startPolling();
    initFirstRunFlow();
    refreshLicenseState();
  }
  if (state === 'error') {
    setStatus('Error');
    statusEl.classList.add('warning');
    showStartupError(message);
  }
});

foldersBtn.disabled = true;
providerSelect.disabled = true;
diagnosticsBtn.disabled = true;

providerSelect.addEventListener('change', async () => {
  const mode = providerSelect.value;
  providerSelect.disabled = true;
  setStatus('applying engine change...');
  try {
    const info = await window.api.setProviderMode(mode);
    applySystemInfo({ ...info, requested_mode: mode });
  } catch (e) {
    setStatus(`failed to change engine: ${e}`);
  } finally {
    providerSelect.disabled = false;
  }
});

filtersToggleBtn.addEventListener('click', () => {
  filtersRowEl.classList.toggle('visible');
});

// ---------- Folders modal ----------

async function loadFoldersList() {
  foldersListEl.innerHTML = '';
  let folders = [];
  try {
    ({ folders } = await window.api.listFolders());
  } catch (e) { /* non-fatal */ }
  if (folders.length === 0) {
    foldersListEl.innerHTML = '<div class="hint">No folders added yet.</div>';
    return;
  }
  for (const folder of folders) {
    const row = document.createElement('div');
    row.className = 'folder-row';

    const pathEl = document.createElement('span');
    pathEl.className = 'folder-path';
    pathEl.textContent = folder.path;
    pathEl.title = folder.path;

    const countEl = document.createElement('span');
    countEl.className = 'folder-count';
    countEl.textContent = `${folder.photo_count} photo${folder.photo_count === 1 ? '' : 's'}`;

    const removeBtn = document.createElement('button');
    removeBtn.className = 'folder-remove-btn';
    removeBtn.textContent = '✕ Remove';
    removeBtn.addEventListener('click', async () => {
      if (!confirm(`Stop indexing "${folder.path}"? Its photos will no longer appear in the library (your files are untouched, and re-adding the folder brings them right back).`)) return;
      await window.api.removeFolder(folder.id);
      await loadFoldersList();
      refreshEverythingAfterLibraryChange();
    });

    row.appendChild(pathEl);
    row.appendChild(countEl);
    row.appendChild(removeBtn);
    foldersListEl.appendChild(row);
  }
}

function refreshEverythingAfterLibraryChange() {
  refreshPlaces();
  updateOnboardingHintVisibility();
  for (const [name, cfg] of Object.entries(TABS)) {
    if (name !== 'search' && name !== 'onthisday') cfg.load();
  }
  if (activeTab === 'search' && queryInput.value.trim().length >= MIN_QUERY_LENGTH) runSearch();
  if (activeTab === 'onthisday') runOnThisDay();
}

foldersBtn.addEventListener('click', async () => {
  foldersModalOverlay.classList.add('visible');
  await loadFoldersList();
});

foldersCloseBtn.addEventListener('click', () => {
  foldersModalOverlay.classList.remove('visible');
});

foldersAddBtn.addEventListener('click', async () => {
  if (isLockedOut()) {
    foldersModalOverlay.classList.remove('visible');
    openPaywall();
    return;
  }
  const folder = await window.api.pickFolder();
  if (!folder) return;
  let result;
  try {
    result = await window.api.indexStart([folder]);
  } catch (e) {
    // Defense in depth -- licenseState could be stale if it changed
    // server-side since the last refresh; the backend's own 402 is the
    // real enforcement, this client-side check is just a nicer UX.
    foldersModalOverlay.classList.remove('visible');
    openPaywall();
    return;
  }
  const pending = result && typeof result.pending === 'number' ? result.pending : null;
  setStatus(
    pending
      ? `Added "${folder}" -- indexing ${pending} photo${pending === 1 ? '' : 's'}.`
      : `Added "${folder}".`,
  );
  startPolling();
  await loadFoldersList();
  updateOnboardingHintVisibility();
});

// ---------- First-run profile + onboarding hint ----------

let onboardingHintDismissed = false;
let cachedProfileEmail = null;

async function initFirstRunFlow() {
  try {
    const { profile } = await window.api.getProfile();
    if (!profile) {
      profileModalOverlay.classList.add('visible');
      profileNameInput.focus();
    } else {
      cachedProfileEmail = profile.email || null;
    }
  } catch (e) { /* non-fatal -- worst case the modal just doesn't show */ }
  updateOnboardingHintVisibility();
}

async function updateOnboardingHintVisibility() {
  if (onboardingHintDismissed) {
    onboardingHintEl.classList.add('hidden');
    return;
  }
  try {
    // Keyed on actual indexed-photo count, not the scan_folders list -- a
    // library indexed before the Folders panel existed has real photos but
    // no scan_folders rows (that table only started being populated once
    // the panel was wired up), which would otherwise make this wrongly
    // greet an established library as brand new.
    const status = await window.api.jobsStatus();
    onboardingHintEl.classList.toggle('hidden', status.total > 0);
  } catch (e) { /* non-fatal */ }
}

onboardingHintDismissBtn.addEventListener('click', () => {
  onboardingHintDismissed = true;
  onboardingHintEl.classList.add('hidden');
});

async function submitProfile() {
  const name = profileNameInput.value.trim();
  const email = profileEmailInput.value.trim();
  const phone = profilePhoneInput.value.trim();
  profileModalError.classList.add('hidden');

  if (!name) {
    profileModalError.textContent = 'Please enter your name.';
    profileModalError.classList.remove('hidden');
    return;
  }
  if (!email.includes('@') || !email.split('@').pop().includes('.')) {
    profileModalError.textContent = 'Please enter a valid email address.';
    profileModalError.classList.remove('hidden');
    return;
  }

  profileModalSubmit.disabled = true;
  try {
    await window.api.setProfile({ name, email, phone: phone || null });
    cachedProfileEmail = email; // so the paywall can prefill it right away
    profileModalOverlay.classList.remove('visible');
  } catch (e) {
    profileModalError.textContent = `Couldn't save that: ${e}`;
    profileModalError.classList.remove('hidden');
  } finally {
    profileModalSubmit.disabled = false;
  }
}

profileModalSubmit.addEventListener('click', submitProfile);
[profileNameInput, profileEmailInput, profilePhoneInput].forEach((el) =>
  el.addEventListener('keydown', (e) => { if (e.key === 'Enter') submitProfile(); })
);

// ---------- Licensing / trial / paywall ----------

let licenseState = { configured: false, allowed: true };

async function refreshLicenseState() {
  try {
    licenseState = await window.api.licenseStatus();
  } catch (e) {
    // Sidecar unreachable or licensing genuinely unconfigured -- either
    // way, fail open exactly like the backend's own default does.
    licenseState = { configured: false, allowed: true };
  }
  applyLicenseState();
}

// Mirrors app/licensing/service.py::_MESSAGES -- the backend sends the same
// text in the 402, this is just the always-visible banner copy.
const LOCKED_BANNER = {
  expired: 'Your trial has ended -- subscribe to keep searching and indexing.',
  tampered: "BoxPick's licensing data looks modified. Reinstall the app, or contact support.",
  clock: 'Your system clock is set in the past. Fix the date & time, then restart BoxPick.',
  setup_incomplete: 'BoxPick needs to reach the licensing service once. Connect to the internet and restart.',
};

// Set by loadDuplicatesView so the trial banner + paywall can quote a real
// "reclaim X GB" figure — the strongest single reason to convert.
let lastReclaimBytes = 0;

function applyLicenseState() {
  if (!licenseState.configured) {
    trialBannerEl.classList.add('hidden');
    return;
  }
  trialBannerEl.classList.remove('urgent');
  if (licenseState.state === 'trial') {
    const days = licenseState.trial_days_left;
    let msg = `${days} day${days === 1 ? '' : 's'} left in your free trial.`;
    if (lastReclaimBytes > 500 * 1024 * 1024) {
      msg += `  ${formatBytes(lastReclaimBytes)} of duplicates found — clean them up before it ends.`;
    }
    trialBannerText.textContent = msg;
    trialBannerEl.classList.remove('hidden');
  } else if (licenseState.state === 'expired') {
    trialBannerText.textContent = lastReclaimBytes > 100 * 1024 * 1024
      ? `Trial ended — subscribe to reclaim ${formatBytes(lastReclaimBytes)} of duplicates and keep searching.`
      : LOCKED_BANNER.expired;
    trialBannerEl.classList.remove('hidden');
    trialBannerEl.classList.add('urgent');
  } else if (LOCKED_BANNER[licenseState.state]) {
    trialBannerText.textContent = LOCKED_BANNER[licenseState.state];
    trialBannerEl.classList.remove('hidden');
    trialBannerEl.classList.add('urgent');
  } else {
    trialBannerEl.classList.add('hidden');
  }
}

function showPaywallError(message) {
  paywallErrorEl.textContent = message;
  paywallErrorEl.classList.remove('hidden');
}

// Provider override for checkout: null = let the service auto-pick by region
// (India -> Razorpay/INR, else Stripe/USD). Set when the user clicks the
// "pay in <other currency>" toggle.
let paywallProviderOverride = null;

const CURRENCY_SYMBOL = { USD: '$', INR: '₹', EUR: '€', GBP: '£' };
function fmtPrice(currency, amount) {
  const sym = CURRENCY_SYMBOL[currency] || (currency + ' ');
  const n = Number.isInteger(amount) ? amount : amount.toFixed(2);
  return `${sym}${n}`;
}

async function loadPaywallPricing() {
  const noteEl = document.getElementById('paywall-provider-note');
  const mEl = document.getElementById('paywall-monthly-price');
  const aEl = document.getElementById('paywall-annual-price');
  noteEl.textContent = '';
  try {
    const p = await window.api.licensePricing(paywallProviderOverride);
    if (!p || p.configured === false || !p.currency) return;
    mEl.textContent = `${fmtPrice(p.currency, p.monthly)}/mo`;
    aEl.textContent = `${fmtPrice(p.currency, p.annual)}/yr`;
    const label = p.provider === 'razorpay' ? 'Razorpay' : 'Stripe';
    const other = p.provider === 'razorpay' ? 'stripe' : 'razorpay';
    const otherCur = other === 'razorpay' ? 'INR' : 'USD';
    noteEl.innerHTML =
      `Billed in ${p.currency} via ${label}. ` +
      `<a href="#" id="paywall-switch-provider" style="color:var(--orange-deep);">Pay in ${otherCur} instead</a>`;
    const sw = document.getElementById('paywall-switch-provider');
    if (sw) sw.addEventListener('click', (e) => {
      e.preventDefault();
      paywallProviderOverride = paywallProviderOverride === other ? null : other;
      loadPaywallPricing();
    });
  } catch (e) {
    /* keep the hardcoded fallback labels */
  }
}

const PAYWALL_DEFAULT_TITLE = 'Subscribe to BoxPick';
const PAYWALL_DEFAULT_SUB = "Everything you've already indexed stays right where it is — subscribing just unlocks new search, new indexing, and removing duplicates.";
const paywallTitleEl = document.getElementById('paywall-title');
const paywallSubEl = document.getElementById('paywall-sub');

// ctx: optional { title, sub } for a contextual pitch (e.g. from the
// duplicates view — "reclaim 4.2 GB").
function openPaywall(ctx) {
  paywallTitleEl.textContent = (ctx && ctx.title) || PAYWALL_DEFAULT_TITLE;
  paywallSubEl.textContent = (ctx && ctx.sub) || PAYWALL_DEFAULT_SUB;
  paywallErrorEl.classList.add('hidden');
  paywallEmailInput.value = cachedProfileEmail || paywallEmailInput.value || '';
  paywallOverlay.classList.add('visible');
  loadPaywallPricing();
}

function closePaywall() {
  paywallOverlay.classList.remove('visible');
}

// True exactly when a gated action (search, add-folder) should be
// intercepted client-side and redirected to the paywall instead of hitting
// the backend and getting a 402 back. Unconfigured licensing (the default
// for everyone who hasn't deployed trial-service/) always returns false.
function isLockedOut() {
  return licenseState.configured && !licenseState.allowed;
}

trialBannerSubscribeBtn.addEventListener('click', () => openPaywall());
paywallCloseBtn.addEventListener('click', closePaywall);
paywallOverlay.addEventListener('click', (e) => {
  if (e.target === paywallOverlay) closePaywall();
});

async function startCheckout(plan) {
  const email = paywallEmailInput.value.trim();
  if (!email || !email.includes('@')) {
    showPaywallError('Enter a valid email first.');
    return;
  }
  paywallErrorEl.classList.add('hidden');
  try {
    await window.api.licenseCheckout(email, plan, paywallProviderOverride);
    setStatus('Opened checkout in your browser -- come back and click Activate once you\'re done.');
  } catch (e) {
    showPaywallError(`Couldn't start checkout: ${e}`);
  }
}
paywallMonthlyBtn.addEventListener('click', () => startCheckout('monthly'));
paywallAnnualBtn.addEventListener('click', () => startCheckout('annual'));

paywallActivateBtn.addEventListener('click', async () => {
  const email = paywallEmailInput.value.trim();
  if (!email || !email.includes('@')) {
    showPaywallError('Enter a valid email first.');
    return;
  }
  paywallErrorEl.classList.add('hidden');
  paywallActivateBtn.disabled = true;
  try {
    licenseState = await window.api.licenseActivate(email);
    applyLicenseState();
    if (licenseState.allowed) {
      closePaywall();
      setStatus('Subscription activated -- thanks!');
    } else {
      showPaywallError("No active subscription found for that email yet -- if you just paid, this can take a minute to sync. Try Activate again shortly.");
    }
  } catch (e) {
    showPaywallError(`Couldn't check that: ${e}`);
  } finally {
    paywallActivateBtn.disabled = false;
  }
});

// ---------- Diagnostics ----------

function formatDiagnostics(info) {
  return [
    'BoxPick diagnostics',
    `Platform: ${info.platform}`,
    `Python: ${info.python_version}`,
    `Requested engine mode: ${info.requested_mode}`,
    `Image encoder (photo indexing): ${info.image_provider}`,
    `Text encoder (search): ${info.text_provider}`,
    info.gpu_fallback ? 'GPU was requested but at least one encoder fell back to CPU (see above).' : null,
    `Available providers: ${(info.available_providers || []).join(', ')}`,
    `Logs folder: ${info.logs_dir}`,
    '',
    `License: ${formatLicenseLine(info.license_status)}`,
  ].filter(Boolean).join('\n');
}

function formatLicenseLine(ls) {
  if (!ls || !ls.configured) return 'not configured (unrestricted)';
  if (ls.state === 'trial') return `trial, ${ls.trial_days_left} day(s) left`;
  if (ls.state === 'active') return `active (${ls.plan || 'unknown plan'})`;
  if (ls.state === 'expired') return `expired${ls.email ? ` (${ls.email})` : ''}`;
  return ls.state || 'unknown';
}

diagnosticsBtn.addEventListener('click', async () => {
  diagnosticsModalOverlay.classList.add('visible');
  diagnosticsBody.textContent = 'Loading...';
  try {
    const info = await window.api.diagnostics();
    diagnosticsBody.textContent = formatDiagnostics(info);
  } catch (e) {
    diagnosticsBody.textContent = `Failed to load diagnostics: ${e}`;
  }
});

diagnosticsCloseBtn.addEventListener('click', () => diagnosticsModalOverlay.classList.remove('visible'));
diagnosticsOpenLogsBtn.addEventListener('click', () => window.api.openLogsFolder());
diagnosticsCopyBtn.addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(diagnosticsBody.textContent);
    const original = diagnosticsCopyBtn.textContent;
    diagnosticsCopyBtn.textContent = 'Copied!';
    setTimeout(() => { diagnosticsCopyBtn.textContent = original; }, 1200);
  } catch (e) {
    alert(`Couldn't copy diagnostics: ${e}`);
  }
});

const diagnosticsResetBtn = document.getElementById('diagnostics-reset-btn');
diagnosticsResetBtn.addEventListener('click', async () => {
  if (!confirm('Wipe the index and re-scan every folder from scratch? This can take a while on a large library. Your original photos are not touched, but named people and any un-exported organizing will be rebuilt.')) return;
  diagnosticsResetBtn.disabled = true;
  diagnosticsResetBtn.textContent = 'Resetting…';
  try {
    const res = await window.api.resetLibrary({ keep_folders: true, keep_collections: true, reindex: true });
    diagnosticsModalOverlay.classList.remove('visible');
    setStatus(res.reindexing
      ? `Index cleared — re-indexing ${res.folders.length} folder${res.folders.length === 1 ? '' : 's'}.`
      : 'Index cleared. Add a folder to start over.');
    if (res.reindexing) startPolling();
    for (const [name, cfg] of Object.entries(TABS)) {
      if (name !== 'search' && name !== 'onthisday' && activeTab === name) cfg.load();
    }
  } catch (e) {
    alert(`Couldn't reset: ${e}`);
  } finally {
    diagnosticsResetBtn.disabled = false;
    diagnosticsResetBtn.textContent = 'Reset & re-index library';
  }
});

clearFiltersBtn.addEventListener('click', () => {
  dateFromInput.value = '';
  dateToInput.value = '';
  placeSelect.value = '';
  if (activeTab === 'search') runSearch();
});
[dateFromInput, dateToInput, placeSelect].forEach((el) =>
  el.addEventListener('change', () => { if (activeTab === 'search') runSearch(); })
);

function fmtEta(sec) {
  if (sec < 90) return 'under a minute';
  const m = Math.round(sec / 60);
  if (m < 60) return `~${m} min`;
  const h = Math.floor(m / 60);
  const rm = m % 60;
  return rm ? `~${h}h ${rm}m` : `~${h}h`;
}

function renderProgress(status) {
  const isActive = status.running || status.pending > 0;
  progressRowEl.classList.toggle('visible', isActive);
  if (!isActive) return;

  const pct = status.total > 0 ? Math.round((status.indexed / status.total) * 100) : 0;
  progressBarFillEl.style.width = `${pct}%`;

  let tail = '';
  if (status.paused) tail = ' — paused';
  else if (!status.running) tail = ' — stopped';
  else if (status.eta_seconds != null) tail = ` · ${fmtEta(status.eta_seconds)} left`;
  else if (status.rate_per_min) tail = ` · ~${Math.round(status.rate_per_min * 60).toLocaleString()}/hr`;

  progressTextEl.textContent =
    `${status.indexed.toLocaleString()} / ${status.total.toLocaleString()}` +
    (status.errors ? ` (${status.errors} err)` : '') + tail;

  pauseResumeBtn.textContent = status.paused ? 'Resume' : 'Pause';
  pauseResumeBtn.style.display = status.running || status.paused ? 'inline-block' : 'none';
}

function startPolling() {
  if (pollHandle) return;
  pollHandle = setInterval(async () => {
    const status = await window.api.jobsStatus();
    // `activeTab`/`detailReturnTab` can change while the await above is in
    // flight (a tab click fires concurrently, since this yields control
    // back to the event loop) -- refreshing whichever tab was active *at
    // read time* raced against that and could reload the wrong grid.
    // Refreshing every category grid instead sidesteps the race entirely:
    // they're cheap GETs, and reloading a currently-hidden grid is harmless.
    renderProgress(status);
    if (!status.running && !status.paused && status.pending === 0) {
      clearInterval(pollHandle);
      pollHandle = null;
      refreshPlaces();
      updateOnboardingHintVisibility();
      // 'onthisday' populates the shared #grid (like 'search' does), so
      // reloading it here regardless of the active tab would silently write
      // into a grid that's supposed to be empty/hidden behind whichever
      // tile-grid tab is actually showing -- only refresh it if it's the
      // one currently on screen, same as search's own handling below.
      for (const [name, cfg] of Object.entries(TABS)) {
        if (name !== 'search' && name !== 'onthisday') cfg.load();
      }
      if (activeTab === 'onthisday') runOnThisDay();
    }
  }, 1500);
}

pauseResumeBtn.addEventListener('click', async () => {
  const status = await window.api.jobsStatus();
  if (status.paused) {
    await window.api.jobsResume();
  } else {
    await window.api.jobsPause();
  }
  const fresh = await window.api.jobsStatus();
  renderProgress(fresh);
});

// ---------- Tabs ----------

function clearMainGrid() {
  gridEl.innerHTML = '';
  emptyEl.style.display = 'none';
  gridToolbarEl.classList.add('hidden');
  exitSelectionMode();
}

function showTab(tab) {
  activeTab = tab;
  if (tab !== 'people') clearPeopleSelection();
  detailReturnTab = null;
  currentDetailCollectionId = null;
  lastDetailReopen = null;
  detailHeaderEl.classList.add('hidden');
  searchPanelEl.classList.toggle('hidden', tab !== 'search');
  onthisdayToolbarEl.classList.toggle('hidden', tab !== 'onthisday');

  for (const [name, cfg] of Object.entries(TABS)) {
    if (name === 'search' || name === 'onthisday') continue;
    cfg.toolbar.classList.toggle('hidden', name !== tab);
    cfg.grid.classList.toggle('hidden', name !== tab);
  }

  document.querySelectorAll('.tab-btn').forEach((btn) => btn.classList.remove('active'));
  document.getElementById(`tab-${tab}`).classList.add('active');

  clearMainGrid();
  if (tab === 'search') {
    if (queryInput.value.trim().length >= MIN_QUERY_LENGTH) runSearch();
  } else if (tab === 'onthisday') {
    runOnThisDay();
  } else {
    TABS[tab].load();
  }
}

Object.keys(TABS).forEach((tab) => {
  document.getElementById(`tab-${tab}`).addEventListener('click', () => showTab(tab));
});

// ---------- Generic detail view (people/places/moods/collections click-through) ----------

async function openDetail(kind, displayName, photosPromiseFactory, collectionId = null) {
  detailReturnTab = kind;
  currentDetailCollectionId = collectionId;
  lastDetailReopen = () => openDetail(kind, displayName, photosPromiseFactory, collectionId);

  TABS[kind].toolbar.classList.add('hidden');
  TABS[kind].grid.classList.add('hidden');
  detailHeaderEl.classList.remove('hidden');
  detailNameEl.textContent = displayName;

  deleteCollectionBtn.classList.toggle('hidden', collectionId === null);
  deleteCollectionBtn.onclick = collectionId === null ? null : async () => {
    if (!confirm(`Delete "${displayName}"? This only removes the collection -- your photos and files are untouched.`)) return;
    await window.api.deleteCollection(collectionId);
    showTab(kind);
  };

  exitSelectionMode();
  const { results } = await photosPromiseFactory();
  detailCountEl.textContent = `${results.length} photo${results.length === 1 ? '' : 's'}`;
  renderResults(results);
}

backBtn.addEventListener('click', () => {
  if (detailReturnTab) showTab(detailReturnTab);
});

// ---------- Creating / deleting custom collections ----------

function renderNewCard(kind, circular) {
  const card = document.createElement('div');
  card.className = circular ? 'person-card' : 'tile-card';
  card.style.boxShadow = 'none';
  card.style.background = 'transparent';
  card.style.border = 'none';
  card.style.cursor = 'default';

  const inner = document.createElement('div');
  inner.className = 'new-card';
  const plus = document.createElement('span');
  plus.className = 'plus';
  plus.textContent = '+';
  const label = document.createElement('span');
  label.textContent = 'New';
  inner.appendChild(plus);
  inner.appendChild(label);
  inner.addEventListener('click', async () => {
    const name = await showNamePrompt('New collection');
    if (!name) return;
    await window.api.createCollection(kind, name);
    TABS[kind].load();
  });

  card.appendChild(inner);
  return card;
}

function attachDeleteBadge(card, kind, col, onDeleted) {
  const badge = document.createElement('div');
  badge.className = 'custom-badge';
  badge.textContent = 'Custom';

  const delBtn = document.createElement('button');
  delBtn.className = 'delete-collection-badge';
  delBtn.textContent = '✕';
  delBtn.title = 'Delete this collection';
  delBtn.addEventListener('click', async (e) => {
    e.stopPropagation();
    if (!confirm(`Delete "${col.name}"? This only removes the collection -- your photos and files are untouched.`)) return;
    await window.api.deleteCollection(col.id);
    onDeleted();
  });

  card.appendChild(badge);
  card.appendChild(delBtn);
}

function renderTileCollectionCard(kind, col) {
  const card = document.createElement('div');
  card.className = 'tile-card';
  attachDeleteBadge(card, kind, col, () => TABS[kind].load());

  const img = document.createElement('img');
  img.src = col.representative_thumbnail_path ? toFileUrl(col.representative_thumbnail_path) : PLACEHOLDER_THUMB;

  const label = document.createElement('div');
  label.className = 'tile-label';
  label.textContent = col.name;

  const count = document.createElement('div');
  count.className = 'tile-count';
  count.textContent = `${col.photo_count} photo${col.photo_count === 1 ? '' : 's'}`;

  card.appendChild(img);
  card.appendChild(label);
  card.appendChild(count);
  card.addEventListener('click', () =>
    openDetail(kind, col.name, () => window.api.collectionPhotos(col.id), col.id)
  );
  return card;
}

// ---------- People grid ----------

async function loadPeopleGrid() {
  const grid = TABS.people.grid;
  grid.innerHTML = '';
  grid.appendChild(renderNewCard('people', true));

  let customCollections = [];
  try {
    ({ collections: customCollections } = await window.api.listCollections('people'));
  } catch (e) { /* non-fatal */ }
  for (const col of customCollections) {
    const card = document.createElement('div');
    card.className = 'person-card';
    attachDeleteBadge(card, 'people', col, () => TABS.people.load());

    const img = document.createElement('img');
    img.className = 'face-thumb';
    img.src = col.representative_thumbnail_path ? toFileUrl(col.representative_thumbnail_path) : PLACEHOLDER_THUMB;
    img.addEventListener('click', () => openDetail('people', col.name, () => window.api.collectionPhotos(col.id), col.id));

    const count = document.createElement('div');
    count.className = 'face-count';
    count.textContent = `${col.photo_count} photo${col.photo_count === 1 ? '' : 's'}`;

    const label = document.createElement('div');
    label.style.cssText = 'font-size:12px; font-weight:600;';
    label.textContent = col.name;

    card.appendChild(img);
    card.appendChild(count);
    card.appendChild(label);
    grid.appendChild(card);
  }

  let people = [];
  try {
    ({ people } = await window.api.listPeople());
  } catch (e) {
    return;
  }
  clearPeopleSelection();
  for (const person of people) {
    const card = document.createElement('div');
    card.className = 'person-card';
    card.dataset.personId = person.id;

    const selectBtn = document.createElement('button');
    selectBtn.className = 'person-select';
    selectBtn.type = 'button';
    selectBtn.textContent = '✓';
    selectBtn.title = 'Select for merge or delete';
    selectBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      togglePersonSelected(person, card);
    });
    card.appendChild(selectBtn);

    const img = document.createElement('img');
    img.className = 'face-thumb';
    img.src = toFileUrl(person.representative_thumbnail_path);
    img.title = 'View all photos of this person';
    img.addEventListener('click', () => {
      if (selectedPeople.size > 0) { togglePersonSelected(person, card); return; }
      openDetail('people', person.name || 'Unnamed person', () => window.api.personPhotos(person.id));
    });

    const count = document.createElement('div');
    count.className = 'face-count';
    count.textContent = `${person.face_count} photo${person.face_count === 1 ? '' : 's'}`;

    const nameInput = document.createElement('input');
    nameInput.className = 'name-input';
    nameInput.type = 'text';
    nameInput.placeholder = 'Add name';
    nameInput.value = person.name || '';
    nameInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') nameInput.blur(); });
    nameInput.addEventListener('blur', async () => {
      const newName = nameInput.value.trim();
      if (newName === (person.name || '')) return;
      person.name = newName;
      await window.api.renamePerson(person.id, newName || null);
    });

    card.appendChild(img);
    card.appendChild(count);
    card.appendChild(nameInput);
    grid.appendChild(card);
  }
}

function togglePersonSelected(person, card) {
  if (selectedPeople.has(person.id)) {
    selectedPeople.delete(person.id);
    card.classList.remove('person-selected');
  } else {
    selectedPeople.set(person.id, person);
    card.classList.add('person-selected');
  }
  refreshPeopleBulkBar();
}

function clearPeopleSelection() {
  selectedPeople.clear();
  TABS.people.grid.classList.remove('people-grid-selecting');
  TABS.people.grid.querySelectorAll('.person-card.person-selected')
    .forEach((c) => c.classList.remove('person-selected'));
  refreshPeopleBulkBar();
}

function refreshPeopleBulkBar() {
  const n = selectedPeople.size;
  peopleBulkBarEl.classList.toggle('visible', n > 0);
  TABS.people.grid.classList.toggle('people-grid-selecting', n > 0);
  peopleBulkCountEl.textContent = `${n} selected`;
  peopleMergeBtn.disabled = n < 2;
}

peopleBulkCancelBtn.addEventListener('click', clearPeopleSelection);

peopleMergeBtn.addEventListener('click', async () => {
  const chosen = [...selectedPeople.values()];
  if (chosen.length < 2) return;
  // Keep the cluster with the most photos as the target -- it has the
  // strongest representative embedding for future matching.
  chosen.sort((a, b) => (b.face_count || 0) - (a.face_count || 0) || a.id - b.id);
  const target = chosen[0];
  const sources = chosen.slice(1).map((p) => p.id);
  const named = chosen.find((p) => p.name)?.name;
  if (!confirm(`Merge ${chosen.length} face groups into one${named ? ` ("${named}")` : ''}? Future photos of this person will use the combined data.`)) return;
  peopleMergeBtn.disabled = true;
  try {
    await window.api.mergePeople(target.id, sources);
    setStatus('Merged.');
  } catch (e) {
    alert(`Couldn't merge: ${e}`);
  }
  clearPeopleSelection();
  await TABS.people.load();
});

peopleDeleteBtn.addEventListener('click', async () => {
  const chosen = [...selectedPeople.values()];
  if (chosen.length === 0) return;
  if (!confirm(`Remove ${chosen.length} face group${chosen.length === 1 ? '' : 's'}? The photos are kept — only the grouping is deleted.`)) return;
  peopleDeleteBtn.disabled = true;
  try {
    for (const p of chosen) await window.api.deletePerson(p.id);
    setStatus('Removed.');
  } catch (e) {
    alert(`Couldn't delete: ${e}`);
  } finally {
    peopleDeleteBtn.disabled = false;
  }
  clearPeopleSelection();
  await TABS.people.load();
});

// ---------- Places grid ----------

async function loadPlacesGrid() {
  const grid = TABS.places.grid;
  grid.innerHTML = '';
  grid.appendChild(renderNewCard('places', false));

  let customCollections = [];
  try {
    ({ collections: customCollections } = await window.api.listCollections('places'));
  } catch (e) { /* non-fatal */ }
  for (const col of customCollections) grid.appendChild(renderTileCollectionCard('places', col));

  let places = [];
  try {
    ({ places } = await window.api.places());
  } catch (e) {
    return;
  }
  for (const place of places) {
    const card = document.createElement('div');
    card.className = 'tile-card';
    card.addEventListener('click', () => openDetail('places', place.place_name, () => window.api.placePhotos(place.place_name)));

    const img = document.createElement('img');
    img.src = toFileUrl(place.representative_thumbnail_path);

    const label = document.createElement('div');
    label.className = 'tile-label';
    label.textContent = place.place_name;

    const count = document.createElement('div');
    count.className = 'tile-count';
    count.textContent = `${place.photo_count} photo${place.photo_count === 1 ? '' : 's'}`;

    card.appendChild(img);
    card.appendChild(label);
    card.appendChild(count);
    grid.appendChild(card);
  }
}

// ---------- Moods grid ----------

async function loadMoodsGrid() {
  const grid = TABS.moods.grid;
  grid.innerHTML = '';
  grid.appendChild(renderNewCard('moods', false));

  let customCollections = [];
  try {
    ({ collections: customCollections } = await window.api.listCollections('moods'));
  } catch (e) { /* non-fatal */ }
  for (const col of customCollections) grid.appendChild(renderTileCollectionCard('moods', col));

  let moods = [];
  try {
    ({ moods } = await window.api.listMoods());
  } catch (e) {
    return;
  }
  for (const m of moods) {
    const card = document.createElement('div');
    card.className = 'tile-card';
    card.addEventListener('click', () => openDetail('moods', m.mood, () => window.api.moodPhotos(m.mood)));

    const img = document.createElement('img');
    img.src = toFileUrl(m.representative_thumbnail_path);

    const label = document.createElement('div');
    label.className = 'tile-label';
    label.innerHTML = `<span class="mood-emoji">${MOOD_EMOJI[m.mood] || ''}</span>${m.mood}`;

    const count = document.createElement('div');
    count.className = 'tile-count';
    count.textContent = `${m.photo_count} photo${m.photo_count === 1 ? '' : 's'}`;

    card.appendChild(img);
    card.appendChild(label);
    card.appendChild(count);
    grid.appendChild(card);
  }
}

// ---------- Documents grid ----------
// A tile-grid of: "+ New" collection, a virtual "All Documents" card (not a
// real collection -- routes into the shared photo grid so selection/copy
// works the same way, but has no delete/move since there's no collection
// backing it), and the user's own document collections.

async function loadDocumentsGrid() {
  const grid = TABS.documents.grid;
  grid.innerHTML = '';
  grid.appendChild(renderNewCard('documents', false));

  let documents = [];
  try {
    ({ documents } = await window.api.listDocuments());
  } catch (e) {
    documents = [];
  }

  const allCard = document.createElement('div');
  allCard.className = 'tile-card';
  const allImg = document.createElement('img');
  allImg.src = documents[0] ? toFileUrl(documents[0].thumbnail_path) : PLACEHOLDER_THUMB;
  const allLabel = document.createElement('div');
  allLabel.className = 'tile-label';
  allLabel.textContent = 'All Documents';
  const allCount = document.createElement('div');
  allCount.className = 'tile-count';
  allCount.textContent = `${documents.length} photo${documents.length === 1 ? '' : 's'}`;
  allCard.appendChild(allImg);
  allCard.appendChild(allLabel);
  allCard.appendChild(allCount);
  allCard.addEventListener('click', () => openDetail('documents', 'All Documents', async () => ({ results: documents })));
  grid.appendChild(allCard);

  // Auto sub-type cards (id_card / receipt / screenshot / note / form; the
  // classifier's leftovers land in "other"). Shown only when non-empty.
  const DOC_TYPE_META = {
    id_card: { label: 'ID & cards', emoji: '🪪' },
    receipt: { label: 'Receipts & bills', emoji: '🧾' },
    screenshot: { label: 'Screenshots', emoji: '📱' },
    note: { label: 'Notes & whiteboards', emoji: '📝' },
    form: { label: 'Forms & pages', emoji: '📄' },
    other: { label: 'Other documents', emoji: '🗂️' },
  };
  for (const [type, meta] of Object.entries(DOC_TYPE_META)) {
    const inType = documents.filter((d) => (d.doc_type || 'other') === type);
    if (inType.length === 0) continue;
    const card = document.createElement('div');
    card.className = 'tile-card';
    const img = document.createElement('img');
    img.src = toFileUrl(inType[0].thumbnail_path);
    const label = document.createElement('div');
    label.className = 'tile-label';
    label.innerHTML = `<span class="mood-emoji">${meta.emoji}</span>${meta.label}`;
    const count = document.createElement('div');
    count.className = 'tile-count';
    count.textContent = `${inType.length} photo${inType.length === 1 ? '' : 's'}`;
    card.append(img, label, count);
    card.addEventListener('click', () => openDetail('documents', meta.label, async () => ({ results: inType })));
    grid.appendChild(card);
  }

  let customCollections = [];
  try {
    ({ collections: customCollections } = await window.api.listCollections('documents'));
  } catch (e) { /* non-fatal */ }
  for (const col of customCollections) grid.appendChild(renderTileCollectionCard('documents', col));
}

// ---------- On This Day ----------

async function runOnThisDay() {
  try {
    const { results } = await window.api.onThisDay();
    renderResults(results, 'No photos from this day in previous years -- check back as your library grows.');
  } catch (e) {
    renderResults([], 'No photos from this day in previous years -- check back as your library grows.');
  }
}

// ---------- Duplicates ----------

const DUP_TIERS = [
  { key: 'exact', title: 'Identical files', blurb: 'Byte-for-byte copies of the same file — always safe to remove all but one.' },
  { key: 'near', title: 'Same photo, different file', blurb: 'One image re-saved, resized, or stripped of metadata. Visually identical.' },
  { key: 'capture', title: 'Same shot, different renditions', blurb: 'RAW/JPEG/HEIC versions of one photo, or an EXIF-preserving edit — matched by camera, exact shutter time and matching pixels.' },
  { key: 'similar', title: 'Same moment', blurb: 'Burst frames or the same scene shot seconds apart. Different expressions of one person are not grouped here — but glance before removing.' },
];

function formatBytes(n) {
  if (!n) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
  return `${(n / 1024 ** i).toFixed(i ? 1 : 0)} ${units[i]}`;
}

async function loadDuplicatesView() {
  duplicatesViewEl.innerHTML = '';
  let data = { exact: [], near: [], capture: [], similar: [], stats: {}, preparing: {} };
  try {
    data = await window.api.listDuplicates();
  } catch (e) { /* non-fatal */ }

  const total = DUP_TIERS.reduce((s, t) => s + (data[t.key]?.length || 0), 0);
  const prep = data.preparing || {};
  duplicatesEmptyEl.classList.toggle('hidden', total > 0 || prep.running);
  duplicatesViewEl.classList.toggle('hidden', total === 0 && !prep.running);

  if (prep.running) {
    const pct = prep.total ? Math.round((prep.done / prep.total) * 100) : 0;
    const banner = document.createElement('div');
    banner.className = 'dup-summary glass';
    banner.innerHTML = `Preparing your library — analysed <strong>${prep.done.toLocaleString()}</strong> of ${prep.total.toLocaleString()} photos (${pct}%). Results below fill in as it runs.`;
    duplicatesViewEl.appendChild(banner);
    clearTimeout(loadDuplicatesView._t);
    loadDuplicatesView._t = setTimeout(() => { if (activeTab === 'duplicates') loadDuplicatesView(); }, 2500);
  }

  if (total === 0) return;

  const stats = data.stats || {};
  const reclaim = stats.reclaimable_bytes || 0;
  const removableCount = Math.max(0, (stats.photos || 0) - (stats.groups || 0));
  lastReclaimBytes = reclaim;
  applyLicenseState(); // let the trial banner quote the figure

  let contextLine = 'One keeper is pre-selected per group; nothing is removed until you confirm, and removals go to the Recycle Bin.';
  if (licenseState.configured && licenseState.state === 'expired') {
    contextLine = 'Your trial has ended — <a href="#" id="dup-reclaim-subscribe" style="color:var(--orange-deep);font-weight:600;">subscribe to reclaim this space</a>. The groups and keeper picks stay visible either way.';
  } else if (licenseState.configured && licenseState.state === 'trial' && typeof licenseState.trial_days_left === 'number') {
    contextLine = `You have ${licenseState.trial_days_left} day${licenseState.trial_days_left === 1 ? '' : 's'} of trial left — plenty of time to clean this up. Removals go to the Recycle Bin.`;
  }

  const banner = document.createElement('div');
  banner.className = 'reclaim-banner';
  banner.innerHTML = `
    <div class="num">${formatBytes(reclaim)}</div>
    <div class="txt">reclaimable — <strong>${removableCount.toLocaleString()}</strong> duplicate file${removableCount === 1 ? '' : 's'}
    across <strong>${(stats.groups || 0).toLocaleString()}</strong> group${stats.groups === 1 ? '' : 's'}.
    ${contextLine}</div>`;
  duplicatesViewEl.appendChild(banner);
  const subLink = document.getElementById('dup-reclaim-subscribe');
  if (subLink) subLink.addEventListener('click', (e) => {
    e.preventDefault();
    openPaywall({
      title: `Reclaim ${formatBytes(reclaim)} of duplicate photos`,
      sub: 'Subscribing unlocks removing duplicates plus new search and indexing. Everything already found stays exactly as it is.',
    });
  });

  for (const tier of DUP_TIERS) {
    const groups = data[tier.key] || [];
    if (groups.length === 0) continue;

    const section = document.createElement('section');
    section.className = 'dup-section';
    const head = document.createElement('div');
    head.className = 'dup-section-head';
    head.innerHTML = `<h3>${tier.title} <span class="dup-count">${groups.length}</span></h3><p>${tier.blurb}</p>`;
    section.appendChild(head);
    for (const group of groups) {
      section.appendChild(renderDuplicateGroup(group, tier.key));
    }
    duplicatesViewEl.appendChild(section);
  }
}

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

function dupFactsHtml(facts) {
  if (!facts) return '';
  const bits = [];
  if (facts.resolution) bits.push(`<span class="fact-strong">${esc(facts.resolution)}</span>`);
  if (facts.size_human) bits.push(esc(facts.size_human));
  bits.push(facts.has_date ? '<span class="fact-yes">date ✓</span>' : '<span class="fact-no">no date</span>');
  bits.push(facts.has_gps ? '<span class="fact-yes">GPS ✓</span>' : '<span class="fact-no">no GPS</span>');
  let html = bits.join(' · ');
  if (facts.folder) html += `<br><span class="fact-no">in /${esc(facts.folder)}</span>`;
  return html;
}

function renderDuplicateGroup(group, tierKey) {
  const container = document.createElement('div');
  container.className = 'dup-group glass';

  const removable = group.filter((p) => !p.keep);

  const top = document.createElement('div');
  top.className = 'dup-group-top';
  const label = document.createElement('div');
  label.className = 'dup-group-label';
  label.textContent = `${group.length} files · ${removable.length} duplicate${removable.length === 1 ? '' : 's'}`;
  top.appendChild(label);

  const groupBtn = document.createElement('button');
  groupBtn.className = 'dup-group-remove';
  groupBtn.textContent = `Remove ${removable.length} → Recycle Bin`;
  groupBtn.disabled = removable.length === 0;
  groupBtn.addEventListener('click', () => removeDuplicates(removable, container, groupBtn, `all ${removable.length} duplicate${removable.length === 1 ? '' : 's'} in this group`));
  top.appendChild(groupBtn);
  container.appendChild(top);

  const row = document.createElement('div');
  row.className = 'dup-row';

  group.forEach((photo, index) => {
    const item = document.createElement('div');
    item.className = 'dup-item';
    if (photo.keep) item.classList.add('is-keeper');
    item.dataset.photoId = photo.photo_id;

    if (photo.keep) {
      const badge = document.createElement('div');
      badge.className = 'dup-keep-badge';
      badge.textContent = 'Keeper';
      item.appendChild(badge);
    }

    const img = document.createElement('img');
    img.src = toFileUrl(photo.thumbnail_path);
    img.loading = 'lazy';
    img.title = photo.path;
    img.addEventListener('click', () => openLightbox(group, index));
    img.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      e.stopPropagation();
      showContextMenu(e.clientX, e.clientY, photo.path);
    });
    item.appendChild(img);

    const facts = document.createElement('div');
    facts.className = 'dup-facts';
    facts.innerHTML = dupFactsHtml(photo.facts);
    item.appendChild(facts);

    const why = document.createElement('div');
    if (photo.keep) {
      why.className = 'dup-why keeper';
      why.textContent = photo.keep_reason || 'Suggested keeper';
    } else if (photo.dup_note) {
      why.className = 'dup-why loser';
      why.textContent = photo.dup_note;
    }
    if (why.textContent) item.appendChild(why);

    const trashBtn = document.createElement('button');
    trashBtn.className = 'dup-trash-btn';
    trashBtn.textContent = photo.keep ? 'Remove the keeper' : '🗑 Recycle Bin';
    trashBtn.addEventListener('click', () => {
      const name = photo.path.split(/[\\/]/).pop();
      removeDuplicates([photo], container, trashBtn, `"${name}"${photo.keep ? ' (this is the suggested keeper)' : ''}`);
    });
    item.appendChild(trashBtn);

    row.appendChild(item);
  });

  container.appendChild(row);
  return container;
}

// Shared removal path for the per-photo and per-group buttons.
async function removeDuplicates(photos, container, triggerBtn, description) {
  if (photos.length === 0) return;

  // Removing duplicates is a paid action once the trial ends — but the
  // groups, the reclaim figure and the keeper reasoning all stay visible.
  if (isLockedOut()) {
    openPaywall({
      title: lastReclaimBytes > 0 ? `Reclaim ${formatBytes(lastReclaimBytes)} of duplicate photos` : 'Subscribe to remove duplicates',
      sub: 'Your trial has ended. Subscribing unlocks removing duplicates plus new search and indexing — nothing already found is hidden.',
    });
    return;
  }

  if (!confirm(`Send ${description} to the Recycle Bin?\n\nReversible: you can Undo right after, or restore from the Recycle Bin later.`)) return;

  const original = triggerBtn.textContent;
  triggerBtn.disabled = true;
  triggerBtn.textContent = 'Removing…';

  let results = [];
  try {
    ({ results } = await window.api.trashPhotos(photos.map((p) => ({ photoId: p.photo_id, path: p.path }))));
  } catch (e) {
    alert(`Couldn't remove: ${e}`);
    triggerBtn.disabled = false;
    triggerBtn.textContent = original;
    return;
  }

  const removed = [];
  const failed = [];
  for (const r of results) {
    if (r.ok) {
      removed.push({ photoId: r.photoId, path: r.path });
      const el = container.querySelector(`.dup-item[data-photo-id="${r.photoId}"]`);
      if (el) el.remove();
    } else {
      failed.push(r);
    }
  }

  // Collapse a group that no longer has ≥2 files.
  const remainingItems = container.querySelectorAll('.dup-item').length;
  if (remainingItems <= 1) {
    const section = container.closest('.dup-section');
    container.remove();
    if (section && section.querySelectorAll('.dup-group').length === 0) section.remove();
  } else {
    // refresh the group's remove button + label
    const stillRemovable = [...container.querySelectorAll('.dup-item:not(.is-keeper)')].length;
    const gb = container.querySelector('.dup-group-remove');
    if (gb) { gb.textContent = `Remove ${stillRemovable} → Recycle Bin`; gb.disabled = stillRemovable === 0; }
    const lb = container.querySelector('.dup-group-label');
    if (lb) lb.textContent = `${remainingItems} files · ${stillRemovable} duplicate${stillRemovable === 1 ? '' : 's'}`;
  }

  if (duplicatesViewEl.querySelectorAll('.dup-group').length === 0) {
    duplicatesViewEl.innerHTML = '';
    duplicatesEmptyEl.classList.remove('hidden');
    duplicatesViewEl.classList.add('hidden');
  }

  if (removed.length) showUndoToast(removed);
  if (failed.length) {
    setStatus(`${failed.length} file${failed.length === 1 ? '' : 's'} couldn't be removed (locked or already gone).`);
  }
}

// ---- Undo toast ----
let dupUndoStack = [];
let dupUndoTimer = null;
const dupUndoToastEl = document.getElementById('dup-undo-toast');
const dupUndoMsgEl = document.getElementById('dup-undo-msg');

function showUndoToast(removed) {
  dupUndoStack = removed;
  dupUndoMsgEl.textContent = `Moved ${removed.length} file${removed.length === 1 ? '' : 's'} to the Recycle Bin.`;
  dupUndoToastEl.classList.add('visible');
  clearTimeout(dupUndoTimer);
  dupUndoTimer = setTimeout(() => dupUndoToastEl.classList.remove('visible'), 9000);
}

document.getElementById('dup-undo-btn').addEventListener('click', async () => {
  const items = dupUndoStack.slice();
  dupUndoStack = [];
  dupUndoToastEl.classList.remove('visible');
  if (items.length === 0) return;
  setStatus(`Restoring ${items.length} file${items.length === 1 ? '' : 's'}…`);
  let ok = 0;
  let manual = 0;
  for (const it of items) {
    try {
      const r = await window.api.restorePhoto(it.photoId, it.path);
      if (r.fileRestored) ok++; else manual++;
    } catch { manual++; }
  }
  if (activeTab === 'duplicates') await loadDuplicatesView();
  setStatus(manual === 0
    ? `Restored ${ok} file${ok === 1 ? '' : 's'}.`
    : `Restored ${ok}. ${manual} still in the Recycle Bin — use the Recycle Bin button to restore ${manual === 1 ? 'it' : 'them'} by hand.`);
});

document.getElementById('dup-rbin-btn').addEventListener('click', () => window.api.openRecycleBin());

// ---------- Selection & bulk actions ----------

function updateBulkBar() {
  bulkBarEl.classList.toggle('visible', selectionMode && selectedPhotoIds.size > 0);
  bulkCountEl.textContent = `${selectedPhotoIds.size} selected`;
  const inCustomCollection = currentDetailCollectionId !== null;
  bulkMoveBtn.classList.toggle('hidden', !inCustomCollection);
  bulkRemoveBtn.classList.toggle('hidden', !inCustomCollection);
}

function exitSelectionMode() {
  selectionMode = false;
  selectedPhotoIds.clear();
  selectToggleBtn.textContent = 'Select';
  gridEl.classList.remove('selecting');
  document.querySelectorAll('#grid .card.selected').forEach((c) => c.classList.remove('selected'));
  updateBulkBar();
}

selectToggleBtn.addEventListener('click', () => {
  if (selectionMode) {
    exitSelectionMode();
  } else {
    selectionMode = true;
    selectToggleBtn.textContent = 'Cancel select';
    gridEl.classList.add('selecting');
    updateBulkBar();
  }
});

function togglePhotoSelection(photoId, cardEl) {
  if (selectedPhotoIds.has(photoId)) {
    selectedPhotoIds.delete(photoId);
    cardEl.classList.remove('selected');
  } else {
    selectedPhotoIds.add(photoId);
    cardEl.classList.add('selected');
  }
  updateBulkBar();
}

async function refreshBulkCollectionOptions() {
  const kind = bulkKindSelect.value;
  let collections = [];
  try {
    ({ collections } = await window.api.listCollections(kind));
  } catch (e) { /* non-fatal */ }
  bulkCollectionSelect.innerHTML = '';
  const newOpt = document.createElement('option');
  newOpt.value = '__new__';
  newOpt.textContent = '+ New collection...';
  bulkCollectionSelect.appendChild(newOpt);
  for (const c of collections) {
    const opt = document.createElement('option');
    opt.value = String(c.id);
    opt.textContent = `${c.name} (${c.photo_count})`;
    bulkCollectionSelect.appendChild(opt);
  }
  bulkNewNameInput.classList.toggle('hidden', bulkCollectionSelect.value !== '__new__');
}

bulkKindSelect.addEventListener('change', refreshBulkCollectionOptions);
bulkCollectionSelect.addEventListener('change', () => {
  bulkNewNameInput.classList.toggle('hidden', bulkCollectionSelect.value !== '__new__');
});

async function resolveTargetCollectionId() {
  if (bulkCollectionSelect.value === '__new__') {
    const name = bulkNewNameInput.value.trim();
    if (!name) {
      alert('Enter a name for the new collection first.');
      return null;
    }
    const created = await window.api.createCollection(bulkKindSelect.value, name);
    return created.id;
  }
  return parseInt(bulkCollectionSelect.value, 10);
}

bulkCopyBtn.addEventListener('click', async () => {
  const targetId = await resolveTargetCollectionId();
  if (targetId === null) return;
  await window.api.addToCollection(targetId, Array.from(selectedPhotoIds));
  exitSelectionMode();
});

bulkMoveBtn.addEventListener('click', async () => {
  if (currentDetailCollectionId === null) return;
  const targetId = await resolveTargetCollectionId();
  if (targetId === null) return;
  const ids = Array.from(selectedPhotoIds);
  await window.api.addToCollection(targetId, ids);
  await window.api.removeFromCollection(currentDetailCollectionId, ids);
  exitSelectionMode();
  if (lastDetailReopen) lastDetailReopen();
});

bulkRemoveBtn.addEventListener('click', async () => {
  if (currentDetailCollectionId === null) return;
  await window.api.removeFromCollection(currentDetailCollectionId, Array.from(selectedPhotoIds));
  exitSelectionMode();
  if (lastDetailReopen) lastDetailReopen();
});

bulkCancelBtn.addEventListener('click', exitSelectionMode);

bulkShareBtn.addEventListener('click', async () => {
  const paths = Array.from(document.querySelectorAll('#grid .card.selected')).map((c) => c.dataset.path);
  if (paths.length === 0) return;
  bulkShareBtn.disabled = true;
  const original = bulkShareBtn.textContent;
  try {
    await window.api.sharePhotos(paths);
    bulkShareBtn.textContent = 'Copied!';
    setStatus(`Copied ${paths.length} photo${paths.length === 1 ? '' : 's'} to the clipboard -- paste anywhere to share`);
  } catch (e) {
    alert(`Couldn't copy those photos: ${e}`);
  } finally {
    setTimeout(() => { bulkShareBtn.textContent = original; bulkShareBtn.disabled = false; }, 1200);
  }
});

shareAppBtn.addEventListener('click', () => window.api.shareApp());

// ---------- In-app image viewer (lightbox) ----------

let lightboxResults = [];
let lightboxIndex = -1;

function renderLightbox() {
  const photo = lightboxResults[lightboxIndex];
  if (!photo) return;
  lightboxImg.src = toFileUrl(photo.path); // full original file, not the thumbnail
  lightboxCaption.textContent = photo.place_name
    ? `${photo.path.split(/[\\/]/).pop()} — ${photo.place_name}`
    : photo.path.split(/[\\/]/).pop();
  lightboxPrevBtn.disabled = lightboxIndex <= 0;
  lightboxNextBtn.disabled = lightboxIndex >= lightboxResults.length - 1;
  lightboxShowBtn.onclick = () => window.api.showInFolder(photo.path);
}

function openLightbox(results, index) {
  lightboxResults = results;
  lightboxIndex = index;
  renderLightbox();
  lightboxOverlay.classList.add('visible');
}

function closeLightbox() {
  lightboxOverlay.classList.remove('visible');
  lightboxImg.src = '';
}

lightboxCloseBtn.addEventListener('click', closeLightbox);
lightboxOverlay.addEventListener('click', (e) => {
  if (e.target === lightboxOverlay) closeLightbox();
});
lightboxPrevBtn.addEventListener('click', () => {
  if (lightboxIndex > 0) { lightboxIndex -= 1; renderLightbox(); }
});
lightboxNextBtn.addEventListener('click', () => {
  if (lightboxIndex < lightboxResults.length - 1) { lightboxIndex += 1; renderLightbox(); }
});
document.addEventListener('keydown', (e) => {
  if (!lightboxOverlay.classList.contains('visible')) return;
  if (e.key === 'Escape') closeLightbox();
  if (e.key === 'ArrowLeft') lightboxPrevBtn.click();
  if (e.key === 'ArrowRight') lightboxNextBtn.click();
});

// ---------- Right-click context menu ----------

let contextMenuPath = null;

function showContextMenu(x, y, path) {
  contextMenuPath = path;
  contextMenuEl.style.left = `${x}px`;
  contextMenuEl.style.top = `${y}px`;
  contextMenuEl.classList.remove('hidden');
}

function hideContextMenu() {
  contextMenuEl.classList.add('hidden');
  contextMenuPath = null;
}

contextMenuShowBtn.addEventListener('click', () => {
  if (contextMenuPath) window.api.showInFolder(contextMenuPath);
  hideContextMenu();
});
document.addEventListener('click', (e) => {
  if (!contextMenuEl.contains(e.target)) hideContextMenu();
});
document.addEventListener('contextmenu', (e) => {
  // Right-clicking anywhere that isn't a photo (handled per-element below,
  // which stopPropagation()s) should just close any menu already open,
  // rather than leaving a stale one from a previous right-click on screen.
  if (!e.defaultPrevented) hideContextMenu();
});

// ---------- Search / shared results grid ----------

function renderResults(results, emptyMessage) {
  gridEl.innerHTML = '';
  emptyMessageEl.textContent = emptyMessage || DEFAULT_EMPTY_MESSAGE;
  emptyEl.style.display = results.length ? 'none' : 'block';
  gridToolbarEl.classList.toggle('hidden', results.length === 0);
  gridEl.classList.toggle('selecting', selectionMode);

  results.forEach((r, index) => {
    const card = document.createElement('div');
    card.className = 'card';
    card.dataset.photoId = r.photo_id;
    card.dataset.path = r.path;

    const check = document.createElement('div');
    check.className = 'select-check';
    check.textContent = '✓';
    card.appendChild(check);

    const img = document.createElement('img');
    img.src = toFileUrl(r.thumbnail_path);
    img.loading = 'lazy';
    card.appendChild(img);

    const meta = document.createElement('div');
    meta.className = 'meta';
    meta.textContent = r.path.split(/[\\/]/).pop();
    meta.title = r.place_name ? `${r.path} — ${r.place_name}` : r.path;
    card.appendChild(meta);

    if (r.text_snippet) {
      const snippet = document.createElement('div');
      snippet.className = 'snippet';
      snippet.textContent = r.text_snippet;
      card.appendChild(snippet);
    }

    card.addEventListener('click', () => {
      if (selectionMode) {
        togglePhotoSelection(r.photo_id, card);
      } else {
        openLightbox(results, index);
      }
    });
    card.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      e.stopPropagation();
      showContextMenu(e.clientX, e.clientY, r.path);
    });
    gridEl.appendChild(card);
  });
}

function currentFilters() {
  const filters = {};
  if (dateFromInput.value) filters.date_from = dateFromInput.value;
  if (dateToInput.value) filters.date_to = dateToInput.value;
  if (placeSelect.value) filters.place = placeSelect.value;
  return filters;
}

async function runSearch() {
  const query = queryInput.value.trim();
  if (!sidecarReady) return;
  if (query.length < MIN_QUERY_LENGTH) {
    clearMainGrid();
    return;
  }
  if (isLockedOut()) {
    openPaywall();
    return;
  }
  try {
    const { results } = await window.api.search(query, 60, currentFilters());
    renderResults(results);
  } catch (e) {
    // Defense in depth against a stale local licenseState -- the backend's
    // 402 is the real enforcement.
    if (String(e).includes('trial has ended')) {
      refreshLicenseState();
      openPaywall();
      return;
    }
    progressTextEl.textContent = `search failed: ${e}`;
    progressRowEl.classList.add('visible');
  }
}

// Debounced, live search -- no button, no Enter required. Enter still
// short-circuits the debounce timer for anyone used to pressing it.
queryInput.addEventListener('input', () => {
  if (activeTab !== 'search') return;
  clearTimeout(searchDebounceHandle);
  searchDebounceHandle = setTimeout(runSearch, SEARCH_DEBOUNCE_MS);
});
queryInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    clearTimeout(searchDebounceHandle);
    runSearch();
  }
});

// Initialize the bulk-collection dropdown for the default kind.
refreshBulkCollectionOptions();
