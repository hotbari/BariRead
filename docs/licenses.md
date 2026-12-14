# 공개 전 점검: 의존성 라이선스

이 저장소를 AGPL-3.0으로 공개하기 전에 백엔드(`backend/uv.lock`)와 웹(`web/package-lock.json`)이 끌어오는 모든 패키지의 라이선스를 정리한 표다. 법률 자문이 아니며, AGPL-3.0과의 호환 여부 판단은 출시 전에 전문가 확인이 필요하다.

## 점검 방법과 한계

- 기준: 커밋 `42b8014`(이 노드의 분기점)의 `backend/uv.lock`, `web/package-lock.json`. 점검일 2026-12-14.
- 백엔드: `uv.lock`의 패키지 60개(프로젝트 자신 제외) 각각의 `이름@버전`을 PyPI JSON API(`https://pypi.org/pypi/<이름>/<버전>/json`)로 조회했다. `license_expression`이 있으면 그 값을, 없으면 `License ::` 분류자(classifier)를, 그것도 없으면 짧은 `license` 필드를 썼다. 어느 것에서 얻었는지는 아래 백엔드 전체 목록의 "확인 출처" 열에 적었다(분류자·`license` 필드로만 확인한 것이 16개).
- 웹: `package-lock.json`의 패키지 745개(플랫폼별 선택 의존성 포함) 모두 잠금 파일의 `license` 필드로 확인했다. 비어 있는 항목은 없었다.
- 도구: 위 조회를 일회성 파이썬 스크립트로 했으며 프로젝트 파일·의존성은 바꾸지 않았다.
- **한계**: 값은 패키지 작성자가 레지스트리에 적은 메타데이터이며, 패키지마다 `LICENSE` 파일을 열어 대조하지는 않았다(`regex` 한 건만 설치된 `LICENSE.txt`를 읽었다). 번들된 제3자 코드(예: `psycopg-binary` 휠 안의 네이티브 라이브러리, 빌드된 바이너리)의 라이선스는 이 표에 없다. 범위 열은 잠금 파일에서 본 것이다(웹 `개발 전용`은 `dev`, `운영(선택)`은 `optional` 표시, 백엔드는 `uv.lock`의 의존 관계 추적).
- 호환성 근거는 FSF 라이선스 목록(<https://www.gnu.org/licenses/license-list.html>)에서 직접 읽은 내용만 썼다. 이 목록에서 찾지 못한 라이선스는 "확인 못 함"으로 표시했다.

## 결론 요약

- 라이선스 메타데이터가 없는 패키지는 없었다(백엔드 60개, 웹 745개 모두 값이 있다).
- 상용 전용이거나 FSF 목록에서 GPL과 비호환으로 적힌 라이선스를 가진 패키지는 찾지 못했다. 단, 아래 "AGPL과 충돌할 수 있는 항목 / 확인 못 함"의 항목은 이 조사로 호환 여부를 확정하지 못했다.
- 가장 중요한 항목은 PyMuPDF다. AGPL-3.0 또는 Artifex 상용 라이선스의 이중 라이선스이며, 이 저장소를 AGPL-3.0으로 공개하는 이유다.

## AGPL과 충돌할 수 있는 항목 / 확인 못 함

| 패키지 | 어디에 | 표기 | 왜 표시했나 |
|---|---|---|---|
| **pymupdf** 1.28.2 | 백엔드 직접 의존성(운영) | Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License | AGPL-3.0 또는 상용. 상용 라이선스를 쓰지 않고 AGPL로 쓰므로 이 저장소를 AGPL-3.0으로 공개한다. 상용 라이선스가 필요한 경우(예: 소스를 공개하지 않는 배포)는 Artifex와 확인해야 한다. |
| **regex** 2026.12.10 | 백엔드 간접 의존성(운영) | Apache-2.0 AND CNRI-Python | 설치된 `LICENSE.txt`는 일부 코드가 "CNRI's Python 1.6 license"이고 나머지가 Apache-2.0이라고 적는다. FSF 목록은 Python 1.6a2 이하와 2.0.1·2.1.1 이후의 Python 라이선스를 GPL 호환으로 적고, 그 사이 판본(1.6b1~2.0, 2.1)은 다른 라이선스라고만 적는다. 어느 쪽에 해당하는지 이 조사로 판단하지 못했다. **확인 못 함.** |
| **isexe, @isaacs/nonrecursive-glob-match, graceful-fs, lru-cache, minimatch** (5개) | 웹 간접 의존성(`isexe`·`graceful-fs`·`minimatch`·`@isaacs/nonrecursive-glob-match`는 운영, `lru-cache`는 개발 전용) | BlueOak-1.0.0 | FSF 라이선스 목록에서 이 라이선스를 찾지 못했다. **확인 못 함.** |
| **caniuse-lite** 1.0.30001832 | 웹 간접 의존성(운영) | CC-BY-4.0 | FSF 목록은 CC BY 4.0이 모든 GPL 버전과 호환된다고 적지만 소프트웨어에는 쓰지 말라고 한다. 설치된 패키지의 설명은 "A smaller version of caniuse-db"(브라우저 지원 데이터의 축소판)다. 데이터에 이 라이선스를 적용하는 것이 AGPL과 어떻게 만나는지는 전문가 확인 대상이다. |

## 조건이 붙는 약한 카피레프트 항목

충돌 후보는 아니지만 라이선스 조건(고지, 대체 가능성 등)이 있어 따로 모았다.

| 패키지 | 어디에 | 표기 | FSF 목록에서 읽은 내용 |
|---|---|---|---|
| **psycopg** 3.3.10, **psycopg-binary** 3.3.10 | 백엔드 직접 의존성(운영, `psycopg[binary]`) | LGPL-3.0-only | LGPLv3는 GPLv3와 호환된다. 강한 카피레프트가 아니며 비자유 모듈과의 링크를 허용한다. |
| **certifi** 2026.11.20 | 백엔드 간접 의존성(운영) | Mozilla Public License 2.0 (MPL 2.0) | MPL-2.0 3.3절이 GNU AGPL 3 이후 버전과의 간접 호환을 제공한다. |
| **@img/sharp-libvips-\*** 10개, **@img/sharp-\*** 4개 | 웹 선택 의존성(os/cpu가 맞는 것만 설치되는 optional 패키지) | LGPL-3.0-or-later 포함 | 위 LGPLv3와 같다. 일부는 `Apache-2.0 AND LGPL-3.0-or-later (AND MIT)` 복합 표기다. |
| **lightningcss\*** (24개, 버전 1.32.0·1.33.0 두 벌), **axe-core** 4.14.1 | 웹 개발 전용 | MPL-2.0 | 위 MPL-2.0과 같다. 잠금 파일이 `dev`로 표시했다(개발 의존성에서만 닿는다). 빌드 산출물에 포함되는지는 확인하지 않았다. |

## 판본·결합 방식을 확인 못 한 항목

분류자가 버전이나 조항 수를 적지 않아 정확한 판본을 알 수 없는 항목이다. 모두 이름상 허용형 라이선스지만 판본은 이 조사로 확인하지 못했다.

| 패키지 | 표기 | 범위 |
|---|---|---|
| anthropic 2.20.0 | Apache Software License | 운영 |
| colorama 0.4.6 | BSD License | 개발 전용 |
| sniffio 1.3.1 | Apache Software License / MIT License | 운영 |
| uvloop 0.24.0 | Apache Software License / MIT License | 운영(extra) |

(`sniffio`·`uvloop`의 `Apache Software License / MIT License`는 분류자 두 개가 나열된 것이어서 `AND`인지 `OR`인지 알 수 없다.)

## 직접 의존성

### 백엔드(`backend/pyproject.toml`)

| 패키지 | 버전(잠금) | 라이선스 | 범위 |
|---|---|---|---|
| alembic | 1.20.1 | MIT | 운영 |
| anthropic | 2.20.0 | Apache Software License | 운영 |
| fastapi | 0.167.0 | MIT | 운영 |
| httpx | 0.29.0 | BSD-3-Clause | 운영 |
| psycopg | 3.3.10 | LGPL-3.0-only | 운영 |
| pydantic-settings | 2.16.4 | MIT | 운영 |
| pyjwt | 2.15.1 | MIT | 운영 |
| pymupdf | 1.28.2 | Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License | 운영 |
| pytest | 9.2.0 | MIT | 개발 전용 |
| python-multipart | 0.0.34 | Apache-2.0 | 운영 |
| ruff | 0.17.7 | MIT | 개발 전용 |
| sqlalchemy | 2.1.10 | MIT | 운영 |
| trafilatura | 2.4.0 | Apache-2.0 | 운영 |
| uvicorn | 0.56.0 | BSD-3-Clause | 운영 |

### 웹(`web/package.json`)

| 패키지 | 버전(잠금) | 라이선스 | 범위 |
|---|---|---|---|
| @base-ui/react | 1.9.0 | MIT | 운영 |
| @supabase/ssr | 0.12.7 | MIT | 운영 |
| @supabase/supabase-js | 2.120.0 | MIT | 운영 |
| @tailwindcss/turbopack | 4.3.3 | MIT | 개발 전용 |
| @testing-library/react | 16.3.3 | MIT | 개발 전용 |
| @testing-library/user-event | 14.6.15 | MIT | 개발 전용 |
| @types/node | 20.19.43 | MIT | 개발 전용 |
| @types/react | 19.3.3 | MIT | 운영 |
| @types/react-dom | 19.3.0 | MIT | 개발 전용 |
| class-variance-authority | 0.7.1 | Apache-2.0 | 운영 |
| cn | 0.5.2 | MIT | 운영 |
| eslint | 10.16.0 | MIT | 개발 전용 |
| eslint-config-next | 16.5.1 | MIT | 개발 전용 |
| jsdom | 29.1.1 | MIT | 개발 전용 |
| lucide-react | 1.89.0 | ISC | 운영 |
| next | 16.5.1 | MIT | 운영 |
| pdfjs-dist | 6.5.438 | Apache-2.0 | 운영 |
| react | 19.3.1 | MIT | 운영 |
| react-dom | 19.3.1 | MIT | 운영 |
| shadcn | 4.24.1 | MIT | 운영 |
| tailwindcss | 4.3.3 | MIT | 개발 전용 |
| tw-animate-css | 1.4.0 | MIT | 운영 |
| typescript | 5.9.3 | Apache-2.0 | 개발 전용 |
| vitest | 4.1.12 | MIT | 개발 전용 |

## 라이선스별 개수

### 백엔드(60개)

| 라이선스(레지스트리 표기 그대로) | 개수 |
|---|---:|
| MIT | 21 |
| BSD-3-Clause | 15 |
| Apache-2.0 | 6 |
| MIT License | 6 |
| LGPL-3.0-only | 2 |
| Apache Software License / MIT License | 2 |
| Apache Software License | 1 |
| Mozilla Public License 2.0 (MPL 2.0) | 1 |
| BSD License | 1 |
| Apache-2.0 OR BSD-2-Clause | 1 |
| BSD-2-Clause | 1 |
| Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License | 1 |
| Apache-2.0 AND CNRI-Python | 1 |
| PSF-2.0 | 1 |
| **합계** | **60** |

### 웹(745개)

| 라이선스(레지스트리 표기 그대로) | 개수 |
|---|---:|
| MIT | 599 |
| Apache-2.0 | 43 |
| ISC | 26 |
| MPL-2.0 | 25 |
| BSD-2-Clause | 13 |
| LGPL-3.0-or-later | 10 |
| BSD-3-Clause | 8 |
| 0BSD | 6 |
| BlueOak-1.0.0 | 5 |
| Apache-2.0 AND LGPL-3.0-or-later | 3 |
| MIT-0 | 2 |
| CC0-1.0 | 2 |
| Apache-2.0 AND LGPL-3.0-or-later AND MIT | 1 |
| CC-BY-4.0 | 1 |
| (MIT OR CC0-1.0) | 1 |
| **합계** | **745** |

## 전체 목록

### 백엔드(60개)

범위 `운영(extra)`는 `psycopg[binary]`·`uvicorn[standard]`처럼 extra로 들어오는 패키지다.

| 패키지 | 버전 | 라이선스 | 범위 | 확인 출처 |
|---|---|---|---|---|
| anthropic | 2.20.0 | Apache Software License | 운영 | PyPI 분류자 |
| sniffio | 1.3.1 | Apache Software License / MIT License | 운영 | PyPI 분류자 |
| uvloop | 0.24.0 | Apache Software License / MIT License | 운영(extra) | PyPI 분류자 |
| courlan | 1.5.0 | Apache-2.0 | 운영 | PyPI license_expression |
| htmldate | 1.11.0 | Apache-2.0 | 운영 | PyPI license_expression |
| opentelemetry-api | 1.46.1 | Apache-2.0 | 운영 | PyPI license_expression |
| python-multipart | 0.0.34 | Apache-2.0 | 운영 | PyPI license_expression |
| trafilatura | 2.4.0 | Apache-2.0 | 운영 | PyPI license_expression |
| tzdata | 2026.6 | Apache-2.0 | 운영 | PyPI license 필드 |
| regex | 2026.12.10 | Apache-2.0 AND CNRI-Python | 운영 | PyPI license_expression |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | 개발 전용 | PyPI license_expression |
| colorama | 0.4.6 | BSD License | 개발 전용 | PyPI 분류자 |
| pygments | 2.21.0 | BSD-2-Clause | 개발 전용 | PyPI license_expression |
| click | 8.5.1 | BSD-3-Clause | 운영 | PyPI license_expression |
| dateparser | 1.5.1 | BSD-3-Clause | 운영 | PyPI license_expression |
| httpcore | 1.0.9 | BSD-3-Clause | 운영 | PyPI license_expression |
| httpcore2 | 2.18.1 | BSD-3-Clause | 운영 | PyPI license_expression |
| httpx | 0.29.0 | BSD-3-Clause | 운영 | PyPI license_expression |
| httpx2 | 2.18.1 | BSD-3-Clause | 운영 | PyPI license_expression |
| httpx2-jsfetch | 1.0 | BSD-3-Clause | 운영 | PyPI license_expression |
| idna | 3.22 | BSD-3-Clause | 운영 | PyPI license_expression |
| lxml | 6.2.1 | BSD-3-Clause | 운영 | PyPI license 필드 |
| markupsafe | 3.0.4 | BSD-3-Clause | 운영 | PyPI license_expression |
| python-dateutil | 4.0.0 | BSD-3-Clause | 운영 | PyPI license_expression |
| python-dotenv | 1.2.4 | BSD-3-Clause | 운영 | PyPI license 필드 |
| starlette | 1.10.0 | BSD-3-Clause | 운영 | PyPI license_expression |
| uvicorn | 0.56.0 | BSD-3-Clause | 운영 | PyPI license_expression |
| websockets | 17.4 | BSD-3-Clause | 운영(extra) | PyPI license_expression |
| pymupdf | 1.28.2 | Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License | 운영 | PyPI license 필드 |
| psycopg | 3.3.10 | LGPL-3.0-only | 운영 | PyPI license_expression |
| psycopg-binary | 3.3.10 | LGPL-3.0-only | 운영(extra) | PyPI license_expression |
| alembic | 1.20.1 | MIT | 운영 | PyPI license_expression |
| annotated-doc | 0.0.7 | MIT | 운영 | PyPI license_expression |
| annotated-types | 0.8.0 | MIT | 운영 | PyPI license_expression |
| anyio | 4.16.0 | MIT | 운영 | PyPI license_expression |
| charset-normalizer | 3.5.3 | MIT | 운영 | PyPI license 필드 |
| fastapi | 0.167.0 | MIT | 운영 | PyPI license_expression |
| httptools | 0.9.0 | MIT | 운영(extra) | PyPI license_expression |
| iniconfig | 2.3.1 | MIT | 개발 전용 | PyPI license_expression |
| jiter | 0.19.0 | MIT | 운영 | PyPI license_expression |
| mako | 1.4.3 | MIT | 운영 | PyPI license_expression |
| pydantic | 2.14.4 | MIT | 운영 | PyPI license_expression |
| pydantic-core | 2.50.5 | MIT | 운영 | PyPI license_expression |
| pydantic-settings | 2.16.4 | MIT | 운영 | PyPI license_expression |
| pyjwt | 2.15.1 | MIT | 운영 | PyPI license_expression |
| pytest | 9.2.0 | MIT | 개발 전용 | PyPI license_expression |
| ruff | 0.17.7 | MIT | 개발 전용 | PyPI license_expression |
| sqlalchemy | 2.1.10 | MIT | 운영 | PyPI license_expression |
| truststore | 0.10.5 | MIT | 운영 | PyPI license_expression |
| typing-inspection | 0.4.5 | MIT | 운영 | PyPI license_expression |
| tzlocal | 5.4.5 | MIT | 운영 | PyPI license_expression |
| urllib3 | 2.8.0 | MIT | 운영 | PyPI license_expression |
| docstring-parser | 0.18.0 | MIT License | 운영 | PyPI 분류자 |
| h11 | 0.16.0 | MIT License | 운영 | PyPI 분류자 |
| pluggy | 1.7.0 | MIT License | 개발 전용 | PyPI 분류자 |
| pytz | 2026.6 | MIT License | 운영 | PyPI 분류자 |
| pyyaml | 6.0.4 | MIT License | 운영(extra) | PyPI 분류자 |
| watchfiles | 1.3.0 | MIT License | 운영(extra) | PyPI 분류자 |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) | 운영 | PyPI 분류자 |
| typing-extensions | 4.16.0 | PSF-2.0 | 운영 | PyPI license_expression |

