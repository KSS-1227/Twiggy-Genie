import Link from "next/link";
import { ArrowLeft, ChartNoAxesCombined } from "lucide-react";
import results from "./results.json";

export const metadata = { title: "Official evaluations | Twiggy Genie" };

const { initial, final } = results;
const percent = (value: number) => (100 * value).toFixed(1) + "%";
const seconds = (value: number) => value.toFixed(2) + " s";
const cost = (value: number | null) =>
  value === null ? "Unavailable" : "$" + value.toFixed(4);
const runs = [
  ["Baseline", initial],
  ["Improved", final],
] as const;
const card = "rounded-2xl border border-border bg-card p-5";
const statuses = ["passed", "failed", "blocked", "unexecuted"] as const;
const colors = ["#37654f", "#c94210", "#94600b", "#766d65"];
const count = (run: typeof initial, status: string) =>
  run.cases.filter((c) => c.status === status).length;

export default function Evaluations() {
  const latencyScale = Math.max(
    ...runs.map(([, report]) => report.summary.p95_seconds),
  );
  const retained = initial.cases.filter((c) => c.status === "passed").length;
  const rerun = initial.cases.filter((c) => c.status === "failed").length;
  const metrics = [
    [
      "Constraint violations",
      initial.summary.violations,
      final.summary.violations,
    ],
    [
      "Average latency",
      seconds(initial.summary.average_seconds),
      seconds(final.summary.average_seconds),
    ],
    [
      "P95 latency",
      seconds(initial.summary.p95_seconds),
      seconds(final.summary.p95_seconds),
    ],
    [
      "Average MCP calls",
      initial.summary.average_tools.toFixed(2),
      final.summary.average_tools.toFixed(2),
    ],
    [
      "Estimated inference cost",
      cost(initial.summary.cost_usd),
      cost(final.summary.cost_usd),
    ],
  ];
  return (
    <main className="mx-auto max-w-6xl space-y-7 px-4 py-8 sm:px-8 sm:py-12">
      <Link
        href="/"
        className="inline-flex items-center gap-2 text-sm font-semibold text-primary"
      >
        <ArrowLeft size={16} /> Back to Twiggy Genie
      </Link>
      <header className="space-y-2">
        <ChartNoAxesCombined aria-hidden className="text-primary" />
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">
          Official evaluations
        </h1>
        <p className="max-w-2xl text-[var(--muted)]">
          {final.summary.completed} official AccioJob intents evaluated against
          the Genie API using {final.summary.model}, LangGraph and MCP.
        </p>
      </header>
      <div className="grid gap-4 lg:grid-cols-3">
        <section className={card}>
          <h2 className="mb-4 text-lg font-bold">Task success rate</h2>
          {runs.map(([label, run]) => (
            <div key={label} className="mb-3">
              <div className="flex justify-between text-sm">
                <span>{label}</span>
                <strong>{percent(run.summary.success_rate)}</strong>
              </div>
              <div className="mt-1 h-2.5 rounded-full bg-[var(--surface-warm)]">
                <div
                  className="h-full rounded-full bg-primary"
                  style={{ width: percent(run.summary.success_rate) }}
                />
              </div>
            </div>
          ))}
        </section>
        <section className={card}>
          <h2 className="mb-4 text-lg font-bold">Intent outcomes</h2>
          {runs.map(([label, run]) => (
            <div key={label} className="mb-3">
              <div className="flex justify-between gap-2 text-sm">
                <span>{label}</span>
                <strong>
                  {count(run, "passed")} passed · {count(run, "failed")} failed
                </strong>
              </div>
              <div className="mt-1 flex h-2.5 overflow-hidden rounded-full bg-[var(--surface-warm)]">
                {statuses.map((status, i) => (
                  <div
                    key={status}
                    style={{
                      width: percent(count(run, status) / run.cases.length),
                      backgroundColor: colors[i],
                    }}
                  />
                ))}
              </div>
              {count(run, "blocked") + count(run, "unexecuted") > 0 && (
                <p className="text-xs">
                  {count(run, "blocked")} blocked · {count(run, "unexecuted")}{" "}
                  unexecuted
                </p>
              )}
            </div>
          ))}
        </section>
        <section className={card}>
          <h2 className="mb-4 text-lg font-bold">Response latency</h2>
          {runs.map(([label, run]) => (
            <div key={label} className="mb-3">
              <div className="flex justify-between gap-2 text-sm">
                <span>{label}</span>
                <strong>{seconds(run.summary.p95_seconds)} P95</strong>
              </div>
              <div className="mt-1 h-2.5 rounded-full bg-[var(--surface-warm)]">
                <div
                  className="h-full rounded-full bg-[var(--primary-border)]"
                  style={{
                    width: percent(run.summary.p95_seconds / latencyScale),
                  }}
                >
                  <div
                    className="h-full rounded-full bg-primary"
                    style={{
                      width: percent(
                        run.summary.average_seconds / run.summary.p95_seconds,
                      ),
                    }}
                  />
                </div>
              </div>
              <p className="mt-1 text-xs text-[var(--muted)]">
                Mean {seconds(run.summary.average_seconds)}
              </p>
            </div>
          ))}
        </section>
      </div>
      <section className={card}>
        <h2 className="mb-3 text-xl font-bold">Run metrics</h2>
        <table className="w-full border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-border">
              <th scope="col" className="py-2">
                Metric
              </th>
              <th scope="col">Baseline</th>
              <th scope="col">Improved</th>
            </tr>
          </thead>
          <tbody>
            {metrics.map(([label, baseline, improved]) => (
              <tr key={label} className="border-b border-border last:border-0">
                <th scope="row" className="py-2 pr-2 font-medium">
                  {label}
                </th>
                <td>{baseline}</td>
                <td className="font-semibold">{improved}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className={card}>
        <h2 className="mb-2 text-xl font-bold">Methodology</h2>
        <p className="text-sm text-[var(--muted)]">
          The runner used fresh evaluation accounts, live Groq inference, and
          deterministic assertions against official expectations and actual cart
          and order state. It simulated {final.summary.opening_hours_ist} IST
          for restaurant opening hours. Improved results retain {retained}{" "}
          baseline passes and rerun the {rerun} baseline failures. Inference
          cost is estimated from reported tokens. Latency measures complete
          intents, including follow-up turns.
        </p>
      </section>
      <section className={card}>
        <h2 className="mb-2 text-xl font-bold">Individual intents</h2>
        <p className="mb-3 text-sm text-[var(--muted)]">
          Each row shows the saved baseline and improved result.
        </p>
        <div
          className="overflow-x-auto"
          tabIndex={0}
          role="region"
          aria-label="Intent results table"
        >
          <table className="w-full min-w-[560px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-border">
                <th scope="col" className="py-2 pr-3">
                  Intent
                </th>
                <th scope="col">Baseline outcome</th>
                <th scope="col">Improved outcome</th>
                <th scope="col">Latency</th>
              </tr>
            </thead>
            <tbody>
              {final.cases.map((item, index) => (
                <tr
                  key={item.id}
                  className="border-b border-border align-top last:border-0"
                >
                  <th scope="row" className="py-3 pr-3 font-semibold">
                    #{item.id}
                  </th>
                  {[initial.cases[index], item].map((entry, i) => (
                    <td key={i} className="py-3 pr-3">
                      <strong
                        className={
                          entry.status === "passed"
                            ? "text-[#37654f]"
                            : "text-primary"
                        }
                      >
                        {entry.status}
                      </strong>
                      <span className="block text-[var(--muted)]">
                        {entry.reason || entry.outcome}
                      </span>
                    </td>
                  ))}
                  <td className="py-3 whitespace-nowrap">
                    {seconds(item.seconds)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
}
