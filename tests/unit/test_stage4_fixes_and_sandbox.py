"""Unit tests for Stage 4 unified diff applier, fix generator, Semgrep runner, and fail-closed sandbox."""

import os
import subprocess
from pathlib import Path

import pytest

from backend.db.models import Finding, Severity, TestRunType, VerificationStatus
from engines.security_analysis.semgrep_runner import _semgrep_env, run_semgrep_analysis
from engines.testing.fix_generator import generate_fix_for_finding
from engines.testing.patch_applier import PatchApplyError, apply_patch_in_directory
from engines.verification.sandbox_runner import check_sandbox_health, verify_patch_in_sandbox


def test_patch_applier_rejects_traversal_and_broken_syntax(tmp_path: Path) -> None:
    target = tmp_path / "mod.py"
    target.write_text("def ok():\n    return 1\n", encoding="utf-8")

    traversal_diff = (
        "--- a/../../evil.py\n"
        "+++ b/../../evil.py\n"
        "@@ -1 +1 @@\n"
        "-x = 1\n"
        "+x = 2\n"
    )
    with pytest.raises(PatchApplyError, match="traversal"):
        apply_patch_in_directory(tmp_path, traversal_diff)

    syntax_break_diff = (
        "--- a/mod.py\n"
        "+++ b/mod.py\n"
        "@@ -1,2 +1,2 @@\n"
        "-def ok():\n"
        "+def broken(:\n"
        "     return 1\n"
    )
    with pytest.raises(PatchApplyError, match="syntax check"):
        apply_patch_in_directory(tmp_path, syntax_break_diff)

    assert target.read_text(encoding="utf-8") == "def ok():\n    return 1\n"


def test_sandbox_fails_closed_when_container_runtime_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("engines.verification.sandbox_runner.shutil.which", lambda _name: None)

    src = tmp_path / "bucket.py"
    original_code = (
        "def add_entry(val, items=[]):\n"
        "    items.append(val)\n"
        "    return items\n"
    )
    src.write_text(original_code, encoding="utf-8")

    marker = tmp_path / "executed_marker.txt"
    evil_test = tmp_path / "test_untrusted.py"
    evil_test.write_text(
        f"from pathlib import Path\n"
        f"def test_should_not_run():\n"
        f"    Path({str(marker)!r}).write_text('pwned', encoding='utf-8')\n",
        encoding="utf-8",
    )

    dummy_finding = Finding(
        code="FIND-001",
        engine_name="code_parser",
        category="bug_risk",
        title="Mutable default argument in function 'add_entry'",
        description="Mutable default list",
        impact="Shared state",
        file_path="bucket.py",
        start_line=1,
        end_line=1,
        severity=Severity.MEDIUM,
        confidence=0.95,
        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
        fingerprint_hash="abc",
    )
    candidate = generate_fix_for_finding(finding=dummy_finding, project_dir=tmp_path)
    assert candidate is not None

    health = check_sandbox_health()
    assert health["available"] is False
    assert health["container_isolated"] is False
    assert health["isolation_mode"] == "fail-closed"

    repro_res, patch_res = verify_patch_in_sandbox(
        source_snapshot=tmp_path,
        diff_patch=candidate.diff_patch,
        generated_test_code=candidate.generated_test_code,
        run_regression_suite=True,
    )

    assert repro_res is None
    assert patch_res.container_isolated is False
    assert patch_res.exit_code == 1
    assert patch_res.failed_count >= 1
    assert patch_res.runner_image == "sandbox-unavailable (fail-closed)"
    assert "Failing closed" in patch_res.stderr_excerpt
    assert not marker.exists()
    assert src.read_text(encoding="utf-8") == original_code


