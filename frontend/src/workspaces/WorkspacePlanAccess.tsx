import type {
  PlanModuleAccess,
  WorkspacePlanAccessSnapshot,
} from "./planAccessApi";

interface WorkspacePlanAccessProps {
  locale: "en" | "ar";
  snapshot: WorkspacePlanAccessSnapshot;
}

const COPY = {
  en: {
    title: "Plan Access & Usage Limits",
    tierLabel: "Current plan",
    enabled: "Enabled",
    disabled: "Disabled",
    unlimited: "Unlimited",
    used: "used",
    remaining: "remaining",
    nearLimit: "Approaching limit",
    atLimit: "Limit reached",
    overLimit: "Over limit",
    ok: "Within limit",
    upgradeNotice: "Upgrade or plan change needed to increase capacity.",
  },
  ar: {
    title: "صلاحيات الباقة وحدود الاستخدام",
    tierLabel: "الباقة الحالية",
    enabled: "مفعّل",
    disabled: "غير مفعّل",
    unlimited: "غير محدود",
    used: "مستخدم",
    remaining: "متبقي",
    nearLimit: "قريب من الحد",
    atLimit: "تم بلوغ الحد",
    overLimit: "تجاوز الحد",
    ok: "ضمن الحد",
    upgradeNotice: "يلزم ترقية الباقة أو تعديلها لزيادة السعة.",
  },
} as const;

function statusBadgeText(
  module: PlanModuleAccess,
  locale: "en" | "ar",
): string {
  const t = COPY[locale];
  switch (module.usage_status) {
    case "disabled":
      return t.disabled;
    case "unlimited":
      return t.unlimited;
    case "near_limit":
      return t.nearLimit;
    case "at_limit":
      return t.atLimit;
    case "over_limit":
      return t.overLimit;
    default:
      return t.ok;
  }
}

export function WorkspacePlanAccess({
  locale,
  snapshot,
}: WorkspacePlanAccessProps) {
  const t = COPY[locale];
  const dir = locale === "ar" ? "rtl" : "ltr";

  return (
    <section
      dir={dir}
      aria-labelledby="plan-access-heading"
      className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2
          id="plan-access-heading"
          className="text-base font-semibold text-slate-900"
        >
          {t.title}
        </h2>
        <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700">
          {t.tierLabel}: {snapshot.plan_tier}
        </span>
      </div>

      {snapshot.commercial_status === "pending_p10" && (
        <p
          role="status"
          className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900"
        >
          {snapshot.commercial_notice[locale]}
        </p>
      )}

      {snapshot.upgrade_needed && (
        <p className="mt-2 text-sm font-medium text-amber-700">
          {t.upgradeNotice}
        </p>
      )}

      <ul className="mt-4 space-y-3">
        {snapshot.modules.map((mod) => {
          const pct =
            mod.unit_limit && mod.unit_limit > 0 && mod.current_usage !== null
              ? Math.min(
                  100,
                  Math.round((mod.current_usage / mod.unit_limit) * 100),
                )
              : 0;
          const barColor =
            mod.usage_status === "at_limit" || mod.usage_status === "over_limit"
              ? "bg-red-600"
              : mod.usage_status === "near_limit"
                ? "bg-amber-500"
                : "bg-emerald-600";

          return (
            <li
              key={mod.module_code}
              className="rounded-md border border-slate-200 p-3"
              data-module-code={mod.module_code}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium text-slate-900">
                  {mod.label[locale]}
                </span>
                <span className="text-xs font-medium text-slate-600">
                  {statusBadgeText(mod, locale)}
                </span>
              </div>

              {mod.unit_limit !== null && mod.current_usage !== null && (
                <div className="mt-2">
                  <div className="flex justify-between text-xs text-slate-600">
                    <span>
                      {mod.current_usage} / {mod.unit_limit} {t.used}
                    </span>
                    <span>
                      {mod.remaining_units ?? 0} {t.remaining}
                    </span>
                  </div>
                  <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className={`h-full ${barColor}`}
                      style={{ width: `${pct}%` }}
                      role="progressbar"
                      aria-valuenow={mod.current_usage}
                      aria-valuemin={0}
                      aria-valuemax={mod.unit_limit}
                    />
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
