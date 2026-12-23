# Tasks — P0.03 Bilingual React Shell

**Inputs** [Specification](spec.md) · [Plan](plan.md) · [Research](research.md) · [Data model](data-model.md) · [UI contract](contracts/shell-ui.md) · [Acceptance quickstart](quickstart.md)

Paths are relative to the repository root. A `[P]` task can run alongside another task with no file overlap once its dependencies are complete. All implementation and verification tasks are pending.

## Phase 1 — Setup

- [X] T001 Pin the tested Node.js 24 patch in `frontend/.nvmrc`. Define a private app package in `frontend/package.json` with React, TypeScript, Vite, TanStack React Query, ESLint, Prettier and Playwright. Add the `dev`, `preview`, `format:check`, `lint`, `typecheck`, `build` and `test:e2e` scripts. Generate `frontend/package-lock.json` and verify restoration with `npm ci`. (FR-007)
- [X] T002 [P] Configure strict TypeScript and React JSX in `frontend/tsconfig.json`, lint rules in `frontend/eslint.config.js`, and exclusions for generated output in `frontend/.prettierignore`. Include application and test code in the applicable quality checks. (FR-007)
- [X] T003 [P] Configure React and the loopback-only dev and preview servers in `frontend/vite.config.ts`. Use default ports 5173 and 4173 respectively with strict port checks, and allow a developer-supplied alternate port. (FR-001, FR-007)

## Phase 2 — Shared foundation

- [X] T004 [P] Define `en` and `ar`, their directions, and the complete typed catalogs for the heading, title and control label in `frontend/src/i18n/messages.ts`. Use the exact values in `specs/003-bilingual-react-shell/contracts/shell-ui.md`. (FR-002, FR-008)
- [X] T005 [P] Set up Playwright Chromium in `frontend/playwright.config.ts` to run the browser suite against a dedicated loopback preview of the built frontend. Use a bounded startup wait and a dedicated strict port. (FR-007)
- [X] T006 Create `frontend/index.html` and `frontend/src/main.tsx` with UTF-8 and viewport metadata, a root mount and one TanStack Query provider. Apply the initial locale metadata before the first app render and wire the mount to `App` when US1 is implemented. Keep the query client idle and independent of the active locale. (FR-001–FR-002)

## Phase 3 — US1 Use the shell in Arabic or English (P1)

**Goal** Deliver one accessible home page with Arabic RTL and English LTR.

**Independent test** In the built shell with the backend stopped, switch English → Arabic → English by keyboard at 320 and 1280 CSS pixels. Check the heading, title, language, direction, pressed state, focus, desktop mirroring and narrow reflow.

- [X] T007 [US1] Add browser checks in `frontend/tests/shell.spec.ts` for exact localized text and metadata, switching in place in both directions, pressed state, keyboard operation and focus. Check both viewport widths for clipping or overflow, assert mirrored desktop geometry, and record requests from navigation through switching to verify local-only runtime serving. (SC-001–SC-002)
- [X] T008 [US1] Build the header, main landmark, localized heading and native language buttons in `frontend/src/App.tsx`. Bind their labels and pressed state to the active locale, preserve the focused button on switching, and keep the title, root language and root direction in sync with content. Connect the shell to `frontend/src/main.tsx`. (FR-001–FR-004)
- [X] T009 [US1] Define the fluid layout, logical spacing, locally available Arabic-capable fonts, visible focus, and selected state in `frontend/src/styles.css`. Use a minimum target size of 24 by 24 CSS pixels and contrast consistent with the applicable WCAG 2.2 AA criteria. Confirm the layout and interaction assertions in `frontend/tests/shell.spec.ts` pass after building. (FR-003–FR-004, SC-001–SC-002)

## Phase 4 — US2 Start in the most appropriate language (P1)

**Goal** Apply a valid saved preference or negotiate a supported browser language before first render.

**Independent test** Run isolated browser cases for saved precedence, ordered language variants, fallback and storage failures. Select a conflicting language and verify the choice on reload and reopen.

- [X] T010 [US2] Add preference coverage in `frontend/tests/locale.spec.ts` for first-render locale, valid saved preference over browser language, ordered regional variants, unsupported and empty preferences, invalid saved values, selecting the active language, reload and reopen on the same origin, and storage read and write failures. Use context setup or initialization scripts for controlled inputs. (SC-003)
- [X] T011 [US2] Implement locale resolution and best-effort preference access in `frontend/src/i18n/locale.ts`. Validate stored values and normalize valid browser language tags using their primary subtags. Fall back to English and allow the page to continue when storage fails. (FR-005–FR-006)
- [X] T012 [US2] Use the resolver in `frontend/src/main.tsx` before first render and save explicit choices from `frontend/src/App.tsx`. Keep the document metadata, shell text and selected state consistent during updates. Rebuild and run `frontend/tests/locale.spec.ts` and `frontend/tests/shell.spec.ts`. (FR-002, FR-005–FR-006, SC-003)

## Phase 5 — US3 Start and validate from a clean checkout (P2)

**Goal** Make the shell repeatable for another contributor without starting the backend.

**Independent test** Follow the development guide from a fresh workspace with the Node version it specifies and the backend stopped. Confirm first startup, an alternate local port and the documented checks.

- [X] T013 [US3] Document tooling, locked installation, local startup, alternate ports, build, quality commands and troubleshooting in `docs/development.md`. Publish the UI contract's conventions for translated copy, direction, supplied time zone and currency formatting, and stable error-code localization. (FR-007–FR-008)
- [X] T014 [US3] Follow `docs/development.md` and `specs/003-bilingual-react-shell/quickstart.md` from a clean checkout or fresh equivalent workspace using `frontend/package-lock.json`. Verify local startup with the backend stopped, loopback binding, alternate-port recovery and all five quality checks. Save the sanitized results for T016. (FR-001, FR-007–FR-008, SC-004)

## Phase 6 — Verification and handoff

- [X] T015 Complete the keyboard, visual and screen-reader checks in `specs/003-bilingual-react-shell/quickstart.md` against both languages in the built preview. Verify the named control states, visible focus, contrast and Arabic readability, and record any discrepancies with the relevant viewport and browser. (FR-004, FR-007, SC-001–SC-003)
- [X] T016 Record the environment, revision or working-tree state, commands and results for SC-001 through SC-004 in `docs/project-status.md`. Link the planning artifacts and update the P0.03 ledger after the applicable acceptance checks pass. Record any outstanding failures as pending with their evidence. (FR-007)

## Dependencies & Execution Order

- **Setup** T001 precedes T002 and T003. Run T002 and T003 in parallel because their files are separate.
- **Foundation** T004 and T005 are independent. T006 requires the setup and catalogs. Finish the foundation before the story slices.
- **US1** T007 defines acceptance independently of the implementation. T008 builds the shell and T009 adds its layout and checks the result.
- **US2** After US1, T010 covers the intended preference transitions. T011 supplies the locale functions. T012 connects them to startup and the shell and reruns both suites.
- **US3** T013 documents the integrated behavior. T014 validates the guide. Once US2 is complete, T013 and T015 can proceed independently with separate previews or with the manual check after automated preview shutdown. Check T014 and T015 results before T016.

## Implementation Strategy

Deliver US1 as the first usable slice. US2 completes the agreed language preference behavior. US3 and final verification provide the reproducible handoff needed by P0.04. Completion requires passing all four success criteria.
