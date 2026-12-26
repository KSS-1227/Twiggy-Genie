import { NextRequest, NextResponse } from "next/server";
const base = (
  process.env.API_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "http://127.0.0.1:8000"
).replace(/\/+$/, "");
const refreshes = new Map<string, Promise<Session | null>>();
type Session = { access_token: string; refresh_token: string };
async function refresh(key: string) {
  let pending = refreshes.get(key);
  if (!pending) {
    pending = fetch(base + "/api/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: key }),
      cache: "no-store",
    }).then(async (r) => (r.ok ? ((await r.json()) as Session) : null));
    refreshes.set(key, pending);
    setTimeout(() => refreshes.delete(key), 10000);
  }
  return pending;
}
async function handle(
  req: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
) {
  const path = (await params).path.join("/");
  if (
    !/^(auth\/(login|signup|logout)|groups(?:\/join|\/[\da-f-]+(?:\/(?:invite|transfer|budget|items\/[\da-f-]+))?)?|profile|addresses(?:\/approximate-location|\/[\da-f-]+)?|cart(?:\/items(?:\/[\da-f-]+)?)?|chat(?:\/stream)?|conversations(?:\/[\da-f-]+(?:\/messages)?)?|restaurants(?:\/[\da-f-]+\/menu)?|orders(?:\/[\da-f-]+(?:\/(?:events|cancel))?)?)$/.test(
      path,
    ) ||
    (path === "orders" && req.method !== "GET")
  )
    return new Response(null, { status: 404 });
  if (
    req.method !== "GET" &&
    req.headers.get("origin") !==
      req.nextUrl.protocol + "//" + req.headers.get("host")
  )
    return new Response(null, { status: 403 });
  const auth = /^auth\/(login|signup)$/.test(path),
    body = req.method === "GET" ? undefined : await req.text();
  const send = (token?: string) =>
    fetch(base + "/api/" + path + req.nextUrl.search, {
      method: req.method,
      body: body || undefined,
      headers: {
        "Content-Type": "application/json",
        ...(req.headers.has("last-event-id")
          ? { "Last-Event-ID": req.headers.get("last-event-id")! }
          : {}),
        ...(token ? { Authorization: "Bearer " + token } : {}),
        ...(req.headers.has("idempotency-key")
          ? { "Idempotency-Key": req.headers.get("idempotency-key")! }
          : {}),
      },
      signal: req.signal,
      redirect: "error",
      cache: "no-store",
    });
  let session: Session | null = null;
  let r = await send(auth ? undefined : req.cookies.get("tg-access")?.value);
  const key = req.cookies.get("tg-refresh")?.value;
  if (!auth && r.status === 401 && key) {
    session = await refresh(key);
    if (session) r = await send(session.access_token);
  }
  const streaming =
    r.ok && r.headers.get("content-type")?.startsWith("text/event-stream");
  const data = streaming || r.status === 204 ? null : await r.json();
  if (auth && r.ok && data.access_token) session = data;
  const out = new NextResponse(
    streaming
      ? r.body
      : r.status === 204
        ? null
        : JSON.stringify(
            auth && r.ok
              ? { verification_required: data.verification_required }
              : data,
          ),
    {
      status: r.status,
      headers: {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
        ...(streaming
          ? { "Content-Type": "text/event-stream", "X-Accel-Buffering": "no" }
          : {}),
      },
    },
  );
  for (const [name, value] of [
    ["tg-access", session?.access_token],
    ["tg-refresh", session?.refresh_token],
  ] as const) {
    if (path === "auth/logout") out.cookies.delete(name);
    else if (value)
      out.cookies.set(name, value, {
        httpOnly: true,
        sameSite: "strict",
        secure: req.nextUrl.protocol === "https:",
        path: "/",
        maxAge: 2592000,
      });
  }
  return out;
}
export const maxDuration = 60;
export { handle as PUT, handle as GET, handle as POST, handle as PATCH, handle as DELETE };

