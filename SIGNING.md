# Windows code signing

Goal: stop the **"Windows protected your PC"** SmartScreen dialog on the
BoxPick installer.

## TL;DR

- SmartScreen is a **reputation** system, not a signature check. An unsigned
  build has *zero* reputation. A signed build accumulates reputation per
  publisher + per file as people download it, and once it crosses Microsoft's
  threshold the prompt disappears — for that publisher, on every future
  signed release.
- **EV certificates no longer grant instant SmartScreen reputation.** That
  changed around 2023. EV still costs 2–3× more and (for the traditional
  kind) needs a hardware token you can't put in CI. For a new indie app the
  EV premium buys very little now.
- **Recommendation: Azure Trusted Signing** (~$10/month). Microsoft-operated,
  no hardware token, first-class CI support, OV-class certs that build
  SmartScreen reputation normally. Fallback: **Certum** (~$100 for 3 years)
  if Azure validation doesn't work for you.

---

## 1. Choosing a certificate

### The landscape changed (read this first)

Two things every guide older than ~2023 gets wrong:

1. **Private keys must live on FIPS-140 hardware now.** Since the June 2023
   CA/Browser Forum baseline change, you can no longer download an OV code
   signing cert as a `.pfx` file. Every new cert (OV *and* EV) ships on a
   USB token, or through a cloud HSM / cloud signing service. A USB token
   cannot be plugged into a GitHub Actions runner, so for automated releases
   you need a **cloud signing** option.

2. **EV no longer means instant reputation.** Microsoft used to fast-track
   SmartScreen for EV-signed binaries. They stopped. Reputation now builds
   the same way for OV and EV: gradually, based on how many people install
   your signed files without incident. So the practical question is just
   "cheapest cloud signing that works in CI", not "OV vs EV".

### Options, cheapest first

| Option | Cost | Hardware? | CI-friendly | Notes |
|---|---|---|---|---|
| **Azure Trusted Signing** | ~$9.99/mo | No | **Yes** (native) | Microsoft-run. OV-class. Needs an Azure subscription + identity validation. Individual validation requires an MS account **3+ years old**; org validation needs a D-U-N-S number. ~1–5 business days. |
| **Certum** (Poland) | ~$70–130 / 1–3 yr | Cloud option ("SimplySign") or card+reader | Yes (SimplySign) | Popular with OSS. "Open Source Code Signing" cert is the cheap tier; standard commercial is a bit more. |
| **SSL.com eSigner** | ~$249+/yr | No (cloud) | Yes (API) | OV or EV, both cloud. More expensive but no Azure account needed. |
| **DigiCert KeyLocker** | Enterprise ($$$) | Cloud HSM | Yes | Overkill here. |
| Traditional OV/EV on a USB token | $200–600/yr | **Yes** | **No** (manual only) | Only viable if you sign by hand on your own machine every release. |

### Decision for BoxPick

**Use Azure Trusted Signing.** It's the cheapest, it's built for CI, and
electron-builder 25 supports it directly. The one risk is the identity
check — if your Microsoft/Azure account is newer than 3 years and you have
no company D-U-N-S number, individual validation may bounce. In that case
fall back to **Certum SimplySign**.

Whichever you pick, the `publisherName` you sign under **must exactly match**
the validated name on the certificate (e.g. `Pallamreddy Venkata Sai Sri
Charan` for an individual, or `BoxPick` / your registered company name).

---

## 2. Azure Trusted Signing — one-time setup

1. **Azure portal → create a "Trusted Signing Account"** (search the
   marketplace for *Trusted Signing*). Pick a region — note its endpoint,
   e.g. `https://eus.codesigning.azure.net/` (East US),
   `https://weu.codesigning.azure.net/` (West Europe).
2. **Create an Identity Validation** inside the account (Public Trust →
   Individual or Organization). Submit ID / company docs. Wait for approval.
3. **Create a Certificate Profile** (type: *Public Trust*) once the identity
   is approved. Note its name, e.g. `boxpick-release`.
4. **Create a service principal for CI:**
   ```bash
   az ad sp create-for-rbac --name "boxpick-signing-ci" \
     --role "Trusted Signing Certificate Profile Signer" \
     --scopes /subscriptions/<SUB_ID>/resourceGroups/<RG>/providers/Microsoft.CodeSigning/codeSigningAccounts/<ACCOUNT_NAME>
   ```
   This prints `appId`, `password`, `tenant`. Those become the three
   `AZURE_*` GitHub secrets below.
