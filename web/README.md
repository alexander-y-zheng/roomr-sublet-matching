# Running Roomr (the React demo)

Roomr runs on one laptop, offline. A local FastAPI server wraps the team's Python matching core
(`demo/core/`: rules, LightGBM models, collaborative filtering, SQLite), and a React client in the
browser shows four windows: subletter, sublessor, landlord and admin. Every user, listing and payment
is synthetic. The Streamlit app in `demo/` is the backup.

This page covers installing, starting, checking and fixing the app. For what to click and say during
the demo, see [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md).

> **In short:** install Python 3.11+ and Node.js 22, install the packages once, add the frozen
> listings snapshot, and generate the training data. Then, from the repo root, run
> `powershell -ExecutionPolicy Bypass -File web\scripts\start-demo.ps1` and open
> `http://localhost:8000/?role=admin`, `?role=subletter`, `?role=sublessor` and `?role=landlord`.

---

## 1. What you need

| | Version | Notes |
|---|---|---|
| Windows 10 or 11, with Windows PowerShell | | The start script is PowerShell. For macOS or Linux, see section 8. |
| Python | 3.11 or newer | Tested on 3.13. |
| Node.js | 22 LTS | Tested on 22.14. Needed only to build the client. |
| A Chromium browser (Chrome or Edge) | | Four windows side by side. |
| The listings snapshot | `listings_2026-12-01.csv` | **Not in git** (see step 2.3). |

Only the install needs the network. Nothing in the running app goes online.

## 2. Install once

Run these from the repo root (`roomr-sublet-matching`) in PowerShell.

**2.1 Python environment** (the core and the API share one virtualenv):

```
cd demo
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r ..\web\api\requirements.txt
cd ..
```

**2.2 Client packages:**

```
cd web\client
npm ci
cd ..\..
```

**2.3 The listings snapshot.** The repo is public, and the scraped table holds street addresses
and post text, so it is kept out of git. Get `listings_2026-12-01.csv` from the team and put it in
`demo\data_frozen\`. Then check that it is the exact file the models were built on:

```
Get-FileHash demo\data_frozen\listings_2026-12-01.csv -Algorithm SHA256
```

The hash must be `9859760420C2A705F113AD649D9184014180A9E67C69FDEE580D9FFD1D6E3D08`
(also listed in `demo/data_frozen/FROZEN.md`).

**2.4 Generate the synthetic data** (`demo/ml/data/`, also kept out of git). This takes about 5 s,
and the same snapshot always gives the same files:

```
cd demo
.venv\Scripts\python -m ml.generate_training_data
cd ..
```

The trained models in `demo/models/` are committed and match this data, so **don't** run
`ml.train`.

## 3. Start the demo

From the repo root:

```
powershell -ExecutionPolicy Bypass -File web\scripts\start-demo.ps1
```

The script:
1. builds the client if `web\client\dist` is missing or older than its sources;
2. resets the database to the `LIVE` preset;
3. loads the models once;
4. serves the app on `http://localhost:8000`, on this machine only.

**Ctrl+C** stops it.

| Option | What it does |
|---|---|
| `-Scenario LIVE_BACKUP` | Starts from another preset. `LIVE_BACKUP` already has an audience profile, 8 swipes and the contrast pair. |
| `-Port 8001` | Uses another port when 8000 is taken. Change the window URLs to match. |
| `-Rebuild` | Builds the client even if the build looks current. |
| `-NoReset` | Keeps the database as it is. Use it to restart after a crash mid-demo without losing state. |
| `-Check` | Starts the app on a temporary database, checks that it answers, and stops it. Your demo database isn't touched. Run it the night before. |

## 4. Open the windows

Open the admin window first and wait for it to draw. Then open the others side by side, one third
of the screen each:

| Window | URL |
|---|---|
| Admin (Demo Control, driver only) | http://localhost:8000/?role=admin |
| Sublessor | http://localhost:8000/?role=sublessor |
| Subletter | http://localhost:8000/?role=subletter |
| Landlord | http://localhost:8000/?role=landlord |

Load presets only from the admin window: **Demo Control → Scenario → Load scenario → Yes, erase and
load**. The other windows follow within about a second.

## 5. Check that it works

- Every window's top bar shows **Scenario LIVE**, the clock at **Tue, Dec 8, 9:00 AM**, and
  **Ranked by: hybrid model**.
- The landlord window (Northline) has four pending listings.
- The subletter window opens on the **New audience profile** form.

If the top bar says **rules (model unavailable)**, the models didn't load. The app still runs on
the rule score, but restart it and read the server output.

## 6. When something goes wrong

The start script stops with a message and the next step. The common ones:

| You see | Do this |
|---|---|
| `No Python virtualenv at demo\.venv` | Do step 2.1. |
| `npm is not on PATH` / `packages are not installed` | Install Node.js 22 LTS and open a new shell, or do step 2.2. |
| `Missing listings.csv ... run python -m ml.generate_training_data` | Do steps 2.3 and 2.4. |
| `Roomr is already running` / `The Streamlit backup is running` | Use the windows that are open, or stop the other server first. Both use `demo\demo.db`, so only one can run. |
| `Port 8000 is in use` | Stop that program, or start with `-Port 8001`. |
| A window is blank, or looks stale | Reload it (F5). Its persona and tab are kept in the URL. |
| A window falls behind | Keep every window visible. Browsers slow down hidden tabs. |
| The app crashed mid-demo | Restart with `-NoReset` to keep the state, or `-Scenario LIVE_BACKUP` to jump to the backup point. |
| The React app won't start at all | Run the Streamlit backup (section 7). |

## 7. Backup: the Streamlit app

It covers the same checklist except F12 (ownership upload), Around Boston and photos. Stop the
React server first, since both use the same database.

```
cd demo
.venv\Scripts\python -m seed.reset --scenario LIVE
.venv\Scripts\streamlit run app.py
```

Its windows are `http://localhost:8501/?role=sublessor` (and `subletter`, `landlord`, `admin`).
Its runbook is [`demo/RUNBOOK.md`](../demo/RUNBOOK.md).

## 8. macOS or Linux (not tested)

The start script is Windows-only. On a Mac, follow **On a Mac** at the end of
[`DEMO_SCRIPT.md`](DEMO_SCRIPT.md#on-a-mac): install (including `brew install libomp`, which
LightGBM needs), the start commands, the same safety checks the script does, the night-before check,
and fixes. In short, from the repo root:

```
cd demo && python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt -r ../web/api/requirements.txt
.venv/bin/python -m ml.generate_training_data && cd ..        # after adding the snapshot (step 2.3)
cd web/client && npm ci && npm run build && cd ../..
demo/.venv/bin/python web/api/run.py --scenario LIVE          # serves on http://localhost:8000
```

Linux works the same way, without Homebrew (install the system's OpenMP runtime, such as `libgomp1`).

## 9. Tests (optional)

```
cd demo; .venv\Scripts\python -m pytest -q                       # core + Streamlit
cd demo; .venv\Scripts\python -m pytest -q ..\web\api\tests       # API
cd web\client; npm run typecheck; npm run lint; npm test -- --run # client
cd web\client; npx playwright install chromium                    # once, for the browser tests
cd web\client; npx playwright test e2e/checklist.spec.ts          # every demo line, twice
```

The browser tests start their own server on port 8123 with their own database, so they never touch
the demo.
