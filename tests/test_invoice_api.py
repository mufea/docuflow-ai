from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from docuflow.models import (
    Document,
    InvoiceBatch,
    InvoiceLineItem,
    InvoiceRecord,
    User,
)
from docuflow.security.passwords import hash_password
from tests.conftest import register_and_login


def _invoice(app, email: str = "invoice-owner@example.com") -> tuple[str, str]:
    db = app.state.ctx.session_factory()
    try:
        user = db.query(User).filter_by(email=email).one_or_none()
        if user is None:
            user = User(email=email, password_hash=hash_password("super-secret-1"), name="Invoice Owner")
            db.add(user)
            db.flush()
        document = Document(
            user_id=user.id,
            original_filename="invoice.pdf",
            content_type="application/pdf",
            kind="pdf",
            byte_size=128,
            page_count=1,
            storage_key=f"{user.id}/{uuid.uuid4().hex}.pdf",
            sha256=uuid.uuid4().hex + uuid.uuid4().hex,
            origin="upload",
            expires_at=datetime.now(UTC) + timedelta(hours=2),
        )
        db.add(document)
        db.flush()
        batch = InvoiceBatch(
            user_id=user.id,
            status="completed",
            total_documents=1,
            processed_documents=1,
            failed_documents=0,
            options={"document_ids": [document.id]},
        )
        db.add(batch)
        db.flush()
        invoice = InvoiceRecord(
            user_id=user.id,
            batch_id=batch.id,
            document_id=document.id,
            document_type="invoice",
            source_type="digital_pdf",
            vendor_name="Example Vendor",
            currency="USD",
            subtotal=Decimal("10.00"),
            tax=Decimal("2.50"),
            total=Decimal("12.50"),
            payment={},
            validation_status="valid",
            validation_warnings=[],
            validation_errors=[],
            extraction_snapshot={"private": "must not be exposed"},
            review_status="pending",
            version=1,
        )
        db.add(invoice)
        db.flush()
        db.add(
            InvoiceLineItem(
                invoice_id=invoice.id,
                position=0,
                description="Widget",
                quantity=Decimal("1"),
                unit_price=Decimal("10.00"),
                tax=Decimal("2.50"),
                amount=Decimal("12.50"),
            )
        )
        db.commit()
        return user.id, invoice.id
    finally:
        db.close()


def test_invoice_get_owner_only_and_hides_snapshot(client: TestClient, app) -> None:
    _, invoice_id = _invoice(app)
    register_and_login(client, "invoice-owner@example.com")

    response = client.get(f"/v1/invoices/{invoice_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == "12.500000"
    assert body["line_items"][0]["description"] == "Widget"
    assert "extraction_snapshot" not in body
    assert "private" not in response.text


def test_invoice_routes_require_auth_and_owner_scope(client: TestClient, app) -> None:
    _, invoice_id = _invoice(app)
    assert client.get(f"/v1/invoices/{invoice_id}").status_code == 401

    register_and_login(client, "another-user@example.com")
    assert client.get(f"/v1/invoices/{invoice_id}").status_code == 404
    assert client.get(f"/v1/invoices/{invoice_id}/reviews").status_code == 404


def test_invoice_accept_requires_csrf_and_records_review(client: TestClient, app) -> None:
    _, invoice_id = _invoice(app)
    register_and_login(client, "invoice-owner@example.com")

    denied = client.post(f"/v1/invoices/{invoice_id}/accept", json={"expected_version": 1})
    assert denied.status_code == 403

    csrf = client.cookies.get("df_csrf")
    accepted = client.post(
        f"/v1/invoices/{invoice_id}/accept",
        json={"expected_version": 1, "note": "checked"},
        headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
    )
    assert accepted.status_code == 200
    assert accepted.json()["review_status"] == "reviewed"
    assert accepted.json()["version"] == 2

    history = client.get(f"/v1/invoices/{invoice_id}/reviews")
    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["action"] == "accept"


def test_invoice_correct_from_reviewed_and_rejects_protected_fields(client: TestClient, app) -> None:
    _, invoice_id = _invoice(app)
    register_and_login(client, "invoice-owner@example.com")
    csrf = client.cookies.get("df_csrf")
    headers = {"X-CSRF-Token": csrf, "Origin": "http://testserver"}

    accepted = client.post(
        f"/v1/invoices/{invoice_id}/accept",
        json={"expected_version": 1},
        headers=headers,
    )
    assert accepted.status_code == 200

    corrected = client.post(
        f"/v1/invoices/{invoice_id}/correct",
        json={"expected_version": 2, "changes": {"notes": "fixed"}},
        headers=headers,
    )
    assert corrected.status_code == 200
    assert corrected.json()["review_status"] == "corrected"
    assert corrected.json()["version"] == 3

    forbidden = client.post(
        f"/v1/invoices/{invoice_id}/correct",
        json={"expected_version": 3, "changes": {"user_id": "other"}},
        headers=headers,
    )
    assert forbidden.status_code == 422


def test_invoice_review_pagination_is_bounded(client: TestClient, app) -> None:
    _, invoice_id = _invoice(app)
    register_and_login(client, "invoice-owner@example.com")
    csrf = client.cookies.get("df_csrf")
    headers = {"X-CSRF-Token": csrf, "Origin": "http://testserver"}
    client.post(f"/v1/invoices/{invoice_id}/accept", json={"expected_version": 1}, headers=headers)

    first = client.get(f"/v1/invoices/{invoice_id}/reviews?page=1&page_size=1")
    assert first.status_code == 200
    assert first.json()["page"] == 1
    assert first.json()["page_size"] == 1
    assert client.get(f"/v1/invoices/{invoice_id}/reviews?page_size=101").status_code == 422

def test_invoice_correct_allows_empty_changes_and_records_noop_review(client: TestClient, app) -> None:
    _, invoice_id = _invoice(app)
    register_and_login(client, "invoice-owner@example.com")
    csrf = client.cookies.get("df_csrf")
    headers = {"X-CSRF-Token": csrf, "Origin": "http://testserver"}

    before = client.get(f"/v1/invoices/{invoice_id}")
    assert before.status_code == 200
    original_total = before.json()["total"]
    original_notes = before.json()["notes"]

    response = client.post(
        f"/v1/invoices/{invoice_id}/correct",
        json={"expected_version": 1, "changes": {}},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["review_status"] == "corrected"
    assert response.json()["version"] == 2
    assert response.json()["total"] == original_total
    assert response.json()["notes"] == original_notes

    history = client.get(f"/v1/invoices/{invoice_id}/reviews")
    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["action"] == "correct"
    assert history.json()["items"][0]["version"] == 2
    assert history.json()["items"][0]["changes"] == {"fields": {}}
