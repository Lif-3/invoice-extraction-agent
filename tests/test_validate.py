from datetime import date

from app.schemas import Invoice, LineItem
from app.validate import run_checks


def inv(**kw):
    base = dict(vendor_name="Harbor Office Supply", vendor_tax_id="TX-48-1937265", invoice_number="HAR-1",
                invoice_date=date(2026, 11, 1), due_date=date(2026, 12, 1), currency="USD", po_number=None,
                line_items=[LineItem(description="Paper", quantity=2, unit_price=50, amount=100)],
                subtotal=100, tax=12, total=112)
    base.update(kw)
    return Invoice(**base)


def failed(i):
    return {c.name for c in run_checks(i, check_duplicates=False) if not c.ok}


def test_clean_invoice_passes_every_check():
    assert failed(inv()) == set()


def test_bad_math_is_caught():
    assert failed(inv(total=212)) == {"total_math"}
    assert "line_items_sum" in failed(inv(subtotal=90, total=102))


def test_due_before_issue_is_caught():
    assert failed(inv(due_date=date(2026, 10, 1))) == {"dates"}


def test_unknown_vendor_and_changed_tax_id_are_caught():
    assert "approved_vendor" in failed(inv(vendor_name="Quickfix IT Solutions"))
    assert failed(inv(vendor_tax_id="TX-00-0000000")) == {"tax_id_matches"}


def test_po_must_exist_belong_to_vendor_and_cover_the_amount():
    assert failed(inv(po_number="PO-9999")) == {"po_match"}
    assert failed(inv(po_number="PO-2203")) == {"po_match"}           # Bayline's PO on a Harbor invoice
    assert failed(inv(po_number="PO-2206")) == set()                  # 412.20 covers 112.00
    big = inv(po_number="PO-2206", line_items=[LineItem(description="x", quantity=1, unit_price=500, amount=500)],
              subtotal=500, tax=60, total=560)
    assert failed(big) == {"po_match"}
