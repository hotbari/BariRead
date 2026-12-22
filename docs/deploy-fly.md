# 배포 — Fly.io(백엔드) + Vercel(웹) + Supabase(DB·인증)

`DEPLOY.md`의 체크리스트를 실제 배포 절차로 옮긴 문서다. 이 문서의 검증 결과는 2026-12-22에 로컬 Docker로 직접 확인한 것이며, Fly.io·Vercel·Supabase에 실제로 올려 본 것은 아니다. 계정 생성과 배포 실행은 운영자가 직접 해야 한다.

## 왜 이 구성인가

`DEPLOY.md` §1에 적힌 대로 아래 상태가 **프로세스 메모리 안에** 있다.

- 동시 AI 호출 상한(`AI_MAX_CONCURRENT_CALLS` 등)
- 문서 처리 — 등록 응답을 돌려준 **뒤** 같은 프로세스의 `BackgroundTasks`에서 돈다
- 전체 번역 작업
- `STORAGE_BACKEND=local` 의 원본 파일

그래서 **백엔드를 서버리스(Vercel Functions·AWS Lambda)에 올릴 수 없다.** 응답 반환과 함께 프로세스가 종료되면 처리 중인 문서가 끊긴다. 장시간 떠 있는 프로세스 하나와 영속 디스크가 필요하다.

| 구성요소 | 호스팅 | 이유 |
|---|---|---|
| web (Next.js) | Vercel | `@supabase/ssr` 조합의 표준 배포처 |
| backend (FastAPI) | Fly.io | 상시 프로세스 + 볼륨. 머신 1개 고정 |
| DB · 인증 · (선택)Storage | Supabase | 이미 전제돼 있다 |

Railway·Render도 같은 조건(상시 프로세스 + 디스크)을 만족한다. Fly를 택한 이유는 도쿄 리전(`nrt`)이 있고 볼륨·머신 수를 설정 파일로 고정할 수 있어서다.

## 준비된 파일

| 파일 | 내용 |
|---|---|
| `backend/Dockerfile` | Python 3.12-slim · uv 0.14.0 · 비루트(uid 10001) · uvicorn 워커 1 |
| `backend/.dockerignore` | `.venv`·캐시·`.env`·`storage`·테스트 제외 |
| `backend/fly.toml` | 머신 1개 고정, `/data` 볼륨, `/health` 검사, `release_command` |

### 로컬에서 확인한 것

```
docker build -t bariread-api:test .        → 성공 (이미지 370MB)
GET /health                                → 200 {"status":"ok"}
GET /api/v1/ai/usage (토큰 없이)            → 401
컨테이너 실행 사용자                         → uid=10001(app), 비루트
alembic upgrade head                       → 0001 ~ 0009 전부 적용 성공
```

> 마이그레이션은 `auth.uid()` 함수와 `anon`·`authenticated` 역할을 요구한다(RLS 정책). **Supabase에는 기본으로 있다.** 일반 PostgreSQL로 시험할 때만 `python scripts/bootstrap_local_postgres.py`를 먼저 돌려야 한다. 위 검증도 그렇게 했다.

## 절차

### 1. Supabase 프로젝트

1. 프로젝트를 만든다.
2. **Project Settings > Database > Connection string** 에서 접속 URL을 복사한다. 연결 풀러(포트 6543)가 아니라 직접 연결(5432)을 쓴다 — Alembic이 트랜잭션 DDL을 쓴다.
3. **Project Settings > API** 에서 아래를 확보한다.
   - `SUPABASE_URL` — `https://<ref>.supabase.co`. **반드시 https.**
   - anon public key — 웹의 `NEXT_PUBLIC_SUPABASE_ANON_KEY`
   - `SUPABASE_JWT_SECRET`(레거시 HS256) **또는** 비대칭 키를 쓰는 프로젝트면 `SUPABASE_URL`만으로 JWKS 검증이 된다
4. 프로젝트가 레거시 JWT secret인지 비대칭 키인지 기록해 둔다(`DEPLOY.md` §2). 2025-10-01 이후 생성한 프로젝트는 비대칭 키일 가능성이 높다.

`STORAGE_BACKEND=supabase`로 쓸 경우에만 Storage 버킷을 **비공개로** 미리 만들고 `SUPABASE_SERVICE_ROLE_KEY`를 확보한다. 기본값은 `local`(Fly 볼륨)이다.

### 2. Fly.io 백엔드

