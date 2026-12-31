"""Retry a Mac job only when GitHub never found a runner for it (.github/scripts/retry_mac.py)."""

import copy
import json
import re
import runpy
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1] / ".github"
SCRIPT = ROOT / "scripts/retry_mac.py"
retry = SimpleNamespace(**runpy.run_path(str(SCRIPT)))
REPO, FORK, RUN, SHA = 1509331409, 42, 900, "a" * 40
CI, RELEASE = ".github/workflows/ci.yml", ".github/workflows/release.yml"
# Both texts as GitHub wrote them. The second one is also on jobs that ran, and on those a newer push cancelled.
LOST = {"annotation_level": "failure", "message": "The job was not acquired by Runner of type hosted even after multiple attempts"}
BUSY = {"annotation_level": "notice", "message":
        "Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times."}


def failure(message):
    return {"annotation_level": "failure", "message": message}


class GitHub:
    """A run whose Mac job finds no runner in its first `losses` attempts, as the API reports it."""

    def __init__(self, path=CI, event="push", losses=1):
        self.name = retry.WATCHED[path][0]
        self.losses, self.posts, self.notes, self.newer = losses, [], [LOST, BUSY], []
        branch = "feature/a b" if event == "pull_request" else "main"
        self.run = dict(id=RUN, path=path, event=event, run_attempt=1, run_number=7, status="completed", conclusion="failure",
                        head_branch=branch, head_sha=SHA, display_title="Build installers for v1.2.3",
                        repository={"id": REPO}, head_repository={"id": REPO, "owner": {"login": "owner"}})
        self.pulls = [{"head": {"sha": SHA}}]
        self.mac = dict(id=5001, name=self.name, status="completed", conclusion="cancelled", steps=[], runner_id=0,
                        runner_name="", labels=["macos-15"])
        self.others = [dict(name="test", conclusion="success"), dict(name="updates", conclusion="skipped")]
        self.waits, self.on_wait = [], lambda: None

    def wait(self, seconds):
        self.waits.append(seconds)
        self.on_wait()

    def api(self, path, method="GET"):
        run = self.run
        if method == "POST":
            self.posts.append(path)
            run["run_attempt"] += 1
            self.mac["id"] += 1
            if run["run_attempt"] > self.losses:
                run.update(status="in_progress", conclusion=None)
                self.mac.update(status="in_progress", conclusion=None, runner_id=9, runner_name="GitHub Actions 9")
            return None
        assert method == "GET"
        jobs = [self.mac, *self.others]
        file = Path(run["path"]).name
        branch = "feature%2Fa%20b" if run["event"] == "pull_request" else "main"
        return copy.deepcopy({
            f"actions/runs/{RUN}": run,
            f"actions/runs/{RUN}/attempts/{run['run_attempt']}/jobs?per_page=100": {"total_count": len(jobs), "jobs": jobs},
            f"check-runs/{self.mac['id']}/annotations?per_page=100": self.notes,
            f"actions/workflows/{file}/runs?event={run['event']}&branch={branch}&per_page=100":
                {"workflow_runs": [*self.newer, run]},
            f"pulls?state=open&head=owner:{branch}&per_page=100": self.pulls,
        }[path])

    def follow(self, attempt=1, clock=lambda: 0):
        return retry.follow(RUN, attempt, REPO, self.api, self.wait, clock)

    def stops(self, reason, posts=0, **kwargs):
        with pytest.raises(retry.Stop, match=reason):
            self.follow(**kwargs)
        assert len(self.posts) == posts


@pytest.mark.parametrize("path, event", [(CI, "push"), (CI, "pull_request"), (RELEASE, "workflow_dispatch")])
def test_runs_only_the_mac_job_again(path, event):
    hub = GitHub(path, event)
    assert hub.follow() == "A Mac picked up attempt 2."
    assert hub.posts == ["actions/jobs/5001/rerun"]
    assert hub.waits == [60, 60]


def test_one_call_follows_every_attempt_and_waits_longer_each_time():
    hub = GitHub(losses=3)
    assert hub.follow() == "A Mac picked up attempt 4."
    assert hub.posts == [f"actions/jobs/{n}/rerun" for n in (5001, 5002, 5003)]
    assert hub.waits == [60, 60, 300, 60, 600, 60]


def test_gives_up_after_the_last_attempt():
    GitHub(losses=99).stops("No Mac was free in 4 attempts", posts=3)
    hub = GitHub(losses=99)  # attempts that a person started count too
    hub.run["run_attempt"] = 4
    hub.stops("No Mac was free in 4 attempts", attempt=4)


def test_a_run_given_by_hand_starts_from_its_latest_attempt():
    hub = GitHub(losses=3)
    hub.run["run_attempt"] = 3
    assert hub.follow(attempt=None) == "A Mac picked up attempt 4."


