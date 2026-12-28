import type { ReactNode } from "react";
import type { Locale } from "../i18n/messages";
import type { WorkspaceAppKey } from "./workspaceApps";

interface NavItem {
  key: WorkspaceAppKey;
  labelEn: string;
  labelAr: string;
  subtitleEn: string;
  subtitleAr: string;
}

interface NavGroup {
  id: string;
  labelEn: string;
  labelAr: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    id: "workspace",
    labelEn: "Workspace",
    labelAr: "مساحة العمل",
    items: [
      {
        key: "all",
        labelEn: "All Modules",
        labelAr: "جميع الوحدات",
        subtitleEn: "Complete workspace overview across every active module.",
        subtitleAr: "نظرة شاملة على جميع وحدات مساحة العمل النشطة.",
      },
      {
        key: "overview",
        labelEn: "Daily Summary",
        labelAr: "الملخص اليومي",
        subtitleEn:
          "Daily operational summary and guided workspace onboarding.",
        subtitleAr: "الملخص التشغيلي اليومي وإعداد مساحة العمل.",
      },
    ],
  },
  {
    id: "operations",
    labelEn: "Operations",
    labelAr: "العمليات والجدولة",
    items: [
      {
        key: "appointments",
        labelEn: "Solo Appointments",
        labelAr: "مواعيد المستقلين",
        subtitleEn:
          "Profile, services, providers, schedule rules, availability, requests, calendar, and customers.",
        subtitleAr:
          "الملف المهني والخدمات ومقدمي الخدمة وقواعد الجدولة والتوافر والطلبات والتقويم والعملاء.",
      },
      {
        key: "teams",
        labelEn: "Teams & Locations",
        labelAr: "الفرق والفروع",
        subtitleEn:
          "Service locations, branches, departments, staff invitations, and multi-location schedule coordination.",
        subtitleAr:
          "مواقع الخدمة والفروع والأقسام ودعوات الموظفين وتنسيق الجداول بين الفروع.",
      },
      {
        key: "resources",
        labelEn: "Exclusive Resources",
        labelAr: "الموارد الحصرية",
        subtitleEn:
          "Manage bookable rooms, courts, and equipment alongside required providers.",
        subtitleAr:
          "إدارة الغرف والملاعب والمعدات القابلة للحجز مع مقدمي الخدمة.",
      },
      {
        key: "capacity",
        labelEn: "Capacity & Sessions",
        labelAr: "السعة والجلسات",
        subtitleEn:
          "Scheduled group occurrences, atomic seat counts, and expiring holds.",
        subtitleAr:
          "الجلسات الجماعية المجدولة وإدارة المقاعد والحجوزات المؤقتة.",
      },
    ],
  },
  {
    id: "commerce",
    labelEn: "Commerce & Clients",
    labelAr: "المبيعات والتجارة",
    items: [
      {
        key: "crm",
        labelEn: "Sales & CRM",
        labelAr: "المبيعات وإدارة العملاء",
        subtitleEn:
          "Capture leads, move deals through pipeline stages, and track assigned follow-ups.",
        subtitleAr:
          "استقطاب العملاء المحتملين وإدارة مراحل الصفقات ومتابعة المهام.",
      },
      {
        key: "payments",
        labelEn: "Payments & Billing",
        labelAr: "المدفوعات والفوترة",
        subtitleEn:
          "Invoices, provider-neutral checkout sessions, verified webhooks, and refunds.",
        subtitleAr:
          "الفواتير وجلسات الدفع الإلكتروني والتحقق من الإشعارات والاسترداد.",
      },
      {
        key: "orders",
        labelEn: "Menus & Orders",
        labelAr: "القوائم والطلبات",
        subtitleEn:
          "Publish menu items and process live orders with immutable price snapshots.",
        subtitleAr: "نشر قوائم المنتجات ومعالجة الطلبات مع حفظ لقطات الأسعار.",
      },
    ],
  },
  {
    id: "legal",
    labelEn: "Legal & Compliance",
    labelAr: "القضايا والمستندات",
    items: [
      {
        key: "legal",
        labelEn: "Cases & Documents",
        labelAr: "القضايا والمستندات",
        subtitleEn:
          "Manage legal cases, parties, restricted document vaults, and deadline tasks.",
        subtitleAr:
          "إدارة القضايا القانونية والأطراف والمستندات المقيدة ومهام المواعيد النهائية.",
      },
    ],
  },
  {
    id: "administration",
    labelEn: "Administration",
    labelAr: "الإدارة والتكاملات",
    items: [
      {
        key: "settings",
        labelEn: "Settings & Integrations",
        labelAr: "الإعدادات والتكاملات",
        subtitleEn:
          "Workspace preferences, plan access, API credentials, webhooks, and support access.",
        subtitleAr:
          "تفضيلات مساحة العمل وصلاحيات الخطة ومفاتيح API والويب هوك والدعم.",
      },
    ],
  },
];

const NAV_ITEMS_BY_KEY: Record<WorkspaceAppKey, NavItem> = Object.fromEntries(
  NAV_GROUPS.flatMap((group) => group.items).map((item) => [item.key, item]),
) as Record<WorkspaceAppKey, NavItem>;