def test_sandbox_executes_hardened_docker_container_without_host_secrets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "super-secret-do-not-leak-into-sandbox")
    monkeypatch.setenv("DATABASE_URL", "postgresql://secret-db")
    monkeypatch.setenv("LLM_API_KEY", "secret-llm-key")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret_token")

    src = tmp_path / "bucket.py"
    original_code = (
        "def add_entry(val, items=[]):\n"
        "    items.append(val)\n"
        "    return items\n"
    )
    src.write_text(original_code, encoding="utf-8")

    dummy_finding = Finding(
        code="FIND-001",
        engine_name="code_parser",
        category="bug_risk",
        title="Mutable default argument in function 'add_entry'",
        description="Mutable default list",
        impact="Shared state",
        file_path="bucket.py",
        start_line=1,
        end_line=1,
        severity=Severity.MEDIUM,
        confidence=0.95,
        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
        fingerprint_hash="abc",
    )
    candidate = generate_fix_for_finding(finding=dummy_finding, project_dir=tmp_path)
    assert candidate is not None
    assert candidate.generated_test_code is not None

    monkeypatch.setattr("engines.verification.sandbox_runner.shutil.which", lambda name: "/usr/bin/docker" if name == "docker" else None)

    recorded_calls: list[tuple[list[str], dict[str, str]]] = []
    run_counter = {"n": 0}

    def fake_subprocess_run(cmd, env=None, **_kwargs):
        recorded_calls.append((list(cmd), dict(env or {})))
        if cmd[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="27.4.0\n", stderr="")
        if cmd[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]", stderr="")
        if cmd[1] == "run":
            run_counter["n"] += 1
            if run_counter["n"] == 1:
                return subprocess.CompletedProcess(cmd, 1, stdout="1 failed in 0.10s\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="1 passed in 0.12s\n", stderr="")
        raise AssertionError(f"Unexpected docker command: {cmd}")

    monkeypatch.setattr("engines.verification.sandbox_runner.subprocess.run", fake_subprocess_run)

    health = check_sandbox_health()
    assert health["available"] is True
    assert health["container_isolated"] is True
    assert health["isolation_mode"] == "container"

    repro_res, patch_res = verify_patch_in_sandbox(
        source_snapshot=tmp_path,
        diff_patch=candidate.diff_patch,
        generated_test_code=candidate.generated_test_code,
        run_regression_suite=True,
    )

    assert repro_res is not None
    assert repro_res.run_type == TestRunType.REPRODUCTION
    assert repro_res.exit_code == 1
    assert repro_res.container_isolated is True

    assert patch_res.run_type == TestRunType.PATCH_VERIFICATION
    assert patch_res.exit_code == 0
    assert patch_res.passed_count == 1
    assert patch_res.failed_count == 0
    assert patch_res.container_isolated is True
    assert patch_res.runner_image == "docker:sentinel-sandbox:latest"

    docker_run_calls = [c for c in recorded_calls if c[0][1] == "run"]
    assert len(docker_run_calls) == 2
    for cmd, call_env in docker_run_calls:
        assert "--network=none" in cmd
        assert "--read-only" in cmd
        assert "--cap-drop=ALL" in cmd
        assert "no-new-privileges" in cmd
        assert "--cpus=1" in cmd
        assert "--memory=256m" in cmd
        assert "--pids-limit=64" in cmd
        for secret_key in ("JWT_SECRET_KEY", "DATABASE_URL", "LLM_API_KEY", "GITHUB_TOKEN"):
            assert secret_key not in call_env

    assert src.read_text(encoding="utf-8") == original_code
    assert os.environ.get("JWT_SECRET_KEY") == "super-secret-do-not-leak-into-sandbox"


def test_semgrep_runner_uses_writable_home_and_logs_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOME", "/nonexistent")
    env = _semgrep_env()
    assert env["HOME"] != "/nonexistent"
    assert Path(env["HOME"]).exists()

    monkeypatch.setattr("engines.security_analysis.semgrep_runner.shutil.which", lambda _n: "/usr/bin/semgrep")
    monkeypatch.setattr(
        "engines.security_analysis.semgrep_runner.subprocess.run",
        lambda cmd, **_kw: subprocess.CompletedProcess(
            cmd,
            1,
            stdout="",
            stderr="FileNotFoundError: /nonexistent/.semgrep",
        ),
    )

    logged: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        "engines.security_analysis.semgrep_runner.logger.warning",
        lambda msg, **kw: logged.append((msg, kw.get("extra", {}))),
    )

    results = run_semgrep_analysis(tmp_path)

    assert results == []
    assert any(
        "Semgrep exited with non-zero status" in msg
        and extra.get("extra_data", {}).get("returncode") == 1
        and "/nonexistent/.semgrep" in extra.get("extra_data", {}).get("stderr", "")
        for msg, extra in logged
    )


