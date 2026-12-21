"""Integration tests for Stage 2: Python project upload, analysis pipeline, findings, and export."""

import io
import zipfile

from fastapi.testclient import TestClient


def _register(client: TestClient, email: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Stage2 Tester",
            "password": "StrongPassword123!",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    return resp.json()["data"]


def _build_sample_python_zip(fake_secret: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "src/auth.py",
            f'GITHUB_TOKEN = "{fake_secret}"\n'
            "import subprocess\n\n"
            "def run_check(cmd):\n"
            "    return subprocess.run(cmd, shell=True)\n",
        )
        zf.writestr(
            "src/broken.py",
            "def syntax_oops(x:\n    return x\n",
        )
        zf.writestr(
            "src/helpers.py",
            "def accumulate(val, bucket=[]):\n"
            "    try:\n"
            "        bucket.append(val)\n"
            "    except:\n"
            "        pass\n"
            "    return bucket\n",
        )
    return buf.getvalue()


def test_python_zip_upload_end_to_end_review_findings_and_export(client: TestClient) -> None:
    alice = _register(client, "stage2@sentinel.dev", "Stage2 Org")
    bob = _register(client, "other@sentinel.dev", "Other Org")

    alice_headers = {
        "Authorization": f"Bearer {alice['access_token']}",
        "X-Organization-ID": alice["organizations"][0]["id"],
    }
    bob_headers = {
        "Authorization": f"Bearer {bob['access_token']}",
        "X-Organization-ID": bob["organizations"][0]["id"],
    }

    fake_secret = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"
    zip_bytes = _build_sample_python_zip(fake_secret)

    submit_resp = client.post(
        "/api/v1/reviews",
        headers=alice_headers,
        data={"project_name": "sample-python-app"},
        files=[("files", ("sample.zip", zip_bytes, "application/zip"))],
    )
    assert submit_resp.status_code == 202, submit_resp.text
    submitted = submit_resp.json()["data"]
    review_id = submitted["review_id"]
    assert submitted["repository_name"] == "sample-python-app"

    # TestClient executes BackgroundTasks synchronously before returning
    detail_resp = client.get(f"/api/v1/reviews/{review_id}", headers=alice_headers)
    assert detail_resp.status_code == 200, detail_resp.text
    review = detail_resp.json()["data"]

    assert review["status"] == "completed"
    assert review["quality_score"] is not None
    assert 0 <= review["quality_score"] < 100
    assert len(review["changed_files"]) == 3

    findings = review["findings"]
    assert len(findings) >= 4
    categories = {f["category"] for f in findings}
    assert {"syntax_error", "security", "secret_exposure", "bug_risk", "error_handling"}.issubset(
        categories
    )

    # Secret value must be redacted everywhere
    serialized_review = detail_resp.text
    assert fake_secret not in serialized_review

    # Filter by severity
    critical_resp = client.get(
        f"/api/v1/reviews/{review_id}?severity=critical",
        headers=alice_headers,
    )
    assert critical_resp.status_code == 200
    assert all(f["severity"] == "critical" for f in critical_resp.json()["data"]["findings"])

    # Finding forensic detail endpoint
    first_finding_id = findings[0]["id"]
    finding_resp = client.get(f"/api/v1/findings/{first_finding_id}", headers=alice_headers)
    assert finding_resp.status_code == 200
    finding_detail = finding_resp.json()["data"]
    assert len(finding_detail["evidence"]) >= 1
    assert finding_detail["verification_status"] == "evidence_supported"

    # Findings list endpoint (Security Center filter)
    sec_findings_resp = client.get(
        "/api/v1/findings?category=security",
        headers=alice_headers,
    )
    assert sec_findings_resp.status_code == 200
    assert len(sec_findings_resp.json()["data"]) >= 1

    # Export Markdown & JSON
    md_resp = client.get(
        f"/api/v1/reviews/{review_id}/export?format=markdown",
        headers=alice_headers,
    )
    assert md_resp.status_code == 200
    assert "# Sentinel AI Code Review Report" in md_resp.text
    assert fake_secret not in md_resp.text

    json_export_resp = client.get(
        f"/api/v1/reviews/{review_id}/export?format=json",
        headers=alice_headers,
    )
    assert json_export_resp.status_code == 200
    assert json_export_resp.json()["data"]["id"] == review_id

    # Overview analytics updated from DB
    overview_resp = client.get("/api/v1/analytics/overview", headers=alice_headers)
    assert overview_resp.status_code == 200
    overview = overview_resp.json()["data"]
    assert overview["completed_reviews"] == 1
    assert overview["total_findings"] == len(findings)
    assert overview["open_high_risk_issues"] >= 2

    # Cross-org isolation: Bob cannot see Alice's review or finding
    assert client.get(f"/api/v1/reviews/{review_id}", headers=bob_headers).status_code == 404
    assert client.get(f"/api/v1/findings/{first_finding_id}", headers=bob_headers).status_code == 404
