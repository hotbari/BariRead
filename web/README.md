# BariRead Web

BariRead(AI 원서 독서·언어 학습 플랫폼)의 웹 프런트엔드. Next.js(App Router) · React · TypeScript · Tailwind CSS · shadcn/ui, 인증은 Supabase Auth. 제품 명세는 저장소 루트의 `PRD.md`를 따른다.

현재 범위: 이메일 가입·로그인·로그아웃, 보호 경로 리다이렉트, 반응형 앱 셸, `/login` · 홈(`/`) 화면, 문서 등록·목록(`/documents`), 독서 화면(`/documents/[id]`: 웹 아티클 본문, PDF.js 원문 뷰어, 마지막 독서 위치 저장·복원, 선택 영역 단어·문장·문단 분석 패널, 문단별 전체 번역 토글), 백엔드 호출용 API 클라이언트.

## 실행

```bash
cp .env.example .env.local   # 값을 채운다
npm install
npm run dev                  # http://localhost:3000
```

| 환경 변수 | 설명 |
|---|---|
| `NEXT_PUBLIC_SUPABASE_URL` | Supabase 프로젝트 URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon key |
| `NEXT_PUBLIC_API_BASE_URL` | FastAPI 백엔드 주소 (기본 `http://localhost:8000`) |

`NEXT_PUBLIC_*` 값은 빌드 시점에 번들에 들어간다. 값이 비어 있어도 `npm run build`는 성공하지만, 이 경우 모든 요청이 비로그인으로 처리되어 `/login`만 열린다.

## 스크립트

| 명령 | 설명 |
|---|---|
| `npm run dev` | 개발 서버 |
| `npm run build` / `npm start` | 프로덕션 빌드 / 실행 |
| `npm run lint` | ESLint |
| `npm test` | Vitest 단위 테스트 (Supabase·백엔드 API는 모킹). 선택 변환·분류, API 오류 매핑, 요청 취소, 패널 상태, 전체 번역 폴링·토글을 다룬다. 독서 화면 컴포넌트 테스트는 `tests/reader-harness.tsx`의 하네스로 `ReaderView`가 내려 주는 props를 대신한다. |

## 구조

