"""Invoice extraction API.

  POST /invoices               upload a PDF, image or text invoice -> extracted fields + checks
  GET  /invoices?status=       review queue
  POST /invoices/{id}/approve  a person approves one that needed review
  POST /invoices/{id}/reject
  GET  /export.csv             approved and ready invoices, one row per line item, for import into accounting
  GET  /                       upload page and review queue
"""
import csv
import io
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from . import store
from .extract import MEDIA, get_extractor, timed_extract
from .schemas import Result, Status
from .validate import run_checks

app = FastAPI(title="Invoice Extraction Agent", version="1.0.0")
extractor = get_extractor()
STATIC = Path(__file__).parent / "static"
MAX_BYTES = 10 * 1024 * 1024
ALLOWED = set(MEDIA) | {".txt"}


@app.get("/", include_in_schema=False)
def page():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health():
    return {"ok": True, "extractor": extractor.name}


@app.post("/invoices", response_model=Result)
async def upload(file: UploadFile = File(...)):
    name = file.filename or "invoice"
    if Path(name.lower()).suffix not in ALLOWED:
        raise HTTPException(415, f"Use one of: {', '.join(sorted(ALLOWED))}")
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File is larger than 10 MB")
    try:
        inv, ms = timed_extract(extractor, name, data)
    except Exception as exc:  # unreadable file or model failure: never post a guess
        raise HTTPException(502, f"Extraction failed: {exc}") from exc
    checks = run_checks(inv)
    status = Status.ready if all(c.ok for c in checks) else Status.review
    result = Result(file=name, invoice=inv, checks=checks, status=status, extractor=extractor.name, latency_ms=ms)
    result.id = store.add(result.model_dump(mode="json"))
    return result


@app.get("/invoices")
def list_invoices(status: Status | None = None):
    return store.all_(status.value if status else None)


def _decide(iid: int, status: Status):
    row = store.get(iid)
    if not row:
        raise HTTPException(404, "No such invoice")
    if row["status"] != Status.review.value:
        raise HTTPException(409, f"Invoice is {row['status']}, not waiting for review")
    store.set_status(iid, status.value)
    return {"id": iid, "status": status.value}


@app.post("/invoices/{iid}/approve")
def approve(iid: int):
    return _decide(iid, Status.approved)


@app.post("/invoices/{iid}/reject")
def reject(iid: int):
    return _decide(iid, Status.rejected)


@app.get("/export.csv")
def export():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["invoice_id", "vendor", "invoice_number", "invoice_date", "due_date", "currency", "po_number",
                "description", "quantity", "unit_price", "amount", "tax", "total"])
    for r in store.all_():
        if r["status"] not in (Status.ready.value, Status.approved.value):
            continue
        inv = r["invoice"]
        for li in inv["line_items"]:
            w.writerow([r["id"], inv["vendor_name"], inv["invoice_number"], inv["invoice_date"], inv["due_date"], inv["currency"],
                        inv["po_number"], li["description"], li["quantity"], li["unit_price"], li["amount"], inv["tax"], inv["total"]])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=invoices.csv"})
