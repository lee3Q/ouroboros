"""Require equivalent HUD results for equivalent JSON integers in probe output."""

import csv
import sys

rows = {
    (row["field"], row["value"]): row["outcome"]
    for row in csv.DictReader(sys.stdin, delimiter="\t", quoting=csv.QUOTE_NONE)
    if row["tool"] == "ouroboros_ac_tree_hud"
}
failed = False
for field, control in (("cursor", "cursor-2/nodes-0"), ("max_nodes", "cursor-0/nodes-2")):
    for value in ("2", "2.0"):
        actual = rows[field, value]
        print(field, value, actual, "expected", control)
        failed |= actual != control
sys.exit(int(failed))
