from pathlib import Path
import pytest
import subprocess

root = Path(__file__).parent


class Record:
    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_call(self, item):
        if (root / "own_repo").exists():
            path = item.funcargs["tmp_path"]
            assert not (path / ".git").exists()
            subprocess.run(["git", "init", "-q", str(path)], check=True)

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.outcome != "passed":
            with (root / "results").open("a") as f:
                print(report.nodeid, report.outcome, report.when, sep="\t", file=f)


raise SystemExit(
    pytest.main(
        [
            "-o",
            "addopts=",
            "-p",
            "no:cacheprovider",
            "-q",
            "--tb=short",
            *(root / "args").read_text().splitlines(),
        ],
        plugins=[Record()],
    )
)
