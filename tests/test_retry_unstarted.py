"""The install lane is retried for want of a runner, and for nothing else.

The jobs below have the shape GitHub's API gave for the runs of 7 and
21 December 2026, whose macOS jobs were cancelled without a machine.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "retry_unstarted.py"
spec = importlib.util.spec_from_file_location("retry_unstarted", SCRIPT)
retry_unstarted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retry_unstarted)

PASSED = {"name": "native (ubuntu-latest)", "conclusion": "success",
          "runner_id": 7, "steps": [{"name": "Set up job"}]}
SKIPPED = {"name": "distros", "conclusion": "skipped", "runner_id": 0, "steps": []}
UNSTARTED = {"name": "native (macos-latest)", "conclusion": "cancelled",
             "runner_id": 0, "steps": []}
FAILED = {"name": "native (windows-latest)", "conclusion": "failure",
          "runner_id": 8, "steps": [{"name": "Set up job"}]}
# Reached its own timeout-minutes: cancelled too, but on a machine.
TIMED_OUT = {**FAILED, "name": "update (macos-latest)", "conclusion": "cancelled"}


def run(**changes) -> dict:
    return {"id": 1, "html_url": "https://example.invalid/1", "status": "completed",
            "conclusion": "failure", "run_attempt": 1, **changes}


def test_jobs_that_never_got_a_runner_are_asked_for_again():
    again, why = retry_unstarted.decide(run(), [PASSED, SKIPPED, UNSTARTED])
    assert again
    assert "native (macos-latest)" in why and "ubuntu" not in why


@pytest.mark.parametrize("real", [FAILED, TIMED_OUT])
def test_a_job_that_ran_and_did_not_pass_stays_red(real):
    again, why = retry_unstarted.decide(run(), [UNSTARTED, real])
    assert not again
    assert real["name"] in why


@pytest.mark.parametrize("changes", [
    {"conclusion": "success"},
    {"conclusion": "cancelled"},
    {"status": "in_progress", "conclusion": None},
    {"run_attempt": retry_unstarted.MAX_ATTEMPTS},
])
def test_a_run_that_is_not_waiting_on_a_runner_is_left_alone(changes):
    assert not retry_unstarted.decide(run(**changes), [UNSTARTED])[0]


@pytest.mark.parametrize("job, reruns", [(UNSTARTED, 1), (FAILED, 0)])
def test_the_rerun_is_sent_only_when_it_is_decided(monkeypatch, job, reruns):
    calls = []

    def gh(*args):
        calls.append(args)
        if args[0] == "-X":
            return {}
        return {"jobs": [job]} if "/jobs" in args[0] else {"workflow_runs": [run()]}

    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/ResearchTex")
    monkeypatch.setattr(retry_unstarted, "gh", gh)
    assert retry_unstarted.main() == 0
    posts = [args for args in calls if args[0] == "-X"]
    assert posts == [
        ("-X", "POST", "repos/someone/ResearchTex/actions/runs/1/rerun-failed-jobs")
    ] * reruns
