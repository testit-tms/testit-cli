#!/usr/bin/env python3
"""E2E: exercise current testit-cli commands against a dedicated Test IT CI project."""
from __future__ import annotations

import hashlib
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

MAX_ATTEMPTS = 15
BACKOFF_MS = (1000, 2000) + (4000,) * 12
NETWORK_MARKERS = (
    "connection reset",
    "connection aborted",
    "connection refused",
    "broken pipe",
    "timed out",
    "timeout",
    "temporarily unavailable",
    "network is unreachable",
    "remote end closed",
    "eof occurred",
    "protocolerror",
    "maxretryerror",
    "urlerror",
    "sslerror",
)

ROOT = Path(__file__).resolve().parent
JUNIT = ROOT / "junit"
ATTACHMENT = ROOT / "e2e-attachment.txt"
NS, CLS = "e2e", "Cli"
LAYER = "API"
LINK_IMPORT = {"url": "https://ci.example/jobs/import", "title": "Import Job", "type": "Related"}
LINK_CREATE = {"url": "https://ci.example/jobs/create", "title": "Create Job", "type": "Related"}
LINK_UPLOAD = {"url": "https://ci.example/jobs/upload", "title": "Upload Job", "type": "Issue"}
CASES = {
    "test_passed": {"outcome": "Passed"},
    "test_failed": {"outcome": "Failed"},
    "test_skipped": {"outcome": "Skipped"},
    "test_flaky": {"outcome": "Failed"},
}


def env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"{name} is required")
    return value


def token() -> str:
    value = (os.environ.get("TMS_TOKEN") or os.environ.get("TMS_PRIVATE_TOKEN") or "").strip()
    if not value:
        raise SystemExit("TMS_TOKEN / TMS_PRIVATE_TOKEN is required")
    return value


def ssl_context():
    flag = os.environ.get("TMS_CERT_VALIDATION", "true").strip().lower()
    if flag in {"0", "false", "no"}:
        return ssl._create_unverified_context()
    return None


def is_transient(error: BaseException) -> bool:
    current: BaseException | None = error
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, urllib.error.HTTPError):
            return False
        if isinstance(
            current,
            (TimeoutError, ConnectionError, ssl.SSLError, socket.timeout, urllib.error.URLError, OSError),
        ):
            return True
        current = current.__cause__ or current.__context__
    text = str(error).lower()
    return any(marker in text for marker in NETWORK_MARKERS)


def looks_like_network(text: str) -> bool:
    lower = text.lower()
    return any(marker in lower for marker in NETWORK_MARKERS)


def retry_network(label: str, action):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return action()
        except Exception as ex:
            if not is_transient(ex) or attempt >= MAX_ATTEMPTS:
                if is_transient(ex):
                    raise SystemExit(f"TMS {label} failed after {attempt} attempts: {ex}") from ex
                raise
            delay_ms = BACKOFF_MS[attempt - 1]
            print(
                f"TMS {label} failed (attempt {attempt}/{MAX_ATTEMPTS}): "
                f"{type(ex).__name__}: {ex}; retry in {delay_ms}ms"
            )
            time.sleep(delay_ms / 1000)
    raise SystemExit(f"TMS {label} failed after {MAX_ATTEMPTS} attempts")