| 경로 | 역할 |
|---|---|
| `proxy.ts` | 보호 경로 접근 제어. 비로그인이면 `/login`으로, 로그인 상태로 `/login`에 오면 `/`로 보낸다. (Next.js 16에서 `middleware`는 `proxy`로 이름이 바뀌었다.) |
| `app/login` | 로그인·회원가입 화면 |
| `app/(app)` | 앱 셸(PC 좌측 내비게이션 / 모바일 하단 탭)과 홈·문서 목록·독서 화면 |
| `components/documents` | 문서 등록 폼(PDF 업로드·URL 입력), 목록, 행(제목 수정·삭제 확인) |
| `components/reader` | 독서 화면: `ReaderView`(문서 상태별 분기, 세그먼트·분석·전체 번역 상태를 한곳에서 쥐고 아래로 내려 준다), `WebReader`(세그먼트 본문), `PdfReader`(PDF.js 캔버스+텍스트 레이어, 페이지 아래 문단 번역 목록), `SelectionActions`(선택 아래 액션 바), `AnalysisPanel`·`analysis-results`(PC 우측 패널 / 모바일 하단 시트와 단어·문장·번역 결과), `TranslationToolbar`·`SegmentTranslation`(전체 번역 버튼·진행 안내·문단별 번역), 빈 상태, 하단 진행률 |
| `hooks/` | `useVisiblePolling`(처리 중일 때만 주기 갱신, 탭이 숨겨지면 중지), `useReadingProgress`(독서 세션 1회 생성, 위치 디바운스 저장·복원), `useSegments`(세그먼트 500개씩 끝까지 읽기·무음 재읽기), `useTextSelection`(`selectionchange`로 선택 감지), `useAnalysis`(요청 취소·오래된 응답 무시·진행 중 중복 무시), `useFullTranslation`(상태 읽기·3초 폴링·보이기/숨기기), `useAiUsage`, `useIsPast` |
| `lib/pdfjs.ts` | `pdfjs-dist`를 브라우저에서만 동적으로 불러오고 worker를 번들러가 내보내는 파일 URL로 지정 |
| `lib/reading-scroll.ts` | 스크롤 위치 ↔ (세그먼트 인덱스, 세그먼트 내 비율) 변환 |
| `lib/document-display.ts` | 상태·종류 라벨, 등록 오류 문구 |
| `lib/text-offsets.ts` | UTF-16 인덱스 → 코드 포인트 인덱스 변환. 서버 오프셋은 파이썬 코드 포인트 기준이므로 서버로 보내는 오프셋은 모두 여기서 바꾼다. |
| `lib/selection.ts`, `lib/selection-dom.ts` | 선택 분류(단어·문장·문단), 앞뒤 공백 제거와 오프셋 계산, 웹 본문·PDF 텍스트 레이어의 `Range` → (세그먼트, 오프셋) 변환 |
| `lib/format-time.ts` | 한도 초기화 같은 시각의 한국어 표기 |
| `components/auth` | 로그인 폼, 로그아웃 버튼 |
| `components/layout/app-nav.tsx` | `SideNav`, `BottomNav` |
| `lib/supabase/client.ts` | 브라우저용 Supabase 클라이언트 |
| `lib/api/client.ts` | `apiFetch(path)`: 현재 세션의 access token을 `Authorization: Bearer`로 붙여 `NEXT_PUBLIC_API_BASE_URL/api/v1{path}`를 호출한다(204는 `undefined`). `apiRequest`는 같은 호출의 Response판(PDF 바이트용). 실패 응답은 `ApiError(status, message, body)`로 던진다. |
| `lib/api/documents.ts` | 문서 등록(`createPdfDocument` multipart / `createWebDocument` JSON)·목록·상세·수정·삭제·세그먼트·PDF 원본. 등록의 409·413·415는 각각 `DuplicateDocumentError`(기존 문서 id 포함)·`FileTooLargeError`·`UnsupportedDocumentError`로 구분한다. |
| `lib/api/reading.ts` | 독서 세션 생성·갱신, `reading-position` 조회, `last_position` JSON 형식 |
| `lib/api/ai.ts` | 단어·문장 분석, `GET /ai/usage`, AI 오류 클래스. `ApiError.retryAfter`는 `Retry-After`(초). 코드별로 `AiRefusedError`(422)·`AiInvalidResponseError`·`AiProviderError`(502)·`AiUnavailableError`·`AiBusyError`(503)·`AiTimeoutError`(504)·`AiDailyLimitError`(429, `resetsAt` 보존)와 선택 오류 `SelectionNotFoundError`(404)·`DocumentNotReadyError`(409)·`SelectionTooLongError`(413)·`SelectionMismatchError`(422)로 나누고 `message`는 한국어 문구다. `describeAiError`가 화면용 문구·재시도 가능 여부를 만든다. |
| `lib/api/translations.ts` | 선택 영역 번역(`POST /translations`), 번역 목록, 전체 번역 요청(`POST /translations/full`, 202)·진행 상태 |
| `tests/` | Vitest + Testing Library |

백엔드 계약의 원본은 `backend/openapi.json`이다. 이 화면들이 쓰는 엔드포인트: `POST/GET /documents`, `GET/PATCH/DELETE /documents/{id}`, `GET /documents/{id}/segments`, `GET /documents/{id}/file`, `GET /documents/{id}/reading-position`, `POST /reading-sessions`, `PATCH /reading-sessions/{id}`, `POST /ai/word-analysis`, `POST /ai/sentence-analysis`, `GET /ai/usage`, `POST /translations`, `POST /translations/full`, `GET /translations/full/{id}`.

## 독서 화면 동작

- 웹 아티클: 세그먼트(`original_text`)를 500개씩 끝까지 받아 세그먼트 단위로 표시한다. 번역문으로 바꾸지 않는다.
- PDF: `/file`을 내려받아 PDF.js로 한 페이지씩 캔버스에 그리고, 텍스트 레이어를 얹어 글자를 선택할 수 있다. 본문 추출 status(UPLOADED 등)와 무관하게 원본이 있으면 표시한다.
- 본문이 없으면 문서 status(UPLOADED·PROCESSING·FAILED·READY)에 맞는 안내를 보여 주고, 처리 중이면 5초마다 문서 상태를 다시 읽는다.
- 마지막 위치(`last_position`): 웹 `{"type":"web","segment_index":n,"offset_ratio":0~1}`, PDF `{"type":"pdf","page":n}`. 문서를 열 때 독서 세션을 한 번 만들고(POST) 이후 같은 세션에 PATCH한다. 위치는 1.5초 디바운스로 저장하며, 탭이 숨겨지거나 화면을 떠날 때 대기 중인 위치를 바로 저장한다.
- 레이아웃(PRD 4.2): 상단에 문서 정보와 전체 번역 컨트롤. PC(lg 이상)는 중앙 원문 + 우측 분석 패널 + 하단 진행률·페이지 이동(좌측 목차는 아직 없다), 모바일은 원문 + 하단 진행률(하단 탭 위)이고 분석 패널은 하단 시트(화면 높이의 45%까지)로 뜬다.

