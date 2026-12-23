# Acceptance Quickstart — P0.03 Bilingual React Shell

These commands describe the acceptance run after implementation. Run with the backend stopped in a clean checkout. Install the Node.js patch from `frontend/.nvmrc` and use its npm. The initial package and browser downloads need network access. The running shell uses bundled assets and needs only its local web origin.

## Local development

From the repository root:

```sh
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173/`. Confirm the home heading and language control display, then stop the server with Ctrl+C. If the port is occupied, run `npm run dev -- --port 5174` and open that origin. A different port has its own language preference.

## Build and check

From `frontend/`:

```sh
npx playwright install chromium
npm run format:check
npm run lint
npm run typecheck
npm run build
npm run test:e2e
```

The tests start and stop their own preview server at `http://127.0.0.1:4173/` and check the built output in `dist/`. Keep the preview port free. After the automated run, start `npm run preview` to perform the manual checks below against that address. Stop it when finished.

## Acceptance checks

| Criteria | Procedure and expected result |
| --- | --- |
| SC-001 | Start in English and select العربية, then English. Both directions update the exact visible and metadata values in the [UI contract](contracts/shell-ui.md). Check that the navigation does not reload or change the address and no backend or third-party request is sent. |
| SC-002 | Inspect Arabic and English at 320 and 1280 CSS pixels, confirm no horizontal overflow or clipping, and verify that the desktop brand and control positions mirror. Confirm Arabic text shapes correctly and selected state is distinguishable without color. Tab and Shift+Tab through the native choices, activate with Enter and Space, and verify focus remains visibly on the chosen button. With a screen reader, verify the group name, language labels and pressed state. Check text and focus-indicator contrast and minimum control target size. |
| SC-003 | Use isolated contexts for Arabic-first, English-first, unsupported followed by supported, unsupported-only and empty preferences. Override a conflicting browser preference by explicitly choosing a language. Reload and close/reopen a page in the same browser context and origin. Seed an invalid saved value, block storage access, and simulate a write failure separately. Each case must follow the [locale model](data-model.md) and allow in-page switching. |
| SC-004 | Follow the install, start and check procedures from a clean checkout. Confirm all five checks pass, the production build renders the shell and the development guide covers translations, direction, formatting and error messages. |

Record the Git revision or working-tree state, operating system, Node/npm and browser versions, commands and SC-001 through SC-004 results in `docs/project-status.md`. Record any limitations and the sanitized failure summary if a check cannot pass.
