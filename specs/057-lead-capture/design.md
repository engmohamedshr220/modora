# Lead Dashboard Design

The Lead dashboard uses the existing `Modora Admin` design system in Stitch project `10084543633488553359`.

| View | Stitch screen | Design intent |
| --- | --- | --- |
| English desktop, LTR | `projects/10084543633488553359/screens/66a281ba5fd942a5a056a0ac3ab03596` — “Modora — CRM Leads Workspace” | Filterable lead table, create action, contact detail/edit, stale edit recovery, and provider read-only state. Implement responsively at 1280 CSS px. |
| Arabic mobile, RTL | `projects/10084543633488553359/screens/b4491c97af7748ccaa4ef09b19b8d3e6` — “Modora — CRM Leads Workspace (320px Mobile Arabic RTL)” | Stacked filters and lead cards, full-width actions, RTL ordering, and a single-column edit state. Implement and verify at 320 CSS px with no horizontal overflow. |

Both screens follow the existing navy, white-surface, thin-border admin theme. The implementation reuses the workspace shell, native form controls, and existing responsive patterns; contact data comes from the live Leads API. Contact search was removed from both screens because the contract intentionally does not expose PII in URL filters. The supported filters are source, assignee, and unassigned. The Stitch screens are design references, not production data sources.
