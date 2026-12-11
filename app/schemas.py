from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str
    quantity: float
    unit_price: float
    amount: float


class Invoice(BaseModel):
    """What the model extracts. Validated against this schema."""

    vendor_name: str
    vendor_tax_id: str | None = Field(default=None, description="Tax ID / TIN / VAT number exactly as printed")
    invoice_number: str
    invoice_date: date
    due_date: date | None = None
    currency: str = Field(description="ISO 4217 code, e.g. USD")
    po_number: str | None = Field(default=None, description="Purchase order number if printed, else null")
    line_items: list[LineItem]
    subtotal: float
    tax: float
    total: float = Field(description="The final amount the invoice asks to be paid, as printed")


class Status(str, Enum):
    ready = "ready_to_post"
    review = "needs_review"
    approved = "approved"
    rejected = "rejected"


class Check(BaseModel):
    name: str
    ok: bool
    detail: str


class Result(BaseModel):
    id: int | None = None
    file: str
    invoice: Invoice
    checks: list[Check]
    status: Status
    extractor: str
    latency_ms: int = 0
