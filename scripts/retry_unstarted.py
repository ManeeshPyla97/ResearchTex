"""Re-run the weekly install run's jobs that never got a runner.

Run by `.github/workflows/install-retry.yml`.  GitHub gives up on a job that
has waited about fifteen minutes for a hosted runner and marks it cancelled,
which paints the run red although nothing in the repository was tested.  It
did that to both macOS jobs on 7 and 21 December 2026.  `timeout-minutes`
does not help, because it counts from when a job starts; only asking again
later does.

A job that ran and failed is an answer, so it is never asked again: a run
holding one is left alone and stays red, even if other jobs in it never
started, because GitHub's re-run takes every unsuccessful job together.

Standard library only, on the runner's bare interpreter.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

WORKFLOW = "install.yml"

# The first attempt and four more.  A shortage that outlasts them is worth
# a person's attention, and so stays red.
MAX_ATTEMPTS = 5


def never_started(job: dict) -> bool:
    """Whether GitHub cancelled this job without ever giving it a machine."""
    return (
        job.get("conclusion") == "cancelled"
        and not job.get("runner_id")
        and not job.get("steps")
    )


def decide(run: dict, jobs: list[dict]) -> tuple[bool, str]:
    """Whether to re-run the run's unsuccessful jobs, and why."""
    if run.get("status") != "completed":
        return False, "it has not finished"
    # A run a person cancelled concludes `cancelled`, and that was meant.
    if run.get("conclusion") != "failure":
        return False, f"it concluded {run.get('conclusion')}"
    unsuccessful = [
        job for job in jobs if job.get("conclusion") not in ("success", "skipped")
    ]
    if not unsuccessful:
        return False, "no unsuccessful job is listed"
    real = [job["name"] for job in unsuccessful if not never_started(job)]
    if real:
        return False, "these ran and did not pass: " + ", ".join(real)
    names = ", ".join(job["name"] for job in unsuccessful)
    if run.get("run_attempt", 1) >= MAX_ATTEMPTS:
        return False, f"{MAX_ATTEMPTS} attempts found no runner for: {names}"
    return True, f"these never got a runner: {names}"


def gh(*args: str) -> dict:
    done = subprocess.run(
        ["gh", "api", *args], check=True, stdout=subprocess.PIPE, encoding="utf-8"
    )
    return json.loads(done.stdout or "{}")


def main() -> int:
    base = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions"
    runs = gh(f"{base}/workflows/{WORKFLOW}/runs?event=schedule&per_page=1")
    if not runs["workflow_runs"]:
        print("no scheduled install run yet")
        return 0
    run = runs["workflow_runs"][0]
    jobs = gh(f"{base}/runs/{run['id']}/jobs?per_page=100")["jobs"]
    again, why = decide(run, jobs)
    print(f"{run['html_url']} attempt {run['run_attempt']}: {why}")
    if again:
        gh("-X", "POST", f"{base}/runs/{run['id']}/rerun-failed-jobs")
        print("re-running them")
    else:
        print("left alone")
    return 0


if __name__ == "__main__":
    sys.exit(main())
