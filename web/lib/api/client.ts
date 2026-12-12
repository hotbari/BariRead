import { createClient } from "@/lib/supabase/client";

const DEFAULT_API_BASE_URL = "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    /** 실패 응답의 JSON 본문(없거나 JSON이 아니면 undefined) */
    public readonly body?: unknown,
    /** 응답의 `Retry-After`(초). 헤더가 없거나 초 단위 숫자가 아니면 undefined */
    public readonly retryAfter?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function parseRetryAfter(value: string | null): number | undefined {
  const seconds = value === null || value.trim() === "" ? NaN : Number(value);
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : undefined;
}

/** 현재 Supabase 세션의 access token을 Bearer로 붙여 `/api/v1{path}`를 호출하고, 성공 Response를 그대로 돌려준다. */
export async function apiRequest(path: string, init: RequestInit = {}): Promise<Response> {
  const baseUrl = (process.env.NEXT_PUBLIC_API_BASE_URL || DEFAULT_API_BASE_URL).replace(/\/+$/, "");
  const {
    data: { session },
  } = await createClient().auth.getSession();

  const headers = new Headers(init.headers);
  if (session) headers.set("Authorization", `Bearer ${session.access_token}`);

  const res = await fetch(`${baseUrl}/api/v1${path}`, { ...init, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => undefined);
    throw new ApiError(res.status, `API 요청 실패 (${res.status})`, body, parseRetryAfter(res.headers.get("Retry-After")));
  }
  return res;
}

/** `apiRequest`의 JSON 응답판. 204(본문 없음)는 undefined로 돌려준다. */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await apiRequest(path, init);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
