"use client";

import { useEffect, useState } from "react";
import { health } from "../lib/api";
import { cn } from "../lib/utils";

export function Status() {
  const [state, setState] = useState<"checking" | "connected" | "unavailable">("checking");

  useEffect(() => {
    const controller = new AbortController();
    const check = () => health(controller.signal).then(
      () => { if (!controller.signal.aborted) setState("connected"); },
      () => { if (!controller.signal.aborted) setState("unavailable"); },
    );
    void check();
    const interval = setInterval(check, 30000);
    return () => {
      clearInterval(interval);
      controller.abort();
    };
  }, []);

  return (
    <div role="status" className="inline-flex items-center gap-3 rounded-full border border-black/10 bg-white px-5 py-3 text-sm font-semibold shadow-sm">
      <span className={cn("size-2.5 rounded-full bg-stone-400", state === "connected" && "bg-emerald-700", state === "unavailable" && "bg-orange-700")} />
      {state === "checking" ? "Checking API connection…" : state === "connected" ? "API connected" : "API unavailable"}
    </div>
  );
}
