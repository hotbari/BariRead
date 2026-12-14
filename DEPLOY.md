# 배포·공개 체크리스트

출시(앱 배포)와 소스 공개 전에 운영자가 확인할 항목이다. 이 문서에 적힌 사실은 2026-12-14에 저장소에서 직접 확인한 것이며, 확인하지 못한 것은 그렇게 표시했다. 법률 해석은 하지 않는다. 라이선스·약관 항목은 전문가 확인이 필요하다.

CI(`.github/workflows/ci.yml`)는 PR과 `main` push마다 백엔드(`ruff check`, `ruff format --check`, `pytest`)와 웹(`lint`, `test`, `build`)을 돌린다. 백엔드 테스트는 `tests/postgres.py`가 임시 Postgres 클러스터를 띄워 실제 DB로 돈다. `tests/test_extraction.py`의 `test_pdf_extraction_memory_limit`은 `RLIMIT_AS`가 적용되는 Linux에서만 실행되므로, macOS·Windows에서 `pytest`를 돌리면 이 1건이 skip으로 보고된다. Linux인 CI 러너에서는 이 1건을 임시로 제외한다(아래 "알려진 문제").

## 알려진 문제

- **PDF 메모리 한도 테스트가 Linux에서 실패한다.** `test_pdf_extraction_memory_limit`은 `PDF_TOO_LARGE`를 기대하지만 `PDF_INVALID`가 발생한다. Linux에서만 실행되는 기존 테스트라 macOS 개발 환경에서는 skip되어 드러나지 않았고, 이 PR의 CI(Actions 실행 49203320691)에서 처음 확인됐다. 원인은 확인하지 못했다. 코드를 읽은 추정으로는 `app/extraction/pdf.py`가 `MemoryError`만 `PDF_TOO_LARGE`로 바꾸고 MuPDF의 `RuntimeError`는 `PDF_INVALID`로 바꾸기 때문이나, Linux에서 재현해 확인한 것은 아니다.
- 그래서 `.github/workflows/ci.yml`의 `pytest`가 이 1건만 `--deselect`한다(나머지 653건은 그대로 돈다). **mission-6의 `pdf-limit` 노드에서 원인을 고친 뒤 `--deselect`와 워크플로의 임시 제외 주석을 제거한다.**
- 영향(추정, 미확인): Linux 운영에서 메모리 한도를 넘는 PDF가 자식 프로세스에서 막히더라도 사용자에게는 `PDF_TOO_LARGE`가 아니라 '손상된 PDF'(`PDF_INVALID`)로 안내될 수 있다.

## 1. 인스턴스는 하나라는 전제

백엔드는 API 프로세스 하나가 도는 것을 전제로 한다. 아래 상태가 프로세스 메모리 안에 있다(`backend/README.md`, `backend/app/ai/gate.py`).

- [ ] 백엔드를 한 프로세스(uvicorn 워커 1개)로 띄운다. 워커를 늘리거나 인스턴스를 여러 개 띄우지 않는다.
- [ ] 배포할 때 기존 프로세스를 끈 뒤 새 프로세스를 띄운다(겹쳐 띄우면 아래 상한이 그동안 두 배가 된다).

여러 개로 늘려야 할 때 필요한 조치는 다음과 같다. 이 표는 현재 구조에서 따라오는 결과이며, 다중 인스턴스에서 실제로 시험한 것은 아니다.

| 항목 | 지금(프로세스 안) | 늘릴 때 필요한 조치 |
|---|---|---|
| 동시 AI 호출 상한 `AI_MAX_CONCURRENT_CALLS`, `AI_MAX_CONCURRENT_CALLS_PER_USER`, `AI_RESERVED_INTERACTIVE_CALLS` | 프로세스마다 센다. 워커·인스턴스가 N개면 합계 상한이 N배다 | 값을 1/N로 낮추거나, 인스턴스 사이에서 공유하는 카운터(DB 등)로 코드를 바꾼다 |
| 문서 처리 `PROCESSING_CONCURRENCY` | 등록 응답 뒤 같은 프로세스의 `BackgroundTasks`(스레드)에서 처리한다. 처리 중 재시작되면 `PROCESSING`으로 남아 `PROCESSING_STALE_SECONDS`(기본 900초) 뒤에 재처리할 수 있다 | 작업 큐와 별도 워커를 두고, 같은 문서를 두 곳에서 처리하지 않게 한다 |
| 전체 번역 `FULL_TRANSLATION_MAX_JOBS` | 같은 프로세스 안의 스레드로 돈다. 재시작되면 오래된 `RUNNING`이 `STALLED`로 보인다 | 위 문서 처리와 같다 |
| 원본 파일 `STORAGE_BACKEND=local` | `STORAGE_DIR`(디스크)에 저장한다 | `supabase` 저장소로 바꾸거나 인스턴스가 공유하는 디스크를 쓴다 |

