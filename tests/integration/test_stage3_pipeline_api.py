"""Integration tests for Stage 3 multi-agent pipeline via review API."""

import io
import zipfile

from fastapi.testclient import TestClient


def _register(client: TestClient, email: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Stage3 Tester",
            "password": "StrongPassword123!",
            "organization_name": "Stage3 Org",
        },
    )
    assert resp.status_code == 201
    return resp.json()["data"]


def test_stage3_multi_agent_review_architecture_perf_quality_and_test_gaps(
    client: TestClient,
) -> None:
    user = _register(client, "stage3@sentinel.dev")
    headers = {
        "Authorization": f"Bearer {user['access_token']}",
        "X-Organization-ID": user["organizations"][0]["id"],
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("pkg/__init__.py", "")
        zf.writestr(
            "pkg/a.py",
            "import time\nimport pkg.b\n\n"
            "async def fetch_data(items):\n"
            "    time.sleep(0.5)\n"
            "    for x in items:\n"
            "        for y in items:\n"
            "            if x and y:\n"
            "                pass\n",
        )
        zf.writestr(
            "pkg/b.py",
            "import subprocess\nimport pkg.a\n\n"
            "def run_unsafe(cmd):\n"
            "    return subprocess.run(cmd, shell=True)\n",
        )

    submit = client.post(
        "/api/v1/reviews",
        headers=headers,
        data={"project_name": "multi-agent-sample"},
        files=[("files", ("multi.zip", buf.getvalue(), "application/zip"))],
    )
    assert submit.status_code == 202, submit.text
    review_id = submit.json()["data"]["review_id"]

    detail = client.get(f"/api/v1/reviews/{review_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]

    assert data["status"] == "completed"
    assert "coordinator" in data["agents_executed"]
    assert "verification_agent" in data["agents_executed"]
    assert "architecture_analyst" in data["agents_executed"]
    assert "test_analyst" in data["agents_executed"]
    assert "report_agent" in data["agents_executed"]

    assert data["ai_report"]["executive_summary"]
    assert len(data["architecture_impact"]["circular_dependencies"]) >= 1
    assert len(data["test_gaps"]) >= 1

    categories = {f["category"] for f in data["findings"]}
    assert {"architecture", "performance", "security"}.issubset(categories)