function NavIcon({ appKey }: { appKey: WorkspaceAppKey }) {
  switch (appKey) {
    case "all":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <rect
            x="3"
            y="3"
            width="6"
            height="6"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.6"
          />
          <rect
            x="11"
            y="3"
            width="6"
            height="6"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.6"
          />
          <rect
            x="3"
            y="11"
            width="6"
            height="6"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.6"
          />
          <rect
            x="11"
            y="11"
            width="6"
            height="6"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.6"
          />
        </svg>
      );
    case "overview":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path
            d="M3 14.5L7.5 10l3.2 3L17 6.5"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M13.5 6.5H17V10"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "appointments":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <rect
            x="3"
            y="4.5"
            width="14"
            height="12.5"
            rx="2"
            stroke="currentColor"
            strokeWidth="1.6"
          />
          <path
            d="M6.5 2.5v3M13.5 2.5v3M3 8.5h14"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      );
    case "teams":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <circle
            cx="7.5"
            cy="7"
            r="2.5"
            stroke="currentColor"
            strokeWidth="1.6"
          />
          <path
            d="M3 16c.5-2.5 2.2-4 4.5-4s4 1.5 4.5 4"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
          <circle
            cx="14"
            cy="7.5"
            r="2"
            stroke="currentColor"
            strokeWidth="1.5"
          />
          <path
            d="M13 12.2c1.8.3 3.2 1.5 3.7 3.8"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
        </svg>
      );
    case "resources":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path
            d="M4 17V4.5A1.5 1.5 0 015.5 3h9A1.5 1.5 0 0116 4.5V17M2.5 17h15M8 7h4M8 10.5h4"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      );
    case "capacity":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <rect
            x="3"
            y="4"
            width="14"
            height="12"
            rx="2"
            stroke="currentColor"
            strokeWidth="1.6"
          />
          <path
            d="M6 12h8M6 8.5h5"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      );
    case "crm":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path
            d="M3 4.5h14l-5.2 6v4.5l-3.6 1.5V10.5L3 4.5z"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "payments":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <rect
            x="2.5"
            y="4.5"
            width="15"
            height="11"
            rx="2"
            stroke="currentColor"
            strokeWidth="1.6"
          />
          <path
            d="M2.5 8.5h15M6 12.5h3"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      );
    case "orders":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path
            d="M4 5h12l-1 11.5H5L4 5z"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          <path
            d="M7.5 5a2.5 2.5 0 015 0"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      );
    case "legal":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path
            d="M5 3h7l4 4v10a1 1 0 01-1 1H5a1 1 0 01-1-1V4a1 1 0 011-1z"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          <path
            d="M7.5 10.5h5M7.5 13.5h3.5"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      );
    case "settings":
      return (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <circle
            cx="10"
            cy="10"
            r="2.75"
            stroke="currentColor"
            strokeWidth="1.6"
          />
          <path
            d="M10 3v2M10 15v2M3 10h2M15 10h2M5.1 5.1l1.4 1.4M13.5 13.5l1.4 1.4M14.9 5.1l-1.4 1.4M6.5 13.5l-1.4 1.4"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      );
  }
}

export function WorkspaceShell({
  locale,
  workspaceName,
  roleLabel,
  activeApp,
  onSelectApp,
  children,
}: {
  locale: Locale;
  workspaceName: string;
  roleLabel?: string;
  activeApp: WorkspaceAppKey;
  onSelectApp: (next: WorkspaceAppKey) => void;
  children: ReactNode;
}) {
  const activeItem = NAV_ITEMS_BY_KEY[activeApp];
  const initials = workspaceName
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");

  return (
    <div className="workspace-shell">
      <aside
        className="workspace-sidebar"
        aria-label={
          locale === "ar" ? "تنقل وحدات مساحة العمل" : "Workspace modules"
        }
      >
        <div className="workspace-sidebar-identity">
          <span className="workspace-avatar" aria-hidden="true">
            {initials || "M"}
          </span>
          <div className="workspace-identity-meta">
            <strong className="workspace-identity-name">
              <bdi>{workspaceName}</bdi>
            </strong>
            {roleLabel ? (
              <span className="workspace-identity-role">{roleLabel}</span>
            ) : null}
          </div>
        </div>

        <nav className="workspace-nav">
          {NAV_GROUPS.map((group) => (
            <div key={group.id} className="workspace-nav-group">
              <span className="workspace-nav-group-label">
                {locale === "ar" ? group.labelAr : group.labelEn}
              </span>
              <div className="workspace-nav-list">
                {group.items.map((item) => {
                  const isActive = activeApp === item.key;
                  return (
                    <button
                      key={item.key}
                      type="button"
                      className="workspace-nav-item"
                      aria-current={isActive ? "page" : undefined}
                      onClick={() => onSelectApp(item.key)}
                    >
                      <span className="workspace-nav-icon">
                        <NavIcon appKey={item.key} />
                      </span>
                      <span>
                        {locale === "ar" ? item.labelAr : item.labelEn}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>
      </aside>

      <div className="workspace-main">
        {activeApp !== "all" ? (
          <div className="workspace-module-banner">
            <div className="workspace-module-banner-text">
              <span className="workspace-module-eyebrow">
                {locale === "ar" ? "وحدة نشطة" : "Active module"}
              </span>
              <h2 className="workspace-module-title">
                {locale === "ar" ? activeItem.labelAr : activeItem.labelEn}
              </h2>
              <p className="workspace-module-subtitle">
                {locale === "ar"
                  ? activeItem.subtitleAr
                  : activeItem.subtitleEn}
              </p>
            </div>
            <button
              type="button"
              className="workspace-module-all-btn"
              onClick={() => onSelectApp("all")}
            >
              {locale === "ar" ? "عرض كل الوحدات" : "View all modules"}
            </button>
          </div>
        ) : null}
        <div className="workspace-main-body">{children}</div>
      </div>
    </div>
  );
}
