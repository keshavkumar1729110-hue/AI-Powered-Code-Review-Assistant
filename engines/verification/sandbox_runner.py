"""Fail-closed isolated container sandbox runner for patch reproduction and verification."""

import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.core.logging import get_logger
from backend.db.models import TestRunType
from engines.testing.patch_applier import PatchApplyError, apply_patch_in_directory

logger = get_logger(__name__)

_PASSED_RE = re.compile(r"(\d+)\s+passed")
_FAILED_RE = re.compile(r"(\d+)\s+(?:failed|error|errors)")

DEFAULT_SANDBOX_IMAGE = "sentinel-sandbox:latest"
_SAFE_DOCKER_ENV_KEYS = (
    "PATH",
    "DOCKER_HOST",
    "DOCKER_TLS_VERIFY",
    "DOCKER_CERT_PATH",
    "SYSTEMROOT",
    "WINDIR",
    "HOME",
)


@dataclass
class SandboxRunResult:
    run_type: TestRunType
    runner_image: str
    exit_code: int
    passed_count: int
    failed_count: int
    duration_ms: int
    stdout_excerpt: str
    stderr_excerpt: str
    container_isolated: bool


def _parse_pytest_counts(stdout: str, exit_code: int) -> tuple[int, int]:
    passed = 0
    failed = 0
    for m in _PASSED_RE.finditer(stdout):
        passed = int(m.group(1))
    for m in _FAILED_RE.finditer(stdout):
        failed += int(m.group(1))
    if exit_code != 0 and failed == 0:
        failed = 1
    return passed, failed


def _sandbox_image() -> str:
    return os.environ.get("SANDBOX_IMAGE", DEFAULT_SANDBOX_IMAGE).strip() or DEFAULT_SANDBOX_IMAGE


def _sandbox_runtime() -> str | None:
    runtime = os.environ.get("SANDBOX_DOCKER_RUNTIME", "").strip()
    return runtime or None


def _docker_cli_env() -> dict[str, str]:
    """Return minimal environment for the Docker CLI without app/DB/JWT secrets."""
    return {k: os.environ[k] for k in _SAFE_DOCKER_ENV_KEYS if k in os.environ}


