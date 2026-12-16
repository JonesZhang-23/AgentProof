# AgentProof console

Use Node 24 with npm and a running AgentProof API. The Vite dev server listens on port 3000. Requests under /api are forwarded to http://127.0.0.1:8000 by default. Set API_ORIGIN before startup to use another development API.

```sh
npm ci
npm run dev
npm run build
```

The production image serves the compiled dashboard on port 3000 and proxies requests to backend:8000. Keep the backend service name in sync with nginx.conf. SSE response buffering is disabled.

## Browser checks

Run against a dedicated test stack. The tests create accounts, projects, events, a policy and a simulated approval. With CHAIN_E2E enabled they also commit records to the configured local chain. They do not remove the generated records.

Windows uses the installed Microsoft Edge by default. Other platforms use Playwright Chromium. Set BROWSER_CHANNEL to select a different installed browser channel. Playwright starts its own development server on 127.0.0.1:3194 unless CONSOLE_URL is set.

```powershell
$env:SEED_E2E = "1"
$env:CHAIN_E2E = "1"
$env:AUDIT_E2E = "1"
npm run e2e
```

```sh
SEED_E2E=1 CHAIN_E2E=1 AUDIT_E2E=1 npm run e2e
```

SEED_E2E creates synthetic events via the real API. AUDIT_E2E requires the MCP service, API and demo audit graph. For a basic browser check with only the API running, omit all three flags. SCREENSHOTS=1 writes reference images into docs/screenshots. Use synthetic accounts for screenshots.

The analytics window includes at most 500 recent records. The live view retains up to 300 events in memory. Merkle Explorer starts from the recent batches returned by the API. Trace playback only reads recorded events. Hash comparisons always use the chain root and the independently recomputed event root returned by the verifier.