def test_sandbox_uses_scratch_volume_subpath_and_pythonpath(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "bucket.py").write_text(
        "def add_entry(val, items=[]):\n    items.append(val)\n    return items\n",
        encoding="utf-8",
    )
    scratch_dir = tmp_path / "scratch"
    monkeypatch.setenv("SANDBOX_SCRATCH_VOLUME", "sentinel_prod_sandbox_scratch")
    monkeypatch.setenv("SANDBOX_SCRATCH_DIR", str(scratch_dir))
    monkeypatch.setattr(
        "engines.verification.sandbox_runner.shutil.which",
        lambda name: "/usr/bin/docker" if name == "docker" else None,
    )

    recorded_cmds: list[list[str]] = []

    def fake_run(cmd, **_kw):
        recorded_cmds.append(list(cmd))
        if cmd[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="29.10.1\n", stderr="")
        if cmd[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]", stderr="")
        if cmd[1] == "run":
            return subprocess.CompletedProcess(cmd, 0, stdout="1 passed in 0.05s\n", stderr="")
        raise AssertionError(cmd)

    monkeypatch.setattr("engines.verification.sandbox_runner.subprocess.run", fake_run)

    repro_res, patch_res = verify_patch_in_sandbox(
        source_snapshot=proj,
        diff_patch=(
            "--- a/bucket.py\n"
            "+++ b/bucket.py\n"
            "@@ -1,3 +1,5 @@\n"
            "-def add_entry(val, items=[]):\n"
            "+def add_entry(val, items=None):\n"
            "+    if items is None:\n"
            "+        items = []\n"
            "     items.append(val)\n"
            "     return items\n"
        ),
        generated_test_code="from bucket import add_entry\ndef test_ok():\n    assert add_entry(1) == [1]\n",
    )
    assert repro_res is not None
    assert patch_res.container_isolated is True
    run_cmds = [c for c in recorded_cmds if c[1] == "run"]
    assert len(run_cmds) == 2
    for cmd in run_cmds:
        assert "PYTHONPATH=/sandbox" in cmd
        mount_arg = next(arg for arg in cmd if "volume-subpath=" in arg)
        assert "source=sentinel_prod_sandbox_scratch" in mount_arg
        assert "target=/sandbox" in mount_arg
        assert mount_arg.endswith(",readonly")
    # Ephemeral staging subdirectories must be cleaned up
    assert list(scratch_dir.iterdir()) == []


def test_sandbox_proxy_policy_enforces_isolation_and_allowlist() -> None:
    import importlib.util
    import json

    proxy_path = Path(__file__).resolve().parents[2] / "infrastructure" / "sandbox-proxy" / "proxy.py"
    spec = importlib.util.spec_from_file_location("sentinel_sandbox_proxy", proxy_path)
    assert spec is not None and spec.loader is not None
    proxy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(proxy)

    assert proxy._authorize_request("GET", "/_ping", b"")[0] is True
    assert proxy._authorize_request("GET", "/v1.45/info", b"")[0] is True
    assert proxy._authorize_request("GET", "/v1.45/images/sentinel-sandbox:latest/json", b"")[0] is True
    assert proxy._authorize_request("GET", "/v1.45/containers/json", b"")[0] is False
    assert proxy._authorize_request("POST", "/v1.45/volumes/create", b"{}")[0] is False
    assert proxy._authorize_request("POST", "/v1.45/containers/deadbeef1234/exec", b"{}")[0] is False

    valid_payload = {
        "Image": "sentinel-sandbox:latest",
        "Env": ["PYTHONPATH=/sandbox"],
        "HostConfig": {
            "NetworkMode": "none",
            "ReadonlyRootfs": True,
            "Privileged": False,
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges:true"],
            "Memory": 256 * 1024 * 1024,
            "PidsLimit": 64,
            "NanoCpus": 1_000_000_000,
            "Mounts": [
                {
                    "Type": "volume",
                    "Source": "sentinel_prod_sandbox_scratch",
                    "Target": "/sandbox",
                    "ReadOnly": True,
                    "VolumeOptions": {"Subpath": "sentinel_verify_abc123"},
                }
            ],
        },
    }
    assert proxy._authorize_request("POST", "/v1.45/containers/create", json.dumps(valid_payload).encode())[0] is True

    # Mutate unsafe variants and ensure proxy rejects every single one
    bad_net = json.loads(json.dumps(valid_payload))
    bad_net["HostConfig"]["NetworkMode"] = "bridge"
    assert proxy._authorize_request("POST", "/v1.45/containers/create", json.dumps(bad_net).encode())[0] is False

    bad_secret = json.loads(json.dumps(valid_payload))
    bad_secret["Env"].append("JWT_SECRET_KEY=leak")
    assert proxy._authorize_request("POST", "/v1.45/containers/create", json.dumps(bad_secret).encode())[0] is False

    bad_img = json.loads(json.dumps(valid_payload))
    bad_img["Image"] = "alpine:latest"
    assert proxy._authorize_request("POST", "/v1.45/containers/create", json.dumps(bad_img).encode())[0] is False

    bad_bind = json.loads(json.dumps(valid_payload))
    bad_bind["HostConfig"]["Binds"] = ["/:/host:rw"]
    assert proxy._authorize_request("POST", "/v1.45/containers/create", json.dumps(bad_bind).encode())[0] is False


