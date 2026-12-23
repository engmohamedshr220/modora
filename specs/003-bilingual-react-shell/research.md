# Research — P0.03 Bilingual React Shell

**Reviewed** 2026-12-22

## R1 — Frontend tooling and reproducibility

**Decision** Use the project's React, TypeScript, Vite and TanStack React Query stack in `frontend/`, with Node.js 24 LTS, npm and a committed `package-lock.json`. Plan for React 19, Vite 8 and TanStack Query 5. Select mutually compatible supported patches during implementation, pin the tested Node patch in `.nvmrc` and use the lock with `npm ci`. Use project-local ESLint, Prettier and the TypeScript compiler.

**Rationale** Node 24 is an LTS line and meets Vite's runtime requirements. The lockfile and pinned runtime give a fresh checkout a defined dependency graph. The Query provider can be initialized once at the root for future feature work. The foundation already reserves `frontend/` and the quality tools. [Node.js release schedule](https://nodejs.org/en/about/previous-releases) · [Vite setup and runtime requirements](https://vite.dev/guide/#scaffolding-your-first-vite-project) · [Vite 8 release](https://vite.dev/blog/announcing-vite8) · [npm ci](https://docs.npmjs.com/cli/v11/commands/npm-ci) · [TanStack Query client provider](https://tanstack.com/query/latest/docs/framework/react/reference/functions/QueryClientProvider) · [Development guide](../../docs/development.md)

**Alternatives considered** A new package manager brings a second toolchain decision with no existing frontend workspace to migrate. Django templates would diverge from the architecture and tie the shell's smoke check to the backend. [Architecture](../../docs/architecture.md)

## R2 — Messages and initial language

**Decision** Keep two small typed dictionaries in source control, keyed by their intended use in the shell. Resolve the locale before the first React render. Use a valid explicit saved choice, the first supported browser preference after normalizing valid language tags to their primary subtag, then English. Selecting a choice updates the current render and attempts to save only `ar` or `en`.

**Rationale** Both catalogs are small and can load with the app. Identical types catch missing keys during type checking. Browser preferences already have an order and can include regional tags. A single locale determines messages, title and direction, and storage access can fail independently of UI state. [Browser language preferences](https://developer.mozilla.org/en-US/docs/Web/API/Navigator/languages) · [Web storage behavior](https://developer.mozilla.org/en-US/docs/Web/API/Window/localStorage)

**Alternatives considered** A translation library earns its cost once features need plural rules, interpolation or asynchronously loaded catalogs. Language in the URL adds routing and public URL policy. Server-side language preferences depend on P1 identity and settings. Cookies add request state to a browser-only preference.

## R3 — Direction, controls and readable layout

**Decision** Put matching `lang` and `dir` on the document root. Use CSS logical properties and ordinary layout order for the shell. Use two native buttons in a localized, labeled group with one pressed state, explicit language and direction on the endonyms, and stable focus. Use system fonts with Arabic coverage and avoid remote assets for this local shell.

**Rationale** Document direction applies to both rendering and semantics. Logical margins and alignment follow the base direction. Native buttons provide keyboard activation and the pressed state exposes the current choice. Test keyboard operation, focus order and visibility, reflow, document and part languages, contrast and target size. [W3C structural direction guidance](https://www.w3.org/International/questions/qa-html-dir) · [WAI button pattern](https://www.w3.org/WAI/ARIA/apg/patterns/button/) · [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

**Alternatives considered** Per-language layouts duplicate structure. CSS-only direction cannot declare the page's language or semantic base direction. A popup or custom radio widget adds interaction states for two short choices.

## R4 — Formatting and future error messages

**Decision** Establish conventions in the UI contract and publish them in the development guide during implementation. Future features use standard locale-aware formatters with the active display locale and the time zone, calendar or currency supplied for the value. Monetary arithmetic stays in the owning service and exact decimal API values retain their precision. Clients map stable Problem Details codes to local messages with a localized generic fallback for unknown codes. A feature that calls the shared API can pass the active language through `Accept-Language`.

**Rationale** Interface language can differ from the business time zone or currency. Documented API codes remain stable when human-readable server text changes language. No current shell view needs date, amount, error or network adapters. [JavaScript internationalization APIs](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Intl) · [Modora contract conventions](../../docs/contract-conventions.md)

**Alternatives considered** Guessing currency or time zone from language would misrepresent supplied data. Parsing server titles or details as error identifiers couples message handling to mutable copy.

## R5 — Local serving and feature boundaries

**Decision** Serve a single root route through the standalone Vite dev or preview process bound to IPv4 loopback. Reject an occupied port at startup and document the alternate-port invocation. Bundle both catalogs and use locally available fonts. Keep the React Query client idle. No runtime value, login, proxy, backend service or customer fixture is needed to render and switch the shell.

**Rationale** This proves the frontend independently of P0.02 and creates a build that P0.04 can exercise in CI. A separate API proxy, router, and integration hooks can follow the first consumers. [Vite host and port configuration](https://vite.dev/config/server-options.html#server-host) · [Modora roadmap](../../docs/roadmap.md)

**Alternatives considered** Compose integration would tie a frontend smoke check to a broader stack. Stub APIs would add interfaces and behavior outside the acceptance scenarios.

## R6 — Acceptance in a real browser

**Decision** Use Playwright Chromium against the loopback preview of the built app. Cover locale negotiation, runtime switching, reload and reopen, storage failure, document metadata, focus, and visible mirroring across 320 and 1280 CSS pixels. Use isolated browser contexts for preference cases. Add a manual keyboard, contrast, target-size and screen-reader check to the implementation acceptance run.

**Rationale** Browser behavior drives locale, storage and layout. The preview smoke exercises what the build actually serves. Automated DOM checks verify focus and selected state. Manual review captures the visible focus indicator, Arabic readability and announcements. [Playwright browser emulation](https://playwright.dev/docs/emulation) · [Playwright web server](https://playwright.dev/docs/test-webserver) · [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

**Alternatives considered** A mock DOM suite cannot establish reflow or mirror geometry. Screenshots alone do not prove keyboard or preference behavior. CI execution and wider browser release coverage belong to later roadmap work.
