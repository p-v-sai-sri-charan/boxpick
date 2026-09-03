// electron-builder `win.sign` hook.
//
// Signs each Windows artifact (the NSIS installer, bundled EXEs/DLLs/.node)
// via Azure Trusted Signing when the CI service-principal env vars are
// present. No-ops otherwise, so a local `npm run dist:win` still produces a
// working — unsigned — build for testing. See ../../SIGNING.md.
const { execFileSync } = require("node:child_process");

exports.default = async function sign(configuration) {
  const filePath = configuration.path;
  const { AZURE_CLIENT_ID, AZURE_CLIENT_SECRET, AZURE_TENANT_ID } = process.env;

  if (!AZURE_CLIENT_ID || !AZURE_CLIENT_SECRET || !AZURE_TENANT_ID) {
    console.log(`[sign] Azure credentials absent — leaving ${filePath} unsigned`);
    return;
  }

  const endpoint = process.env.AZURE_ENDPOINT;
  const account = process.env.AZURE_CODE_SIGNING_ACCOUNT_NAME;
  const profile = process.env.AZURE_CERT_PROFILE_NAME;
  if (!endpoint || !account || !profile) {
    throw new Error(
      "[sign] AZURE_* credentials are set but AZURE_ENDPOINT / " +
        "AZURE_CODE_SIGNING_ACCOUNT_NAME / AZURE_CERT_PROFILE_NAME are missing"
    );
  }

  // Microsoft's official signing CLI (`dotnet tool install --global sign`).
  // It authenticates with DefaultAzureCredential, which picks up the AZURE_*
  // env vars automatically.
  execFileSync(
    "sign",
    [
      "code", "trusted-signing",
      "--trusted-signing-endpoint", endpoint,
      "--trusted-signing-account", account,
      "--trusted-signing-certificate-profile", profile,
      "--file-digest", "SHA256",
      "--timestamp-digest", "SHA256",
      "--timestamp-url", "http://timestamp.acs.microsoft.com",
      filePath,
    ],
    { stdio: "inherit" }
  );
  console.log(`[sign] signed ${filePath}`);
};
