import { useWallet } from "../store";
import { formatMinor } from "../money";
import { IconRequest } from "../components/Icons";
import { useLanguage } from "../i18n";

export function RequestView() {
  const { t } = useLanguage();
  const req = useWallet((s) => s.requests[0]);
  return (
    <section className="card p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="w-9 h-9 rounded-lg bg-tbc-300/10 ring-1 ring-tbc-300/30 text-tbc-200 flex items-center justify-center">
            <IconRequest width={18} height={18} />
          </div>
          <div>
            <div className="label">{t("customerRequest")}</div>
            <h2 className="mt-1 text-base font-semibold text-white">
              {t("georgianRequest")}
            </h2>
          </div>
        </div>
        <div className="text-right">
          <div className="label">{t("cap")}</div>
          <div className="mt-0.5 text-lg font-semibold text-tbc-200 tabular">
            {formatMinor(req.cap_minor, req.currency)}
          </div>
        </div>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <div className="rounded-lg bg-navy-900/60 border border-navy-700/60 p-3">
          <div className="label" lang="ka">ქართული</div>
          <div className="mt-1.5 text-sm text-white leading-relaxed" lang="ka">
            {req.text_ka}
          </div>
        </div>
        <div className="rounded-lg bg-navy-900/60 border border-navy-700/60 p-3">
          <div className="label" lang="en">English</div>
          <div className="mt-1.5 text-sm text-white leading-relaxed" lang="en">
            {req.text_en}
          </div>
        </div>
      </div>

      <div className="mono mt-3">
        {t("requestId")}: {req.request_id} · {t("createdAt")}: {req.created_at}
      </div>
    </section>
  );
}
