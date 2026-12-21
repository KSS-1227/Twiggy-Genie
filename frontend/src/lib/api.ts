import type { Health, ApiFailure } from "../types/api";

export const apiUrl = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly requestId?: string;
  constructor(status: number, requestId?: string) {
    super("Request failed");
    this.status = status;
    this.requestId = requestId;
  }
}

export async function getJson(path: string, signal?: AbortSignal, timeout = 4000): Promise<unknown> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(apiUrl + path, {
      cache: "no-store",
      signal: signal ? AbortSignal.any([controller.signal, signal]) : controller.signal,
    });
    if (!response.ok) {
      const failure: Partial<ApiFailure> | null = await response.json().catch(() => null);
      throw new ApiError(response.status, failure?.request_id);
    }
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

export async function health(signal?: AbortSignal): Promise<Health> {
  const data = await getJson("/api/health", signal) as Partial<Health> | null;
  if (data?.status !== "ok" || typeof data.service !== "string" || typeof data.version !== "string") {
    throw new ApiError(502);
  }
  return { status: data.status, service: data.service, version: data.version };
}
