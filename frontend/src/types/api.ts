export type Health = { status: "ok"; service: string; version: string };
export type ApiFailure = { error: { code: string; message: string }; request_id: string };