def request(method: str, path: str, body=None):
    def once():
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(
            f"{env('TMS_URL').rstrip('/')}{path}",
            data=data,
            method=method,
            headers={
                "Authorization": f"PrivateToken {token()}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60, context=ssl_context()) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                return None
            detail = ex.read().decode(errors="replace")
            raise SystemExit(f"{method} {path} -> {ex.code}: {detail}") from ex

    return retry_network(f"{method} {path}", once)


def search_projects(name: str | None = None, deleted: bool = False) -> list[dict]:
    found: list[dict] = []
    skip = 0
    while True:
        payload = {"isDeleted": deleted}
        if name:
            payload["name"] = name
        page = request("POST", f"/adapters/projects/search?Skip={skip}&Take=100", payload) or []
        found.extend(page)
        if len(page) < 100:
            return found
        skip += 100


def find_project(name: str, deleted: bool = False) -> dict | None:
    for project in search_projects(name, deleted):
        if project.get("name") == name:
            return project
    return None


def archive_by_name(name: str) -> None:
    project = find_project(name)
    if project is None:
        print(f"Project not found (no-op): {name}")
        return
    request("DELETE", f"/api/v2/projects/{project['id']}")
    print(f"Archived project {project['id']}")


def cli(*args: str) -> subprocess.CompletedProcess:
    cmd = [sys.executable, "-m", "testit_cli", *args, "--disable-cert-validation"]
    env_vars = os.environ.copy()
    env_vars.update({"TMS_URL": env("TMS_URL"), "TMS_TOKEN": token()})

    def once():
        proc = subprocess.run(cmd, env=env_vars, capture_output=True, text=True)
        sys.stdout.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        if proc.returncode:
            output = f"{proc.stdout}\n{proc.stderr}"
            message = f"CLI failed ({proc.returncode}): {' '.join(args)}"
            if looks_like_network(output):
                raise ConnectionError(message)
            raise SystemExit(message)
        return proc

    return retry_network(f"cli {' '.join(args[:3])}", once)


def ensure_project(name: str, work: Path) -> dict:
    project = find_project(name)
    if project:
        print(f"Using project {name} ({project['id']})")
        return project
    archived = find_project(name, deleted=True)
    if archived:
        request("POST", f"/api/v2/projects/{archived['id']}/restore")
        print(f"Restored project {name} ({archived['id']})")
        return archived
    out = work / "project.id"
    cli("project", "create", "--name", name, "--description", "CLI e2e", "--output", str(out))
    project_id = out.read_text(encoding="utf-8").strip()
    created = find_project(name)
    if not created or created["id"] != project_id:
        raise SystemExit(f"project create mismatch: {project_id} vs {created}")
    print(f"Created project {name} ({project_id})")
    return created


def first_configuration_id(project_id: str) -> str:
    configs = request("POST", "/adapters/configurations/search?Take=1", {"projectIds": [project_id]}) or []
    if not configs:
        raise SystemExit(f"No configuration for project {project_id}")
    return configs[0]["id"]


def ext_id(name: str) -> str:
    return hashlib.md5(f"{NS}{CLS}{name}".encode()).hexdigest()


def autotest_by_name(project_id: str, name: str) -> dict:
    found = request(
        "POST",
        "/adapters/autoTests/search?Take=10",
        {
            "filter": {"projectIds": [project_id], "externalIds": [ext_id(name)], "isDeleted": False},
            "includes": {"includeSteps": True, "includeLinks": True, "includeLabels": True},
        },
    ) or []
    if not found:
        raise SystemExit(f"Autotest not found: {name} ({ext_id(name)})")
    return found[0]


def result_outcome(item: dict) -> str:
    status = item.get("status")
    if isinstance(status, dict):
        return str(status.get("type") or status.get("code") or "")
    return str(item.get("outcome") or status or "")


def outcome_matches(actual: str, expected: str) -> bool:
    aliases = {
        "passed": {"passed", "succeeded"},
        "failed": {"failed"},
        "skipped": {"skipped", "incomplete"},
        "inprogress": {"inprogress", "in_progress"},
    }
    return actual.lower().replace(" ", "") in aliases.get(expected.lower(), {expected.lower()})


def collect_results(test_run_id: str) -> dict:
    results = request("POST", "/adapters/testResults/search?Take=100", {"testRunIds": [test_run_id]}) or []
    by_ext = {}
    for item in results:
        ext = item.get("autotestExternalId") or item.get("autoTestExternalId")
        if ext:
            by_ext[ext] = item
    return by_ext


def get_run(test_run_id: str) -> dict:
    run = request("GET", f"/adapters/testRuns/{test_run_id}")
    if not run:
        raise SystemExit(f"Test run not found: {test_run_id}")
    return run


def run_state(run: dict) -> str:
    state = run.get("stateName") or run.get("state") or ""
    return str(getattr(state, "value", state))


def assert_run_meta(run: dict, tags: set[str], urls: set[str], attachment: bool = False) -> None:
    got_tags = set(run.get("tags") or [])
    if not tags <= got_tags:
        raise SystemExit(f"run tags {sorted(got_tags)} missing {sorted(tags)}")
    got_urls = {link.get("url") for link in (run.get("links") or [])}
    if not urls <= got_urls:
        raise SystemExit(f"run links {sorted(got_urls)} missing {sorted(urls)}")
    if attachment:
        names = {item.get("name") for item in (run.get("attachments") or [])}
        if ATTACHMENT.name not in names:
            raise SystemExit(f"run attachments missing {ATTACHMENT.name}: {sorted(names)}")


def assert_autotests(project_id: str, by_ext: dict, expected: dict, outcome_override: str | None = None) -> None:
    for name, spec in expected.items():
        auto = autotest_by_name(project_id, name)
        if auto.get("name") != name:
            raise SystemExit(f"{name}: autotest name {auto.get('name')!r}")
        if auto.get("namespace") != NS or auto.get("classname") != CLS:
            raise SystemExit(f"{name}: ns/class {auto.get('namespace')}/{auto.get('classname')}")
        layer = auto.get("layer") or {}
        layer_name = layer.get("name") if isinstance(layer, dict) else layer
        if layer_name != LAYER:
            raise SystemExit(f"{name}: layer {layer_name!r} != {LAYER!r}")
        item = by_ext.get(ext_id(name))
        if not item:
            raise SystemExit(f"Missing result for {name}; got {sorted(by_ext)}")
        want = outcome_override or spec["outcome"]
        got = result_outcome(item)
        if not outcome_matches(got, want):
            raise SystemExit(f"{name}: outcome {got!r} != {want!r}")


def created_run_id(proc: subprocess.CompletedProcess) -> str:
    for line in (proc.stdout + proc.stderr).splitlines():
        if "Created new testrun (ID:" in line:
            return line.split("Created new testrun (ID:")[1].split(")")[0].strip()
    raise SystemExit("CLI did not print created test run id")


def walk_suites(nodes) -> list[dict]:
    if isinstance(nodes, dict):
        nodes = [nodes]
    found = []
    for node in nodes or []:
        found.append(node)
        found.extend(walk_suites(node.get("children")))
    return found


def ensure_work_item(project_id: str) -> dict:
    items = request(
        "POST",
        "/adapters/workItems/search?Take=100",
        {"filter": {"projectIds": [project_id], "isDeleted": False}},
    ) or []
    for item in items:
        if item.get("name") == "E2E CLI Case":
            return item
    return request(
        "POST",
        "/adapters/workItems",
        {
            "projectId": project_id,
            "name": "E2E CLI Case",
            "entityTypeName": "TestCases",
            "duration": 1,
            "state": "Ready",
            "priority": "Medium",
        },
    )


def prepare_launch_autotest(project_id: str, name: str) -> dict:
    auto = autotest_by_name(project_id, name)
    request(
        "PUT",
        "/adapters/autoTests",
        {
            "id": auto["id"],
            "projectId": project_id,
            "externalId": auto["externalId"],
            "name": auto["name"],
            "namespace": auto.get("namespace"),
            "classname": auto.get("classname"),
            "externalKey": name,
            "tags": ["smoke"],
            "resetLayer": False,
            "layer": auto.get("layer"),
        },
    )
    return autotest_by_name(project_id, name)


def ensure_test_plan(project_id: str, configuration_id: str, work_item_id: str) -> str:
    plans = request("GET", f"/api/v2/projects/{project_id}/testPlans") or []
    plan = next((item for item in plans if item.get("name") == "E2E CLI Plan"), None)
    if plan is None:
        plan = request(
            "POST",
            "/api/v2/testPlans",
            {"name": "E2E CLI Plan", "projectId": project_id, "attributes": {}},
        )
    request("POST", f"/api/v2/testPlans/{plan['id']}/workItems/withSections", [work_item_id])
    suites = walk_suites(request("GET", f"/api/v2/testPlans/{plan['id']}/testSuites") or [])
    if not suites:
        raise SystemExit("Test plan has no suites after adding work items")
    for suite in suites:
        request("POST", f"/api/v2/testSuites/{suite['id']}/configurations", [configuration_id])
    return plan["id"]


def run_e2e(project_name: str) -> None:
    work = Path(tempfile.mkdtemp(prefix="cli-e2e-"))
    project = ensure_project(project_name, work)
    project_id = project["id"]
    configuration_id = first_configuration_id(project_id)
    common = ["--url", env("TMS_URL"), "--token", token()]

    print("== results import ==")
    imported = cli(
        "results", "import", *common,
        "--project-id", project_id,
        "--configuration-id", configuration_id,
        "--testrun-name", "CliE2EImport",
        "--separator", ".",
        "--autotest-layer", LAYER,
        "--testruntags", "smoke,ci",
        "--testrunlinks", json.dumps([LINK_IMPORT]),
        "--results", str(JUNIT / "e2e-results.xml"),
        "--attachments", str(ATTACHMENT),
    )
    import_run_id = created_run_id(imported)
    import_run = get_run(import_run_id)
    if run_state(import_run).lower() != "completed":
        raise SystemExit(f"import run state {run_state(import_run)!r} != Completed")
    assert_run_meta(import_run, {"smoke", "ci"}, {LINK_IMPORT["url"]}, attachment=True)
    assert_autotests(project_id, collect_results(import_run_id), CASES)

    print("== ignore flakyFailure ==")
    flaky = cli(
        "results", "import", *common,
        "--project-id", project_id,
        "--configuration-id", configuration_id,
        "--testrun-name", "CliE2EFlaky",
        "--separator", ".",
        "--autotest-layer", LAYER,
        "--ignore-flaky-failure",
        "--results", str(JUNIT / "e2e-results.xml"),
    )
    flaky_run_id = created_run_id(flaky)
    flaky_results = collect_results(flaky_run_id)
    got = result_outcome(flaky_results[ext_id("test_flaky")])
    if not outcome_matches(got, "Passed"):
        raise SystemExit(f"ignore-flaky-failure outcome {got!r} != Passed")

    print("== parallel create / upload / attachments / complete ==")
    run_file = work / "parallel.id"
    cli(
        "testrun", "create", *common,
        "--project-id", project_id,
        "--testrun-name", "CliE2EParallel",
        "--testruntags", "ci",
        "--testrunlinks", json.dumps([LINK_CREATE]),
        "--output", str(run_file),
    )
    parallel_id = run_file.read_text(encoding="utf-8").strip()
    assert_run_meta(get_run(parallel_id), {"ci"}, {LINK_CREATE["url"]})
    cli(
        "results", "upload", *common,
        "--configuration-id", configuration_id,
        "--testrun-id", parallel_id,
        "--separator", ".",
        "--autotest-layer", LAYER,
        "--testruntags", "nightly",
        "--testrunlinks", json.dumps([LINK_UPLOAD]),
        "--results", str(JUNIT / "e2e-upload.xml"),
    )
    uploaded = collect_results(parallel_id)
    if ext_id("test_upload") not in uploaded:
        raise SystemExit(f"upload result missing; got {sorted(uploaded)}")
    assert_run_meta(get_run(parallel_id), {"ci", "nightly"}, {LINK_CREATE["url"], LINK_UPLOAD["url"]})
    cli("testrun", "upload_attachments", *common, "--testrun-id", parallel_id, "--attachments", str(ATTACHMENT))
    cli("testrun", "complete", *common, "--testrun-id", parallel_id)
    parallel = get_run(parallel_id)
    if run_state(parallel).lower() != "completed":
        raise SystemExit(f"parallel run state {run_state(parallel)!r} != Completed")
    assert_run_meta(parallel, {"ci", "nightly"}, {LINK_CREATE["url"], LINK_UPLOAD["url"]}, attachment=True)

    print("== launch by tags / external ids / autotests_filter ==")
    tagged = prepare_launch_autotest(project_id, "test_passed")
    prepare_launch_autotest(project_id, "test_skipped")
    tags_run = cli(
        "testrun", "create", "launch", *common,
        "--project-id", project_id,
        "--configuration-id", configuration_id,
        "--filter", "tags=smoke",
        "--testrun-name", "CliE2ELaunchTags",
    ).stdout.strip().splitlines()[-1]
    tag_results = collect_results(tags_run)
    if ext_id("test_passed") not in tag_results:
        raise SystemExit(f"tags launch missing test_passed; got {sorted(tag_results)}")
    if not outcome_matches(result_outcome(tag_results[ext_id("test_passed")]), "InProgress"):
        raise SystemExit(f"tags launch outcome {result_outcome(tag_results[ext_id('test_passed')])!r}")

    ids_file = work / "ids.txt"
    ids_file.write_text(f"# subset\n{ext_id('test_passed')}\n{ext_id('test_skipped')}\n", encoding="utf-8")
    ids_out = work / "ids.run"
    cli(
        "testrun", "create", "launch", *common,
        "--project-id", project_id,
        "--configuration-id", configuration_id,
        "--autotest-external-ids-file", str(ids_file),
        "--testrun-name", "CliE2ELaunchIds",
        "--output", str(ids_out),
    )
    ids_run = ids_out.read_text(encoding="utf-8").strip()
    ids_results = collect_results(ids_run)
    missing = [name for name in ("test_passed", "test_skipped") if ext_id(name) not in ids_results]
    if missing:
        raise SystemExit(f"ids launch missing {missing}; got {sorted(ids_results)}")

    filter_file = work / "filter.txt"
    cli(
        "autotests_filter", *common,
        "--configuration-id", configuration_id,
        "--testrun-id", ids_run,
        "--framework", "pytest",
        "--output", str(filter_file),
    )
    filt = filter_file.read_text(encoding="utf-8")
    key = tagged.get("externalKey") or "test_passed"
    if key not in filt or "test_skipped" not in filt:
        raise SystemExit(f"autotests_filter mismatch: {filt!r}")

    print("== launch by test plan ==")
    work_item = ensure_work_item(project_id)
    request("POST", f"/adapters/autoTests/{tagged['id']}/work-items", {"id": work_item["id"]})
    plan_id = ensure_test_plan(project_id, configuration_id, work_item["id"])
    plan_run = cli(
        "testrun", "create", "launch", *common,
        "--project-id", project_id,
        "--configuration-id", configuration_id,
        "--test-plan-id", plan_id,
        "--testrun-name", "CliE2ELaunchPlan",
    ).stdout.strip().splitlines()[-1]
    plan_results = collect_results(plan_run)
    if ext_id("test_passed") not in plan_results:
        raise SystemExit(f"plan launch missing test_passed; got {sorted(plan_results)}")

    print("== testrun rerun ==")
    before = collect_results(import_run_id)
    failed_before = result_outcome(before[ext_id("test_failed")])
    cli("testrun", "rerun", *common, "--testrun-id", import_run_id, "--autotest-name", "test_failed")
    after = collect_results(import_run_id)
    failed_after = result_outcome(after[ext_id("test_failed")])
    reruns = after[ext_id("test_failed")].get("rerunCompletedCount") or 0
    if not outcome_matches(failed_after, "InProgress") and reruns < 1:
        raise SystemExit(
            f"rerun did not reset test_failed: before={failed_before!r} after={failed_after!r} reruns={reruns}"
        )

    print(f"Validated CLI e2e in project {project_id}")


def main(argv: list[str]) -> None:
    if len(argv) < 2:
        raise SystemExit("usage: e2e.py prepare|run|cleanup-name")
    cmd = argv[1]
    project_name = env("TMS_CI_PROJECT_NAME")
    if cmd in {"prepare", "cleanup-name"}:
        archive_by_name(project_name)
        return
    if cmd != "run":
        raise SystemExit(f"unknown command: {cmd}")
    run_e2e(project_name)


if __name__ == "__main__":
    main(sys.argv)
