from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime

import httpx

from .config import PaymentSettings
from .models import TaxpayerVerification

SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
SERVICE_NS = "services.rs.ge"


class RevenueServiceTaxpayerClient:
    """Read-only taxpayer lookup through the Revenue Service Get_Payer_Info SOAP method."""

    def __init__(
        self,
        settings: PaymentSettings,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._client = client

    async def verify(self, tax_id: str) -> TaxpayerVerification:
        checked_at = datetime.now(UTC)
        username = self._settings.rs_ge_username
        password = self._settings.rs_ge_password
        if not username or not password:
            return TaxpayerVerification(
                status="not_configured", tax_id=tax_id, checked_at=checked_at
            )

        envelope = ET.Element(f"{{{SOAP_NS}}}Envelope")
        body = ET.SubElement(envelope, f"{{{SOAP_NS}}}Body")
        operation = ET.SubElement(body, f"{{{SERVICE_NS}}}Get_Payer_Info")
        ET.SubElement(operation, f"{{{SERVICE_NS}}}userName").text = username.get_secret_value()
        ET.SubElement(operation, f"{{{SERVICE_NS}}}password").text = password.get_secret_value()
        ET.SubElement(operation, f"{{{SERVICE_NS}}}saidCode").text = tax_id
        payload = ET.tostring(envelope, encoding="utf-8", xml_declaration=True)
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": '"services.rs.ge/Get_Payer_Info"',
        }
        owns_client = self._client is None
        client = self._client or httpx.AsyncClient(timeout=10.0)
        try:
            response = await client.post(
                self._settings.rs_ge_service_url,
                content=payload,
                headers=headers,
            )
            response.raise_for_status()
            root = ET.fromstring(response.content)
        except (httpx.HTTPError, ET.ParseError, ValueError):
            return TaxpayerVerification(
                status="unavailable", tax_id=tax_id, checked_at=checked_at
            )
        finally:
            if owns_client:
                await client.aclose()

        response_status = _text_by_local_name(root, "ResponseStatus")
        if response_status is None or response_status.casefold() != "true":
            return TaxpayerVerification(
                status="unavailable", tax_id=tax_id, checked_at=checked_at
            )

        returned_tax_id = _text_by_local_name(root, "SaidCode")
        taxpayer_name = _text_by_local_name(root, "Name")
        vat_date = _text_by_local_name(root, "isVatDate")
        if returned_tax_id is None or returned_tax_id.strip() != tax_id.strip():
            return TaxpayerVerification(
                status="mismatch",
                tax_id=tax_id,
                taxpayer_name=taxpayer_name,
                checked_at=checked_at,
            )

        parsed_vat_date = _parse_registry_date(vat_date)
        if vat_date and parsed_vat_date is None:
            return TaxpayerVerification(
                status="unavailable",
                tax_id=tax_id,
                taxpayer_name=taxpayer_name,
                checked_at=checked_at,
            )
        return TaxpayerVerification(
            status="verified",
            tax_id=tax_id,
            taxpayer_name=taxpayer_name,
            vat_registered=parsed_vat_date is not None,
            vat_registration_date=parsed_vat_date.isoformat() if parsed_vat_date else None,
            checked_at=checked_at,
        )


def _text_by_local_name(root: ET.Element, name: str) -> str | None:
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == name:
            return (element.text or "").strip()
    return None


def _parse_registry_date(value: str | None) -> date | None:
    if not value:
        return None
    normalized = value.strip()
    try:
        return datetime.fromisoformat(normalized.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(normalized[:10])
        except ValueError:
            return None