### 웹(745개)

<details>
<summary>펼쳐서 보기</summary>

| 패키지 | 버전 | 라이선스 | 범위 |
|---|---|---|---|
| type-fest | 4.41.0 | (MIT OR CC0-1.0) | 운영 |
| tslib | 2.8.1 | 0BSD | 운영 |
| tslib | 2.8.1 | 0BSD | 운영 |
| tslib | 2.8.1 | 0BSD | 운영 |
| tslib | 2.8.1 | 0BSD | 운영 |
| tslib | 2.8.1 | 0BSD | 운영 |
| tslib | 2.9.1 | 0BSD | 운영 |
| @eslint/config-array | 0.23.7 | Apache-2.0 | 개발 전용 |
| @eslint/config-helpers | 0.7.0 | Apache-2.0 | 개발 전용 |
| @eslint/core | 1.2.1 | Apache-2.0 | 개발 전용 |
| @eslint/object-schema | 3.0.5 | Apache-2.0 | 개발 전용 |
| @eslint/plugin-kit | 0.7.3 | Apache-2.0 | 개발 전용 |
| @humanfs/core | 0.19.2 | Apache-2.0 | 개발 전용 |
| @humanfs/node | 0.16.8 | Apache-2.0 | 개발 전용 |
| @humanfs/types | 0.15.0 | Apache-2.0 | 개발 전용 |
| @humanwhocodes/module-importer | 1.0.1 | Apache-2.0 | 개발 전용 |
| @humanwhocodes/retry | 0.4.3 | Apache-2.0 | 개발 전용 |
| @img/sharp-darwin-arm64 | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-darwin-x64 | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-freebsd-wasm32 | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-linux-arm | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-linux-arm64 | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-linux-ppc64 | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-linux-riscv64 | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-linux-s390x | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-linux-x64 | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-linuxmusl-arm64 | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-linuxmusl-x64 | 0.35.6 | Apache-2.0 | 운영(선택) |
| @img/sharp-webcontainers-wasm32 | 0.35.6 | Apache-2.0 | 운영(선택) |
| @modelcontextprotocol/core | 2.5.0 | Apache-2.0 | 운영 |
| @modelcontextprotocol/server | 2.5.0 | Apache-2.0 | 운영 |
| @opentelemetry/api | 1.9.1 | Apache-2.0 | 운영 |
| @swc/helpers | 0.5.24 | Apache-2.0 | 운영 |
| aria-query | 5.3.0 | Apache-2.0 | 개발 전용 |
| aria-query | 5.3.2 | Apache-2.0 | 개발 전용 |
| axobject-query | 4.1.0 | Apache-2.0 | 개발 전용 |
| baseline-browser-mapping | 2.11.43 | Apache-2.0 | 운영 |
| class-variance-authority | 0.7.1 | Apache-2.0 | 운영 |
| detect-libc | 2.1.2 | Apache-2.0 | 운영 |
| doctrine | 2.1.0 | Apache-2.0 | 개발 전용 |
| eslint-visitor-keys | 3.4.3 | Apache-2.0 | 개발 전용 |
| eslint-visitor-keys | 3.4.3 | Apache-2.0 | 개발 전용 |
| eslint-visitor-keys | 5.0.1 | Apache-2.0 | 개발 전용 |
| expect-type | 1.4.0 | Apache-2.0 | 개발 전용 |
| human-signals | 2.1.0 | Apache-2.0 | 운영 |
| human-signals | 8.0.1 | Apache-2.0 | 운영 |
| pdfjs-dist | 6.5.438 | Apache-2.0 | 운영 |
| sharp | 0.35.6 | Apache-2.0 | 운영(선택) |
| typescript | 5.9.3 | Apache-2.0 | 개발 전용 |
| xml-name-validator | 5.0.0 | Apache-2.0 | 개발 전용 |
| @img/sharp-win32-arm64 | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-win32-ia32 | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-win32-x64 | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-wasm32 | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later AND MIT | 운영(선택) |
| damerau-levenshtein | 1.0.8 | BSD-2-Clause | 개발 전용 |
| dotenv | 17.4.2 | BSD-2-Clause | 운영 |
| entities | 9.0.0 | BSD-2-Clause | 개발 전용 |
| eslint-scope | 9.1.2 | BSD-2-Clause | 개발 전용 |
| espree | 11.2.0 | BSD-2-Clause | 개발 전용 |
| esprima | 4.0.1 | BSD-2-Clause | 운영 |
| esrecurse | 4.3.0 | BSD-2-Clause | 개발 전용 |
| estraverse | 5.3.0 | BSD-2-Clause | 개발 전용 |
| esutils | 2.0.3 | BSD-2-Clause | 개발 전용 |
| json-schema-typed | 7.0.3 | BSD-2-Clause | 운영 |
| stringify-object | 5.0.0 | BSD-2-Clause | 운영 |
| uri-js | 4.4.1 | BSD-2-Clause | 개발 전용 |
| webidl-conversions | 8.0.1 | BSD-2-Clause | 개발 전용 |
| @dotenvx/dotenvx | 1.75.1 | BSD-3-Clause | 운영 |
| @dotenvx/primitives | 0.8.0 | BSD-3-Clause | 운영 |
| diff | 8.0.4 | BSD-3-Clause | 운영 |
| esquery | 1.7.0 | BSD-3-Clause | 개발 전용 |
| fast-uri | 3.1.9 | BSD-3-Clause | 운영 |
| source-map | 0.6.1 | BSD-3-Clause | 운영 |
| source-map-js | 1.3.0 | BSD-3-Clause | 운영 |
| tough-cookie | 6.1.0 | BSD-3-Clause | 개발 전용 |
| @isaacs/nonrecursive-glob-match | 1.1.0 | BlueOak-1.0.0 | 운영 |
| graceful-fs | 4.2.12 | BlueOak-1.0.0 | 운영 |
| isexe | 3.1.5 | BlueOak-1.0.0 | 운영 |
| lru-cache | 11.6.0 | BlueOak-1.0.0 | 개발 전용 |
| minimatch | 11.0.12 | BlueOak-1.0.0 | 운영 |
| caniuse-lite | 1.0.30001832 | CC-BY-4.0 | 운영 |
| language-subtag-registry | 0.3.23 | CC0-1.0 | 개발 전용 |
| mdn-data | 2.27.1 | CC0-1.0 | 개발 전용 |
| electron-to-chromium | 1.5.506 | ISC | 운영 |
| eslint-import-resolver-typescript | 3.10.1 | ISC | 개발 전용 |
| fastq | 1.20.3 | ISC | 운영 |
| flatted | 3.6.1 | ISC | 개발 전용 |
| glob-parent | 5.1.2 | ISC | 운영 |
| glob-parent | 5.1.2 | ISC | 개발 전용 |
| glob-parent | 5.1.2 | ISC | 운영 |
| glob-parent | 6.0.2 | ISC | 개발 전용 |
| isexe | 2.0.0 | ISC | 운영 |
| lru-cache | 5.1.1 | ISC | 운영 |
| lucide-react | 1.89.0 | ISC | 운영 |
| minimatch | 3.1.5 | ISC | 개발 전용 |
| picocolors | 1.1.1 | ISC | 운영 |
| saxes | 6.0.0 | ISC | 개발 전용 |
| semver | 6.3.2 | ISC | 운영 |
| semver | 7.8.6 | ISC | 개발 전용 |
| semver | 7.8.6 | ISC | 운영 |
| semver | 7.8.6 | ISC | 개발 전용 |
| semver | 7.8.6 | ISC | 운영(선택) |
| siginfo | 2.0.0 | ISC | 개발 전용 |
| signal-exit | 3.0.7 | ISC | 운영 |
| signal-exit | 4.1.0 | ISC | 운영 |
| validate-npm-package-name | 7.0.2 | ISC | 운영 |
| which | 2.0.2 | ISC | 운영 |
| which | 4.0.0 | ISC | 운영 |
| yallist | 3.1.1 | ISC | 운영 |
| @img/sharp-libvips-darwin-arm64 | 1.3.5 | LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-libvips-darwin-x64 | 1.3.5 | LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-libvips-linux-arm | 1.3.5 | LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-libvips-linux-arm64 | 1.3.5 | LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-libvips-linux-ppc64 | 1.3.5 | LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-libvips-linux-riscv64 | 1.3.5 | LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-libvips-linux-s390x | 1.3.5 | LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-libvips-linux-x64 | 1.3.5 | LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-libvips-linuxmusl-arm64 | 1.3.5 | LGPL-3.0-or-later | 운영(선택) |
| @img/sharp-libvips-linuxmusl-x64 | 1.3.5 | LGPL-3.0-or-later | 운영(선택) |
| @alloc/quick-lru | 5.3.0 | MIT | 개발 전용 |
| @asamuzakjp/css-color | 5.1.11 | MIT | 개발 전용 |
| @asamuzakjp/dom-selector | 7.1.1 | MIT | 개발 전용 |
| @asamuzakjp/generational-cache | 1.0.1 | MIT | 개발 전용 |
| @asamuzakjp/nwsapi | 2.3.9 | MIT | 개발 전용 |
| @babel/code-frame | 7.29.17 | MIT | 운영 |
| @babel/compat-data | 7.29.17 | MIT | 운영 |
| @babel/core | 7.29.17 | MIT | 운영 |
| @babel/generator | 7.29.17 | MIT | 운영 |
| @babel/helper-annotate-as-pure | 7.29.17 | MIT | 운영 |
| @babel/helper-compilation-targets | 7.29.17 | MIT | 운영 |
| @babel/helper-create-class-features-plugin | 7.29.18 | MIT | 운영 |
| @babel/helper-globals | 7.29.17 | MIT | 운영 |
| @babel/helper-member-expression-to-functions | 7.29.18 | MIT | 운영 |
| @babel/helper-module-imports | 7.29.17 | MIT | 운영 |
| @babel/helper-module-transforms | 7.29.17 | MIT | 운영 |
| @babel/helper-optimise-call-expression | 7.29.17 | MIT | 운영 |
| @babel/helper-plugin-utils | 7.29.17 | MIT | 운영 |
| @babel/helper-replace-supers | 7.29.17 | MIT | 운영 |
| @babel/helper-skip-transparent-expression-wrappers | 7.29.17 | MIT | 운영 |
| @babel/helper-string-parser | 7.29.17 | MIT | 운영 |
| @babel/helper-validator-identifier | 7.29.17 | MIT | 운영 |
| @babel/helper-validator-option | 7.29.17 | MIT | 운영 |
| @babel/helpers | 7.29.17 | MIT | 운영 |
| @babel/parser | 7.29.18 | MIT | 운영 |
| @babel/plugin-syntax-jsx | 7.29.17 | MIT | 운영 |
| @babel/plugin-syntax-typescript | 7.29.17 | MIT | 운영 |
| @babel/plugin-transform-modules-commonjs | 7.29.17 | MIT | 운영 |
| @babel/plugin-transform-typescript | 7.29.18 | MIT | 운영 |
| @babel/preset-typescript | 7.29.17 | MIT | 운영 |
| @babel/runtime | 7.29.17 | MIT | 개발 전용 |
| @babel/runtime | 7.29.17 | MIT | 개발 전용 |
| @babel/runtime | 8.1.5 | MIT | 운영 |
| @babel/template | 7.29.17 | MIT | 운영 |
| @babel/traverse | 7.29.18 | MIT | 운영 |
| @babel/types | 7.29.18 | MIT | 운영 |
| @base-ui/react | 1.9.0 | MIT | 운영 |
| @base-ui/utils | 0.5.0 | MIT | 운영 |
| @bramus/specificity | 2.4.5 | MIT | 개발 전용 |
| @cacheable/memory | 2.2.0 | MIT | 개발 전용 |
| @cacheable/utils | 2.5.0 | MIT | 개발 전용 |
| @csstools/css-calc | 3.4.4 | MIT | 개발 전용 |
| @csstools/css-color-parser | 4.2.8 | MIT | 개발 전용 |
| @csstools/css-parser-algorithms | 4.0.3 | MIT | 개발 전용 |
| @csstools/css-tokenizer | 4.0.3 | MIT | 개발 전용 |
| @emnapi/runtime | 1.11.3 | MIT | 운영(선택) |
| @eslint-community/eslint-utils | 4.10.1 | MIT | 개발 전용 |
| @eslint-community/eslint-utils | 4.9.1 | MIT | 개발 전용 |
| @eslint-community/regexpp | 4.12.4 | MIT | 개발 전용 |
| @exodus/bytes | 1.16.0 | MIT | 개발 전용 |
| @floating-ui/core | 1.8.0 | MIT | 운영 |
| @floating-ui/dom | 1.8.0 | MIT | 운영 |
| @floating-ui/react-dom | 2.1.9 | MIT | 운영 |
| @floating-ui/utils | 0.2.12 | MIT | 운영 |
| @img/colour | 1.1.0 | MIT | 운영(선택) |
| @jridgewell/gen-mapping | 0.3.13 | MIT | 운영 |
| @jridgewell/remapping | 2.3.5 | MIT | 운영 |
| @jridgewell/resolve-uri | 3.1.3 | MIT | 운영 |
| @jridgewell/sourcemap-codec | 1.6.0 | MIT | 운영 |
| @jridgewell/trace-mapping | 0.3.31 | MIT | 운영 |
| @keyv/bigmap | 1.3.1 | MIT | 개발 전용 |
| @keyv/serialize | 1.1.1 | MIT | 개발 전용 |
| @napi-rs/canvas | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-android-arm64 | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-darwin-arm64 | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-darwin-x64 | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-linux-arm-gnueabihf | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-linux-arm64-gnu | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-linux-arm64-musl | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-linux-riscv64-gnu | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-linux-x64-gnu | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-linux-x64-musl | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-win32-arm64-msvc | 1.2.1 | MIT | 운영(선택) |
| @napi-rs/canvas-win32-x64-msvc | 1.2.1 | MIT | 운영(선택) |
| @next/env | 16.5.1 | MIT | 운영 |
| @next/eslint-plugin-next | 16.5.1 | MIT | 개발 전용 |
| @next/safe-image-optimization | 0.0.5 | MIT | 운영 |
| @next/safe-image-optimization-darwin-arm64 | 0.0.5 | MIT | 운영(선택) |
| @next/safe-image-optimization-darwin-x64 | 0.0.5 | MIT | 운영(선택) |
| @next/safe-image-optimization-freebsd-wasm | 0.0.5 | MIT | 운영(선택) |
| @next/safe-image-optimization-linux-arm64-gnu | 0.0.5 | MIT | 운영(선택) |
| @next/safe-image-optimization-linux-arm64-musl | 0.0.5 | MIT | 운영(선택) |
| @next/safe-image-optimization-linux-riscv64-gnu | 0.0.5 | MIT | 운영(선택) |
| @next/safe-image-optimization-linux-x64-gnu | 0.0.5 | MIT | 운영(선택) |
| @next/safe-image-optimization-linux-x64-musl | 0.0.5 | MIT | 운영(선택) |
| @next/safe-image-optimization-webcontainers-wasm | 0.0.5 | MIT | 운영(선택) |
| @next/safe-image-optimization-win32-arm64-msvc | 0.0.5 | MIT | 운영(선택) |
| @next/safe-image-optimization-win32-x64-msvc | 0.0.5 | MIT | 운영(선택) |
| @next/swc-darwin-arm64 | 16.5.1 | MIT | 운영(선택) |
| @next/swc-darwin-x64 | 16.5.1 | MIT | 운영(선택) |
| @next/swc-linux-arm64-gnu | 16.5.1 | MIT | 운영(선택) |
| @next/swc-linux-arm64-musl | 16.5.1 | MIT | 운영(선택) |
| @next/swc-linux-x64-gnu | 16.5.1 | MIT | 운영(선택) |
| @next/swc-linux-x64-musl | 16.5.1 | MIT | 운영(선택) |
| @next/swc-win32-arm64-msvc | 16.5.1 | MIT | 운영(선택) |
| @next/swc-win32-x64-msvc | 16.5.1 | MIT | 운영(선택) |
| @nodelib/fs.scandir | 2.1.5 | MIT | 운영 |
| @nodelib/fs.stat | 2.0.5 | MIT | 운영 |
| @nodelib/fs.walk | 1.2.8 | MIT | 운영 |
| @nolyfill/is-core-module | 1.0.39 | MIT | 개발 전용 |
| @oxc-project/types | 0.161.0 | MIT | 개발 전용 |
| @rolldown/binding-android-arm-eabi | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-android-arm64 | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-darwin-arm64 | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-darwin-x64 | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-freebsd-x64 | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-linux-arm-gnueabihf | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-linux-arm64-gnu | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-linux-arm64-musl | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-linux-ppc64-gnu | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-linux-s390x-gnu | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-linux-x64-gnu | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-linux-x64-musl | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-openharmony-arm64 | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-wasm32-wasi | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-win32-arm64-msvc | 1.4.0 | MIT | 개발 전용 |
| @rolldown/binding-win32-x64-msvc | 1.4.0 | MIT | 개발 전용 |
| @rolldown/pluginutils | 1.1.2 | MIT | 개발 전용 |
| @rtsao/scc | 1.1.0 | MIT | 개발 전용 |
| @sec-ant/readable-stream | 0.4.1 | MIT | 운영 |
| @shadcn/registry | 0.3.1 | MIT | 운영 |
| @sindresorhus/merge-streams | 4.0.0 | MIT | 운영 |
| @standard-schema/spec | 1.1.0 | MIT | 개발 전용 |
| @supabase/auth-js | 2.120.0 | MIT | 운영 |
| @supabase/functions-js | 2.120.0 | MIT | 운영 |
| @supabase/phoenix | 0.4.5 | MIT | 운영 |
| @supabase/postgrest-js | 2.120.0 | MIT | 운영 |
| @supabase/realtime-js | 2.120.0 | MIT | 운영 |
| @supabase/ssr | 0.12.7 | MIT | 운영 |
| @supabase/storage-js | 2.120.0 | MIT | 운영 |
| @supabase/supabase-js | 2.120.0 | MIT | 운영 |
| @tailwindcss/node | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-android-arm64 | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-darwin-arm64 | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-darwin-x64 | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-freebsd-x64 | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-linux-arm-gnueabihf | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-linux-arm64-gnu | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-linux-arm64-musl | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-linux-x64-gnu | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-linux-x64-musl | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-wasm32-wasi | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-win32-arm64-msvc | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/oxide-win32-x64-msvc | 4.3.3 | MIT | 개발 전용 |
| @tailwindcss/turbopack | 4.3.3 | MIT | 개발 전용 |
| @testing-library/dom | 10.4.2 | MIT | 개발 전용 |
| @testing-library/react | 16.3.3 | MIT | 개발 전용 |
| @testing-library/user-event | 14.6.15 | MIT | 개발 전용 |
| @ts-morph/common | 0.29.1 | MIT | 운영 |
| @types/aria-query | 5.0.4 | MIT | 개발 전용 |
| @types/chai | 5.2.3 | MIT | 개발 전용 |
| @types/deep-eql | 4.0.2 | MIT | 개발 전용 |
| @types/esrecurse | 4.3.1 | MIT | 개발 전용 |
| @types/estree | 1.0.11 | MIT | 개발 전용 |
| @types/json-schema | 7.0.15 | MIT | 개발 전용 |
| @types/json5 | 0.0.29 | MIT | 개발 전용 |
| @types/node | 20.19.43 | MIT | 개발 전용 |
| @types/react | 19.3.3 | MIT | 운영 |
| @types/react-dom | 19.3.0 | MIT | 개발 전용 |
| @types/validate-npm-package-name | 4.0.2 | MIT | 운영 |
| @typescript-eslint/eslint-plugin | 8.75.0 | MIT | 개발 전용 |
| @typescript-eslint/parser | 8.75.0 | MIT | 개발 전용 |
| @typescript-eslint/project-service | 8.75.0 | MIT | 개발 전용 |
| @typescript-eslint/scope-manager | 8.75.0 | MIT | 개발 전용 |
| @typescript-eslint/tsconfig-utils | 8.75.0 | MIT | 개발 전용 |
| @typescript-eslint/type-utils | 8.75.0 | MIT | 개발 전용 |
| @typescript-eslint/types | 8.75.0 | MIT | 개발 전용 |
| @typescript-eslint/typescript-estree | 8.75.0 | MIT | 개발 전용 |
| @typescript-eslint/utils | 8.75.0 | MIT | 개발 전용 |
| @typescript-eslint/visitor-keys | 8.75.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-android-arm-eabi | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-android-arm64 | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-darwin-arm64 | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-darwin-x64 | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-freebsd-x64 | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-arm-gnueabihf | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-arm-musleabihf | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-arm64-gnu | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-arm64-musl | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-loong64-gnu | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-loong64-musl | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-ppc64-gnu | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-riscv64-gnu | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-riscv64-musl | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-s390x-gnu | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-x64-gnu | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-linux-x64-musl | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-openharmony-arm64 | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-win32-arm64-msvc | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-win32-ia32-msvc | 1.13.0 | MIT | 개발 전용 |
| @unrs/resolver-binding-win32-x64-msvc | 1.13.0 | MIT | 개발 전용 |
| @vitest/expect | 4.1.12 | MIT | 개발 전용 |
| @vitest/mocker | 4.1.12 | MIT | 개발 전용 |
| @vitest/pretty-format | 4.1.12 | MIT | 개발 전용 |
| @vitest/runner | 4.1.12 | MIT | 개발 전용 |
| @vitest/snapshot | 4.1.12 | MIT | 개발 전용 |
| @vitest/spy | 4.1.12 | MIT | 개발 전용 |
| @vitest/utils | 4.1.12 | MIT | 개발 전용 |
| acorn | 8.19.0 | MIT | 개발 전용 |
| acorn-jsx | 5.3.2 | MIT | 개발 전용 |
| ajv | 6.15.0 | MIT | 개발 전용 |
| ajv | 8.20.0 | MIT | 운영 |
| ajv | 8.20.0 | MIT | 운영 |
| ajv-formats | 2.1.1 | MIT | 운영 |
| ansi-colors | 4.1.3 | MIT | 운영 |
| ansi-regex | 5.0.1 | MIT | 운영 |
| ansi-regex | 6.6.0 | MIT | 운영 |
| ansi-regex | 6.6.0 | MIT | 운영 |
| ansi-styles | 5.2.0 | MIT | 개발 전용 |
| array-buffer-byte-length | 1.0.2 | MIT | 개발 전용 |
| array-includes | 3.2.1 | MIT | 개발 전용 |
| array.prototype.findlast | 1.2.5 | MIT | 개발 전용 |
| array.prototype.findlastindex | 1.2.6 | MIT | 개발 전용 |
| array.prototype.flat | 1.3.3 | MIT | 개발 전용 |
| array.prototype.flatmap | 1.3.3 | MIT | 개발 전용 |
| array.prototype.tosorted | 1.1.4 | MIT | 개발 전용 |
| arraybuffer.prototype.slice | 1.0.4 | MIT | 개발 전용 |
| assertion-error | 2.0.1 | MIT | 개발 전용 |
| ast-types | 0.16.3 | MIT | 운영 |
| ast-types-flow | 0.0.8 | MIT | 개발 전용 |
| async-function | 1.0.0 | MIT | 개발 전용 |
| atomically | 1.7.0 | MIT | 운영 |
| available-typed-arrays | 1.0.7 | MIT | 개발 전용 |
| balanced-match | 1.0.2 | MIT | 개발 전용 |
| balanced-match | 4.0.4 | MIT | 운영 |
| bidi-js | 1.1.0 | MIT | 개발 전용 |
| brace-expansion | 1.1.22 | MIT | 개발 전용 |
| brace-expansion | 5.1.4 | MIT | 운영 |
| braces | 3.0.3 | MIT | 운영 |
| browserslist | 4.29.6 | MIT | 운영 |
| bundle-name | 4.1.1 | MIT | 운영 |
| cacheable | 2.5.0 | MIT | 개발 전용 |
| call-bind | 1.0.9 | MIT | 개발 전용 |
| call-bind-apply-helpers | 1.0.2 | MIT | 개발 전용 |
| call-bound | 1.0.4 | MIT | 개발 전용 |
| chai | 6.3.0 | MIT | 개발 전용 |
| chalk | 5.6.2 | MIT | 운영 |
| cli-cursor | 5.0.0 | MIT | 운영 |
| cli-spinners | 2.9.2 | MIT | 운영 |
| client-only | 0.0.1 | MIT | 운영 |
| clsx | 2.1.1 | MIT | 운영 |
| cn | 0.2.6 | MIT | 운영 |
| cn | 0.2.6 | MIT | 운영 |
| cn | 0.5.2 | MIT | 운영 |
| code-block-writer | 13.0.3 | MIT | 운영 |
| commander | 11.1.0 | MIT | 운영 |
| commander | 14.0.3 | MIT | 운영 |
| concat-map | 0.0.1 | MIT | 개발 전용 |
| conf | 10.2.0 | MIT | 운영 |
| convert-source-map | 2.0.0 | MIT | 운영 |
| cookie | 1.1.1 | MIT | 운영 |
| cross-spawn | 7.1.2 | MIT | 운영 |
| css-tree | 3.2.1 | MIT | 개발 전용 |
| csstype | 3.2.4 | MIT | 운영 |
| data-urls | 7.0.0 | MIT | 개발 전용 |
| data-view-buffer | 1.0.2 | MIT | 개발 전용 |
| data-view-byte-length | 1.0.2 | MIT | 개발 전용 |
| data-view-byte-offset | 1.0.1 | MIT | 개발 전용 |
| debounce-fn | 4.0.0 | MIT | 운영 |
| debug | 3.2.7 | MIT | 개발 전용 |
| debug | 3.2.7 | MIT | 개발 전용 |
| debug | 3.2.7 | MIT | 개발 전용 |
| debug | 4.4.3 | MIT | 운영 |
| decimal.js | 10.6.0 | MIT | 개발 전용 |
| dedent | 1.7.2 | MIT | 운영 |
| deep-is | 0.1.4 | MIT | 개발 전용 |
| deepmerge | 4.3.1 | MIT | 운영 |
| default-browser | 5.5.1 | MIT | 운영 |
| default-browser-id | 5.0.1 | MIT | 운영 |
| define-data-property | 1.1.4 | MIT | 개발 전용 |
| define-lazy-prop | 2.0.0 | MIT | 운영 |
| define-lazy-prop | 3.0.0 | MIT | 운영 |
| define-properties | 1.2.1 | MIT | 개발 전용 |
| dequal | 2.0.3 | MIT | 개발 전용 |
| dom-accessibility-api | 0.5.16 | MIT | 개발 전용 |
| dot-prop | 6.0.1 | MIT | 운영 |
| dunder-proto | 1.0.1 | MIT | 개발 전용 |
| emoji-regex | 10.6.0 | MIT | 운영 |
| emoji-regex | 9.2.2 | MIT | 개발 전용 |
| enhanced-resolve | 5.27.2 | MIT | 개발 전용 |
| enquirer | 2.4.1 | MIT | 운영 |
| env-paths | 2.2.1 | MIT | 운영 |
| es-abstract | 1.24.2 | MIT | 개발 전용 |
| es-abstract-get | 1.0.0 | MIT | 개발 전용 |
| es-define-property | 1.0.1 | MIT | 개발 전용 |
| es-errors | 1.3.0 | MIT | 개발 전용 |
| es-iterator-helpers | 1.4.0 | MIT | 개발 전용 |
| es-module-lexer | 2.3.2 | MIT | 개발 전용 |
| es-object-atoms | 1.1.2 | MIT | 개발 전용 |
| es-set-tostringtag | 2.1.0 | MIT | 개발 전용 |
| es-shim-unscopables | 1.1.0 | MIT | 개발 전용 |
| es-to-primitive | 1.3.4 | MIT | 개발 전용 |
| escalade | 3.2.0 | MIT | 운영 |
| escape-string-regexp | 4.0.0 | MIT | 개발 전용 |
| eslint | 10.16.0 | MIT | 개발 전용 |
| eslint-config-next | 16.5.1 | MIT | 개발 전용 |
| eslint-import-resolver-node | 0.3.10 | MIT | 개발 전용 |
| eslint-module-utils | 2.14.0 | MIT | 개발 전용 |
| eslint-plugin-import | 2.32.0 | MIT | 개발 전용 |
| eslint-plugin-jsx-a11y | 6.10.2 | MIT | 개발 전용 |
| eslint-plugin-react | 7.37.5 | MIT | 개발 전용 |
| eslint-plugin-react-hooks | 7.1.1 | MIT | 개발 전용 |
| estree-walker | 3.0.3 | MIT | 개발 전용 |
| execa | 5.1.1 | MIT | 운영 |
| execa | 9.6.1 | MIT | 운영 |
| fast-deep-equal | 3.1.3 | MIT | 운영 |
| fast-glob | 3.3.1 | MIT | 개발 전용 |
| fast-glob | 3.3.3 | MIT | 운영 |
| fast-glob | 3.3.3 | MIT | 운영 |
| fast-json-stable-stringify | 2.1.0 | MIT | 개발 전용 |
| fast-levenshtein | 2.0.6 | MIT | 개발 전용 |
| fdir | 6.5.0 | MIT | 운영 |
| fdir | 6.5.0 | MIT | 운영 |
| figures | 6.1.0 | MIT | 운영 |
| file-entry-cache | 11.1.5 | MIT | 개발 전용 |
| fill-range | 7.1.1 | MIT | 운영 |
| find-up | 3.0.0 | MIT | 운영 |
| find-up | 5.0.0 | MIT | 개발 전용 |
| flat-cache | 6.1.23 | MIT | 개발 전용 |
| for-each | 0.3.5 | MIT | 개발 전용 |
| fs-extra | 11.4.1 | MIT | 운영 |
| fsevents | 2.3.3 | MIT | 개발 전용 |
| function-bind | 1.1.2 | MIT | 개발 전용 |
| function.prototype.name | 1.2.0 | MIT | 개발 전용 |
| functions-have-names | 1.2.3 | MIT | 개발 전용 |
| fuzzysort | 3.1.0 | MIT | 운영 |
| generator-function | 2.0.1 | MIT | 개발 전용 |
| gensync | 1.0.0-beta.2 | MIT | 운영 |
| get-east-asian-width | 1.7.0 | MIT | 운영 |
| get-intrinsic | 1.3.0 | MIT | 개발 전용 |
| get-own-enumerable-keys | 1.0.0 | MIT | 운영 |
| get-proto | 1.0.1 | MIT | 개발 전용 |
| get-stream | 6.0.1 | MIT | 운영 |
| get-stream | 9.0.1 | MIT | 운영 |
| get-symbol-description | 1.1.0 | MIT | 개발 전용 |
| get-tsconfig | 4.14.7 | MIT | 개발 전용 |
| globals | 16.4.0 | MIT | 개발 전용 |
| globalthis | 1.0.4 | MIT | 개발 전용 |
| gopd | 1.2.0 | MIT | 개발 전용 |
| has-bigints | 1.1.0 | MIT | 개발 전용 |
| has-property-descriptors | 1.0.2 | MIT | 개발 전용 |
| has-proto | 1.2.0 | MIT | 개발 전용 |
| has-symbols | 1.1.0 | MIT | 개발 전용 |
| has-tostringtag | 1.0.2 | MIT | 개발 전용 |
| hashery | 1.5.1 | MIT | 개발 전용 |
| hasown | 2.0.4 | MIT | 개발 전용 |
| hermes-estree | 0.25.1 | MIT | 개발 전용 |
| hermes-parser | 0.25.1 | MIT | 개발 전용 |
| hookified | 1.15.1 | MIT | 개발 전용 |
| hookified | 2.2.0 | MIT | 개발 전용 |
| html-encoding-sniffer | 6.0.0 | MIT | 개발 전용 |
| iceberg-js | 0.8.1 | MIT | 운영 |
| ignore | 5.3.2 | MIT | 운영 |
| ignore | 7.0.17 | MIT | 개발 전용 |
| imurmurhash | 0.1.4 | MIT | 개발 전용 |
| internal-slot | 1.1.0 | MIT | 개발 전용 |
| ip-address | 10.7.7 | MIT | 운영 |
| is-array-buffer | 3.0.5 | MIT | 개발 전용 |
| is-async-function | 2.1.1 | MIT | 개발 전용 |
| is-bigint | 1.1.0 | MIT | 개발 전용 |
| is-boolean-object | 1.2.2 | MIT | 개발 전용 |
| is-bun-module | 2.0.0 | MIT | 개발 전용 |
| is-callable | 1.2.7 | MIT | 개발 전용 |
| is-core-module | 2.18.0 | MIT | 개발 전용 |
| is-data-view | 1.0.2 | MIT | 개발 전용 |
| is-date-object | 1.1.0 | MIT | 개발 전용 |
| is-docker | 2.2.1 | MIT | 운영 |
| is-docker | 3.0.0 | MIT | 운영 |
| is-document.all | 1.0.0 | MIT | 개발 전용 |
| is-extglob | 2.1.1 | MIT | 운영 |
| is-finalizationregistry | 1.1.1 | MIT | 개발 전용 |
| is-generator-function | 1.1.2 | MIT | 개발 전용 |
| is-glob | 4.0.3 | MIT | 운영 |
| is-in-ssh | 1.0.0 | MIT | 운영 |
| is-inside-container | 1.0.0 | MIT | 운영 |
| is-interactive | 2.0.0 | MIT | 운영 |
| is-map | 2.0.3 | MIT | 개발 전용 |
| is-negative-zero | 2.0.3 | MIT | 개발 전용 |
| is-number | 7.0.0 | MIT | 운영 |
| is-number-object | 1.1.1 | MIT | 개발 전용 |
| is-obj | 2.0.0 | MIT | 운영 |
| is-obj | 3.0.0 | MIT | 운영 |
| is-plain-obj | 4.1.0 | MIT | 운영 |
| is-potential-custom-element-name | 1.0.1 | MIT | 개발 전용 |
| is-regex | 1.2.1 | MIT | 개발 전용 |
| is-regexp | 3.1.0 | MIT | 운영 |
| is-set | 2.0.3 | MIT | 개발 전용 |
| is-shared-array-buffer | 1.0.4 | MIT | 개발 전용 |
| is-stream | 2.0.1 | MIT | 운영 |
| is-stream | 4.0.1 | MIT | 운영 |
| is-string | 1.1.1 | MIT | 개발 전용 |
| is-symbol | 1.1.1 | MIT | 개발 전용 |
| is-typed-array | 1.1.15 | MIT | 개발 전용 |
| is-unicode-supported | 1.3.0 | MIT | 운영 |
| is-unicode-supported | 2.1.0 | MIT | 운영 |
| is-weakmap | 2.0.2 | MIT | 개발 전용 |
| is-weakref | 1.1.1 | MIT | 개발 전용 |
| is-weakset | 2.0.4 | MIT | 개발 전용 |
| is-wsl | 2.2.0 | MIT | 운영 |
| is-wsl | 3.1.1 | MIT | 운영 |
| isarray | 2.0.5 | MIT | 개발 전용 |
| iterator.prototype | 1.1.5 | MIT | 개발 전용 |
| jiti | 2.7.0 | MIT | 개발 전용 |
| js-tokens | 4.0.0 | MIT | 운영 |
| jsdom | 29.1.1 | MIT | 개발 전용 |
| jsesc | 3.1.0 | MIT | 운영 |
| json-schema-traverse | 0.4.1 | MIT | 개발 전용 |
| json-schema-traverse | 1.0.0 | MIT | 운영 |
| json-schema-traverse | 1.0.0 | MIT | 운영 |
| json-stable-stringify-without-jsonify | 1.0.1 | MIT | 개발 전용 |
| json5 | 1.0.2 | MIT | 개발 전용 |
| json5 | 2.2.3 | MIT | 운영 |
| jsonfile | 6.2.1 | MIT | 운영 |
| jsx-ast-utils | 3.3.5 | MIT | 개발 전용 |
| keyv | 5.6.0 | MIT | 개발 전용 |
| kleur | 3.0.3 | MIT | 운영 |
| kleur | 4.1.5 | MIT | 운영 |
| language-tags | 1.0.9 | MIT | 개발 전용 |
| levn | 0.4.1 | MIT | 개발 전용 |
| locate-path | 3.0.0 | MIT | 운영 |
| locate-path | 6.0.0 | MIT | 개발 전용 |
| log-symbols | 6.0.0 | MIT | 운영 |
| loose-envify | 1.4.0 | MIT | 개발 전용 |
| lz-string | 1.5.0 | MIT | 개발 전용 |
| magic-string | 0.30.21 | MIT | 개발 전용 |
| math-intrinsics | 1.1.0 | MIT | 개발 전용 |
| merge-stream | 2.0.0 | MIT | 운영 |
| merge2 | 1.4.1 | MIT | 운영 |
| micromatch | 4.0.8 | MIT | 운영 |
| mimic-fn | 2.1.0 | MIT | 운영 |
| mimic-fn | 3.1.0 | MIT | 운영 |
| mimic-function | 5.0.1 | MIT | 운영 |
| minimist | 1.2.8 | MIT | 운영 |
| ms | 2.1.3 | MIT | 운영 |
| nanoid | 3.3.20 | MIT | 운영 |
| napi-postinstall | 0.3.8 | MIT | 개발 전용 |
| napi-windows-process-start-time | 0.1.0 | MIT | 개발 전용 |
| natural-compare | 1.4.0 | MIT | 개발 전용 |
| next | 16.5.1 | MIT | 운영 |
| node-exports-info | 1.6.2 | MIT | 개발 전용 |
| node-releases | 2.0.69 | MIT | 운영 |
| npm-run-path | 4.0.1 | MIT | 운영 |
| npm-run-path | 6.0.0 | MIT | 운영 |
| object-assign | 4.1.1 | MIT | 개발 전용 |
| object-inspect | 1.14.0 | MIT | 개발 전용 |
| object-keys | 1.1.1 | MIT | 개발 전용 |
| object-treeify | 1.1.33 | MIT | 운영 |
| object.assign | 4.1.7 | MIT | 개발 전용 |
| object.entries | 1.1.9 | MIT | 개발 전용 |
| object.fromentries | 2.0.8 | MIT | 개발 전용 |
| object.groupby | 1.0.3 | MIT | 개발 전용 |
| object.values | 1.2.1 | MIT | 개발 전용 |
| obug | 2.2.1 | MIT | 개발 전용 |
| onetime | 5.1.2 | MIT | 운영 |
| onetime | 7.0.0 | MIT | 운영 |
| open | 11.0.4 | MIT | 운영 |
| open | 8.4.2 | MIT | 운영 |
| optionator | 0.9.4 | MIT | 개발 전용 |
| ora | 8.2.0 | MIT | 운영 |
| own-keys | 1.0.2 | MIT | 개발 전용 |
| p-limit | 2.3.0 | MIT | 운영 |
| p-limit | 3.1.0 | MIT | 개발 전용 |
| p-locate | 3.0.0 | MIT | 운영 |
| p-locate | 5.0.0 | MIT | 개발 전용 |
| p-try | 2.2.0 | MIT | 운영 |
| parse-ms | 4.0.0 | MIT | 운영 |
| parse5 | 8.1.1 | MIT | 개발 전용 |
| path-browserify | 1.0.1 | MIT | 운영 |
| path-exists | 3.0.0 | MIT | 운영 |
| path-exists | 4.0.0 | MIT | 개발 전용 |
| path-key | 3.1.1 | MIT | 운영 |
| path-key | 4.0.0 | MIT | 운영 |
| path-parse | 1.0.7 | MIT | 개발 전용 |
| pathe | 2.0.3 | MIT | 개발 전용 |
| picomatch | 2.3.2 | MIT | 운영 |
| picomatch | 4.0.7 | MIT | 운영 |
| picomatch | 4.0.7 | MIT | 운영 |
| picomatch | 4.0.7 | MIT | 개발 전용 |
| picomatch | 4.0.7 | MIT | 개발 전용 |
| pkg-up | 3.1.0 | MIT | 운영 |
| possible-typed-array-names | 1.1.0 | MIT | 개발 전용 |
| postcss | 8.5.23 | MIT | 운영 |
| postcss | 8.5.34 | MIT | 개발 전용 |
| postcss-selector-parser | 7.2.1 | MIT | 운영 |
| powershell-utils | 0.2.1 | MIT | 운영 |
| prelude-ls | 1.2.1 | MIT | 개발 전용 |
| pretty-format | 27.5.1 | MIT | 개발 전용 |
| pretty-ms | 9.3.1 | MIT | 운영 |
| prompts | 2.4.2 | MIT | 운영 |
| prop-types | 15.8.1 | MIT | 개발 전용 |
| punycode | 2.3.1 | MIT | 개발 전용 |
| qified | 0.10.1 | MIT | 개발 전용 |
| queue-microtask | 1.2.3 | MIT | 운영 |
| react | 19.3.1 | MIT | 운영 |
| react-dom | 19.3.1 | MIT | 운영 |
| react-is | 16.13.1 | MIT | 개발 전용 |
| react-is | 17.0.2 | MIT | 개발 전용 |
| recast | 0.23.21 | MIT | 운영 |
| reflect.getprototypeof | 1.0.10 | MIT | 개발 전용 |
| regexp.prototype.flags | 1.5.4 | MIT | 개발 전용 |
| require-from-string | 2.0.2 | MIT | 운영 |
| reselect | 5.3.0 | MIT | 운영 |
| resolve | 2.0.0-next.7 | MIT | 개발 전용 |
| resolve-pkg-maps | 1.0.0 | MIT | 개발 전용 |
| restore-cursor | 5.1.0 | MIT | 운영 |
| reusify | 1.1.0 | MIT | 운영 |
| rolldown | 1.4.0 | MIT | 개발 전용 |
| run-applescript | 7.1.0 | MIT | 운영 |
| run-parallel | 1.2.0 | MIT | 운영 |
| safe-array-concat | 1.1.4 | MIT | 개발 전용 |
| safe-push-apply | 1.0.0 | MIT | 개발 전용 |
| safe-regex-test | 1.1.0 | MIT | 개발 전용 |
| scheduler | 0.28.0 | MIT | 운영 |
| set-function-length | 1.2.2 | MIT | 개발 전용 |
| set-function-name | 2.0.2 | MIT | 개발 전용 |
| set-proto | 1.0.0 | MIT | 개발 전용 |
| shadcn | 4.24.1 | MIT | 운영 |
| shebang-command | 2.0.0 | MIT | 운영 |
| shebang-regex | 3.0.0 | MIT | 운영 |
| side-channel | 1.1.1 | MIT | 개발 전용 |
| side-channel-list | 1.0.1 | MIT | 개발 전용 |
| side-channel-map | 1.0.1 | MIT | 개발 전용 |
| side-channel-weakmap | 1.0.2 | MIT | 개발 전용 |
| sisteransi | 1.0.5 | MIT | 운영 |
| smart-buffer | 4.2.0 | MIT | 운영 |
| socks | 2.8.11 | MIT | 운영 |
| stable-hash | 0.0.5 | MIT | 개발 전용 |
| stackback | 0.0.2 | MIT | 개발 전용 |
| std-env | 4.3.0 | MIT | 개발 전용 |
| stdin-discarder | 0.2.2 | MIT | 운영 |
| stop-iteration-iterator | 1.1.0 | MIT | 개발 전용 |
| string-width | 7.2.0 | MIT | 운영 |
| string.prototype.includes | 2.0.1 | MIT | 개발 전용 |
| string.prototype.matchall | 4.1.0 | MIT | 개발 전용 |
| string.prototype.repeat | 1.0.0 | MIT | 개발 전용 |
| string.prototype.trim | 1.2.11 | MIT | 개발 전용 |
| string.prototype.trimend | 1.0.10 | MIT | 개발 전용 |
| string.prototype.trimstart | 1.0.8 | MIT | 개발 전용 |
| strip-ansi | 6.0.1 | MIT | 운영 |
| strip-ansi | 7.2.0 | MIT | 운영 |
| strip-ansi | 7.2.0 | MIT | 운영 |
| strip-bom | 3.0.0 | MIT | 운영 |
| strip-final-newline | 2.0.0 | MIT | 운영 |
| strip-final-newline | 4.0.0 | MIT | 운영 |
| styled-jsx | 5.1.6 | MIT | 운영 |
| supports-preserve-symlinks-flag | 1.0.0 | MIT | 개발 전용 |
| symbol-tree | 3.2.4 | MIT | 개발 전용 |
| systeminformation | 5.33.33 | MIT | 운영 |
| tailwindcss | 4.3.3 | MIT | 개발 전용 |
| tapable | 2.3.6 | MIT | 개발 전용 |
| tiny-invariant | 1.3.3 | MIT | 운영 |
| tinybench | 2.9.0 | MIT | 개발 전용 |
| tinyexec | 1.5.1 | MIT | 개발 전용 |
| tinyglobby | 0.2.17 | MIT | 운영 |
| tinyrainbow | 3.2.1 | MIT | 개발 전용 |
| tldts | 7.6.6 | MIT | 개발 전용 |
| tldts-core | 7.6.6 | MIT | 개발 전용 |
| to-regex-range | 5.0.1 | MIT | 운영 |
| tr46 | 6.0.0 | MIT | 개발 전용 |
| ts-api-utils | 2.5.0 | MIT | 개발 전용 |
| ts-morph | 28.0.0 | MIT | 운영 |
| tsconfig-paths | 3.15.0 | MIT | 개발 전용 |
| tsconfig-paths | 4.2.0 | MIT | 운영 |
| tsconfig-paths | 4.2.0 | MIT | 운영 |
| tw-animate-css | 1.4.0 | MIT | 운영 |
| type-check | 0.4.0 | MIT | 개발 전용 |
| typed-array-buffer | 1.0.3 | MIT | 개발 전용 |
| typed-array-byte-length | 1.0.3 | MIT | 개발 전용 |
| typed-array-byte-offset | 1.0.5 | MIT | 개발 전용 |
| typed-array-length | 1.0.8 | MIT | 개발 전용 |
| typescript-eslint | 8.75.0 | MIT | 개발 전용 |
| unbox-primitive | 1.1.0 | MIT | 개발 전용 |
| undici | 7.30.5 | MIT | 운영 |
| undici-types | 6.21.0 | MIT | 개발 전용 |
| unicorn-magic | 0.3.0 | MIT | 운영 |
| universalify | 2.0.1 | MIT | 운영 |
| unrs-resolver | 1.13.0 | MIT | 개발 전용 |
| update-browserslist-db | 1.4.0 | MIT | 운영 |
| use-sync-external-store | 1.7.0 | MIT | 운영 |
| util-deprecate | 1.0.2 | MIT | 운영 |
| vite | 8.4.2 | MIT | 개발 전용 |
| vitest | 4.1.12 | MIT | 개발 전용 |
| w3c-xmlserializer | 5.0.0 | MIT | 개발 전용 |
| whatwg-mimetype | 5.0.0 | MIT | 개발 전용 |
| whatwg-url | 16.0.1 | MIT | 개발 전용 |
| which-boxed-primitive | 1.1.1 | MIT | 개발 전용 |
| which-builtin-type | 1.2.1 | MIT | 개발 전용 |
| which-collection | 1.0.2 | MIT | 개발 전용 |
| which-typed-array | 1.1.24 | MIT | 개발 전용 |
| why-is-node-running | 2.3.0 | MIT | 개발 전용 |
| word-wrap | 1.2.5 | MIT | 개발 전용 |
| wsl-utils | 1.0.1 | MIT | 운영 |
| xmlchars | 2.2.0 | MIT | 개발 전용 |
| yocto-queue | 0.1.0 | MIT | 개발 전용 |
| yocto-spinner | 1.2.2 | MIT | 운영 |
| yoctocolors | 2.2.0 | MIT | 운영 |
| zod | 4.6.7 | MIT | 운영 |
| zod-validation-error | 4.0.2 | MIT | 개발 전용 |
| @csstools/color-helpers | 6.1.3 | MIT-0 | 개발 전용 |
| @csstools/css-syntax-patches-for-csstree | 1.1.17 | MIT-0 | 개발 전용 |
| axe-core | 4.14.1 | MPL-2.0 | 개발 전용 |
| lightningcss | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-android-arm64 | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-android-arm64 | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-darwin-arm64 | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-darwin-arm64 | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-darwin-x64 | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-darwin-x64 | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-freebsd-x64 | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-freebsd-x64 | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-linux-arm-gnueabihf | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-linux-arm-gnueabihf | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-linux-arm64-gnu | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-linux-arm64-gnu | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-linux-arm64-musl | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-linux-arm64-musl | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-linux-x64-gnu | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-linux-x64-gnu | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-linux-x64-musl | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-linux-x64-musl | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-win32-arm64-msvc | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-win32-arm64-msvc | 1.33.0 | MPL-2.0 | 개발 전용 |
| lightningcss-win32-x64-msvc | 1.32.0 | MPL-2.0 | 개발 전용 |
| lightningcss-win32-x64-msvc | 1.33.0 | MPL-2.0 | 개발 전용 |

</details>
