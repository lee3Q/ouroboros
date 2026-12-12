"""Run in a fresh Python process. See README.md for the optional launch adapter."""

import argparse
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from types import ModuleType
from unittest.mock import patch

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2] / "src/ouroboros"
# Skip optional application package initializers. Load all runner code from disk.
for part in ("", "core", "orchestrator"):
    name = "ouroboros" + ("." + part if part else "")
    package = sys.modules[name] = ModuleType(name)
    package.__path__ = [str(ROOT / part)]
from ouroboros.orchestrator import playtest as play  # noqa: E402


CASES = "normal omit slow missing stop timeout edge crowded".split()
TIMEOUTS = {"timeout", "edge", "crowded"}


def decode(path):
    with Image.open(path) as image:
        data = bytes(image.getpixel((10 + i * 20, 110))[0] for i in range(16))
    return [data[:12].decode().strip(), int.from_bytes(data[12:14], "big"), *data[14:]]


def run(mode, browser, site):
    html = (HERE / "fixture.html").read_text().replace("MODE", mode)
    (site / "index.html").write_text(html)
    nonce = secrets.token_hex(6)
    stop = threading.Event()
    steps = [{"type": "x"}] * {"edge": 19, "crowded": 20}.get(mode, 0)
    steps += [{"click_text": "Task title"}, {"type": nonce}]
    if mode != "omit":
        steps.append({"press": "Enter"})
    steps += [
        {"shot": "receipt"},
        {"click_text": "Save"},
        {"wait": 5000 if mode == "stop" else 1500},
        {"shot": "motion"},
        {"press": "ArrowRight"},
        {"shot": "end"},
    ]
    script = play.parse_play_script(json.dumps({"steps": steps}), site)
    assert script and list(script.steps) == steps
    samples = {}
    timers = []
    timeouts = []
    call = play._Pipe.call

    def trace(pipe, method, *args, **kwargs):
        try:
            return call(pipe, method, *args, **kwargs)
        except TimeoutError:
            timeouts.append(method)
            raise

    def observe(rates, empty):
        samples.update(
            empty=None if empty is None else round(empty, 2),
            fps=[round(r, 2) for _, _, r in rates],
        )
        return original(rates, empty)

    def save(*args):
        write(*args)
        if mode == "stop" and not timers:
            timer = threading.Timer(0.35, stop.set)
            timers.append(timer)
            timer.start()

    original, write = play.frame_notes, play.save_in
    deadline = 1.8 if mode in TIMEOUTS else play.CDP_CALL_TIMEOUT_SECONDS
    with (
        patch.object(play._Pipe, "call", trace),
        patch.object(play, "frame_notes", observe),
        patch.object(play, "save_in", save),
        patch.object(play, "CDP_CALL_TIMEOUT_SECONDS", deadline),
    ):
        report = play.play(site, script, site / "shots", browser, stop)
    shots = [decode(path) for path in report.shots]
    result = {
        "case": mode,
        "nonce": nonce,
        "shots": shots,
        **samples,
        "notes": list(dict.fromkeys(report.notes)),
        "count": len(report.notes),
        "timeouts": timeouts,
        "errors": report.errors,
    }
    print(json.dumps(result), flush=True)
    assert timeouts == (["Input.dispatchMouseEvent"] if mode in TIMEOUTS else [])
    assert not report.errors
    assert len(report.notes) <= play.MAX_NOTES
    assert sorted((site / "shots").glob("*.png")) == report.shots
    assert all(s[0] == ("" if mode == "omit" else nonce) for s in shots)
    assert shots and shots[0][2:] == [0, 0]
    notes = " ".join(report.notes)
    if mode == "stop" or mode in TIMEOUTS:
        assert len(shots) == 1
        assert stop.is_set() == (mode == "stop")
        expected = play.STOPPED_NOTE if mode == "stop" else "stopped answering at step"
        if mode in ("edge", "crowded"):
            assert len(report.notes) == 20
        assert expected in notes, f"{mode}: missing terminal note"
        return
    assert len(shots) == 3 and [s[3] for s in shots] == [0, 0, int(mode != "omit")]
    assert "stopped" not in notes
    if mode == "missing":
        assert shots[1][2] == 1 and shots[1][1] > 0 and samples["fps"] == []
        assert "frames a second" not in notes
    else:
        (fps,) = samples["fps"]
        delta = shots[1][1] - shots[0][1]
        assert delta > 0 and samples["empty"] >= 30
        assert (fps < 10) == (mode == "slow")
        assert ("app's own drawing" in notes) == (mode == "slow")
        assert (delta < 20) == (mode == "slow")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", default=play.find_browser())
    parser.add_argument("cases", nargs="*", default=CASES)
    args = parser.parse_args()
    if not args.browser or not __debug__:
        sys.exit("Need installed Chromium and assertions enabled")
    for case in args.cases:
        if case not in CASES:
            parser.error("unknown case")
        with tempfile.TemporaryDirectory() as directory:
            run(case, args.browser, Path(directory))
