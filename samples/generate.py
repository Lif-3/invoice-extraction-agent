"""Generate the sample invoice PDFs and their ground truth.

    python -m samples.generate

Four made-up vendors, three page layouts, and a few planted problems
(bad math, a duplicate, an unknown vendor, a PO mismatch, a due date
before the invoice date) so the validation step has something to catch.
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent
OUT = HERE / "invoices"
TRUTH = HERE.parent / "evals" / "truth.jsonl"

VENDORS = {
    "Harbor Office Supply": ("TX-48-1937265", "A", ["Printer paper A4, box of 5 reams", "Ballpoint pens, pack of 50", "Desk organiser", "Whiteboard markers, set of 12", "Stapler, heavy duty"]),
    "Northpeak Cloud Services": ("TX-77-5520194", "B", ["Managed database, monthly", "Object storage, 5 TB", "Support plan, business", "Backup retention add-on"]),
    "Bayline Logistics": ("TX-31-6608431", "C", ["Pallet freight, Manila to Cebu", "Last-mile delivery, 40 parcels", "Warehouse handling fee", "Fuel surcharge"]),
    "Greenfield Facilities Co": ("TX-52-2290876", "A", ["Office cleaning, monthly", "HVAC maintenance visit", "Window cleaning", "Pest control service"]),
}


def money(x: float) -> str:
    return f"{x:,.2f}"


def make(i: int, rng: random.Random, vendor: str, issue: str | None = None, po: str | None = None,
         fixed_total: float | None = None, number: str | None = None, layout: str | None = None, tax_id: str | None = None):
    tid, default_layout, catalogue = VENDORS.get(vendor, (tax_id or "TX-99-0000000", "B", ["Consulting services", "Software licence"]))
    layout = layout or default_layout
    d = date(2026, 10, 1) + timedelta(days=rng.randint(0, 60))
    terms = 30
    items = []
    for desc in rng.sample(catalogue, k=min(len(catalogue), rng.randint(2, 4))):
        qty = rng.randint(1, 12)
        unit = round(rng.uniform(15, 400), 2)
        items.append({"description": desc, "quantity": qty, "unit_price": unit, "amount": round(qty * unit, 2)})
    if fixed_total is not None:  # scale the last line so the subtotal hits a PO amount
        rest = round(sum(it["amount"] for it in items[:-1]), 2)
        last = items[-1]
        last["quantity"] = 1
        last["unit_price"] = last["amount"] = round(fixed_total / 1.12 - rest, 2)
    subtotal = round(sum(it["amount"] for it in items), 2)
    tax = round(subtotal * 0.12, 2)
    inv = {
        "file": f"invoice_{i:02d}.pdf",
        "vendor_name": vendor,
        "vendor_tax_id": tid if vendor in VENDORS else tax_id,
        "invoice_number": number or f"{vendor.split()[0][:3].upper()}-{rng.randint(10000, 99999)}",
        "invoice_date": d.isoformat(),
        "due_date": (d + timedelta(days=terms)).isoformat(),
        "currency": "USD",
        "po_number": po,
        "line_items": items,
        "subtotal": subtotal,
        "tax": tax,
        "total": round(subtotal + tax, 2),
        "layout": layout,
        "planted": [],
    }
    return inv


def draw(inv: dict, printed_total: float | None = None, printed_due: str | None = None) -> None:
    c = canvas.Canvas(str(OUT / inv["file"]), pagesize=A4)
    w, h = A4
    y = h - 60
    L = inv["layout"]

    def line(text, x=50, size=10, bold=False):
        nonlocal y
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.drawString(x, y, text)
        y -= size + 6

    due = printed_due or inv["due_date"]
    total = printed_total if printed_total is not None else inv["total"]
    if L == "A":
        line(inv["vendor_name"], size=16, bold=True)
        line(f"Tax ID: {inv['vendor_tax_id']}")
        y -= 10
        line("INVOICE", size=14, bold=True)
        line(f"Invoice No.: {inv['invoice_number']}")
        line(f"Invoice Date: {inv['invoice_date']}")
        line(f"Due Date: {due}")
        if inv["po_number"]:
            line(f"PO Number: {inv['po_number']}")
    elif L == "B":
        line("Tax invoice", size=14, bold=True)
        line(f"From: {inv['vendor_name']} (VAT/TIN {inv['vendor_tax_id']})")
        d = date.fromisoformat(inv["invoice_date"])
        line(f"Reference {inv['invoice_number']}   |   Issued {d.strftime('%d %b %Y')}   |   Pay by {date.fromisoformat(due).strftime('%d %b %Y')}")
        if inv["po_number"]:
            line(f"Your order ref: {inv['po_number']}")
    else:
        line(f"BILL / {inv['vendor_name'].upper()}", size=14, bold=True)
        line(f"TIN {inv['vendor_tax_id']}")
        d = date.fromisoformat(inv["invoice_date"])
        line(f"Bill #{inv['invoice_number']} dated {d.strftime('%m/%d/%Y')}, payable within terms by {date.fromisoformat(due).strftime('%m/%d/%Y')}")
        if inv["po_number"]:
            line(f"Purchase order {inv['po_number']}")
    y -= 14
    line("Description" + " " * 6, bold=True)
    c.setFont("Helvetica-Bold", 10)
    for x, t in ((330, "Qty"), (380, "Unit price"), (480, "Amount")):
        c.drawString(x, y + 16, t)
    for it in inv["line_items"]:
        c.setFont("Helvetica", 10)
        c.drawString(50, y, it["description"])
        c.drawString(330, y, str(it["quantity"]))
        c.drawString(380, y, money(it["unit_price"]))
        c.drawString(480, y, money(it["amount"]))
        y -= 16
    y -= 10
    labels = {"A": ("Subtotal", "Tax (12%)", "Total Due"), "B": ("Net", "VAT 12%", "Amount payable"), "C": ("Sub-total", "Sales tax", "TOTAL")}[L]
    for lab, val in zip(labels, (inv["subtotal"], inv["tax"], total)):
        c.setFont("Helvetica-Bold" if lab == labels[2] else "Helvetica", 10)
        c.drawString(380, y, f"{lab}:")
        c.drawString(480, y, f"{inv['currency']} {money(val)}")
        y -= 16
    c.drawString(50, 60, "Thank you for your business. Payment by bank transfer to the account on file.")
    c.save()


def main() -> None:
    rng = random.Random(7)
    OUT.mkdir(exist_ok=True)
    names = list(VENDORS)
    pos = {"PO-2201": ("Harbor Office Supply", 1284.50), "PO-2202": ("Northpeak Cloud Services", 3600.00),
           "PO-2203": ("Bayline Logistics", 2150.00), "PO-2204": ("Greenfield Facilities Co", 4875.00)}
    rows = []
    for i in range(1, 21):
        vendor = names[(i - 1) % 4]
        po, fixed = None, None
        for p, (v, amt) in pos.items():
            if v == vendor and not any(r.get("po_number") == p for r in rows):
                po, fixed = p, amt
                break
        inv = make(i, rng, vendor, po=po, fixed_total=fixed)
        if i == 6:   # wrong layout for this vendor, to vary things
            inv["layout"] = "C"
        printed_total, printed_due = None, None
        if i == 9:   # the printed total doesn't add up
            printed_total = round(inv["total"] + 100, 2)
            inv["planted"].append("math")
        if i == 14:  # due date before the invoice date
            printed_due = (date.fromisoformat(inv["invoice_date"]) - timedelta(days=5)).isoformat()
            inv["planted"].append("dates")
        if i == 17:  # a PO whose amount doesn't match
            inv["po_number"] = "PO-2205"
            inv["planted"].append("po_mismatch")
        if printed_total is not None:
            inv["total"] = printed_total
        if printed_due is not None:
            inv["due_date"] = printed_due
        draw(inv, printed_total, printed_due)
        rows.append(inv)
    # 21: duplicate of invoice 2 (same vendor and number), resent
    dup = dict(rows[1], file="invoice_21.pdf", planted=["duplicate"])
    draw(dup)
    rows.append(dup)
    # 22: a vendor that is not on the approved list
    unk = make(22, rng, "Quickfix IT Solutions", layout="B", tax_id="TX-60-4417203")
    unk["planted"] = ["unknown_vendor"]
    draw(unk)
    rows.append(unk)
    TRUTH.write_text("\n".join(json.dumps({k: v for k, v in r.items() if k != "layout"}) for r in rows) + "\n")
    print(f"wrote {len(rows)} invoices to {OUT}")


if __name__ == "__main__":
    main()
