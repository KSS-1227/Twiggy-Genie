import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "backend/evaluation"
DESTINATION = ROOT / "frontend/src/app/evaluations/results.json"
SUMMARY_FIELDS = (
    "completed", "passed", "violations", "success_rate", "average_seconds",
    "p95_seconds", "average_tools", "cost_usd", "opening_hours_ist", "model",
)
CASE_FIELDS = ("status", "seconds", "tool_calls", "reason", "outcome")


def export_run(label):
    data = json.loads((SOURCE / f"{label}.json").read_text(encoding="utf8"))
    with (SOURCE / f"{label}.csv").open(encoding="utf8", newline="") as source:
        rows = list(csv.DictReader(source))
    cases = []
    for case, row in zip(data["cases"], rows, strict=True):
        for field in ("id", *CASE_FIELDS):
            if str(case[field]) != row[field]:
                raise ValueError(f"{label}: JSON and CSV differ for case {case['id']} ({field})")
        cases.append({"id": case["id"], **{field: case[field] for field in CASE_FIELDS}})
    return {"summary": {field: data["summary"][field] for field in SUMMARY_FIELDS}, "cases": cases}


if __name__ == "__main__":
    report = {label: export_run(label) for label in ("initial", "final")}
    DESTINATION.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