### 선택 영역 분석

- 드래그(터치는 길게 눌러 선택)하면 선택 아래에 액션 바만 뜨고, 누를 때만 AI를 호출한다. 단어(공백 없는 64자 이하) → "단어 분석", 한 문장(1000자 이하) → "문장 분석"·"번역", 그 밖(여러 문장·더 긴 글·여러 문단에 걸친 선택) → 문단으로 보고 "번역"만 제공한다(문단 분석 API는 아직 없다). 글자·숫자가 없는 선택은 무시한다.
- 요청은 문서·세그먼트·선택 글·오프셋만 보낸다(앞뒤 문장 문맥은 서버가 만든다). 오프셋은 세그먼트 `original_text`의 코드 포인트 기준이고, 선택 글은 앞뒤 공백을 잘라 `original_text[start:end]`와 정확히 같게 보낸다.
- 여러 세그먼트에 걸친 선택은 첫 세그먼트의 선택 부분으로 제한하고 액션 바에 안내한다(API가 세그먼트 하나만 받는다).
- PDF는 텍스트 레이어에서 고른 글을 현재 페이지의 세그먼트(`page_number`)에서 공백을 정규화해 찾아 위치를 정한다. 같은 글이 여러 번 나오면 레이어 안의 위치 비율이 가장 가까운 것을 쓰고, 찾지 못하면(하이픈으로 끊긴 단어, 다른 페이지에 이어지는 문단 등) 액션 바를 띄우지 않는다.
- 패널: 로딩, 코드별 오류 문구(재시도할 수 있으면 "다시 시도", `Retry-After`는 안내), 한도 초과(429)는 초기화 시각을 보여 주고 그때까지 버튼 비활성, AI가 거부한 선택은 재시도 없음. 모든 AI 결과에 "AI가 생성한 설명" 안내, 어원이 불확실하면 "불확실" 표시. 새 요청은 이전 요청을 취소하고 오래된 응답은 버린다. 닫기(X, Esc)는 진행 중 요청을 취소하고 브라우저의 선택은 그대로 둔다. 모바일 시트가 선택을 가리면 선택이 시트 위로 보이게 스크롤하고, 닫을 때 그 사이 직접 스크롤하지 않았다면 원래 위치로 돌려 놓는다.

### 전체 번역

- 기본은 원문만 보인다. 문서를 열 때는 진행 상태(`GET /translations/full/{id}`)만 읽고 번역은 요청하지 않는다. 아직 번역한 적 없는 문서에서 "전체 번역"을 눌렀을 때만 `POST /translations/full`을 보내고, 이미 번역된 문서는 버튼이 "번역 보기"로 바뀌어 요청 없이 저장된 번역만 보여 준다. 숨겨도 번역은 서버에 남는다.
- RUNNING인 동안 3초마다 진행을 읽고(탭이 숨겨지면 중지, 끝나면 중지) 번역된 문단 수가 늘면 세그먼트를 다시 읽어 그 문단 아래에 번역을 붙인다. 번역이 있는 문단마다 "번역 보기/닫기"가 있다.
- PAUSED(한도 초과면 초기화 시각 안내, 그때까지 "이어서 번역" 비활성)·STALLED는 "이어서 번역", 실패 문단은 문단별 "다시 시도"(`segment_ids`)와 "실패한 N개 문단 다시 번역"(`retry_failed`).
- PDF는 캔버스라 문단 사이에 번역을 끼울 수 없으므로 현재 페이지 아래에 그 페이지 문단(원문 + 번역) 목록을 둔다. 번역이 하나도 없고 전체 번역이 꺼져 있으면 이 목록은 나타나지 않는다.