5. **Assign the role** (if the `--role` above didn't take): in the Trusted
   Signing Account → Access control (IAM) → add role assignment → *Trusted
   Signing Certificate Profile Signer* → the service principal.

---

## 3. electron-builder integration

BoxPick builds in two stages (PyInstaller sidecar, then electron-builder).
Only the electron-builder stage signs — it signs the NSIS installer **and**
the bundled `boxpick-backend.exe` / native `.node` / `.dll` files inside.

### 3a. The sign hook

`electron-builder.yml` points `win.sign` at a script so that **local builds
without Azure credentials still succeed (unsigned)** and only CI signs.

`electron/build/azure-sign.js`:

```js
// electron-builder `win.sign` hook.
// Signs each artifact via Azure Trusted Signing when the service-principal
// env vars are present (CI). No-ops otherwise, so a local `npm run dist:win`
// still produces a working (unsigned) build for testing.
const { execFileSync } = require("node:child_process");

exports.default = async function sign(configuration) {
  const { AZURE_CLIENT_ID, AZURE_CLIENT_SECRET, AZURE_TENANT_ID } = process.env;
  const filePath = configuration.path;

  if (!AZURE_CLIENT_ID || !AZURE_CLIENT_SECRET || !AZURE_TENANT_ID) {
    console.log(`[sign] Azure credentials absent — leaving ${filePath} unsigned`);
    return;
  }

  // Microsoft's official 'sign' CLI: dotnet tool install --global sign
  // It authenticates with DefaultAzureCredential, which reads the AZURE_* env vars.
  execFileSync(
    "sign",
    [
      "code", "trusted-signing",
      "--trusted-signing-endpoint", process.env.AZURE_ENDPOINT,
      "--trusted-signing-account", process.env.AZURE_CODE_SIGNING_ACCOUNT_NAME,
      "--trusted-signing-certificate-profile", process.env.AZURE_CERT_PROFILE_NAME,
      "--file-digest", "SHA256",
      "--timestamp-digest", "SHA256",
      "--timestamp-url", "http://timestamp.acs.microsoft.com",
      filePath,
    ],
    { stdio: "inherit" }
  );
  console.log(`[sign] signed ${filePath}`);
};
```

### 3b. `electron-builder.yml` — replace the `win:` block

```yaml
win:
  icon: build/icon.ico
  target:
    - target: nsis
      arch:
        - x64
  artifactName: "${productName}-Setup-${version}.${ext}"
  # Signed in CI via Azure Trusted Signing; local builds fall through unsigned.
  # publisherName MUST match the validated name on the certificate.
  publisherName: "BoxPick"
  signingHashAlgorithms:
    - sha256
  sign: build/azure-sign.js
```

Nothing else in `electron-builder.yml` changes. `nsis.oneClick: false` etc.
stay as they are.

**What gets signed:** `BoxPick.exe` and `BoxPick-Setup-<version>.exe`. That's
what SmartScreen checks at install time, so it's enough to kill the prompt.

**What does NOT get signed:** files under `extraResources` — notably
`backend/boxpick-backend.exe` (the PyInstaller sidecar). electron-builder
copies those verbatim. A signed parent app spawning an unsigned child is
normally fine, but if Defender/SmartScreen ever flags the sidecar on first
run, sign it in the PyInstaller CI step before electron-builder runs:

```yaml
# in the "Build sidecar" step, after pyinstaller:
- run: sign code trusted-signing --trusted-signing-endpoint $env:AZURE_ENDPOINT --trusted-signing-account $env:AZURE_CODE_SIGNING_ACCOUNT_NAME --trusted-signing-certificate-profile $env:AZURE_CERT_PROFILE_NAME backend/dist/boxpick-backend/boxpick-backend.exe
```

> Verified against electron-builder **25.1.8**: `win.sign` (string path to a
> module), `win.publisherName`, and `win.signingHashAlgorithms` are all valid
> top-level keys. If for some reason the hook isn't invoked, add an empty
> `signtoolOptions: {}` under `win:` to force electron-builder down the
> Windows-signing code path. (`win.azureSignOptions` also exists as a built-in
> beta alternative, but the custom hook is what gives the graceful
> unsigned-local-build behaviour.)

### 3c. Verifying a signed build

```powershell
# after a signed build:
Get-AuthenticodeSignature .\release\BoxPick-Setup-0.1.2.exe | Format-List
# Status should be 'Valid', SignerCertificate issued to your validated name,
# and TimeStamperCertificate present.
signtool verify /pa /v .\release\BoxPick-Setup-0.1.2.exe
```

---

## 4. GitHub Actions release pipeline

`.github/workflows/release.yml` — triggered by pushing a `v*` tag. It builds
the sidecar, builds + signs the installer, pushes the three update-feed files
to R2, and attaches the installer to a GitHub Release.

```yaml
name: release
on:
  push:
    tags: ["v*"]           # e.g. git tag v0.1.3 && git push --tags
  workflow_dispatch: {}     # manual trigger from the Actions tab

permissions:
  contents: write           # to create the GitHub Release

jobs:
  build-windows:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4

      # --- Python sidecar (PyInstaller) ---
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Build sidecar
        working-directory: backend
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt pyinstaller
          pyinstaller pyinstaller.spec --noconfirm
        # backend/models/ (face + tokenizer, ~38 MB) is committed; the two big
        # CLIP files are intentionally NOT bundled (downloaded on first run).

      # --- Signing toolchain ---
      - name: Install Microsoft sign CLI
        run: dotnet tool install --global sign --version "0.9.1-beta.24170.3"

      # --- Electron build + sign ---
      - uses: actions/setup-node@v4
        with:
          node-version: "20"
      - name: Build & sign installer
        working-directory: electron
        env:
          AZURE_TENANT_ID: ${{ secrets.AZURE_TENANT_ID }}
          AZURE_CLIENT_ID: ${{ secrets.AZURE_CLIENT_ID }}
          AZURE_CLIENT_SECRET: ${{ secrets.AZURE_CLIENT_SECRET }}
          AZURE_ENDPOINT: ${{ vars.AZURE_ENDPOINT }}
          AZURE_CODE_SIGNING_ACCOUNT_NAME: ${{ vars.AZURE_CODE_SIGNING_ACCOUNT_NAME }}
          AZURE_CERT_PROFILE_NAME: ${{ vars.AZURE_CERT_PROFILE_NAME }}
        run: |
          npm ci
          npm run dist:win

      # --- Publish the auto-update feed to R2 ---
      - name: Upload to R2
        working-directory: trial-service
        env:
          R2_KEY: ${{ secrets.R2_KEY }}
          R2_SECRET: ${{ secrets.R2_SECRET }}
        run: |
          npm ci
          $v = (Get-Content ../electron/package.json | ConvertFrom-Json).version
          node scripts/upload-r2.mjs boxpick-models `
            "../electron/release/BoxPick-Setup-$v.exe" `
            "../electron/release/BoxPick-Setup-$v.exe.blockmap" `
            "../electron/release/latest.yml"

      # --- GitHub Release (secondary distribution / changelog) ---
      - name: Create GitHub Release
        uses: softprops/action-gh-release@v2
        with:
          files: electron/release/BoxPick-Setup-*.exe
          generate_release_notes: true
```

### Secrets & variables to add (repo → Settings → Secrets and variables → Actions)

**Secrets:**
- `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` — from the
  `az ad sp create-for-rbac` output in §2.4
- `R2_KEY`, `R2_SECRET` — the R2 API token (Object Read & Write on
  `boxpick-models`)

**Variables** (not secret):
- `AZURE_ENDPOINT` — e.g. `https://eus.codesigning.azure.net/`
- `AZURE_CODE_SIGNING_ACCOUNT_NAME` — your Trusted Signing account name
- `AZURE_CERT_PROFILE_NAME` — e.g. `boxpick-release`

### Release procedure once this is in place

```powershell
# 1. bump the version in the three spots (see RUNNING.md "Shipping a release")
#    - electron/package.json
#    - landing/_redirects
#    - landing/index.html JSON-LD softwareVersion
# 2. commit, then:
git tag v0.1.3
git push origin v0.1.3
# 3. the workflow builds, signs, uploads to R2, and cuts a GitHub Release.
# 4. redeploy the landing page (npx wrangler pages deploy landing ...)
# 5. purge the Cloudflare cache for latest.yml
```

---

## 5. Reputation timeline (what to expect)

- **Release 1 (signed):** SmartScreen may still show "Windows protected your
  PC", but now it says *BoxPick* (your validated name) instead of *Unknown
  publisher*, and it clears faster.
- **After ~a few hundred clean installs** (weeks, depending on download
  volume): the prompt stops for new downloads.
- **Every subsequent signed release** inherits the publisher reputation —
  no fresh cliff, unless you change the signing identity.
- The landing page's SmartScreen callout (`landing/index.html`, the amber
  notice before the download button) should stay up until you've confirmed
  the prompt is gone on a clean machine, then be removed.

## 6. If you can't get Azure Trusted Signing

Certum SimplySign path:
1. Buy "Certum Code Signing in the cloud" (SimplySign).
2. Complete identity validation, install the SimplySign desktop app once to
   activate, then export the cloud credential config for CI.
3. Swap the sign hook to call `signtool` with Certum's SimplySign CSP:
   ```js
   execFileSync("signtool", [
     "sign", "/tr", "http://time.certum.pl", "/td", "sha256", "/fd", "sha256",
     "/n", process.env.CERT_SUBJECT_NAME,   // your validated name
     "/csp", "Certum SignService CSP",
     "/kc", process.env.CERT_KEY_CONTAINER, // from SimplySign export
     filePath,
   ], { stdio: "inherit" });
   ```
4. CI secrets become `CERT_SUBJECT_NAME`, `CERT_KEY_CONTAINER`, plus the
   SimplySign credential file written to disk in a step before the build.

Everything else (electron-builder config shape, the GH Actions structure,
R2 upload) is identical.
