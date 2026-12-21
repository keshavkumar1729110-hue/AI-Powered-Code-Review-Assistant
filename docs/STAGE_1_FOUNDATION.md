# Stage 1: Foundation Architecture Decisions

## Key Architectural Choices
1. **Cross-Dialect SQLAlchemy 2.0 + Native PostgreSQL RLS (`backend/db/`)**:
   - Production runs on PostgreSQL 16 + `pgvector` with Row-Level Security (`app.current_org_id`) enabled across all 14 tenant-owned tables (`0001_initial_schema.py`).
   - Dialect-aware `GUID`, `JSONType`, and `EmbeddingVector` types allow unit/integration tests and local SQLite development to run the exact same Alembic migration and ORM queries without requiring a live Postgres daemon in restricted environments.
2. **Stdlib `scrypt` Password Hashing + JWT Access/Refresh Isolation (`backend/authentication/security.py`)**:
   - Uses Python `hashlib.scrypt` with per-password 16-byte random salts and `hmac.compare_digest` verification, avoiding C-extension compatibility issues on Python 3.14 while maintaining memory-hard hashing.
   - Enforces explicit `type` claims (`access` vs `refresh`) so refresh tokens cannot access protected APIs and access tokens cannot mint refreshes.
3. **5-Tier Organization RBAC & Immutable Audit Trail (`backend/authentication/dependencies.py`, `backend/core/audit.py`)**:
   - Every tenant-scoped endpoint enforces `require_org_role(min_role)` (`viewer < member < reviewer < admin < owner`) and logs security-sensitive events to `audit_logs`.
4. **Uniform API Envelope (`backend/core/errors.py`)**:
   - All responses—success, validation failure, HTTP error, and unexpected 500s—return `{ data, meta, error }` with `X-Request-ID` correlation and secret-redacted JSON logs.
