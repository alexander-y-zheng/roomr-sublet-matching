r"""Start the Roomr API and the built client (web/CLAUDE.md section 4.1).

    demo\.venv\Scripts\python web\api\run.py                    # http://127.0.0.1:8000/?role=admin
    demo\.venv\Scripts\python web\api\run.py --scenario LIVE    # reset to a preset first

Puts `demo/` on `sys.path` (the core imports as top-level `core`, `seed`, `ml`), creates the
database if it is missing, preloads the models and CF counts (server.startup), and runs uvicorn
with one worker on 127.0.0.1 only. Paths in `core/config.py` are absolute, so the working
directory doesn't matter.
"""

import argparse
import logging
import os
import sys
from pathlib import Path

API_DIR = Path(__file__).resolve().parent
DEMO_DIR = API_DIR.parent.parent / "demo"
for p in (str(API_DIR), str(DEMO_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

HOST = "127.0.0.1"  # never bind beyond this machine (section 1, non-goals)
DEFAULT_PORT = 8000


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Roomr demo API and client.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--db", help="database file (default demo/demo.db); sets DEMO_DB_PATH")
    parser.add_argument("--scenario", help="load this preset (erases the database) before serving")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if args.db:
        from core import config

        os.environ[config.DB_PATH_ENV] = str(Path(args.db).resolve())
    if args.scenario:
        from core import services

        services.ensure_database()
        result = services.load_scenario(args.scenario)
        if not result.ok:
            print(f"{result.message} {result.next_step}".strip(), file=sys.stderr)
            return 1
        print(result.message)

    import uvicorn

    from server import app

    # One worker (services take SQLite's write lock); open live streams get 2 s to close on Ctrl+C.
    uvicorn.run(app, host=HOST, port=args.port, workers=1, log_level="info", timeout_graceful_shutdown=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
