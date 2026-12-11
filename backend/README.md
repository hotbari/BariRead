# BariRead 백엔드

FastAPI + SQLAlchemy + Alembic, 데이터베이스는 PostgreSQL(Supabase)이다. 제품 명세는 저장소 루트 `PRD.md`.

## 실행

[uv](https://docs.astral.sh/uv/)가 필요하다. 명령은 모두 `backend/`에서 실행한다.

```sh
uv sync                       # 의존성 설치(.venv)
cp .env.example .env          # 값 채우기: DATABASE_URL, SUPABASE_JWT_SECRET, CORS_ORIGINS
uv run python scripts/bootstrap_local_postgres.py   # Supabase가 아닌 Postgres일 때만(아래 참고)
uv run alembic upgrade head   # 스키마 적용
uv run uvicorn app.main:app --reload
```

`scripts/bootstrap_local_postgres.py`는 일반 Postgres(로컬 개발용 빈 DB 등)에 Supabase가 제공하는
객체 중 마이그레이션이 기대하는 것(`anon`·`authenticated` 역할, `auth` 스키마와 `auth.uid()`,
`public` 테이블 기본 권한)을 `DATABASE_URL`에 만든다. 내용은 `scripts/bootstrap_local_postgres.sql`이며
이미 있는 객체는 건드리지 않는다. Supabase 프로젝트에서는 실행하지 않는다. 이 단계 없이 일반
Postgres에서 `upgrade head`를 실행하면 마이그레이션 `0002`가 이 스크립트를 안내하는 에러로 멈춘다.

| 환경변수 | 필수 | 설명 |
|---|---|---|
| `DATABASE_URL` | 아니오 | Postgres 접속 URL. 기본값 `postgresql+psycopg://postgres:postgres@localhost:5432/bariread`. `postgres://`, `postgresql://`로 시작해도 된다. |
| `SUPABASE_JWT_SECRET` | 예 | Supabase JWT Secret(HS256), 32자 이상. 서버에만 둔다. 앱·alembic·부트스트랩 스크립트 모두 설정을 읽으므로 비어 있으면 시작되지 않는다. |
| `CORS_ORIGINS` | 아니오 | 허용 origin, 쉼표 구분. 기본값 `http://localhost:3000`. |

## API

API 경로는 `/api/v1` 아래에 둔다.

| Method | 경로 | 인증 | 응답 |
|---|---|---|---|
| GET | `/health` | 없음 | `200 {"status": "ok"}` |
| GET | `/api/v1/me` | Bearer | `200 {"id": "<JWT sub>", "email": "<JWT email 또는 null>"}` |

인증은 Supabase Auth가 맡는다. 클라이언트는 Supabase 로그인으로 받은 access token을
`Authorization: Bearer <token>`으로 보낸다. 서버는 `SUPABASE_JWT_SECRET`으로 HS256 서명,
audience `authenticated`, 만료(`exp`)와 `sub`(UUID) 존재를 검증하고, 헤더가 없거나 토큰이 잘못되었거나
만료되었으면 `401`(`WWW-Authenticate: Bearer`)을 돌려준다. 이 구현은 공유 비밀키(HS256) 검증만
하므로, Supabase 프로젝트가 비대칭 서명 키(JWKS)로 토큰을 발급하도록 바꾸면 검증 방식도 바꿔야 한다.

## 데이터 접근 원칙

- 모든 사용자 소유 테이블에 Row Level Security(RLS)가 켜져 있고, 정책은 `auth.uid()`와 행의
  소유자(`user_id`, 또는 부모 `documents`·`vocabulary`의 `user_id`)를 비교한다. 쓰기는 참조하는
  문서·어휘가 본인 것인지, `segment_id`가 있으면 그 세그먼트가 같은 문서에 속하는지도 확인한다.
  이 정책은 Supabase 클라이언트처럼 `authenticated` 역할로 접속할 때 적용되며, `anon` 역할은
  아무 행에도 접근하지 못한다.
- `users`는 `auth.users`를 따라가는 사본이므로 클라이언트는 본인 행을 읽기만 한다.
- Alembic의 `alembic_version` 테이블도 RLS를 켜고 `anon`·`authenticated` 권한을 회수한다
  (Supabase Data API로 노출되지 않게).
- FastAPI는 서비스 롤 또는 테이블 소유자 계정으로 DB에 접속하므로 **RLS를 우회한다.**
  그러므로 API 계층의 모든 조회·수정·삭제는 RLS에 기대지 않고 **항상 인증된 사용자의 `user_id`로
  직접 거른다.**

## 스키마와 마이그레이션

- 모델: `app/models.py`(PRD 5.2의 11개 테이블). 스키마의 원본은 `alembic/versions/`이며
  `tests/test_migrations.py`가 모델과 마이그레이션의 차이를 검사한다.
  - `0001`: 테이블, 외래키, 인덱스, 상태 값 CHECK 제약
  - `0002`: 테이블별 RLS와 정책
- 스키마를 바꿀 때: 모델을 고치고 `uv run alembic revision --autogenerate -m "..."`로 초안을 만든
  뒤 검토해서 커밋한다.
- `users`에는 `password_hash`가 없다(Supabase Auth가 관리). `users.id`는 Supabase
  `auth.users.id`와 같은 값이며, `auth.users`가 있는 DB(Supabase)에서만 마이그레이션이
  `auth.users(id)`로의 FK(`ON DELETE CASCADE`)를 건다.
- `0002`는 Supabase가 제공하는 `auth.uid()` 함수와 `anon`·`authenticated` 역할이 있어야 적용된다.
  마이그레이션은 이것들을 만들지 않으며, 일반 Postgres에서는 먼저
  `scripts/bootstrap_local_postgres.py`를 실행한다.
- 가입한 Supabase 사용자를 `public.users`에 넣는 동기화는 아직 없다(이후 작업).

## 테스트와 린트

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

DB 테스트는 실제 Postgres(13 이상)에서 돈다. 별도 설정이 없으면 `initdb`/`pg_ctl`로 임시 디렉터리에
클러스터를 띄우고 끝나면 지운다. 바이너리는 `PG_BIN`(바이너리 디렉터리), `PATH`의 `initdb`,
`pg_config --bindir` 순으로 찾는다. 이미 떠 있는 서버를 쓰려면 `TEST_DATABASE_URL`을 지정한다
(테스트가 임시 database를 만들고 지우므로 `CREATEDB` 권한이 필요하다). 테스트는 `downgrade base`로
스키마를 지우므로 개발용 `DATABASE_URL`은 일부러 읽지 않는다.

각 DB 테스트는 새 database를 만들고 README 절차와 같은 `scripts/bootstrap_local_postgres.sql`로
Supabase 대체물을 깐 뒤 마이그레이션을 적용한다. 마이그레이션 테스트 하나는 완전히 빈 database에서
위 실행 절차(부트스트랩 스크립트 → `alembic upgrade head` → `downgrade base`)를 명령 그대로 돌린다. RLS 테스트는
Supabase가 요청마다 하듯 `SET LOCAL ROLE authenticated`와 `request.jwt.claims`를 설정하고 쿼리한다.
