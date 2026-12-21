"""Integration tests for Stage 4 Fix Assistant: diff generation, approval/rejection, and sandbox verification."""

import io
import subprocess
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.core.config import get_settings


def _register(client: TestClient, email: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Stage4 Tester",
            "password": "StrongPassword123!",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    return resp.json()["data"]


def test_stage4_fix_approval_rejection_and_sandbox_verification_workflow(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = _register(client, "owner4@sentinel.dev", "Stage4 Org")
    member = _register(client, "member4@sentinel.dev", "Member Temp Org")

    org_id = owner["organizations"][0]["id"]
    owner_headers = {
        "Authorization": f"Bearer {owner['access_token']}",
        "X-Organization-ID": org_id,
    }
    member_headers = {
        "Authorization": f"Bearer {member['access_token']}",
        "X-Organization-ID": org_id,
    }

    # Add second user as 'member' (below 'reviewer')
    invite = client.post(
        "/api/v1/organizations/current/members",
        headers=owner_headers,
        json={"email": "member4@sentinel.dev", "role": "member"},
    )
    assert invite.status_code == 201

    # Upload Python project with mutable default + bare except + passing unit test
    buf = io.BytesIO()
    original_store_code = (
        "def collect(item, bucket=[]):\n"
        "    try:\n"
        "        bucket.append(item)\n"
        "    except:\n"
        "        pass\n"
        "    return bucket\n"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("store.py", original_store_code)
        zf.writestr(
            "test_store.py",
            "from store import collect\n\n"
            "def test_collect_returns_item():\n"
            "    res = collect('alpha', [])\n"
            "    assert res == ['alpha']\n",
        )

    submit = client.post(
        "/api/v1/reviews",
        headers=owner_headers,
        data={"project_name": "fixable-project"},
        files=[("files", ("fixable.zip", buf.getvalue(), "application/zip"))],
    )
    assert submit.status_code == 202
    review_id = submit.json()["data"]["review_id"]

    # List suggested fixes generated during review
    fixes_resp = client.get(f"/api/v1/fixes?review_id={review_id}", headers=owner_headers)
    assert fixes_resp.status_code == 200
    fixes = fixes_resp.json()["data"]
    assert len(fixes) >= 2

    mutable_fix = next(f for f in fixes if "items" in f["diff_patch"] or "bucket=None" in f["diff_patch"])
    bare_except_fix = next(f for f in fixes if "except Exception:" in f["diff_patch"])

    # Cannot verify BEFORE approval
    unapproved_verify = client.post(
        f"/api/v1/fixes/{mutable_fix['id']}/verify",
        headers=owner_headers,
        json={"run_regression_suite": True},
    )
    assert unapproved_verify.status_code == 400

    # Member role cannot approve fixes (requires Reviewer+)
    member_approve = client.post(
        f"/api/v1/fixes/{mutable_fix['id']}/approve",
        headers=member_headers,
    )
    assert member_approve.status_code == 403

    # Reviewer/Owner approves the mutable-default fix
    approve_resp = client.post(
        f"/api/v1/fixes/{mutable_fix['id']}/approve",
        headers=owner_headers,
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["data"]["is_approved"] is True

    # Fail-closed check when isolated container runtime is unavailable
    monkeypatch.setattr("engines.verification.sandbox_runner.shutil.which", lambda _n: None)
    fail_closed_resp = client.post(
        f"/api/v1/fixes/{mutable_fix['id']}/verify",
        headers=owner_headers,
        json={"run_regression_suite": True},
    )
    assert fail_closed_resp.status_code == 200, fail_closed_resp.text
    fail_closed_data = fail_closed_resp.json()["data"]
    assert fail_closed_data["actually_verified"] is False
    assert fail_closed_data["fix"]["verification_status"] == "failed"
    assert fail_closed_data["fix"]["test_runs"][-1]["runner_image"] == "sandbox-unavailable (fail-closed)"

    status_failed = client.get(
        f"/api/v1/fixes/{mutable_fix['id']}/verification-status",
        headers=owner_headers,
    )
    assert status_failed.status_code == 200
    assert status_failed.json()["data"]["state"] == "failed"

    # Run isolated container sandbox verification after approval (Docker runner boundary)
    monkeypatch.setattr(
        "engines.verification.sandbox_runner.shutil.which",
        lambda name: "/usr/bin/docker" if name == "docker" else None,
    )
    run_counter = {"n": 0}

    def fake_docker_run(cmd, **_kwargs):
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

    verify_resp = client.post(
        f"/api/v1/fixes/{mutable_fix['id']}/verify",
        headers=owner_headers,
        json={"run_regression_suite": True},
    )
    assert verify_resp.status_code == 200, verify_resp.text
    verify_data = verify_resp.json()["data"]
    assert verify_data["actually_verified"] is True
    assert verify_data["fix"]["verification_status"] == "passed"
    assert verify_data["fix"]["finding"]["verification_status"] == "fix_verified"
    assert len(verify_data["fix"]["test_runs"]) >= 2
    run_types = {tr["run_type"] for tr in verify_data["fix"]["test_runs"]}
    assert {"reproduction", "patch_verification"}.issubset(run_types)

    status_completed = client.get(
        f"/api/v1/fixes/{mutable_fix['id']}/verification-status",
        headers=owner_headers,
    )
    assert status_completed.status_code == 200
    assert status_completed.json()["data"]["state"] == "completed"

    # Reject the other proposed fix
    reject_resp = client.post(
        f"/api/v1/fixes/{bare_except_fix['id']}/reject",
        headers=owner_headers,
        json={"reason": "Will replace with specific IOError handler"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["data"]["verification_status"] == "skipped"
    assert reject_resp.json()["data"]["is_approved"] is False

    # Original snapshot must NEVER have been silently mutated
    snapshot_store = Path(get_settings().storage_path) / org_id / review_id / "store.py"
    assert snapshot_store.read_text(encoding="utf-8") == original_store_code

    # Audit logs must record approve, verify, and reject
    audit_resp = client.get("/api/v1/organizations/current/audit-logs", headers=owner_headers)
    assert audit_resp.status_code == 200
    actions = {entry["action"] for entry in audit_resp.json()["data"]}
    assert {"fix.approved", "fix.verified", "fix.rejected"}.issubset(actions)


def test_generate_missing_fixes_endpoint_and_deduplication(client: TestClient) -> None:
    owner = _register(client, "genfixes@sentinel.dev", "GenFixes Org")
    org_id = owner["organizations"][0]["id"]
    headers = {
        "Authorization": f"Bearer {owner['access_token']}",
        "X-Organization-ID": org_id,
    }

    code = (
        "import sqlite3\n"
        "import hashlib\n\n"
        "def create_user(username, password):\n"
        "    conn = sqlite3.connect('users.db')\n"
        "    cursor = conn.cursor()\n"
        "    query = f\"INSERT INTO users VALUES ('{username}', '{password}')\"\n"
        "    cursor.execute(query)\n"
        "    return hashlib.md5(password.encode()).hexdigest()\n"
    )
    submit = client.post(
        "/api/v1/reviews",
        headers=headers,
        data={"project_name": "wrong-code-repo"},
        files=[("files", ("Wrong Code.py", code.encode("utf-8"), "text/x-python"))],
    )
    assert submit.status_code == 202
    review_id = submit.json()["data"]["review_id"]

    fixes_resp = client.get(f"/api/v1/fixes?review_id={review_id}", headers=headers)
    assert fixes_resp.status_code == 200
    fixes = fixes_resp.json()["data"]
    assert len(fixes) >= 2
    # Ensure duplicate identical patches were deduplicated within the review
    diffs = [f["diff_patch"] for f in fixes]
    assert len(diffs) == len(set(diffs))

    # Calling batch generate again should be idempotent (0 new duplicate fixes)
    gen_resp = client.post(
        "/api/v1/fixes/generate",
        headers=headers,
        json={"review_id": review_id},
    )
    assert gen_resp.status_code == 200
    assert gen_resp.json()["data"]["created_count"] == 0