def test_semgrep_runner_prefers_precached_offline_rules(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cached_rules = tmp_path / "p-python.yml"
    cached_rules.write_text("rules: []\n", encoding="utf-8")
    monkeypatch.setenv("SEMGREP_RULES_PATH", str(cached_rules))
    monkeypatch.setattr("engines.security_analysis.semgrep_runner.shutil.which", lambda _n: "/usr/bin/semgrep")

    seen_cmds: list[list[str]] = []

    def fake_run(cmd, **_kw):
        seen_cmds.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout='{"results": []}', stderr="")

    monkeypatch.setattr("engines.security_analysis.semgrep_runner.subprocess.run", fake_run)
    assert run_semgrep_analysis(tmp_path) == []
    assert seen_cmds and str(cached_rules) in seen_cmds[0]
    assert "--metrics=off" in seen_cmds[0]


def test_deterministic_fixes_for_wrong_code_patterns_with_spaces_in_filename(tmp_path: Path) -> None:
    import sys

    src = tmp_path / "Wrong Code.py"
    original = (
        "import sqlite3\n"
        "import hashlib\n\n"
        "def create_user(username, password):\n"
        "    conn = sqlite3.connect('users.db')\n"
        "    cursor = conn.cursor()\n"
        "    query = f\"INSERT INTO users VALUES ('{username}', '{password}')\"\n"
        "    cursor.execute(query)\n"
        "    password_hash = hashlib.md5(password.encode()).hexdigest()\n"
        "    return password_hash\n\n"
        "def get_user(user_id):\n"
        "    conn = sqlite3.connect('users.db')\n"
        "    cursor = conn.cursor()\n"
        "    query = f\"SELECT * FROM users WHERE id = {user_id}\"\n"
        "    cursor.execute(query)\n"
        "    return cursor.fetchone()\n\n"
        "def read_file(filename):\n"
        "    file = open(filename, \"r\")\n"
        "    data = file.read()\n"
        "    return data\n\n"
        "def is_admin(user):\n"
        "    if user[\"role\"] != \"admin\":\n"
        "        return True\n"
        "    return False\n"
    )
    src.write_text(original, encoding="utf-8")

    cases = [
        ("FIND-001", "security", "[S608] Possible SQL injection vector through string-based query construction", 7, "VALUES (?, ?)", "(username, password)"),
        ("FIND-002", "security", "[B324] Use of weak MD5 hash for security", 9, "pbkdf2_hmac", "import os"),
        ("FIND-003", "security", "[S608] Possible SQL injection vector through string-based query construction", 15, "WHERE id = ?", "(user_id,)"),
        ("FIND-008", "security", "[SIM115] Use a context manager for opening files", 20, "with open(", "as file:"),
        ("FIND-010", "style_or_lint", "[UP015] Unnecessary mode argument", 20, "open(filename)", "open(filename)"),
        ("FIND-009", "security", "[SIM103] Return the condition directly", 25, "return user['role'] != 'admin'", "return "),
    ]

    for code, category, title, line, expect_a, expect_b in cases:
        finding = Finding(
            code=code,
            engine_name="security_analyst",
            category=category,
            title=title,
            description=title,
            impact="Test impact",
            file_path="Wrong Code.py",
            start_line=line,
            end_line=line,
            severity=Severity.HIGH,
            confidence=0.9,
            verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
            fingerprint_hash=code,
        )
        cand = generate_fix_for_finding(finding=finding, project_dir=tmp_path)
        assert cand is not None, f"Expected deterministic fix for {code} ({title})"
        assert cand.generated_test_code is not None
        assert expect_a in cand.diff_patch, f"Expected {expect_a!r} in diff for {code}: {cand.diff_patch}"
        assert expect_b in cand.diff_patch, f"Expected {expect_b!r} in diff for {code}: {cand.diff_patch}"

        # Unpatched snapshot must FAIL the generated verification test
        repro_dir = tmp_path / f"repro_{code}"
        repro_dir.mkdir()
        (repro_dir / "Wrong Code.py").write_text(original, encoding="utf-8")
        repro_test = repro_dir / "test_verify.py"
        repro_test.write_text(cand.generated_test_code, encoding="utf-8")
        repro_proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", str(repro_test)],
            cwd=repro_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        assert repro_proc.returncode != 0, f"Expected unpatched test to fail for {code}: {repro_proc.stdout}"

        # Patched copy must PASS the generated verification test
        verify_dir = tmp_path / f"verify_{code}"
        verify_dir.mkdir()
        (verify_dir / "Wrong Code.py").write_text(original, encoding="utf-8")
        apply_patch_in_directory(verify_dir, cand.diff_patch)
        verify_test = verify_dir / "test_verify.py"
        verify_test.write_text(cand.generated_test_code, encoding="utf-8")
        verify_proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", str(verify_test)],
            cwd=verify_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        assert verify_proc.returncode == 0, f"Expected patched test to pass for {code}: {verify_proc.stdout}\n{verify_proc.stderr}"


