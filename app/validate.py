"""Checks an accounts payable clerk would do, in plain code. Any failed
check sends the invoice to a person; only clean invoices are ready to post."""
import csv
import os
from pathlib import Path

from . import store
from .schemas import Check, Invoice

DATA = Path(os.getenv("REFERENCE_DIR", Path(__file__).resolve().parent.parent / "data"))
TOL = 0.02  # cents of rounding we accept
PO_TOL = float(os.getenv("PO_TOLERANCE", "0.01"))  # 1% over the PO is accepted


def _csv(name: str) -> list[dict]:
    with open(DATA / name, newline="") as f:
        return list(csv.DictReader(f))


def _norm(s: str | None) -> str:
    return " ".join((s or "").lower().replace(",", " ").replace(".", " ").split())


def run_checks(inv: Invoice, check_duplicates: bool = True) -> list[Check]:
    checks: list[Check] = []
    items_sum = round(sum(i.amount for i in inv.line_items), 2)
    checks.append(Check(name="line_items_sum", ok=bool(inv.line_items) and abs(items_sum - inv.subtotal) <= TOL,
                        detail=f"lines {items_sum:.2f} vs subtotal {inv.subtotal:.2f}"))
    checks.append(Check(name="total_math", ok=abs(inv.subtotal + inv.tax - inv.total) <= TOL,
                        detail=f"subtotal + tax = {inv.subtotal + inv.tax:.2f} vs total {inv.total:.2f}"))
    if inv.due_date:
        checks.append(Check(name="dates", ok=inv.due_date >= inv.invoice_date,
                            detail=f"invoice {inv.invoice_date}, due {inv.due_date}"))
    vendors = {_norm(v["vendor_name"]): v for v in _csv("vendors.csv")}
    v = vendors.get(_norm(inv.vendor_name))
    checks.append(Check(name="approved_vendor", ok=v is not None,
                        detail="on the approved vendor list" if v else f"'{inv.vendor_name}' is not an approved vendor"))
    if v and inv.vendor_tax_id:
        same = inv.vendor_tax_id.replace(" ", "") == v["tax_id"]
        checks.append(Check(name="tax_id_matches", ok=same,
                            detail="matches the vendor master" if same else "differs from the vendor master: possible fraud, check by phone"))
    if inv.po_number:
        po = {p["po_number"]: p for p in _csv("purchase_orders.csv")}.get(inv.po_number)
        if not po:
            checks.append(Check(name="po_match", ok=False, detail=f"{inv.po_number} not found"))
        else:
            amount = float(po["amount"])
            ok = _norm(po["vendor_name"]) == _norm(inv.vendor_name) and inv.total <= amount * (1 + PO_TOL)
            checks.append(Check(name="po_match", ok=ok,
                                detail=f"{inv.po_number} is {po['vendor_name']} for {amount:.2f}; invoice {inv.total:.2f}"))
    if check_duplicates:
        dup = store.seen(inv.vendor_name, inv.invoice_number)
        checks.append(Check(name="not_duplicate", ok=dup is None,
                            detail="first time seen" if dup is None else f"same vendor and number as invoice #{dup}"))
    return checks
