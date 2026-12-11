"""Extract every sample invoice and score fields and checks against ground truth.

    python -m evals.run             # Claude if ANTHROPIC_API_KEY is set, else the regex baseline
    python -m evals.run --baseline  # regex baseline, free

Field accuracy: share of fields extracted exactly (amounts to the cent).
Problems caught: planted problems (bad math, due before issue date, PO
mismatch, duplicate, unknown vendor) that failed the matching check.
False alarms: invoices with no planted problem that were sent to review.
"""
import argparse
import json
import os
import statistics
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ["vendor_name", "vendor_tax_id", "invoice_number", "invoice_date", "due_date", "po_number", "subtotal", "tax", "total"]
CHECK_FOR = {"math": "total_math", "dates": "dates", "po_mismatch": "po_match", "duplicate": "not_duplicate", "unknown_vendor": "approved_vendor"}


def same(a, b) -> bool:
    if isinstance(b, float) or isinstance(a, float):
        return a is not None and b is not None and abs(float(a) - float(b)) < 0.005
    return str(a or "").strip().lower() == str(b or "").strip().lower()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", action="store_true")
    ap.add_argument("--min-caught", type=int, default=0)
    args = ap.parse_args()
    os.environ["DATABASE_PATH"] = os.path.join(tempfile.mkdtemp(), "eval.db")  # fresh, so duplicates are judged in order

    from app import store
    from app.extract import RegexExtractor, get_extractor, timed_extract
    from app.validate import run_checks

    ex = RegexExtractor() if args.baseline else get_extractor()
    truth = [json.loads(l) for l in (Path(__file__).parent / "truth.jsonl").read_text().splitlines() if l.strip()]

    field_ok = field_n = docs_ok = lines_ok = caught = planted = false_alarms = clean = tok_in = tok_out = 0
    lat, misses = [], []
    for t in truth:
        data = (ROOT / "samples" / "invoices" / t["file"]).read_bytes()
        try:
            inv, ms = timed_extract(ex, t["file"], data)
        except Exception as exc:
            misses.append({"file": t["file"], "error": str(exc)})
            continue
        lat.append(ms)
        tok_in += ex.last_usage[0]
        tok_out += ex.last_usage[1]
        got = inv.model_dump(mode="json")
        wrong = [f for f in FIELDS if not same(got[f], t[f])]
        field_ok += len(FIELDS) - len(wrong)
        field_n += len(FIELDS)
        lines_match = len(inv.line_items) == len(t["line_items"]) and all(
            same(a.amount, b["amount"]) for a, b in zip(inv.line_items, t["line_items"]))
        lines_ok += lines_match
        docs_ok += not wrong and lines_match
        checks = run_checks(inv)
        failed = {c.name for c in checks if not c.ok}
        for p in t["planted"]:
            planted += 1
            caught += CHECK_FOR[p] in failed
        if not t["planted"]:
            clean += 1
            false_alarms += bool(failed)
        store.add({"invoice": got, "status": "ready_to_post" if not failed else "needs_review"})
        if wrong or not lines_match or (t["planted"] and not all(CHECK_FOR[p] in failed for p in t["planted"])) or (not t["planted"] and failed):
            misses.append({"file": t["file"], "wrong_fields": wrong, "lines_ok": lines_match, "planted": t["planted"], "failed_checks": sorted(failed)})

    n = len(truth)
    pin, pout = float(os.getenv("PRICE_IN_PER_MTOK", "4")), float(os.getenv("PRICE_OUT_PER_MTOK", "20"))
    report = {
        "extractor": ex.name,
        "invoices": n,
        "field_accuracy": round(field_ok / max(field_n, 1), 3),
        "line_items_exact": f"{lines_ok}/{n}",
        "invoices_fully_correct": f"{docs_ok}/{n}",
        "problems_caught": f"{caught}/{planted}",
        "false_alarms_on_clean_invoices": f"{false_alarms}/{clean}",
        "median_latency_ms": int(statistics.median(lat)) if lat else None,
        "cost_per_invoice_usd": round((tok_in * pin + tok_out * pout) / 1_000_000 / n, 5),
    }
    print(json.dumps(report, indent=2))
    if misses:
        print(f"\n{len(misses)} invoices with issues:")
        for m in misses:
            print(" -", json.dumps(m))
    out = Path(__file__).parent / "results"
    out.mkdir(exist_ok=True)
    (out / f"{ex.name}.json").write_text(json.dumps({"report": report, "misses": misses}, indent=2))
    return 0 if caught >= args.min_caught else 1


if __name__ == "__main__":
    sys.exit(main())
