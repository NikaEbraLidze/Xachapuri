import { useEffect, useState, type FormEvent } from "react";
import { useLanguage, type MessageKey } from "../i18n";
import { formatMinor } from "../money";
import {
  paymentsApi,
  type InvoiceEvidenceReport,
  type InvoiceEvidenceSubmission,
  type StoredOrder,
} from "../payments";

const CHECK_LABELS: Record<string, MessageKey> = {
  seller_tax_id_matches_quoted_merchant: "invoiceCheckSeller",
  currency_matches_payment: "invoiceCheckCurrency",
  line_items_match_quote: "invoiceCheckItems",
  delivery_matches_quote: "invoiceCheckDelivery",
  total_matches_paid_order: "invoiceCheckTotal",
  seller_tax_id_confirmed_by_revenue_service: "invoiceCheckRegistry",
  invoice_vat_claim_matches_revenue_service: "invoiceCheckVat",
};

export function InvoiceEvidencePanel({
  order,
  token,
}: {
  order: StoredOrder;
  token: string;
}) {
  const { t } = useLanguage();
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [sellerTaxId, setSellerTaxId] = useState(order.order.seller_tax_id ?? "");
  const [sellerVatRegistered, setSellerVatRegistered] = useState(
    order.order.seller_vat_registered === false ? "false" : "true"
  );
  const [total, setTotal] = useState(String(order.order.total_minor));
  const [delivery, setDelivery] = useState(String(order.order.delivery_minor));
  const [vatAmount, setVatAmount] = useState("");
  const [lineItems, setLineItems] = useState(order.order.line_items.map((item) => ({ ...item })));
  const [document, setDocument] = useState<File | undefined>();
  const [report, setReport] = useState<InvoiceEvidenceReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    void paymentsApi
      .getInvoiceEvidence(order.order.order_id, token)
      .then((saved) => {
        if (!cancelled) setReport(saved);
      })
      .catch((cause) => {
        if (!cancelled && (cause as { status?: number }).status !== 404) {
          setError((cause as Error).message);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [order.order.order_id, token]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!document) {
      setError(t("invoiceMissingPdf"));
      return;
    }
    if (document.size > 5 * 1024 * 1024) {
      setError(t("invoicePdfTooLarge"));
      return;
    }
    const parsedTotal = Number(total);
    const parsedDelivery = Number(delivery);
    const parsedVat = vatAmount.trim() ? Number(vatAmount) : null;
    if (
      !Number.isSafeInteger(parsedTotal) ||
      parsedTotal < 0 ||
      !Number.isSafeInteger(parsedDelivery) ||
      parsedDelivery < 0 ||
      (parsedVat !== null && (!Number.isSafeInteger(parsedVat) || parsedVat < 0)) ||
      lineItems.some(
        (item) =>
          !Number.isSafeInteger(item.quantity) ||
          item.quantity < 1 ||
          !Number.isSafeInteger(item.unit_amount_minor) ||
          item.unit_amount_minor < 0
      )
    ) {
      setError(t("invoiceInvalidAmounts"));
      return;
    }

    setBusy(true);
    setError("");
    try {
      const submission: InvoiceEvidenceSubmission = {
        invoice_number: invoiceNumber.trim(),
        seller_tax_id: sellerTaxId.trim(),
        seller_vat_registered: sellerVatRegistered === "true",
        currency: "GEL",
        line_items: lineItems.map(({ sku, quantity, unit_amount_minor }) => ({
          sku: sku.trim(),
          quantity,
          unit_amount_minor,
        })),
        delivery_minor: parsedDelivery,
        total_minor: parsedTotal,
        vat_minor: parsedVat,
        document_pdf_base64: await fileToBase64(document),
      };
      setReport(
        await paymentsApi.submitInvoiceEvidence(order.order.order_id, token, submission)
      );
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const taxpayerMessage: Record<InvoiceEvidenceReport["taxpayer"]["status"], MessageKey> = {
    verified: "invoiceRegistryVerified",
    not_configured: "invoiceRegistryNotConfigured",
    unavailable: "invoiceRegistryUnavailable",
    mismatch: "invoiceRegistryMismatch",
  };

  return (
    <section className="relative mt-6 rounded-2xl border border-tbc-200 bg-white p-5 sm:p-6">
      <h2 className="text-lg font-extrabold text-tbc-500">{t("invoiceEvidenceTitle")}</h2>
      <p className="mt-2 text-sm text-tbc-400">{t("invoiceEvidenceIntro")}</p>
      <p className="mt-2 text-xs text-amber-800">{t("invoiceDocumentNotRetained")}</p>

      {report && (
        <div className={`mt-4 rounded-xl border px-4 py-3 ${report.match_status === "matched" ? "border-emerald-200 bg-emerald-50" : "border-amber-200 bg-amber-50"}`}>
          <div className="font-bold text-tbc-500">
            {t(report.match_status === "matched" ? "invoiceMatched" : "invoiceNeedsReview")}
            <span className="ml-2 text-xs font-semibold">{t("invoiceRevision", { revision: report.revision })}</span>
          </div>
          <p className="mt-2 text-sm text-tbc-500">{t(taxpayerMessage[report.taxpayer.status])}</p>
          {report.taxpayer.taxpayer_name && (
            <p className="mt-1 text-sm text-tbc-500">
              {report.taxpayer.taxpayer_name} · {report.taxpayer.tax_id}
              {report.taxpayer.vat_registration_date ? ` · VAT from ${report.taxpayer.vat_registration_date}` : ""}
            </p>
          )}
          {report.vat_minor !== null && (
            <p className="mt-1 text-sm text-tbc-500">
              {t("invoiceVatAmount")}: {formatMinor(report.vat_minor)}
            </p>
          )}
          <div className="mt-3">
            <div className="label">{t("invoiceReportChecks")}</div>
            <ul className="mt-2 space-y-1 text-sm">
              {report.checks.map((check) => (
                <li key={check.code} className={check.passed ? "text-emerald-800" : "text-amber-900"}>
                  {check.passed ? "✓" : "!"} {t(CHECK_LABELS[check.code] ?? "invoiceReportChecks")}
                  {check.expected !== null && check.actual !== null && check.expected !== check.actual && (
                    <span className="ml-1 text-xs">({String(check.actual)} / {String(check.expected)})</span>
                  )}
                </li>
              ))}
            </ul>
          </div>
          <div className="mt-3 break-all font-mono text-xs text-tbc-400">SHA-256 {report.document_sha256}</div>
        </div>
      )}

      <form onSubmit={(event) => void submit(event)} className="mt-5 grid gap-4 sm:grid-cols-2">
        <label className="block text-sm font-semibold text-tbc-500">
          {t("invoiceNumber")}
          <input required maxLength={100} value={invoiceNumber} onChange={(event) => setInvoiceNumber(event.target.value)} className="input-bg mt-1 block w-full px-3 py-2" />
        </label>
        <label className="block text-sm font-semibold text-tbc-500">
          {t("sellerTaxId")}
          <input required maxLength={32} value={sellerTaxId} onChange={(event) => setSellerTaxId(event.target.value)} className="input-bg mt-1 block w-full px-3 py-2" />
        </label>
        <label className="block text-sm font-semibold text-tbc-500">
          {t("invoiceTotal")}
          <input required type="number" min="0" step="1" value={total} onChange={(event) => setTotal(event.target.value)} className="input-bg mt-1 block w-full px-3 py-2" />
          <span className="mt-1 block text-xs font-normal">{t("invoiceExpected", { amount: formatMinor(order.order.total_minor) })}</span>
        </label>
        <label className="block text-sm font-semibold text-tbc-500">
          {t("invoiceDelivery")}
          <input required type="number" min="0" step="1" value={delivery} onChange={(event) => setDelivery(event.target.value)} className="input-bg mt-1 block w-full px-3 py-2" />
        </label>
        <label className="block text-sm font-semibold text-tbc-500">
          {t("invoiceVatAmount")}
          <input type="number" min="0" step="1" value={vatAmount} onChange={(event) => setVatAmount(event.target.value)} className="input-bg mt-1 block w-full px-3 py-2" />
        </label>
        <label className="block text-sm font-semibold text-tbc-500">
          {t("invoiceVatStatus")}
          <select value={sellerVatRegistered} onChange={(event) => setSellerVatRegistered(event.target.value)} className="input-bg mt-1 block w-full px-3 py-2">
            <option value="true">Yes</option>
            <option value="false">No</option>
          </select>
        </label>

        <div className="sm:col-span-2 rounded-xl border border-tbc-100 p-3">
          <div className="label">{t("invoiceCheckItems")}</div>
          {lineItems.map((item, index) => (
            <div key={`${item.sku}-${index}`} className="mt-3 grid gap-2 sm:grid-cols-3">
              <label className="text-xs font-semibold text-tbc-400">{t("invoiceSku")}
                <input value={item.sku} onChange={(event) => setLineItems((items) => items.map((entry, i) => i === index ? { ...entry, sku: event.target.value } : entry))} className="input-bg mt-1 block w-full px-2 py-1.5 text-sm" />
              </label>
              <label className="text-xs font-semibold text-tbc-400">{t("invoiceQuantity")}
                <input type="number" min="1" step="1" value={item.quantity} onChange={(event) => setLineItems((items) => items.map((entry, i) => i === index ? { ...entry, quantity: Number(event.target.value) } : entry))} className="input-bg mt-1 block w-full px-2 py-1.5 text-sm" />
              </label>
              <label className="text-xs font-semibold text-tbc-400">{t("invoiceUnitPrice")}
                <input type="number" min="0" step="1" value={item.unit_amount_minor} onChange={(event) => setLineItems((items) => items.map((entry, i) => i === index ? { ...entry, unit_amount_minor: Number(event.target.value) } : entry))} className="input-bg mt-1 block w-full px-2 py-1.5 text-sm" />
              </label>
            </div>
          ))}
        </div>

        <label className="sm:col-span-2 block text-sm font-semibold text-tbc-500">
          {t("invoiceDocument")}
          <input required type="file" accept="application/pdf,.pdf" onChange={(event) => setDocument(event.target.files?.[0])} className="mt-1 block w-full text-sm" />
        </label>
        {error && <p role="alert" className="sm:col-span-2 break-all text-sm text-red-700">{t("invoiceSubmitError")}: {error}</p>}
        <button className="btn-primary sm:col-span-2" disabled={busy} type="submit">
          {busy ? t("invoiceChecking") : t("invoiceSubmit")}
        </button>
      </form>
    </section>
  );
}

async function fileToBase64(file: File): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  const chunkSize = 0x8000;
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize));
  }
  return btoa(binary);
}
