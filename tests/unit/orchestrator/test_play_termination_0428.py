"""Exercise play() with a deterministic CDP transport and a real output directory."""

import threading

import pytest

from ouroboros.orchestrator import playtest
from tests.unit.orchestrator.test_playtest import _FakePipe, _site


@pytest.mark.parametrize("ending", ["complete", "timeout", "stop", "budget", "broken"])
def test_crowded_input_dispatch(tmp_path, monkeypatch, ending):
    stop = threading.Event()

    class Pipe(_FakePipe):
        def __init__(self, browser, profile):
            super().__init__(browser, profile)
            self.dialogs = [f"dialog {i}" for i in range(21)]
            self.events = [
                {
                    "method": "Runtime.exceptionThrown",
                    "params": {"exceptionDetails": {"text": "boom"}},
                }
            ]

        def call(self, method, params=None, session=None):
            if method == "Runtime.evaluate":
                return {"result": {"value": False}}
            if method == "Input.insertText":
                if ending == "stop":
                    stop.set()
                    raise RuntimeError("closed")
                if ending == "timeout":
                    raise TimeoutError
                if ending == "budget":
                    monkeypatch.setattr(playtest, "MAX_PLAY_SECONDS", -1)
                if ending == "broken":
                    raise RuntimeError("unexpected failure")
            return super().call(method, params, session)

    monkeypatch.setattr(playtest, "_Pipe", Pipe)
    monkeypatch.setattr(playtest, "LOAD_SETTLE_SECONDS", 0)
    site = _site(tmp_path)
    script = playtest.PlayScript(
        page="index.html",
        steps=({"shot": "before"}, {"click_text": "Absent"}, {"type": "x"}, {"shot": "after"}),
    )

    def run():
        return playtest.play(site, script, site / "shots", "unused", stop)

    if ending == "broken":
        with pytest.raises(RuntimeError, match="unexpected failure"):
            run()
        return

    report = run()
    assert report.errors == ["boom"]
    assert len(report.notes) == playtest.MAX_NOTES == 20
    assert report.notes[0] == "dialog 0"
    assert "no visible control labelled 'Absent'" in report.notes
    assert any("no text field had focus" in note for note in report.notes)
    expected = {
        "complete": None,
        "stop": playtest.STOPPED_NOTE,
        "timeout": 'the page stopped answering at step 3 (type "x")',
        "budget": "the play stopped before step 4 of 4",
    }[ending]
    terminal = [note for note in report.notes if "stopped" in note]
    if expected is None:
        assert not terminal
    else:
        assert len(terminal) == 1 and terminal[0].startswith(expected)
    names = ["01-before.png"] + (["02-after.png"] if ending == "complete" else [])
    assert [path.name for path in report.shots] == names
