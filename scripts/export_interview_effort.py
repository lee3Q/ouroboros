#!/usr/bin/env python3
"""Report effort to first saved Seed for one fresh CLI init interview.

Usage: python scripts/export_interview_effort.py --db events.db --interview-id ID

A decision is a confirmation (yes or no) or a menu selection. Input characters
are submitted free-text Unicode code points, including paste, excluding the
initial context and control keys. Physical keystrokes are unobservable. Visible
turns count CLI prompts, including retries and decisions, before the workflow
offer. Missing evidence (including legacy and resumed-only runs) yields nulls.
"""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys


def first_seed_effort(db: Path, interview_id: str) -> dict[str, int | None]:
    """Read only the first successful save. Never export IDs, previews or source text."""
    counts: dict[str, int | None] = dict.fromkeys(("decisions", "input_chars", "visible_turns"))
    with closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        rows = connection.execute(
            """
            SELECT event_type, CASE WHEN event_type = 'interview.first_seed_saved' THEN payload END
            FROM events WHERE aggregate_type = 'interview' AND aggregate_id = ?
            AND event_type IN ('interview.started', 'interview.first_seed_saved')
            ORDER BY rowid
            """,
            (interview_id,),
        ).fetchmany(2)
    if [row[0] for row in rows] != ["interview.started", "interview.first_seed_saved"]:
        return counts
    try:
        data = json.loads(rows[1][1])
    except (TypeError, ValueError):
        return counts
    if isinstance(data, dict):
        for key in counts:
            value = data.get(key)
            if type(value) is int and value >= 0:
                counts[key] = value
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--interview-id", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(first_seed_effort(args.db, args.interview_id)))
    except (OSError, sqlite3.Error):
        print("Could not read the EventStore.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
