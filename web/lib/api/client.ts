import { createClient } from "@/lib/supabase/client";

const DEFAULT_API_BASE_URL = "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** 현재 Supabase 세션의 access token을 Bearer로 붙여 `/api/v1{path}`를 호출한다. */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const baseUrl = (process.env.NEXT_PUBLIC_API_BASE_URL || DEFAULT_API_BASE_URL).replace(/\/+$/, "");
  const {
    data: { session },
  } = await createClient().auth.getSession();

  const headers = new Headers(init.headers);
  if (session) headers.set("Authorization", `Bearer ${session.access_token}`);

  const res = await fetch(`${baseUrl}/api/v1${path}`, { ...init, headers });
  if (!res.ok) throw new ApiError(res.status, `API 요청 실패 (${res.status})`);
  return (await res.json()) as T;
}
