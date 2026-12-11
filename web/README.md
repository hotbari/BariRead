# BariRead Web

BariRead(AI 원서 독서·언어 학습 플랫폼)의 웹 프런트엔드. Next.js(App Router) · React · TypeScript · Tailwind CSS · shadcn/ui, 인증은 Supabase Auth. 제품 명세는 저장소 루트의 `PRD.md`를 따른다.

현재 범위(Week 1 기반): 이메일 가입·로그인·로그아웃, 보호 경로 리다이렉트, 반응형 앱 셸, `/login` · 홈(`/`) · 문서 목록(`/documents`, 빈 상태) 화면, 백엔드 호출용 API 클라이언트.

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
| `app/(app)` | 앱 셸(PC 좌측 내비게이션 / 모바일 하단 탭)과 홈·문서 목록 |
| `components/auth` | 로그인 폼, 로그아웃 버튼 |
| `components/layout/app-nav.tsx` | `SideNav`, `BottomNav` |
| `lib/supabase/client.ts` | 브라우저용 Supabase 클라이언트 |
| `lib/api/client.ts` | `apiFetch(path)`: 현재 세션의 access token을 `Authorization: Bearer`로 붙여 `NEXT_PUBLIC_API_BASE_URL/api/v1{path}`를 호출한다. 실패 응답은 `ApiError(status)`로 던진다. |
| `tests/` | Vitest + Testing Library |

백엔드와 합의된 계약은 `GET /api/v1/me`(Bearer Supabase JWT, 401이면 인증 실패)와 `GET /health`뿐이다.