def check_sandbox_health() -> dict[str, Any]:
    """Perform a harmless read-only check of the isolated container sandbox runtime.

    Never executes untrusted code. Reports whether Docker/gVisor and the sandbox image
    are available so callers and health checks can verify isolation readiness.
    """
    image = _sandbox_image()
    runtime = _sandbox_runtime() or "default"
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return {
            "available": False,
            "container_isolated": False,
            "runtime": runtime,
            "image": image,
            "isolation_mode": "fail-closed",
            "reason": "docker CLI not found in worker PATH",
        }

    cli_env = _docker_cli_env()
    try:
        daemon_probe = subprocess.run(
            [docker_bin, "info", "--format", "{{.ServerVersion}}"],
            env=cli_env,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if daemon_probe.returncode != 0:
            return {
                "available": False,
                "container_isolated": False,
                "runtime": runtime,
                "image": image,
                "isolation_mode": "fail-closed",
                "reason": (daemon_probe.stderr or "Docker daemon unreachable").strip()[:200],
            }

        image_probe = subprocess.run(
            [docker_bin, "image", "inspect", image],
            env=cli_env,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if image_probe.returncode != 0:
            return {
                "available": False,
                "container_isolated": False,
                "runtime": runtime,
                "image": image,
                "isolation_mode": "fail-closed",
                "reason": f"Sandbox image '{image}' is not available locally",
            }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "available": False,
            "container_isolated": False,
            "runtime": runtime,
            "image": image,
            "isolation_mode": "fail-closed",
            "reason": str(exc)[:200],
        }

    return {
        "available": True,
        "container_isolated": True,
        "runtime": runtime,
        "image": image,
        "isolation_mode": "container",
        "daemon_version": daemon_probe.stdout.strip(),
        "reason": None,
    }


def _docker_sandbox_available() -> bool:
    return bool(check_sandbox_health()["available"])


def _fail_closed_result(run_type: TestRunType, reason: str, duration_ms: int = 1) -> SandboxRunResult:
    logger.warning(
        "Sandbox isolation unavailable; failing closed without executing untrusted code",
        extra={"extra_data": {"run_type": run_type.value, "reason": reason}},
    )
    return SandboxRunResult(
        run_type=run_type,
        runner_image="sandbox-unavailable (fail-closed)",
        exit_code=1,
        passed_count=0,
        failed_count=1,
        duration_ms=max(1, duration_ms),
        stdout_excerpt="",
        stderr_excerpt=(
            "Sandbox isolation unavailable: verified container runtime "
            f"({reason}). Failing closed without executing untrusted code."
        ),
        container_isolated=False,
    )


def _sandbox_mount_args(work_dir: Path, volume_subpath: str | None = None) -> list[str]:
    scratch_volume = os.environ.get("SANDBOX_SCRATCH_VOLUME", "").strip()
    if scratch_volume and volume_subpath:
        return [
            "--mount",
            f"type=volume,source={scratch_volume},target=/sandbox,volume-subpath={volume_subpath},readonly",
        ]
    return ["-v", f"{work_dir.resolve()}:/sandbox:ro"]


@contextmanager
def _ephemeral_sandbox_dir(prefix: str) -> Iterator[tuple[Path, str | None]]:
    scratch_dir = os.environ.get("SANDBOX_SCRATCH_DIR", "").strip()
    scratch_volume = os.environ.get("SANDBOX_SCRATCH_VOLUME", "").strip()
    if scratch_dir and scratch_volume:
        root = Path(scratch_dir)
        root.mkdir(parents=True, exist_ok=True)
        subpath = f"{prefix}{uuid.uuid4().hex}"
        work_dir = root / subpath
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            yield work_dir, subpath
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
        return

    with tempfile.TemporaryDirectory(prefix=prefix) as tmp_str:
        yield Path(tmp_str) / "project", None


def _make_world_readable(root: Path) -> None:
    """Ensure staged ephemeral files are readable by non-root runner user inside sandbox."""
    try:
        root.chmod(root.stat().st_mode | 0o555)
        for dirpath, dirnames, filenames in os.walk(root):
            dp = Path(dirpath)
            dp.chmod(dp.stat().st_mode | 0o555)
            for d in dirnames:
                sub = dp / d
                sub.chmod(sub.stat().st_mode | 0o555)
            for f in filenames:
                fp = dp / f
                fp.chmod(fp.stat().st_mode | 0o444)
    except OSError:
        pass


def _run_pytest_in_isolated_dir(
    *,
    work_dir: Path,
    run_type: TestRunType,
    timeout_seconds: int = 15,
    volume_subpath: str | None = None,
) -> SandboxRunResult:
    """Execute pytest strictly inside an isolated container; fail closed if unavailable."""
    started = time.perf_counter()
    health = check_sandbox_health()
    if not health["available"]:
        return _fail_closed_result(
            run_type=run_type,
            reason=str(health.get("reason") or "container runtime unavailable"),
        )

    docker_bin = shutil.which("docker")
    if not docker_bin:
        return _fail_closed_result(run_type=run_type, reason="docker CLI missing")

    image = str(health["image"])
    runtime = _sandbox_runtime()
    cmd = [
        docker_bin,
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "--cap-drop=ALL",
        "--security-opt",
        "no-new-privileges",
        "--cpus=1",
        "--memory=256m",
        "--pids-limit=64",
        "-e",
        "PYTHONPATH=/sandbox",
    ]
    if runtime:
        cmd.extend(["--runtime", runtime])
    cmd.extend(_sandbox_mount_args(work_dir, volume_subpath=volume_subpath))
    cmd.extend(
        [
            image,
            "pytest",
            "-q",
            "--tb=short",
            "-o",
            "cache_dir=/tmp/pytest_cache",
        ]
    )

    try:
        proc = subprocess.run(
            cmd,
            env=_docker_cli_env(),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        passed, failed = _parse_pytest_counts(proc.stdout, proc.returncode)
        return SandboxRunResult(
            run_type=run_type,
            runner_image=f"docker:{image}",
            exit_code=proc.returncode,
            passed_count=passed,
            failed_count=failed,
            duration_ms=duration_ms,
            stdout_excerpt=proc.stdout[-2000:],
            stderr_excerpt=proc.stderr[-2000:],
            container_isolated=True,
        )
    except subprocess.TimeoutExpired:
        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        return SandboxRunResult(
            run_type=run_type,
            runner_image=f"docker:{image}",
            exit_code=124,
            passed_count=0,
            failed_count=1,
            duration_ms=duration_ms,
            stdout_excerpt="",
            stderr_excerpt=f"Sandbox execution exceeded {timeout_seconds}s timeout.",
            container_isolated=True,
        )
    except OSError as exc:
        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        return _fail_closed_result(
            run_type=run_type,
            reason=f"container launch error: {exc}",
            duration_ms=duration_ms,
        )


def _prepare_ephemeral_copy(
    source_snapshot: Path,
    target_dir: Path,
    generated_test_code: str | None,
) -> None:
    shutil.copytree(source_snapshot, target_dir, dirs_exist_ok=True)
    if generated_test_code:
        tests_dir = target_dir / "_sentinel_tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        (tests_dir / "test_sentinel_verify.py").write_text(generated_test_code, encoding="utf-8")


def verify_patch_in_sandbox(
    *,
    source_snapshot: Path,
    diff_patch: str,
    generated_test_code: str | None,
    run_regression_suite: bool = True,
    timeout_seconds: int = 15,
) -> tuple[SandboxRunResult | None, SandboxRunResult]:
    """Run before-and-after verification in isolated ephemeral containers; fail closed if unavailable."""
    health = check_sandbox_health()
    if not health["available"]:
        reason = str(health.get("reason") or "container runtime unavailable")
        return None, _fail_closed_result(
            run_type=TestRunType.PATCH_VERIFICATION,
            reason=reason,
        )

    reproduction_result: SandboxRunResult | None = None

    # Step 1: Reproduce bug on unpatched ephemeral copy when generated test exists
    if generated_test_code:
        with _ephemeral_sandbox_dir("sentinel_repro_") as (repro_dir, repro_subpath):
            _prepare_ephemeral_copy(source_snapshot, repro_dir, generated_test_code)
            _make_world_readable(repro_dir)
            reproduction_result = _run_pytest_in_isolated_dir(
                work_dir=repro_dir,
                run_type=TestRunType.REPRODUCTION,
                timeout_seconds=timeout_seconds,
                volume_subpath=repro_subpath,
            )

    # Step 2: Apply approved diff to a fresh ephemeral copy and verify tests pass
    with _ephemeral_sandbox_dir("sentinel_verify_") as (verify_dir, verify_subpath):
        _prepare_ephemeral_copy(
            source_snapshot,
            verify_dir,
            generated_test_code,
        )
        try:
            apply_patch_in_directory(verify_dir, diff_patch)
        except PatchApplyError as exc:
            return reproduction_result, SandboxRunResult(
                run_type=TestRunType.PATCH_VERIFICATION,
                runner_image="patch-applier",
                exit_code=1,
                passed_count=0,
                failed_count=1,
                duration_ms=1,
                stdout_excerpt="",
                stderr_excerpt=str(exc),
                container_isolated=False,
            )

        if not run_regression_suite and generated_test_code:
            test_file = verify_dir / "_sentinel_tests" / "test_sentinel_verify.py"
            if test_file.exists():
                for existing in list(verify_dir.rglob("test_*.py")):
                    if existing.resolve() != test_file.resolve():
                        existing.unlink(missing_ok=True)

        _make_world_readable(verify_dir)
        patch_result = _run_pytest_in_isolated_dir(
            work_dir=verify_dir,
            run_type=TestRunType.PATCH_VERIFICATION,
            timeout_seconds=timeout_seconds,
            volume_subpath=verify_subpath,
        )
        return reproduction_result, patch_result
