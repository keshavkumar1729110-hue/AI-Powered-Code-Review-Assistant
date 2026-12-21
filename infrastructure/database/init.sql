-- Sentinel AI PostgreSQL Initialization
-- Enables pgvector and UUID generation extensions, plus fail-closed RLS helper functions.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "vector";

CREATE OR REPLACE FUNCTION current_org_id() RETURNS uuid AS $$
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
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION current_user_id() RETURNS uuid AS $$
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
$$ LANGUAGE plpgsql STABLE;