```bash
# 설치와 로그인 (한 번만)
brew install flyctl
fly auth login

cd backend

# 앱 생성 — fly.toml 의 app 이름과 맞춘다. 이름이 선점돼 있으면 fly.toml 을 고친다.
fly apps create bariread-api

# 볼륨 (fly.toml 의 [[mounts]] source 와 같은 이름)
fly volumes create bariread_data --region nrt --size 3

# 시크릿. release_command(alembic)도 DATABASE_URL 과 토큰 검증 설정을 읽으므로
# 첫 배포 전에 반드시 등록한다.
fly secrets set \
  DATABASE_URL='postgresql+psycopg://postgres:<PW>@db.<ref>.supabase.co:5432/postgres' \
  SUPABASE_URL='https://<ref>.supabase.co' \
  SUPABASE_JWT_SECRET='<레거시 HS256 시크릿. 비대칭 키 프로젝트면 생략>' \
  ANTHROPIC_API_KEY='<키>' \
  CORS_ORIGINS='https://<vercel-도메인>'

fly deploy
```

`fly deploy`는 `release_command`로 `alembic upgrade head`를 먼저 돌린 뒤 새 머신을 띄운다. 마이그레이션이 실패하면 배포가 중단되고 기존 머신이 그대로 남는다.

```bash
fly status          # 머신이 1개인지 확인
fly logs
curl https://bariread-api.fly.dev/health      # {"status":"ok"}
```

> **머신을 늘리지 않는다.** `fly scale count 2` 를 실행하면 동시 호출 상한이 두 배가 되고 `/data` 가 갈라진다. 늘려야 할 때 필요한 코드 변경은 `DEPLOY.md` §1 표에 있다.

### 3. Vercel 웹

1. 저장소를 import 하고 **Root Directory 를 `web`** 으로 지정한다.
2. 환경 변수 — **공개 키만 넣는다.**

   | 변수 | 값 |
   |---|---|
   | `NEXT_PUBLIC_SUPABASE_URL` | `https://<ref>.supabase.co` |
   | `NEXT_PUBLIC_SUPABASE_ANON_KEY` | anon public key |
   | `NEXT_PUBLIC_API_BASE_URL` | `https://bariread-api.fly.dev` |

   `SUPABASE_SERVICE_ROLE_KEY`·`ANTHROPIC_API_KEY`·`SUPABASE_JWT_SECRET` 은 **절대 `NEXT_PUBLIC_*` 에 넣지 않는다.** 브라우저로 그대로 나간다.
3. 배포 후 도메인을 Fly 의 `CORS_ORIGINS` 에 반영한다.

   ```bash
   fly secrets set CORS_ORIGINS='https://<vercel-도메인>' -a bariread-api
   ```

### 4. 마무리

```bash
gh repo edit hotbari/BariRead --homepage "https://<vercel-도메인>"
```

- `DEPLOY.md` §2 — 실제 Supabase 계정으로 가입·로그인하고, 그 세션으로 `GET /api/v1/ai/usage` 가 200, 토큰이 없거나 잘못되면 401 인지 확인한다.
- `DEPLOY.md` §5 — 공개 직전에 `docs/secret-scan.md` 의 점검을 다시 돌린다.
- `web/components/layout/source-link.tsx` 의 `SOURCE_REPOSITORY_URL` 이 실제 저장소 주소인지 확인한다(AGPL-3.0 요건).

## 비용

Fly·Vercel·Supabase 모두 무료 티어로 시작할 수 있다. **실제로 돈이 드는 것은 Anthropic API 호출뿐이다.**

`fly.toml` 의 `AI_DAILY_REQUEST_LIMIT` 를 기본값 200이 아닌 **50**으로 낮춰 두었다. 사용자 한 명이 UTC 하루에 쓸 수 있는 호출 수다. 공개 범위를 넓히기 전에 `fly logs` 로 실제 사용량을 보고 조정한다.

Fly 볼륨은 3GB로 잡았다. 원본 PDF를 디스크에 쌓으므로 사용량을 주기적으로 본다. Supabase Storage(`STORAGE_BACKEND=supabase`)로 옮기면 볼륨이 필요 없어진다.

## 알려진 제약

- 머신이 하나뿐이라 **배포 중 짧은 중단이 있다**(`strategy = "immediate"`). 겹쳐 띄우지 않는 쪽을 택한 결과다.
- 머신이 재시작되면 처리 중이던 문서는 `PROCESSING` 으로 남고 `PROCESSING_STALE_SECONDS`(900초) 뒤에 재처리할 수 있게 된다.
- `AI_DAILY_REQUEST_LIMIT` 은 DB의 `ai_usage` 기록으로 세지만, 여러 인스턴스에서 맞게 동작하는지는 확인되지 않았다(`DEPLOY.md` §1).