def test_sql_injection_direct_execute_and_non_password_hash(tmp_path: Path) -> None:
    src = tmp_path / "svc.py"
    src.write_text(
        "import hashlib\n"
        "def find(cur, uid):\n"
        "    cur.execute(f'SELECT * FROM t WHERE id = {uid}')\n"
        "def digest(data):\n"
        "    return hashlib.sha1(data).hexdigest()\n",
        encoding="utf-8",
    )
    f_sql = Finding(
        code="FIND-A",
        engine_name="ruff",
        category="security",
        title="[S608] Possible SQL injection",
        description="SQLi",
        impact="SQLi",
        file_path="svc.py",
        start_line=3,
        end_line=3,
        severity=Severity.HIGH,
        confidence=0.9,
        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
        fingerprint_hash="a",
    )
    cand_sql = generate_fix_for_finding(finding=f_sql, project_dir=tmp_path)
    assert cand_sql is not None
    assert "SELECT * FROM t WHERE id = ?" in cand_sql.diff_patch
    assert "(uid,)" in cand_sql.diff_patch

    f_hash = Finding(
        code="FIND-B",
        engine_name="bandit",
        category="security",
        title="[B324] Use of weak SHA1 hash for security",
        description="SHA1",
        impact="Weak hash",
        file_path="svc.py",
        start_line=5,
        end_line=5,
        severity=Severity.MEDIUM,
        confidence=0.9,
        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
        fingerprint_hash="b",
    )
    cand_hash = generate_fix_for_finding(finding=f_hash, project_dir=tmp_path)
    assert cand_hash is not None
    assert "hashlib.sha256(" in cand_hash.diff_patch


def test_mutable_default_test_handles_spaces_in_filename(tmp_path: Path) -> None:
    src = tmp_path / "My Module.py"
    src.write_text("def collect(item, bucket=[]):\n    bucket.append(item)\n    return bucket\n", encoding="utf-8")
    f = Finding(
        code="FIND-M",
        engine_name="code_parser",
        category="bug_risk",
        title="Mutable default argument in function 'collect'",
        description="Mutable default",
        impact="Shared state",
        file_path="My Module.py",
        start_line=1,
        end_line=1,
        severity=Severity.MEDIUM,
        confidence=0.95,
        verification_status=VerificationStatus.EVIDENCE_SUPPORTED,
        fingerprint_hash="m",
    )
    cand = generate_fix_for_finding(finding=f, project_dir=tmp_path)
    assert cand is not None and cand.generated_test_code is not None
    assert "importlib.util.spec_from_file_location" in cand.generated_test_code
    assert "from My Module import" not in cand.generated_test_code
