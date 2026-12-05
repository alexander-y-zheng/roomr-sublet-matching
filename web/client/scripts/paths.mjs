// Paths shared by the Node-side helper scripts (no @types/node in this project, so these stay .mjs).
import path from "node:path";
import { fileURLToPath } from "node:url";

export const CLIENT_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const WEB_DIR = path.resolve(CLIENT_DIR, "..");
export const API_DIR = path.join(WEB_DIR, "api");
export const DEMO_DIR = path.resolve(WEB_DIR, "..", "demo");

// The demo's virtualenv Python (root CLAUDE.md section 21), which also holds the API packages.
export const PYTHON =
  process.platform === "win32"
    ? path.join(DEMO_DIR, ".venv", "Scripts", "python.exe")
    : path.join(DEMO_DIR, ".venv", "bin", "python");