사용자별 하루 AI 호출 한도(`AI_DAILY_REQUEST_LIMIT`)는 DB의 `ai_usage` 기록으로 센다고 README에 적혀 있다. 여러 인스턴스에서 이 한도가 맞게 동작하는지는 확인하지 않았다.

## 2. JWT와 Supabase 로그인

- 현재 `main`의 `backend/README.md`는 JWT 검증을 `SUPABASE_JWT_SECRET`(HS256)으로만 설명한다. HS256과 비대칭 키(JWKS, `SUPABASE_URL`)를 모두 지원하는 변경은 mission-6의 `jwt` 노드로 들어온다. 구현은 그 PR을 본다.
- Supabase 블로그(<https://supabase.com/blog/jwt-signing-keys>)는 2025년 10월 1일부터 새 프로젝트가 비대칭 JWT를 기본으로 쓰고, 기존 프로젝트는 원할 때 전환한다고 적는다. 따라서 새로 만든 프로젝트는 비대칭 키일 가능성이 높다.
- [ ] 출시 전에 **실제 Supabase 프로젝트**로 가입·로그인하고, 그 세션으로 보호된 API(예: `GET /api/v1/ai/usage`)가 `200`을 주는지, 토큰이 없거나 잘못되면 `401`을 주는지 확인한다. 운영에 쓸 프로젝트가 레거시 JWT secret인지 비대칭 키인지 함께 기록한다.

이 확인은 이 노드에서 하지 못했다. 실제 Supabase 프로젝트와 운영자 계정의 시크릿을 쓰지 않았다.

## 3. 마이그레이션 0007 전 중복 검사

운영 DB에 `vocabulary` 행이 이미 있으면 `alembic upgrade`로 `0007`을 적용하기 전에 아래를 확인한다. `0007`은 `(user_id, term)` UNIQUE를 `(user_id, normalized_lemma)` UNIQUE로 바꾸고, 기존 행의 `normalized_lemma`를 `lower(btrim(normalize(coalesce(lemma, term), NFC)))`로 채운다. 같은 사용자 안에서 이 값이 같은 행이 둘 이상이면(예: 표면형 `swollen`·`swells`가 모두 기본형 `swell`) UNIQUE를 만들 수 없어 `0007`이 `UniqueViolation`으로 실패한다. `vocabulary`가 비어 있으면 검사할 필요가 없다. `normalize()`는 PostgreSQL 13 이상이 필요하고 DB 인코딩은 UTF8이어야 한다.

```sql
SELECT user_id,
       lower(btrim(normalize(coalesce(lemma, term), NFC))) AS normalized_lemma,
       count(*) AS row_count,
       array_agg(id ORDER BY created_at, id) AS vocabulary_ids,
       array_agg(term ORDER BY created_at, id) AS terms
FROM vocabulary
GROUP BY user_id, lower(btrim(normalize(coalesce(lemma, term), NFC)))
HAVING count(*) > 1
ORDER BY user_id, normalized_lemma;
```

- [ ] 위 쿼리가 **0행**을 돌려주는지 확인한다.
- [ ] 행이 나오면 `pg_dump` 등으로 백업한 뒤, 사용자별로 남길 행을 정하고 나머지를 정리한다. 단어(`vocabulary`)를 지우면 그 단어의 문맥(`vocabulary_contexts`)과 복습 기록(`vocabulary_reviews`)이 외래 키(`ON DELETE CASCADE`)로 함께 지워지므로, 남길 문맥·복습 기록이 있으면 먼저 남길 행으로 옮긴다. 어느 행을 남길지는 데이터를 보고 운영자가 정한다.
- [ ] 쿼리가 0행이 된 뒤 `alembic upgrade head`를 실행한다.

이 쿼리는 `0006` 상태의 임시 Postgres 14.18에서 확인했다. 중복 행 4개를 넣었을 때 2그룹이 나왔고, 중복이 있는 채로 `0007`을 적용하면 `uq_vocabulary_user_normalized_lemma` UNIQUE 생성에서 실패했다. 중복 행을 지우고 같은 DB에 다시 적용하니 성공했다. 운영 DB에서는 실행하지 않았다.

`0007`을 적용한 뒤 `downgrade`는 기본형이 달라 따로 저장된 같은 표면형이 있으면 실패한다(`backend/README.md`).

## 4. PyMuPDF(AGPL)와 앱 스토어

- PDF 본문 추출에 쓰는 PyMuPDF는 AGPL-3.0 또는 Artifex 상용 라이선스의 이중 라이선스다(`docs/licenses.md`). 상용 라이선스를 쓰지 않으므로 이 저장소를 AGPL-3.0으로 공개한다(`README.md`).
- [ ] 서비스 화면에서 소스 저장소(<https://github.com/hotbari/BariRead>)로 연결되는 링크를 제공한다. **현재 `web/` 소스에는 이 링크가 없다**(`git grep`으로 저장소 주소·`hotbari`·AGPL·소스 안내 문구를 찾았으나 `web/`에서 나온 것이 없었다). 이 노드는 `web/` 코드를 바꾸지 않으므로 별도 작업이 필요하다.
- [ ] 서비스를 수정해 운영할 때 수정한 소스를 사용자에게 제공하는 방법(예: 수정본을 같은 저장소 또는 포크로 공개하고 화면에서 링크)을 정해 둔다.
- [ ] **앱 스토어 약관 확인(검증하지 못함)**: 앱을 App Store·Google Play 같은 스토어로 배포할 경우, 스토어 약관과 AGPL-3.0 배포 조건이 양립하는지 이 조사에서는 확인하지 못했다. 초기 지원 플랫폼은 PC Web·Mobile Web·PWA다(`PRD.md`). 스토어용 앱을 만들기로 하면 각 스토어 약관 원문과 함께 전문가에게 확인한다.
- [ ] PyMuPDF를 AGPL로 쓰는 것이 이 서비스에 맞는지(대안: Artifex 상용 라이선스)는 법적 해석이 필요하다. 전문가 확인 전까지는 확정으로 보지 않는다.

## 5. 공개 전 점검

- [ ] **`PRD.md`를 공개해도 되는지 운영자가 정한다.** `PRD.md`에는 사용자 검증 계획(10장), 향후 확장 방향(11장), 개발 일정(8장)이 있다. 이 파일은 저장소가 이미 공개이므로 현재도 누구나 볼 수 있고(커밋 `627e176`), `backend/README.md`와 `web/README.md`가 제품 명세로 참조한다. 공개하지 않기로 하면 파일을 지우는 것만으로는 이력에 남으므로 이력을 다시 써야 한다(이 노드에서는 하지 않는다).
- [ ] **비밀 값**: `docs/secret-scan.md`. 기준 커밋까지의 이력과 원격 ref 전체에서 발견 0건. 공개 직전에 다시 실행한다.
- [ ] **의존성 라이선스**: `docs/licenses.md`. 라이선스를 확인하지 못했거나 호환 여부를 확정하지 못한 항목은 `regex`(`CNRI-Python`), `BlueOak-1.0.0` 5개, `caniuse-lite`(`CC-BY-4.0`)다. 전문가 확인이 필요하다.
- [ ] **운영 환경변수**: `FETCH_ALLOW_PRIVATE_HOSTS`는 `false`(기본값)로 둔다. `SUPABASE_SERVICE_ROLE_KEY`·`ANTHROPIC_API_KEY`·`SUPABASE_JWT_SECRET`은 서버에만 두고, 웹의 `NEXT_PUBLIC_*`에는 넣지 않는다(`backend/README.md`, `web/README.md`).
- [ ] **커밋 작성자 이메일**: 공개된 이력에 작성자 이메일 2종이 있다(비밀 값은 아님, `docs/secret-scan.md`).
- [ ] **저작권자 표기**: `LICENSE`는 GNU AGPL-3.0 전문이며 저작권자 표기를 따로 두지 않았다. 표기 방식은 운영자가 정한다.
- [ ] 공개 직전 `main`에서 CI가 통과하는지 확인한다.