@pytest.mark.parametrize("change, reason", [
    ({"conclusion": "cancelled"}, "did not fail"),  # by a person, or by a newer push after the Mac job lost its runner
    ({"conclusion": "success"}, "did not fail"),
    ({"status": "in_progress", "conclusion": None}, "did not fail"),
    ({"path": ".github/workflows/other.yml"}, "not retried"),  # another workflow can use the name `ci`
    ({"event": "workflow_dispatch"}, "not retried"),
    ({"event": "pull_request_target"}, "not retried"),
    ({"repository": {"id": FORK}}, "another repository"),
    ({"head_repository": {"id": FORK, "owner": {"login": "owner"}}}, "another repository"),
    ({"head_repository": None}, "another repository"),
    ({"head_branch": "feature"}, "not on main"),
    ({"run_attempt": 2}, "Someone else"),
])
def test_never_retries_another_kind_of_run(change, reason):
    hub = GitHub()
    hub.run.update(change)
    hub.stops(reason)


def test_a_release_run_is_only_retried_when_started_on_main():
    hub = GitHub(RELEASE, "workflow_dispatch")
    hub.run["head_branch"] = "feature"
    hub.stops("not on main")
    hub = GitHub(RELEASE, "workflow_dispatch")
    hub.run["event"] = "push"
    hub.stops("not retried")


@pytest.mark.parametrize("change, reason", [
    ({"conclusion": "failure"}, "not cancelled"),
    ({"conclusion": "timed_out"}, "not cancelled"),
    ({"steps": [{"name": "Set up job"}]}, "had a runner"),
    ({"runner_id": 9}, "had a runner"),
    ({"runner_name": "GitHub Actions 9"}, "had a runner"),
    ({"labels": ["self-hosted", "macos-15"]}, "standard hosted Mac"),
    ({"labels": ["macos-15-xlarge"]}, "standard hosted Mac"),  # billed by the minute
    ({"labels": ["ubuntu-24.04"]}, "standard hosted Mac"),
    ({"name": "mac"}, "Expected one Mac job"),
])
def test_never_retries_a_mac_job_that_started_or_failed(change, reason):
    hub = GitHub()
    hub.mac.update(change)
    hub.stops(reason)


@pytest.mark.parametrize("notes, reason", [
    ([], "another reason"),
    ([BUSY], "another reason"),
    ([failure("Canceling since a higher priority waiting request for ci-37 exists"), BUSY], "another reason"),
    ([failure("The run was canceled by @someone."), BUSY], "another reason"),
    ([LOST, failure("The operation was canceled."), BUSY], "another reason"),
    ([dict(LOST, annotation_level="notice"), BUSY], "another reason"),
    ([LOST], "lack of Macs"),
])
def test_requires_both_annotations_and_no_other_error(notes, reason):
    hub = GitHub()
    hub.notes = notes
    hub.stops(reason)


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "timed_out", "action_required", None])
def test_another_job_that_did_not_pass_prevents_the_retry(conclusion):
    hub = GitHub()
    hub.others[0]["conclusion"] = conclusion
    hub.stops("Another job")


def test_an_incomplete_job_list_prevents_the_retry():
    hub = GitHub()

    def api(path, method="GET"):
        answer = hub.api(path, method)
        return dict(answer, total_count=101) if "/jobs?" in path else answer
    with pytest.raises(retry.Stop, match="incomplete"):
        retry.follow(RUN, 1, REPO, api, hub.wait, lambda: 0)


@pytest.mark.parametrize("path, event, field", [
    (CI, "push", "head_sha"), (CI, "pull_request", "head_branch"), (RELEASE, "workflow_dispatch", "display_title")])
def test_a_newer_run_that_shares_the_concurrency_group_prevents_the_retry(path, event, field):
    hub = GitHub(path, event)
    hub.newer = [dict(hub.run, id=901, run_number=8)]
    hub.stops("newer run")
    hub.newer[0][field] = "another"
    hub.follow()
    assert len(hub.posts) == 1


@pytest.mark.parametrize("pulls", [[], [{"head": {"sha": "b" * 40}}]])
def test_a_closed_or_updated_pull_request_prevents_the_retry(pulls):
    hub = GitHub(event="pull_request")
    hub.pulls = pulls
    hub.stops("closed or has new commits")


@pytest.mark.parametrize("change", [{"run_attempt": 2}, {"status": "queued"}])
def test_looks_again_after_the_pause(change):
    hub = GitHub()
    hub.on_wait = lambda: hub.run.update(change)
    hub.stops("Someone else")


def test_a_push_during_the_pause_prevents_the_retry():
    hub = GitHub(event="pull_request")
    hub.on_wait = lambda: hub.newer.append(dict(hub.run, id=901, run_number=8))
    hub.stops("newer run")


