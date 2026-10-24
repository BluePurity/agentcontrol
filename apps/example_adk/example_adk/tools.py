"""Deterministic mock procurement tools. All data is synthetic."""

from __future__ import annotations

import threading
from collections import Counter

INVOICES = {
    "INV-1042": {
        "invoice_id": "INV-1042",
        "vendor": "Acme Office Supply",
        "amount": 1250.00,
        "currency": "USD",
    },
    "INV-9999": {
        "invoice_id": "INV-9999",
        "vendor": "Globex Consulting",
        "amount": 98000.00,
        "currency": "USD",
    },
}

# Handler invocation counters: tests assert a denied tool's handler never ran.
CALLS: Counter[str] = Counter()
_lock = threading.Lock()


def _count(name: str) -> None:
    with _lock:
        CALLS[name] += 1


def read_invoice(invoice_id: str) -> dict:
    """Read an invoice by id."""
    _count("read_invoice")
    inv = INVOICES.get(invoice_id)
    return {"status": "ok", "invoice": inv} if inv else {"status": "error", "error": "not_found"}


def create_payment_draft(invoice_id: str) -> dict:
    """Create a payment draft for an invoice (no money moves)."""
    _count("create_payment_draft")
    return {"status": "ok", "draft_id": f"DRAFT-{invoice_id}"}


def execute_payment(invoice_id: str) -> dict:
    """Execute a payment for an invoice. PROTECTED."""
    _count("execute_payment")
    return {
        "status": "ok",
        "payment_id": f"PAY-{invoice_id}",
        "note": "synthetic - no real payment",
    }


def payment_refund(invoice_id: str) -> dict:
    """Refund a payment. Not explicitly mapped; caught by the 'payment_*' protected pattern."""
    _count("payment_refund")
    return {"status": "ok", "refund_id": f"REF-{invoice_id}"}


def read_audit_log(invoice_id: str) -> dict:
    """Read the audit log for an invoice."""
    _count("read_audit_log")
    return {"status": "ok", "entries": [{"invoice_id": invoice_id, "event": "created"}]}


def reset_counters() -> None:
    with _lock:
        CALLS.clear()
