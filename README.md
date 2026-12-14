# BariRead

BariRead는 외국어 원서(PDF·웹 문서)를 원문 그대로 읽으면서, 모르는 단어와 문장을 선택해 문맥에 맞는 AI 분석·번역을 받고, 저장한 단어를 복습하는 독서·언어 학습 서비스다. 제품 명세는 [`PRD.md`](PRD.md)에 있다.

| 경로 | 내용 |
|---|---|
| [`backend/`](backend/README.md) | FastAPI + SQLAlchemy + Alembic, PostgreSQL(Supabase) |
| [`web/`](web/README.md) | Next.js(App Router) 웹 프런트엔드 |
| [`DEPLOY.md`](DEPLOY.md) | 배포·공개 전 체크리스트 |
| [`docs/licenses.md`](docs/licenses.md) | 공개 전 점검: 의존성 라이선스 표와 비밀 값 검사 결과 |

PR과 `main` push마다 [GitHub Actions](.github/workflows/ci.yml)가 백엔드(`ruff`, `pytest`)와 웹(`lint`, `test`, `build`)을 검사한다.

## 라이선스

이 저장소는 [GNU Affero General Public License v3.0](LICENSE)(AGPL-3.0)로 공개한다.

- **이유**: PDF 본문 추출에 쓰는 PyMuPDF가 AGPL-3.0 또는 Artifex의 상용 라이선스로 이중 배포된다. 상용 라이선스를 쓰지 않고 AGPL 쪽으로 쓰므로, 이 저장소도 AGPL-3.0으로 공개한다.
- **서비스 화면의 소스 저장소 링크**: AGPL-3.0은 네트워크로 사용자와 상호작용하는 프로그램을 수정해 운영하면 그 사용자에게 해당 소스를 받을 방법을 제공하라고 한다(제13조). 이 서비스를 운영할 때는 서비스 화면에서 이 저장소(<https://github.com/hotbari/BariRead>)로 연결되는 링크를 제공해야 한다. 웹 화면의 로그인 화면과 로그인 후 모든 화면 하단에 "소스 코드 (AGPL-3.0)" 링크가 있다. 저장소 주소를 바꾸면 `web/components/layout/source-link.tsx`도 고치고, [`DEPLOY.md`](DEPLOY.md)의 점검 항목으로 확인한다.
- **수정해 운영하는 경우**: 이 코드를 수정해 서비스로 운영하는 사람도 같은 방식으로, 수정한 버전의 소스를 그 서비스의 사용자에게 AGPL-3.0으로 제공해야 한다.

이 안내는 법률 자문이 아니다. AGPL-3.0이 이 서비스(웹 서비스 운영, 의존성과의 결합, 앱 스토어 배포 등)에 어떻게 적용되는지는 법적 해석이 필요한 문제이므로, 출시 전에 전문가(변호사 등)에게 확인해야 한다.
