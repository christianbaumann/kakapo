"""Run a Mac job again when GitHub never found a runner for it.

GitHub gives up on a hosted Mac after about 15 minutes in the queue. The job is cancelled before its first step, and the
run fails. Only that is retried, and only while the run is still the latest of its kind. Any doubt ends the retry.

One call follows a run through all its retries: GitHub does not promise a new `workflow_run` event for an attempt that
the workflow token started."""

import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

# The Mac job of each workflow, and for each event the field that newer runs replacing this one share with it.
WATCHED = {
    ".github/workflows/ci.yml": ("mac-install", {"push": "head_sha", "pull_request": "head_branch"}),
    ".github/workflows/release.yml": ("mac", {"workflow_dispatch": "display_title"}),  # the title names the tag
}
NOT_ACQUIRED = "The job was not acquired by Runner of type hosted even after multiple attempts"
CAPACITY = re.compile(r"Due to capacity constraints, .*\bmacOS\b.*")
PAUSES = {1: 60, 2: 300, 3: 600}  # seconds to wait after each lost attempt
ATTEMPTS = len(PAUSES) + 1  # counts the first run, and any that a person started
POLL = 60
LIMIT = 110 * 60  # below the timeout of the job


class Stop(Exception):
    """There is nothing to retry, or no longer."""


def require(condition, reason):
    if not condition:
        raise Stop(reason)


def gh(path, method="GET"):
    for left in (2, 1, 0) if method == "GET" else (0,):  # never repeat a request that may have started a run
        try:
            out = subprocess.check_output(["gh", "api", "-X", method, f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"])
            return json.loads(out or "null")
        except subprocess.CalledProcessError:
            if not left:
                raise
            time.sleep(10)


def watched(run, repository):
    """The name of the Mac job of a run this may retry."""
    name, events = WATCHED.get(run["path"], ("", {}))
    require(run["event"] in events, "This workflow or event is not retried")
    head = (run.get("head_repository") or {}).get("id")
    require(run["repository"]["id"] == head == repository, "The run comes from another repository")
    require(run["event"] == "pull_request" or run["head_branch"] == "main", "The run is not on main")
    return name


def jobs_of(api, run):
    page = api(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100")
    require(page["total_count"] == len(page["jobs"]), "The job list is incomplete")
    return page["jobs"]


def lost_job(api, run, name):
    """The ID of the Mac job, if the lack of a runner is the only thing that went wrong."""
    # A run that a person or a newer push cancelled ends as cancelled, even if the Mac job had lost its runner before.
    require(run["status"] == "completed" and run["conclusion"] == "failure", "The run did not fail")
    jobs = jobs_of(api, run)
    found = [job for job in jobs if job["name"] == name]
    require(len(found) == 1, "Expected one Mac job")
    mac, = found
    require(all(job is mac or job["conclusion"] in ("success", "skipped") for job in jobs), "Another job did not pass")
    require(mac["status"] == "completed" and mac["conclusion"] == "cancelled", "The Mac job was not cancelled")
    require(not mac["steps"] and not mac["runner_id"] and not mac["runner_name"], "The Mac job had a runner")
    require(len(mac["labels"]) == 1 and re.fullmatch(r"macos-[0-9]+", mac["labels"][0]), "Not a standard hosted Mac")
    notes = api(f"check-runs/{mac['id']}/annotations?per_page=100")
    require({note["message"] for note in notes if note["annotation_level"] == "failure"} == {NOT_ACQUIRED},
            "The Mac job was cancelled for another reason")
    require(any(CAPACITY.fullmatch(note["message"]) for note in notes), "GitHub did not report a lack of Macs")
    return mac["id"]


def require_latest(api, run):
    """A retry joins the concurrency group of its run, so retrying an old one could cancel its replacement."""
    file, event, branch = Path(run["path"]).name, run["event"], quote(run["head_branch"], safe="")
    field = WATCHED[run["path"]][1][event]
    runs = api(f"actions/workflows/{file}/runs?event={event}&branch={branch}&per_page=100")["workflow_runs"]
    require(any(other["id"] == run["id"] for other in runs), "The run is too old")
    require(not any(other["run_number"] > run["run_number"] and other[field] == run[field] for other in runs),
            "A newer run replaced this one")
    if event == "pull_request":
        owner = run["head_repository"]["owner"]["login"]
        pulls = api(f"pulls?state=open&head={owner}:{branch}&per_page=100")
        require(any(pull["head"]["sha"] == run["head_sha"] for pull in pulls), "The pull request is closed or has new commits")


def follow(number, attempt, repository, api=gh, wait=time.sleep, clock=time.monotonic):
    """Retry until a Mac picks the job up. `attempt` is the one that failed, or None for the latest."""
    path, deadline = f"actions/runs/{number}", clock() + LIMIT

    def read():
        run = api(path)
        require(run["run_attempt"] <= attempt, "Someone else ran it again")
        return run

    attempt = attempt or api(path)["run_attempt"]
    while True:
        run = read()
        name = watched(run, repository)
        job = lost_job(api, run, name)
        require(attempt < ATTEMPTS, f"No Mac was free in {attempt} attempts. Run the failed job again later")
        print(f"Attempt {attempt} got no Mac. Trying again in {PAUSES[attempt]} seconds", flush=True)
        wait(PAUSES[attempt])
        # Much can change during the pause. Look again right before the request.
        run = read()
        require(run["status"] == "completed", "Someone else ran it again")
        require_latest(api, run)
        api(f"actions/jobs/{job}/rerun", "POST")  # this job and those that need it, never the whole run
        attempt += 1
        while True:
            require(clock() < deadline, "Gave up waiting for a Mac")
            wait(POLL)
            run = read()
            if run["run_attempt"] < attempt:
                continue  # GitHub has not registered the new attempt yet
            if any(job["name"] == name and (job["runner_id"] or job["steps"]) for job in jobs_of(api, run)):
                return f"A Mac picked up attempt {attempt}."
            if run["status"] == "completed":
                break


def requested(event):
    if "workflow_run" in event:
        return event["workflow_run"]["id"], event["workflow_run"]["run_attempt"]
    number = event["inputs"]["run_id"]
    require(re.fullmatch(r"[1-9][0-9]{0,18}", number), "Invalid run ID")
    return int(number), None


if __name__ == "__main__":
    try:
        payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        result = follow(*requested(payload), int(os.environ["GITHUB_REPOSITORY_ID"]))
    except Stop as reason:
        result = f"{reason}."
    print(result)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(result, file=summary)
