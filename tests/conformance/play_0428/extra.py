"""Additional synthetic cases using R3's pixel decoder and unmodified product driver."""

import argparse
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from run import HERE, decode, play


def check(site, browser, mixed):
    html = (HERE / "fixture.html").read_text().replace("MODE", "timeout")
    if mixed:
        html = html.replace('mode === "slow"', 'mode === "timeout"')
    (site / "index.html").write_text(html)
    nonce = "abcde1234567"
    steps = [{"type": str(i)} for i in range(21)]
    if mixed:
        steps.append({"click_text": "Absent"})
    steps += [{"click_text": "Task title"}, {"type": nonce}, {"press": "Enter"}]
    if mixed:
        steps.append({"wait": 1500})
    steps += [{"shot": "receipt"}, {"click_text": "Save"}, {"shot": "after"}]
    script = play.parse_play_script(json.dumps({"steps": steps}), site)
    assert script and list(script.steps) == steps
    with patch.object(play, "CDP_CALL_TIMEOUT_SECONDS", 1.8):
        report = play.play(site, script, site / "shots", browser)
    shots = [decode(path) for path in report.shots]
    print(
        json.dumps({"mixed": mixed, "shots": shots, "notes": report.notes, "errors": report.errors})
    )
    assert not report.errors and len(shots) == 1
    assert shots[0][0] == nonce and shots[0][2:] == [0, 0]
    assert len(report.notes) == play.MAX_NOTES == 20
    notes = " ".join(report.notes)
    assert "no text field had focus" in notes
    assert f'stopped answering at step {len(steps) - 1} (click_text "Save")' in notes
    if mixed:
        assert "no visible control labelled 'Absent'" in notes
        assert "app's own drawing" in notes


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", required=True)
    parser.add_argument("--mixed", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("assertions required")
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory), args.browser, args.mixed)
