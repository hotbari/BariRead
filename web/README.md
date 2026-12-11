# BariRead Web

BariRead(AI 원서 독서·언어 학습 플랫폼)의 웹 프런트엔드. Next.js(App Router) · React · TypeScript · Tailwind CSS · shadcn/ui, 인증은 Supabase Auth. 제품 명세는 저장소 루트의 `PRD.md`를 따른다.

현재 범위: 이메일 가입·로그인·로그아웃, 보호 경로 리다이렉트, 반응형 앱 셸, `/login` · 홈(`/`) 화면, 문서 등록·목록(`/documents`), 독서 화면(`/documents/[id]`: 웹 아티클 본문, PDF.js 원문 뷰어, 마지막 독서 위치 저장·복원), 백엔드 호출용 API 클라이언트.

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
| `npm test` | Vitest 단위 테스트 (Supabase는 모킹) |

## 구조

| 경로 | 역할 |
|---|---|
| `proxy.ts` | 보호 경로 접근 제어. 비로그인이면 `/login`으로, 로그인 상태로 `/login`에 오면 `/`로 보낸다. (Next.js 16에서 `middleware`는 `proxy`로 이름이 바뀌었다.) |
| `app/login` | 로그인·회원가입 화면 |
| `app/(app)` | 앱 셸(PC 좌측 내비게이션 / 모바일 하단 탭)과 홈·문서 목록·독서 화면 |
| `components/documents` | 문서 등록 폼(PDF 업로드·URL 입력), 목록, 행(제목 수정·삭제 확인) |
| `components/reader` | 독서 화면: `ReaderView`(문서 상태별 분기), `WebReader`(세그먼트 본문), `PdfReader`(PDF.js 캔버스+텍스트 레이어), 빈 상태, 하단 진행률 |
| `hooks/` | `useVisiblePolling`(처리 중일 때만 주기 갱신, 탭이 숨겨지면 중지), `useReadingProgress`(독서 세션 1회 생성, 위치 디바운스 저장·복원) |
| `lib/pdfjs.ts` | `pdfjs-dist`를 브라우저에서만 동적으로 불러오고 worker를 번들러가 내보내는 파일 URL로 지정 |
| `lib/reading-scroll.ts` | 스크롤 위치 ↔ (세그먼트 인덱스, 세그먼트 내 비율) 변환 |
| `lib/document-display.ts` | 상태·종류 라벨, 등록 오류 문구 |
| `components/auth` | 로그인 폼, 로그아웃 버튼 |
| `components/layout/app-nav.tsx` | `SideNav`, `BottomNav` |
| `lib/supabase/client.ts` | 브라우저용 Supabase 클라이언트 |
| `lib/api/client.ts` | `apiFetch(path)`: 현재 세션의 access token을 `Authorization: Bearer`로 붙여 `NEXT_PUBLIC_API_BASE_URL/api/v1{path}`를 호출한다(204는 `undefined`). `apiRequest`는 같은 호출의 Response판(PDF 바이트용). 실패 응답은 `ApiError(status, message, body)`로 던진다. |
| `lib/api/documents.ts` | 문서 등록(`createPdfDocument` multipart / `createWebDocument` JSON)·목록·상세·수정·삭제·세그먼트·PDF 원본. 등록의 409·413·415는 각각 `DuplicateDocumentError`(기존 문서 id 포함)·`FileTooLargeError`·`UnsupportedDocumentError`로 구분한다. |
| `lib/api/reading.ts` | 독서 세션 생성·갱신, `reading-position` 조회, `last_position` JSON 형식 |
| `tests/` | Vitest + Testing Library |

백엔드 계약의 원본은 `backend/openapi.json`이다. 이 화면들이 쓰는 엔드포인트: `POST/GET /documents`, `GET/PATCH/DELETE /documents/{id}`, `GET /documents/{id}/segments`, `GET /documents/{id}/file`, `GET /documents/{id}/reading-position`, `POST /reading-sessions`, `PATCH /reading-sessions/{id}`.

## 독서 화면 동작

- 웹 아티클: 세그먼트(`original_text`)를 500개씩 끝까지 받아 세그먼트 단위로 표시한다. 번역문으로 바꾸지 않는다.
- PDF: `/file`을 내려받아 PDF.js로 한 페이지씩 캔버스에 그리고, 텍스트 레이어를 얹어 글자를 선택할 수 있다. 본문 추출 status(UPLOADED 등)와 무관하게 원본이 있으면 표시한다.
- 본문이 없으면 문서 status(UPLOADED·PROCESSING·FAILED·READY)에 맞는 안내를 보여 주고, 처리 중이면 5초마다 문서 상태를 다시 읽는다.
- 마지막 위치(`last_position`): 웹 `{"type":"web","segment_index":n,"offset_ratio":0~1}`, PDF `{"type":"pdf","page":n}`. 문서를 열 때 독서 세션을 한 번 만들고(POST) 이후 같은 세션에 PATCH한다. 위치는 1.5초 디바운스로 저장하며, 탭이 숨겨지거나 화면을 떠날 때 대기 중인 위치를 바로 저장한다.
- 레이아웃(PRD 4.2): PC는 좌측 문서 정보 + 중앙 원문 + 하단 진행률·페이지 이동, 모바일은 원문 + 하단 진행률(하단 탭 위). 우측 분석 패널 자리는 Week 3에서 채운다.