@pytest.mark.parametrize("run, reason", [
    (dict(status="completed", conclusion="cancelled"), "did not fail"),
    (dict(run_attempt=3), "Someone else"),
])
def test_stops_when_a_person_takes_over_during_a_retry(run, reason):
    hub = GitHub(losses=99)
    hub.on_wait = lambda: hub.posts and hub.run.update(run)
    hub.stops(reason, posts=1)


def test_waits_for_a_queued_attempt_and_stops_at_the_time_limit():
    hub, now = GitHub(losses=99), [0]

    def on_wait():
        now[0] += hub.waits[-1]
        if hub.posts:
            hub.run.update(status="queued", conclusion=None)
            hub.mac.update(status="queued", conclusion=None, runner_id=None, runner_name=None)
    hub.on_wait = on_wait
    hub.stops("Gave up waiting", posts=1, clock=lambda: now[0])
    assert retry.LIMIT <= sum(hub.waits) <= retry.LIMIT + retry.POLL


def test_reads_are_repeated_but_a_retry_is_requested_once(monkeypatch):
    calls = []

    def fail(command):
        calls.append(command)
        raise subprocess.CalledProcessError(1, command)
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setattr(subprocess, "check_output", fail)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    for method, count in (("GET", 3), ("POST", 1)):
        calls.clear()
        with pytest.raises(subprocess.CalledProcessError):
            retry.gh("actions/runs/1", method)
        assert calls == [["gh", "api", "-X", method, "repos/owner/repo/actions/runs/1"]] * count
    monkeypatch.setattr(subprocess, "check_output", lambda command: b"")  # GitHub's answer to a retry
    assert retry.gh("actions/jobs/1/rerun", "POST") is None


def test_reads_the_run_from_either_event():
    assert retry.requested({"workflow_run": {"id": 5, "run_attempt": 2}}) == (5, 2)
    assert retry.requested({"inputs": {"run_id": "5"}}) == (5, None)
    for number in ("", "0", "5/cancel", "5\n", "٥"):
        with pytest.raises(retry.Stop):
            retry.requested({"inputs": {"run_id": number}})


def workflow(name):
    return yaml.load((ROOT / f"workflows/{name}.yml").read_text(), Loader=yaml.BaseLoader)


def test_the_workflow_runs_only_code_of_main_with_the_rights_it_needs():
    doc = workflow("retry-mac")
    assert doc["permissions"] == {} and set(doc["on"]) == {"workflow_run", "workflow_dispatch"}
    job, = doc["jobs"].values()
    assert job["permissions"] == {"actions": "write", "checks": "read", "contents": "read", "pull-requests": "read"}
    assert "environment" not in job and "secrets" not in json.dumps(doc)
    checkout, run = job["steps"]
    assert checkout["with"] == {"ref": "main", "persist-credentials": "false", "sparse-checkout": "/.github/scripts/retry_mac.py",
                                "sparse-checkout-cone-mode": "false"}
    assert run["run"] == "python3 -I .github/scripts/retry_mac.py" and set(run["env"]) == {"GH_TOKEN"}
    # Text from the run or the person who started this must never reach a shell.
    assert "${{" not in run["run"]


def test_the_workflow_filters_events_and_outlasts_the_script():
    doc = workflow("retry-mac")
    job = doc["jobs"]["retry-mac"]
    condition = " ".join(job["if"].split())
    assert "workflow_run.conclusion == 'failure'" in condition
    assert "workflow_run.head_repository.full_name == github.repository" in condition
    assert "github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'" in condition
    assert f"workflow_run.run_attempt < {retry.ATTEMPTS} &&" in condition
    assert retry.LIMIT + 5 * 60 <= int(job["timeout-minutes"]) * 60
    assert doc["concurrency"] == {"group": "retry-mac-${{ github.event.workflow_run.id || inputs.run_id }}",
                                  "cancel-in-progress": "false"}


def test_the_watched_workflows_have_these_names_jobs_and_events():
    names = []
    for path, (job, events) in retry.WATCHED.items():
        doc = workflow(Path(path).stem)
        names.append(doc["name"])
        assert set(events) <= set(doc["on"])
        assert re.fullmatch(r"macos-[0-9]+", doc["jobs"][job]["runs-on"]) and "name" not in doc["jobs"][job]
    assert workflow("retry-mac")["on"]["workflow_run"] == {"workflows": names, "types": ["completed"]}
    # Newer runs are found by the fields that set the concurrency group of each workflow.
    assert "github.event.pull_request.number || github.sha" in workflow("ci")["concurrency"]["group"]
    release = workflow("release")
    assert "${{ inputs.tag }}" in release["run-name"] and "${{ inputs.tag }}" in release["concurrency"]["group"]
