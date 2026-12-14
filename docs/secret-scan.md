# 공개 전 점검: 비밀 값 검사

저장소를 공개하기 전에 커밋 이력 전체와 현재 트리에 키·토큰·비밀번호가 들어 있는지 검사한 결과다. **발견된 비밀 값은 없다.** 이 문서에는 값을 적지 않으며, 후보로 잡힌 항목은 파일·커밋·종류만 적었다.

- 점검일: 2026-12-14
- 기준 커밋: `42b8014`(`main`)

## 범위

- 로컬 저장소의 모든 ref(`git log --all`): 41커밋(병합 16, 병합이 아닌 것 25). 로컬 브랜치, 원격 추적 브랜치, 원격에 올리지 않은 로컬 전용 `check/*` 브랜치를 포함한다.
- GitHub 원격 ref 32개(`HEAD` 1, 브랜치 16, 풀 리퀘스트 head 15)를 `git ls-remote origin`으로 받아, 각 SHA가 로컬에 있고 위 범위(`--all`)에서 닿는 커밋인지 확인했다. 닿지 않는 것은 0개였다.
- 현재 트리의 추적 파일.

## 방법과 결과

| 방법 | 결과 |
|---|---|
| gitleaks v8.30.1(일회성으로 저장소 밖에서 빌드, 프로젝트에 추가하지 않음). `gitleaks git --log-opts="--all" --redact` | 25커밋 스캔(병합 커밋은 변경 내용이 없어 대상이 아니다), **발견 0건** |
| 이력 전체 패치(`git log --all -p`)에서 패턴 검색 | 아래 표. 후보는 모두 비밀 값이 아니었다 |
| 이력에 한 번이라도 추가된 파일 이름 검색(`.env`, `*.pem`, `*.key`, `id_rsa`, `credentials`, `secret`, `*.p12`, `*.pfx`, `service.account`) | `backend/.env.example`, `web/.env.example`뿐. 현재 트리에서 추적 중인 `.env` 계열도 이 두 파일뿐이다 |
| 모든 커밋 메시지에서 `sk-ant`, `PRIVATE KEY`, JWT 형태, `password=`, `secret=`, `token=` 검색 | 0건 |
| 현재 트리 `git grep`(`BEGIN … PRIVATE KEY`, `sk-ant-…`, `AKIA…`, `ghp_…`) | 0건 |

### 패턴별 일치

일치한 줄 수는 패치 전체(추가·삭제·맥락 줄)에서 센 것이다.

| 패턴 | 일치 줄 | 판정 |
|---|---:|---|
| `BEGIN … PRIVATE KEY` | 0 | |
| `sk-…` / `sk-ant-` | 1 | `backend/tests/test_ai_provider.py`(커밋 `6bf4c268`)의 테스트용 문자열 상수. 이름이 `...never-sent-anywhere`인 더미 값이다 |
| JWT 형태(`eyJ….….`) | 0 | |
| `eyJ` 단독 | 1 | `web/package-lock.json`(커밋 `dfde0d6e`)의 `integrity` 해시 안에서 우연히 일치한 것이다 |
| `AKIA…`(AWS), `ghp_`·`gho_`·`github_pat_`(GitHub), `xox[bap]-`(Slack) | 0 | |
| `user:password@`가 있는 DB URL | 13 | 모두 로컬 개발 기본값(`postgres:postgres@localhost`)이거나 테스트 예시(`u:p@db.test`). `backend/.env.example`, `backend/README.md`, `backend/app/config.py`, `backend/tests/*` |
| `ANTHROPIC_API_KEY`, `SUPABASE_JWT_SECRET`, `SUPABASE_SERVICE_ROLE_KEY`에 값이 대입된 줄 | 0 | `backend/.env.example`에서 이 세 키와 `SUPABASE_URL`은 값이 비어 있다(길이 0 확인) |
| `service_role` | 19 | 모두 변수 이름·주석·문서 설명(`backend/app/storage/*`, `backend/app/config.py`, `backend/README.md`, `backend/alembic/versions/0002_*`, 테스트). 값은 없고, 테스트의 `SERVICE_ROLE_KEY`는 `"service-role-key"`라는 더미 문자열이다 |
| `password=`·`password:` | 11 | `render_as_string(hide_password=…)` 인자, 화면 문구(`weak_password` 오류 안내), 테스트의 로그인 폼 입력 `secret-pass-1`(가짜 값) |
| 40자 이상 연속 영숫자 문자열(잠금 파일·`openapi.json` 제외) | 13 | 전부 `backend/tests/` 안의 테스트 함수 이름이다 |

테스트용 JWT 서명 키(`backend/tests/tokens.py`)는 `test-jwt-secret-…`로 시작하는 더미 문자열이며 운영 키가 아니다.

## 한계

- gitleaks 기본 규칙과 위 패턴은 알려진 형식을 찾는다. 형식이 없는 임의 문자열(예: 직접 만든 비밀번호)은 놓칠 수 있다.
- 저장소 밖의 공개 정보는 보지 않았다: GitHub 이슈·PR 본문과 댓글, Actions 로그, 위키, 삭제된 PR의 내용.
- 이 PR의 변경과 기준 커밋 이후의 커밋은 포함하지 않았다.
- 로컬에만 있는 `git fsck`상의 연결되지 않은(dangling) 커밋 1개는 공개되지 않은 것이라 검사하지 않았다.
- `.gitignore`에 걸려 커밋되지 않은 로컬 파일(`.env` 등)은 이 검사의 대상이 아니다.

## 참고: 비밀은 아니지만 공개되는 정보

- 이력의 커밋 작성자 이메일 주소가 2종(GitHub `noreply` 주소 1, 개인 도메인 주소 1) 공개되어 있다. 비밀 값은 아니다. 숨기려면 이력을 다시 써야 하므로 이 노드에서는 하지 않았다.
- 저장소는 이미 공개 상태이므로 위 이력은 지금도 누구나 볼 수 있다.
