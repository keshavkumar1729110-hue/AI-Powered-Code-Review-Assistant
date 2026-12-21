# Sentinel AI — Sandbox Isolation Architecture & Limitations

## 1. Fail-Closed Enforcement (`BUG-02` Remediation)

`engines/verification/sandbox_runner.py` requires an isolated container runtime (`sentinel-sandbox:latest` via Docker / gVisor `runsc`) before executing any untrusted project tests:
- **No Unisolated Fallback:** The legacy `local-isolated-subprocess` fallback has been completely removed. If the container runtime or `sentinel-sandbox:latest` image is unavailable, `verify_patch_in_sandbox()` fails closed immediately without invoking `pytest`.
- **Container Constraints:**
  - `--network=none` (zero outbound or inbound network interfaces)
  - `--read-only` root filesystem with `--tmpfs /tmp:rw,noexec,nosuid,size=64m`
  - `--cap-drop=ALL` and `--security-opt no-new-privileges`
  - `--cpus=1`, `--memory=256m`, `--pids-limit=64`, and 15-second hard wall-clock timeout
  - Ephemeral project mount (`:ro` at `/sandbox`) with zero application environment secrets (`DATABASE_URL`, `JWT_SECRET_KEY`, `REDIS_URL`, `LLM_API_KEY`, `GITHUB_*` are stripped from the Docker CLI environment).
- **Verification Gate:** `backend/fixes/tasks.py` requires `patch_res.container_isolated == True` in addition to `exit_code == 0` before marking any fix `FIX_VERIFIED`.

---

## 2. Harmless Health Checks

- `engines.verification.sandbox_runner.check_sandbox_health()` and `GET /api/v1/health/sandbox` perform read-only checks (`docker info --format '{{.ServerVersion}}'` and `docker image inspect sentinel-sandbox:latest`) without running any untrusted code.

---

## 3. Documented Isolation Limitations & Production Requirements

1. **Docker Daemon / Socket Access in Workers:**
   - Standard worker containers (`docker-compose.staging.yml` / `docker-compose.prod.yml`) do **not** mount `/var/run/docker.sock` directly by default, because unrestricted Docker socket access equals root on the host.
   - Consequently, unless a dedicated sandbox host, a restricted Docker socket proxy (allowing only `containers/create`, `start`, `wait`, `logs`, `remove` for `sentinel-sandbox:latest`), or a remote sandbox runner service is wired, `check_sandbox_health()` returns `available: false` and fix verification **fails closed** cleanly.
2. **Host Kernel Sharing (`runc` vs. `gVisor` / Firecracker):**
   - Standard Linux containers (`runc`) share the host OS kernel. For multi-tenant public production executing arbitrary third-party PR code, configure `SANDBOX_DOCKER_RUNTIME=runsc` (gVisor) or Firecracker microVMs on dedicated sandbox nodes.
3. **Host-Path Bind Mounts:**
   - Ephemeral directories must reside on a path accessible to the Docker daemon (for Docker-in-Docker or remote Docker host setups, use a shared scratch volume between worker and sandbox daemon).
