# Feature Specification — P0.03 Bilingual React Shell

**Feature branch** `003-bilingual-react-shell`\
**Created** 2026-12-22\
**Status** Ready for planning\
**Roadmap** [P0.03 Engineering baseline](../../docs/roadmap.md#p0--engineering-baseline)

## User Scenarios & Testing

### User Story 1 — Use the shell in Arabic or English (P1)

As a visitor, I can read Modora's home shell and change its language and reading direction so I can use it in my preferred language.

**Independent test** Open the home page, select Arabic and then English without reloading, and repeat using only the keyboard. Check the document language, title, visible copy, layout, active language, and focus at 320 and 1280 CSS pixels.

1. **Given** the English shell, **when** I select العربية, **then** the home heading, page title and language-control label appear in Arabic, the page reports Arabic and right-to-left direction, and Arabic is visibly and programmatically selected. The address and keyboard focus on the activated control are preserved.
2. **Given** the Arabic shell, **when** I select English, **then** the corresponding text and page metadata switch to English and the layout returns to left-to-right on the same page.
3. **Given** either language at the desktop width, **when** I compare the layouts, **then** the Modora identity is at the reading start and the language controls are at the reading end. At the narrow width, the page reflows and both choices remain readable and reachable without horizontal scrolling.
4. **Given** I use a keyboard, **when** I tab through the language controls and activate each, **then** focus is visible, the choices are distinguishable by name and selected state, and I can tab away normally.

### User Story 2 — Start in the most appropriate language (P1)

As a returning visitor, I see the language I chose when I open the shell again in the same browser. On my first visit, the shell starts in a language I am likely to understand.

**Independent test** Open fresh browser contexts with Arabic, English and unsupported preferences. In another context select a language that differs from the browser preference, reload, and repeat with corrupt and unavailable preference storage.

1. **Given** I explicitly chose a supported language and return to the same site origin in the same browser profile with storage available, **when** I reload or reopen the page, **then** my choice takes priority over my browser language and is applied to the first rendered shell.
2. **Given** I have no valid saved choice, **when** my browser advertises one or more preferences, **then** the first supported preference supplies the page language. Arabic and English regional variants are treated as Arabic and English respectively. English is used if none match.
3. **Given** preference storage is blocked, **when** I open the shell and switch languages, **then** initial rendering follows the browser/default rule, and switching still updates the current page.

### User Story 3 — Start and validate the frontend from a clean checkout (P2)

As a Modora contributor, I can follow the development guide to run and check the frontend independently so I have a reproducible baseline for building product screens.

**Independent test** From a clean checkout with the documented frontend tooling, install locked dependencies, launch the shell while the backend is stopped, and run the documented build and validation checks.

1. **Given** the frontend prerequisites, **when** I follow the documented setup, **then** the home shell opens on a local address without backend services, credentials or tenant setup.
2. **Given** a clean checkout, **when** I run the documented quality commands, **then** formatting, linting, type checking, build and automated browser acceptance each exit successfully. The built shell serves the same home experience.
3. **Given** I am starting a product screen in a later feature, **when** I use the documented frontend conventions, **then** I can identify the source for translated messages, the layout direction rules, and the rules for displaying localized dates, amounts and integration errors.

### Edge Cases

- Missing, empty, or unrecognized saved language values are ignored.
- A preference such as `fr-FR` followed by `ar-EG` selects Arabic. Unsupported or malformed entries are skipped and an empty list falls back to English.
- Choosing the already active language is valid and records the explicit preference if storage is available.
- A browser that refuses to save a preference still shows the selected language for the current page. The browser/default rule applies at the next startup if there is no valid saved choice.
- The native labels English and العربية remain in their own language in either mode. Language controls use stable interaction order and the Modora name remains recognizable in both directions.

## Requirements

### Functional Requirements

- **FR-001** The home shell MUST be usable on a local address with zero backend or third-party runtime requests. It MUST contain the Modora identity, a home heading and a language control.
- **FR-002** The shell MUST have complete Arabic and English messages for its heading, page title and language-control label. The first rendered shell and each language change MUST set the matching page language and base direction. Switching MUST preserve the page address and avoid reloading.
- **FR-003** At desktop width, the Modora identity and language controls MUST occupy the reading start and end respectively. At 320 CSS pixels, both languages MUST fit without horizontal scrolling or clipping.
- **FR-004** The language controls MUST stay available in both languages and show each choice in its own language. The active choice MUST have a visible and programmatically exposed state. Keyboard users MUST be able to reach and activate each choice, retain visible focus on switching, and leave the control normally.
- **FR-005** At startup, the shell MUST use a valid saved choice first, then the first supported browser preference, then English. Supported regional variants MUST resolve to their base language. Invalid values MUST be ignored.
- **FR-006** An explicit choice MUST survive reload and reopen on the same site origin and browser profile when storage is available. Storage failures MUST allow rendering and language switching to continue in the current page. Only the selected language is saved by this feature.
- **FR-007** A documented clean-checkout workflow MUST provide a reproducible install, local start, formatting check, lint, type check, build and automated browser acceptance. Verification MUST exercise the built shell with the backend unavailable and include a manual keyboard and layout review in both languages.
- **FR-008** The development guide MUST document shared frontend conventions for translated copy, bidirectional layout, localization of dates and monetary amounts using their supplied time zone and currency, and mapping stable integration error codes to localized messages. The shell needs no live product data to demonstrate these conventions.

### Key Entities

- **Display locale** — English or Arabic. Each locale has a reading direction and a complete set of shell messages.
- **Language preference** — An explicit visitor selection confined to this site origin and browser profile.

## Success Criteria

### Measurable Outcomes

- **SC-001** One English-to-Arabic and one Arabic-to-English switch on the home page each update the title, heading, control label, selected state and reported language and direction without loading a new page. The shell renders with zero requests to backend or third-party services. (FR-001–FR-002, FR-004)
- **SC-002** All four combinations of language and viewport width (320 and 1280 CSS pixels) keep the controls usable and the content unclipped without horizontal page overflow. The desktop endpoints mirror. Both language choices pass a keyboard-only round trip with stable, visible focus and an announced selected state. (FR-003–FR-004)
- **SC-003** Saved choice, Arabic-first, English-first, later supported preference, unsupported or empty preferences, invalid saved choice, and unavailable storage cases all produce the specified language and direction. An explicit selection survives one reload and one reopen with storage enabled. (FR-005–FR-006)
- **SC-004** One clean-checkout walkthrough installs locked dependencies, starts and serves the shell, and completes all five quality checks with zero failures. The guide documents all four convention areas in FR-008. (FR-001, FR-007–FR-008)

## Assumptions

- The shell uses the preferred browser language on first visit, with English as the final fallback. A choice applies to one browser profile and site origin. Account and workspace settings belong to P1.
- The baseline supports the home shell in modern desktop and mobile browser layouts. This feature publishes no product pages, navigation destinations, API operations, webhooks or business data.
- P0.01 supplies shared contract conventions and P0.02 supplies a separate local backend. Running the shell needs no live backend. P0.04 owns CI and staging integration. [Contract conventions](../../docs/contract-conventions.md) · [Feature roadmap](../../docs/roadmap.md)
