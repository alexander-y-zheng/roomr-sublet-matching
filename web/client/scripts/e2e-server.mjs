// Playwright's webServer (playwright.config.ts): build the client, then start the API on the e2e
// port with its own database file, reset to the LIVE preset (web/CLAUDE.md section 7). The API
// serves the built client, so the tests run against what demo day runs.
import { spawn, spawnSync } from "node:child_process";
import os from "node:os";
import path from "node:path";
import { API_DIR, CLIENT_DIR, PYTHON } from "./paths.mjs";

const port = process.env.ROOMR_E2E_PORT ?? "8123";
const scenario = process.env.ROOMR_E2E_SCENARIO ?? "LIVE";
const dbFile = path.join(os.tmpdir(), `roomr-e2e-${port}.db`);
// Uploaded ownership documents go to a temp folder too, so e2e never touches web/api/uploads (S2).
const uploadsDir = path.join(os.tmpdir(), `roomr-e2e-${port}-uploads`);

const build = spawnSync("npm run build", { cwd: CLIENT_DIR, stdio: "inherit", shell: true });
if (build.status !== 0) process.exit(build.status ?? 1);

const server = spawn(PYTHON, [path.join(API_DIR, "run.py"), "--port", port, "--db", dbFile, "--scenario", scenario], {
  stdio: "inherit",
  env: { ...process.env, ROOMR_UPLOADS_DIR: uploadsDir },
});
const stop = () => server.kill();
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
server.on("exit", (code) => process.exit(code ?? 0));
