-- 일반 Postgres(로컬 개발, 테스트)에 Supabase가 제공하는 객체 중 마이그레이션이 기대하는 것만 만든다.
-- Supabase 프로젝트에는 실행할 필요가 없고, 실행해도 이미 있는 객체는 건드리지 않는다.
--
-- - anon, authenticated 역할
-- - auth 스키마와 auth.uid(): Supabase 구현처럼 request.jwt.claim.sub 또는
--   request.jwt.claims의 sub를 uuid로 돌려준다.
-- - public 스키마 새 테이블의 기본 권한: Supabase처럼 anon, authenticated에 모든 권한을 준다.
--   행 접근은 RLS가 가른다. 실행한 역할이 이후 만드는 테이블에 적용된다.

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
        CREATE ROLE anon NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
        CREATE ROLE authenticated NOLOGIN;
    END IF;
END
$$;

CREATE SCHEMA IF NOT EXISTS auth;
GRANT USAGE ON SCHEMA auth TO anon, authenticated;

DO $$
BEGIN
    IF to_regprocedure('auth.uid()') IS NULL THEN
        CREATE FUNCTION auth.uid() RETURNS uuid
        LANGUAGE sql STABLE
        AS $fn$
            SELECT coalesce(
                nullif(current_setting('request.jwt.claim.sub', true), ''),
                nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub'
            )::uuid
        $fn$;
    END IF;
END
$$;

ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO anon, authenticated;
