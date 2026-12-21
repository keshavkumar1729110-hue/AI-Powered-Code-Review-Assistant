-- =============================================================================
-- Sentinel AI — Production PostgreSQL 16 + pgvector Role & RLS Bootstrap
-- =============================================================================
-- Execute ONCE by a PostgreSQL DBA / superuser admin BEFORE running Alembic.
-- Pass secrets strictly via psql variables from your Secrets Manager session:
--
--   psql -h "$PG_HOST" -U "$PG_ADMIN_USER" -d sentinel_ai_prod -v ON_ERROR_STOP=1 \
--     -v migrator_pw="$POSTGRES_MIGRATOR_PASSWORD" \
--     -v app_pw="$POSTGRES_APP_PASSWORD" \
--     -f infrastructure/database/prod-bootstrap.sql
--
-- Security Invariants Enforced:
--   1. sentinel_app has NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION.
--   2. sentinel_app has NO CREATE privilege on schema public and owns NO objects.
--   3. sentinel_migrator owns schema objects & runs Alembic DDL only.
--   4. FORCE ROW LEVEL SECURITY on all 14 tenant tables cannot be bypassed.
-- =============================================================================

-- 1. Required Extensions (must be installed by DBA admin)
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "vector";

-- 2. Dedicated Schema-Owner / Migration Role (used ONLY by one-shot migrate job)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sentinel_migrator') THEN
        CREATE ROLE sentinel_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;
    END IF;
END
$$;
ALTER ROLE sentinel_migrator WITH NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION PASSWORD :'migrator_pw';

-- 3. Dedicated Application Runtime Role (MANDATORY least-privilege runtime role)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sentinel_app') THEN
        CREATE ROLE sentinel_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;
    END IF;
END
$$;
ALTER ROLE sentinel_app WITH NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION PASSWORD :'app_pw';

-- 4. Lock down PUBLIC defaults on database and schema
DO $$
BEGIN
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO sentinel_migrator, sentinel_app', current_database());
END
$$;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO sentinel_migrator;
GRANT USAGE ON SCHEMA public TO sentinel_app;

-- Ensure sentinel_app has DML only (never DDL/TRUNCATE/TRIGGER/REFERENCES)
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO sentinel_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO sentinel_app;

ALTER DEFAULT PRIVILEGES FOR ROLE sentinel_migrator IN SCHEMA public
    REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE sentinel_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sentinel_app;
ALTER DEFAULT PRIVILEGES FOR ROLE sentinel_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO sentinel_app;
ALTER DEFAULT PRIVILEGES FOR ROLE sentinel_migrator IN SCHEMA public
    REVOKE ALL ON FUNCTIONS FROM PUBLIC;

-- 5. Fail-Closed RLS Helper Functions (owned by sentinel_migrator, SECURITY INVOKER, pinned search_path)
CREATE OR REPLACE FUNCTION public.current_org_id() RETURNS uuid
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = pg_catalog, public
AS $$
DECLARE
    org_setting text;
BEGIN
    org_setting := current_setting('app.current_org_id', true);
    IF org_setting IS NULL OR btrim(org_setting) = '' THEN
        RETURN NULL;
    END IF;
    RETURN org_setting::uuid;
EXCEPTION WHEN invalid_text_representation THEN
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION public.current_user_id() RETURNS uuid
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = pg_catalog, public
AS $$
DECLARE
    user_setting text;
BEGIN
    user_setting := current_setting('app.current_user_id', true);
    IF user_setting IS NULL OR btrim(user_setting) = '' THEN
        RETURN NULL;
    END IF;
    RETURN user_setting::uuid;
EXCEPTION WHEN invalid_text_representation THEN
    RETURN NULL;
END;
$$;

ALTER FUNCTION public.current_org_id() OWNER TO sentinel_migrator;
ALTER FUNCTION public.current_user_id() OWNER TO sentinel_migrator;

REVOKE ALL ON FUNCTION public.current_org_id() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.current_user_id() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.current_org_id() TO sentinel_app, sentinel_migrator;
GRANT EXECUTE ON FUNCTION public.current_user_id() TO sentinel_app, sentinel_migrator;

-- 6. Assert Least-Privilege Invariants & Function Ownership (fail bootstrap on violation)
DO $$
DECLARE
    bad_role record;
    fn_row record;
    fn_name text;
BEGIN
    SELECT rolname, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole
    INTO bad_role
    FROM pg_roles
    WHERE rolname = 'sentinel_app'
      AND (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole);

    IF FOUND THEN
        RAISE EXCEPTION 'Security invariant violated: sentinel_app has elevated privileges (%)', bad_role;
    END IF;

    FOREACH fn_name IN ARRAY ARRAY['current_org_id', 'current_user_id'] LOOP
        SELECT p.proname, r.rolname AS owner_name, p.prosecdef, p.proconfig
        INTO fn_row
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        JOIN pg_roles r ON r.oid = p.proowner
        WHERE n.nspname = 'public' AND p.proname = fn_name;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Missing RLS helper function public.%()', fn_name;
        END IF;
        IF fn_row.owner_name <> 'sentinel_migrator' THEN
            RAISE EXCEPTION 'Function public.%() owner is %, expected sentinel_migrator', fn_name, fn_row.owner_name;
        END IF;
        IF fn_row.prosecdef THEN
            RAISE EXCEPTION 'Function public.%() must be SECURITY INVOKER, not SECURITY DEFINER', fn_name;
        END IF;
        IF fn_row.proconfig IS NULL OR NOT ('search_path=pg_catalog, public' = ANY(fn_row.proconfig)) THEN
            RAISE EXCEPTION 'Function public.%() missing pinned search_path=pg_catalog, public', fn_name;
        END IF;
        IF has_function_privilege('public', format('public.%I()', fn_name), 'EXECUTE') THEN
            RAISE EXCEPTION 'Function public.%() must not grant EXECUTE to PUBLIC', fn_name;
        END IF;
    END LOOP;
END
$$;

SELECT rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, rolbypassrls
FROM pg_roles
WHERE rolname IN ('sentinel_app', 'sentinel_migrator')
ORDER BY rolname;

SELECT p.proname, pg_get_userbyid(p.proowner) AS owner, p.prosecdef AS security_definer, p.proconfig
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname = 'public' AND p.proname IN ('current_org_id', 'current_user_id')
ORDER BY p.proname;
