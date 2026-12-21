"""Integration tests for Stage 5 Assistant Chat, Source File Viewer, and Execution Visualizer APIs."""

import io
import zipfile

from fastapi.testclient import TestClient


def _register(client: TestClient, email: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Stage5 Tester",
            "password": "StrongPassword123!",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    return resp.json()["data"]


def test_stage5_assistant_chat_file_viewer_and_visualizer_endpoints(client: TestClient) -> None:
    alice = _register(client, "alice5@sentinel.dev", "Stage5 Org")
    bob = _register(client, "bob5@sentinel.dev", "Other Stage5 Org")

    alice_headers = {
        "Authorization": f"Bearer {alice['access_token']}",
        "X-Organization-ID": alice["organizations"][0]["id"],
    }
    bob_headers = {
        "Authorization": f"Bearer {bob['access_token']}",
        "X-Organization-ID": bob["organizations"][0]["id"],
    }

    fake_secret = "ghp_" + "Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("app/__init__.py", "")
        zf.writestr(
            "app/entry.py",
            f'TOKEN = "{fake_secret}"\n'
            "from app.worker import run_job\n\n"
            "def route_request(payload):\n"
            "    if payload:\n"
            "        return run_job(payload)\n"
            "    return None\n",
        )
        zf.writestr(
            "app/worker.py",
            "import subprocess\n\n"
            "def run_job(cmd):\n"
            "    cmd_str = cmd\n"
            "    return subprocess.run(cmd_str, shell=True)\n",
        )

    submit = client.post(
        "/api/v1/reviews",
        headers=alice_headers,
        data={"project_name": "viz-assistant-app"},
        files=[("files", ("app.zip", buf.getvalue(), "application/zip"))],
    )
    assert submit.status_code == 202
    review_id = submit.json()["data"]["review_id"]

    review_detail = client.get(f"/api/v1/reviews/{review_id}", headers=alice_headers).json()["data"]
    first_finding_id = review_detail["findings"][0]["id"]

    # 1. Contextual AI Assistant chat grounded in review + finding
    chat_resp = client.post(
        "/api/v1/assistant/chat",
        headers=alice_headers,
        json={
            "review_id": review_id,
            "finding_id": first_finding_id,
            "message": "Explain this issue and cite exact lines.",
            "history": [],
        },
    )
    assert chat_resp.status_code == 200, chat_resp.text
    chat_data = chat_resp.json()["data"]
    assert chat_data["review_id"] == review_id
    assert chat_data["answer"]
    assert len(chat_data["citations"]) >= 1
    assert fake_secret not in chat_data["answer"]

    # 2. Source file viewer redacts secrets & rejects traversal
    file_resp = client.get(
        f"/api/v1/reviews/{review_id}/files?path=app/entry.py",
        headers=alice_headers,
    )
    assert file_resp.status_code == 200
    assert fake_secret not in file_resp.json()["data"]["content"]
    assert "def route_request" in file_resp.json()["data"]["content"]

    bad_file_resp = client.get(
        f"/api/v1/reviews/{review_id}/files?path=../../secret.txt",
        headers=alice_headers,
    )
    assert bad_file_resp.status_code == 400

    # 3. Execution visualizer graph endpoint
    viz_resp = client.get(
        f"/api/v1/reviews/{review_id}/visualizer?file_path=app/worker.py&function_name=run_job",
        headers=alice_headers,
    )
    assert viz_resp.status_code == 200, viz_resp.text
    viz = viz_resp.json()["data"]
    assert len(viz["dependency_graph"]["nodes"]) >= 2
    assert any(
        e["source"] == "app/entry.py::route_request" and e["target"] == "app/worker.py::run_job"
        for e in viz["call_graph"]["edges"]
    )
    assert viz["cfg"]["function_name"] == "run_job"
    assert len(viz["cfg"]["failure_path_node_ids"]) >= 1
    assert viz["data_flow"]["supported"] is True

    # 4. Cross-org tenant isolation
    assert client.get(f"/api/v1/reviews/{review_id}/visualizer", headers=bob_headers).status_code == 404
    assert (
        client.post(
            "/api/v1/assistant/chat",
            headers=bob_headers,
            json={"review_id": review_id, "message": "hello"},
        ).status_code
        == 404
    )
