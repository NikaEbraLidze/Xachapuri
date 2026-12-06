from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime

from .models import (
    AuthorizedOrder,
    InvoiceEvidenceReport,
    InvoiceEvidenceSubmission,
    InvoiceMatchCheck,
    TaxpayerVerification,
)

INVOICE_UPLOAD_TTL_SECONDS = 60 * 60 * 24 * 90
MAX_INVOICE_PDF_BYTES = 5 * 1024 * 1024


def create_invoice_upload_token(
    order: AuthorizedOrder,
    *,
    secret: str,
    now: int | None = None,
) -> str:
    expires_at = (now or int(time.time())) + INVOICE_UPLOAD_TTL_SECONDS
    payload = json.dumps(
        {"order_id": order.order_id, "authorization_id": order.authorization_id, "exp": expires_at},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    signature = hmac.new(
        secret.encode("utf-8"), b"gaia-invoice-v1." + payload, hashlib.sha256
    ).digest()
    return f"{_b64url(payload)}.{_b64url(signature)}"


def verify_invoice_upload_token(
    token: str,
    order: AuthorizedOrder,
    *,
    secret: str,
    now: int | None = None,
) -> bool:
    try:
        encoded_payload, encoded_signature = token.split(".", 1)
        payload = _unb64url(encoded_payload)
        signature = _unb64url(encoded_signature)
        expected = hmac.new(
            secret.encode("utf-8"), b"gaia-invoice-v1." + payload, hashlib.sha256
        ).digest()
        data = json.loads(payload)
        return (
            hmac.compare_digest(signature, expected)
            and data.get("order_id") == order.order_id
            and data.get("authorization_id") == order.authorization_id
            and isinstance(data.get("exp"), int)
            and data["exp"] >= (now or int(time.time()))
        )
    except (ValueError, TypeError, json.JSONDecodeError):
        return False


def fingerprint_pdf(encoded_pdf: str) -> str:
    try:
        pdf_bytes = base64.b64decode(encoded_pdf, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invoice document is not valid base64") from exc
    if len(pdf_bytes) > MAX_INVOICE_PDF_BYTES:
        raise ValueError("Invoice PDF exceeds the 5 MB limit")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("Invoice document must be a PDF")
    return hashlib.sha256(pdf_bytes).hexdigest()


def build_invoice_report(
    order: AuthorizedOrder,
    submission: InvoiceEvidenceSubmission,
    *,
    taxpayer: TaxpayerVerification,
    document_sha256: str,
    now: datetime | None = None,
) -> InvoiceEvidenceReport:
    expected_lines = sorted(
        (item.sku, item.quantity, item.unit_amount_minor) for item in order.line_items
    )
    submitted_lines = sorted(
        (item.sku, item.quantity, item.unit_amount_minor) for item in submission.line_items
    )
    checks = [
        InvoiceMatchCheck(
            code="seller_tax_id_matches_quoted_merchant",
            passed=bool(order.seller_tax_id)
            and submission.seller_tax_id.strip() == (order.seller_tax_id or "").strip(),
            expected=order.seller_tax_id,
            actual=submission.seller_tax_id.strip(),
        ),
        InvoiceMatchCheck(
            code="currency_matches_payment",
            passed=submission.currency == order.currency,
            expected=order.currency,
            actual=submission.currency,
        ),
        InvoiceMatchCheck(
            code="line_items_match_quote",
            passed=submitted_lines == expected_lines,
            expected=len(expected_lines),
            actual=len(submitted_lines),
        ),
        InvoiceMatchCheck(
            code="delivery_matches_quote",
            passed=submission.delivery_minor == order.delivery_minor,
            expected=order.delivery_minor,
            actual=submission.delivery_minor,
        ),
        InvoiceMatchCheck(
            code="total_matches_paid_order",
            passed=submission.total_minor == order.total_minor,
            expected=order.total_minor,
            actual=submission.total_minor,
        ),
        InvoiceMatchCheck(
            code="seller_tax_id_confirmed_by_revenue_service",
            passed=taxpayer.status == "verified",
            expected=order.seller_tax_id,
            actual=taxpayer.tax_id if taxpayer.status == "verified" else taxpayer.status,
        ),
    ]
    if taxpayer.status == "verified":
        checks.append(
            InvoiceMatchCheck(
                code="invoice_vat_claim_matches_revenue_service",
                passed=(
                    submission.seller_vat_registered is not None
                    and submission.seller_vat_registered == taxpayer.vat_registered
                ),
                expected=(
                    int(taxpayer.vat_registered)
                    if taxpayer.vat_registered is not None
                    else None
                ),
                actual=(
                    int(submission.seller_vat_registered)
                    if submission.seller_vat_registered is not None
                    else None
                ),
            )
        )
    return InvoiceEvidenceReport(
        order_id=order.order_id,
        invoice_number=submission.invoice_number,
        revision=1,
        match_status="matched" if all(check.passed for check in checks) else "needs_review",
        checks=checks,
        taxpayer=taxpayer,
        vat_minor=submission.vat_minor,
        document_sha256=document_sha256,
        created_at=now or datetime.now(UTC),
    )


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64url(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
