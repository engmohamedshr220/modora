# Implementation Plan — P0.03 Bilingual React Shell

**Branch** `003-bilingual-react-shell` · **Date** 2026-12-22 · **Spec** [spec.md](spec.md)

## Summary

Create a standalone home shell at `/` using the approved frontend stack. Ship Arabic and English messages together, initialize the browser locale before the first render, and use one layout that responds to the document's direction. Verify a production build in a local browser and publish the contributing instructions. This is a planning deliverable. The source paths and commands below describe future implementation.

## Technical Context

**Language/Version**: TypeScript on Node.js 24 LTS for development tooling. Use the exact supported Node patch recorded in `frontend/.nvmrc`.
**Primary Dependencies**: React 19, TypeScript, Vite 8 and TanStack React Query 5. Use npm with a committed lockfile, ESLint, Prettier, `tsc --noEmit`, and Playwright. Select compatible patches when generating the first lockfile.
**Storage**: N/A
**Client state** Local storage for the explicit language preference, backed by in-memory state for the current page.
**Testing** Built-app Playwright Chromium acceptance at 320 and 1280 CSS pixels, plus manual keyboard, visual and screen-reader acceptance.
**Target platform** Local modern web browsers on desktop and mobile layouts. Start with macOS arm64 for the documented clean-checkout run.
**Project type** Standalone frontend in the existing modular-monolith repository.
**Performance goals** Switch languages in place with both catalogs bundled and zero backend or third-party requests in the shell.
**Scope** One root page, two locales, one preference. No runtime dependency on P0.02 services. P0.04 owns CI and staging. [Research decisions](research.md)

## Constitution Check

The local Spec Kit constitution is an unfilled template. Apply the engineering instructions in `AGENTS.md`, the coding restrictions and the roadmap as the effective gates without ratifying or altering the constitution.

| Gate | Before research | After design |
| --- | --- | --- |
| Follow the modular-monolith layout and minimize abstractions | Root `frontend/` and the prescribed stack | One entry point, one shell, existing browser facilities for localization and no new server layer. |
| Keep tenant and business operations behind the shared backend contracts | Shell has no tenant, authorization or domain behavior | Locale preference is browser-only. Query provider is idle. The UI contract refers future feature calls to the common `/v1` conventions. |
| Verify applicable behavior and record evidence | Plan browser and reproducibility checks | The UI contract defines observable metadata, controls and geometry. Quickstart maps checks to SC-001 through SC-004. |
| Keep changes scoped and preserve existing behavior | Planning stop before code | No backend changes, migrations, credentials, changes to the local Compose stack or staging work are needed. |

All applicable design gates pass. Runtime acceptance remains a future implementation task.

## Project Structure

### Documentation

```text
specs/003-bilingual-react-shell/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── tasks.md
├── checklists/requirements.md
└── contracts/shell-ui.md
```

### Planned source locations

```text
frontend/
├── .nvmrc
├── .prettierignore
├── index.html
├── package.json
├── package-lock.json
├── eslint.config.js
├── tsconfig.json
├── vite.config.ts
├── playwright.config.ts
├── src/
│   ├── main.tsx
│   ├── App.tsx
│   ├── styles.css
│   └── i18n/
│       ├── messages.ts
│       └── locale.ts
└── tests/
    ├── shell.spec.ts
    └── locale.spec.ts
docs/
├── development.md
└── project-status.md
```

Keep frontend commands and configuration together in `frontend/`. Root ignore rules already cover dependency directories, builds and Playwright artifacts. Keep durable developer instructions and eventual verification evidence in the two existing docs files.

## Design and delivery sequence

1. **Shared setup** Define the locked frontend package, compiler and local development commands. Bind both Vite dev and preview explicitly to `127.0.0.1`, with default ports 5173 and 4173 respectively and strict port checks. No backend proxy, environment file or remote assets.
2. **Shared foundation** Define locale metadata and message keys, root document and React entry. Mount one Query client for the lifetime of the app. Resolve and apply the locale and title before rendering the first shell. Add the local Playwright harness configured to serve the build on the preview port.
3. **US1** Build the single bilingual shell and accessible in-page control. Use one layout and CSS logical properties. Keep both language buttons mounted through switching. Validate language metadata, text, state, focus, zero external runtime requests, mirrored desktop geometry and responsive reflow.
4. **US2** Add origin-local preference persistence and browser-language negotiation. Centralize each in `i18n/locale.ts`. Give storage operations a best-effort failure path and use one locale as the source for all render state. Verify priority, regional variants, unknown values and blocked reads or writes.
5. **US3** Document the clean-checkout commands, alternate port, and the shared frontend conventions. Verify the scaffolding, built experience and checks with the backend stopped. Record sanitized acceptance evidence and leave P0.04 automation to its own spec.

## Phase outputs

- **Phase 0** [Research decisions and sources](research.md)
- **Phase 1** [Locale and preference model](data-model.md), [UI contract](contracts/shell-ui.md), and [acceptance quickstart](quickstart.md)
- **Phase 2** [Dependency-ordered tasks](tasks.md)

No OpenAPI operation, webhook, database migration, deployment or tenant scope is introduced by the shell. Future business operations follow the contracts and evidence requirements for their owning features.
