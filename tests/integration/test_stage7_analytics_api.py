"""Integration tests for Stage 7 Engineering Intelligence Analytics API."""

import io
import subprocess
import zipfile

import pytest
from fastapi.testclient import TestClient


def _register(client: TestClient, email: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Stage7 Tester",
            "password": "StrongPassword123!",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    return resp.json()["data"]


def _zip_of(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


def test_stage7_analytics_overview_trends_latency_and_fix_metrics(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    alice = _register(client, "alice7@sentinel.dev", "Stage7 Org")
    bob = _register(client, "bob7@sentinel.dev", "Isolated Org")

    alice_headers = {
        "Authorization": f"Bearer {alice['access_token']}",
        "X-Organization-ID": alice["organizations"][0]["id"],
    }
    bob_headers = {
        "Authorization": f"Bearer {bob['access_token']}",
        "X-Organization-ID": bob["organizations"][0]["id"],
    }

    # Review 1: Project with mutable default + shell=True security bug + passing unit test
    zip1 = _zip_of(
        {
            "svc.py": (
                "import subprocess\n\n"
                "def add_tag(tag, tags=[]):\n"
                "    tags.append(tag)\n"
                "    return tags\n\n"
                "def run_tool(cmd):\n"
                "    return subprocess.run(cmd, shell=True)\n"
            ),
            "test_svc.py": (
                "from svc import add_tag\n\n"
                "def test_explicit_list():\n"
                "    assert add_tag('a', []) == ['a']\n"
            ),
        }
    )
    r1 = client.post(
        "/api/v1/reviews",
        headers=alice_headers,
        data={"project_name": "repo-alpha"},
        files=[("files", ("alpha.zip", zip1, "application/zip"))],
    )
    assert r1.status_code == 202
    repo_alpha_id = r1.json()["data"]["repository_id"]
    rev1_id = r1.json()["data"]["review_id"]

    # Approve and verify one suggested fix on repo-alpha (mock isolated Docker sandbox boundary)
    monkeypatch.setattr(
        "engines.verification.sandbox_runner.shutil.which",
        lambda name: "/usr/bin/docker" if name == "docker" else None,
    )
    run_counter = {"n": 0}
    orig_run = subprocess.run

    def fake_docker_run(cmd, **kwargs):
        if not cmd or cmd[0] != "/usr/bin/docker":
            return orig_run(cmd, **kwargs)
        if cmd[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="27.4.0\n", stderr="")
        if cmd[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]", stderr="")
        if cmd[1] == "run":
            run_counter["n"] += 1
            if run_counter["n"] == 1:
                return subprocess.CompletedProcess(cmd, 1, stdout="1 failed in 0.08s\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="2 passed in 0.11s\n", stderr="")
        raise AssertionError(f"Unexpected docker command: {cmd}")

    monkeypatch.setattr("engines.verification.sandbox_runner.subprocess.run", fake_docker_run)

    fixes = client.get(f"/api/v1/fixes?review_id={rev1_id}", headers=alice_headers).json()["data"]
    mut_fix = next(f for f in fixes if "tags=None" in f["diff_patch"])
    assert client.post(f"/api/v1/fixes/{mut_fix['id']}/approve", headers=alice_headers).status_code == 200
    ver = client.post(
        f"/api/v1/fixes/{mut_fix['id']}/verify",
        headers=alice_headers,
        json={"run_regression_suite": True},
    )
    assert ver.status_code == 200
    assert ver.json()["data"]["actually_verified"] is True

    # Review 2: Clean project
    zip2 = _zip_of(
        {
            "clean.py": (
                "def multiply(a: int, b: int) -> int:\n"
                '    """Multiply two integers."""\n'
                "    return a * b\n"
            )
        }
    )
    r2 = client.post(
        "/api/v1/reviews",
        headers=alice_headers,
        data={"project_name": "repo-beta"},
        files=[("files", ("beta.zip", zip2, "application/zip"))],
    )
    assert r2.status_code == 202
    repo_beta_id = r2.json()["data"]["repository_id"]

    # Org-wide analytics overview
    ov_resp = client.get("/api/v1/analytics/overview?window_days=30", headers=alice_headers)
    assert ov_resp.status_code == 200, ov_resp.text
    ov = ov_resp.json()["data"]

    assert ov["total_repositories"] == 2
    assert ov["total_reviews"] == 2
    assert ov["completed_reviews"] == 2
    assert ov["failed_reviews"] == 0
    assert ov["security_issues_count"] >= 1
    assert ov["findings_by_verification_status"]["fix_verified"] >= 1
    assert ov["fix_metrics"]["approved_fixes"] == 1
    assert ov["fix_metrics"]["passed_fixes"] == 1
    assert ov["fix_metrics"]["acceptance_rate"] > 0
    assert ov["fix_metrics"]["verification_rate"] > 0
    assert ov["latency_metrics"]["avg_ms"] is not None
    assert ov["latency_metrics"]["p50_ms"] is not None
    assert ov["latency_metrics"]["p95_ms"] is not None
    assert len(ov["trends"]) == 1
    assert ov["trends"][0]["reviews_count"] == 2
    assert len(ov["review_history"]) == 2
    assert any(c["cwe_id"] == "CWE-78" for c in ov["top_cwe_categories"])

    # Scoped by repo-beta (clean)
    beta_ov = client.get(
        f"/api/v1/analytics/overview?window_days=30&repo_id={repo_beta_id}",
        headers=alice_headers,
    ).json()["data"]
    assert beta_ov["total_reviews"] == 1
    assert beta_ov["total_findings"] == 0
    assert beta_ov["fix_metrics"]["total_fixes"] == 0
    assert beta_ov["avg_quality_score"] == 100.0
    assert repo_alpha_id != repo_beta_id

    # Cross-org tenant isolation
    bob_ov = client.get("/api/v1/analytics/overview", headers=bob_headers).json()["data"]
    assert bob_ov["total_reviews"] == 0
    assert bob_ov["total_findings"] == 0
