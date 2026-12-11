from pathlib import Path

from fastapi.testclient import TestClient

from app import main

client = TestClient(main.app)
SAMPLES = Path(__file__).resolve().parent.parent / "samples" / "invoices"


def post(name):
    return client.post("/invoices", files={"file": (name, (SAMPLES / name).read_bytes(), "application/pdf")})


def test_clean_invoice_is_ready_and_exported():
    r = post("invoice_02.pdf").json()
    assert r["status"] == "ready_to_post" and all(c["ok"] for c in r["checks"])
    csv = client.get("/export.csv").text
    assert r["invoice"]["invoice_number"] in csv


def test_resent_invoice_is_flagged_as_duplicate_then_approved_by_a_person():
    first = post("invoice_05.pdf").json()
    again = post("invoice_05.pdf").json()
    assert again["status"] == "needs_review"
    assert any(c["name"] == "not_duplicate" and not c["ok"] for c in again["checks"])
    assert client.post(f"/invoices/{again['id']}/reject").json()["status"] == "rejected"
    assert client.post(f"/invoices/{again['id']}/approve").status_code == 409
    assert client.post(f"/invoices/{first['id']}/approve").status_code == 409  # already ready, not in review


def test_bad_math_goes_to_review():
    r = post("invoice_09.pdf").json()
    assert r["status"] == "needs_review" and any(c["name"] == "total_math" and not c["ok"] for c in r["checks"])
    assert client.post(f"/invoices/{r['id']}/approve").json()["status"] == "approved"


def test_rejects_unsupported_files_and_serves_page():
    assert client.post("/invoices", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 415
    assert client.get("/").status_code == 200 and client.get("/health").json()["ok"]
