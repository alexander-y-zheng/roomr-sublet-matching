"""Command line: rebuild the demo database as a scenario preset (CLAUDE.md sections 15.4 and 21).

    python -m seed.reset --scenario LIVE
    python -m seed.reset --list

The schema is rebuilt when the file was made by an older models.py (for example, before the
`note_flag` staff item kind), using the fingerprint in `PRAGMA user_version` (db.reset_db).
Prints what loaded and how long it took.
"""

import argparse
import sys
import time

_STARTED = time.perf_counter()

from sqlmodel import func, select  # noqa: E402

from core import db  # noqa: E402
from core.models import Listing, Match, Swipe, User  # noqa: E402
from seed import scenarios  # noqa: E402
from seed.population import PopulationError  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m seed.reset", description="Load a scenario preset.")
    parser.add_argument("--scenario", default="LIVE", help="preset name (default LIVE)")
    parser.add_argument("--list", action="store_true", help="list the presets and exit")
    args = parser.parse_args(argv)
    if args.list:
        print("\n".join(scenarios.PRESETS))
        return 0
    try:
        report = scenarios.load_scenario(args.scenario)
    except (scenarios.ScenarioError, PopulationError) as error:
        print(f"Could not load {args.scenario}: {error}", file=sys.stderr)
        return 1
    with db.session_scope() as s:
        counts = {label: s.exec(select(func.count()).select_from(model)).one()
                  for label, model in (("users", User), ("listings", Listing), ("swipes", Swipe), ("matches", Match))}
    print(f"Loaded {report.name} into {db.db_path()}")
    print(f"  schema rebuilt: {'yes (models.py changed)' if report.schema_recreated else 'no'}")
    print("  rows: " + ", ".join(f"{n} {label}" for label, n in counts.items()))
    if report.build.population is not None:
        p = report.build.population.counts
        print(f"  background: {p['listings']} pool rooms ({p['live_listings']} live, {p['price_checked']} "
              f"price-checked), {p['background_subletters']} subletters, {p['swipes']} swipes")
    print("  suggested personas: " + (", ".join(f"{k} -> {v}" for k, v in report.suggested.items()) or "none"))
    print(f"  load {report.seconds:.2f}s; whole command {time.perf_counter() - _STARTED:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
