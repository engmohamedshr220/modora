# Data Model — P0.03 Bilingual React Shell

## Display Locale

| Field | Representation | Rule |
| --- | --- | --- |
| ID | `en` or `ar` | Closed set for the shell. English is the final fallback. |
| Direction | `ltr` or `rtl` | Derived from the locale as `en → ltr` and `ar → rtl`. |
| Messages | Typed catalog keyed by use | Each locale supplies a nonempty home heading, document title and language-control label. The product identity and language endonyms are shared. |

The active locale is application memory. The shell title, root metadata, visible messages and pressed state derive from that value. Catalogs ship together and are complete for both languages.

## Language Preference

| Field | Representation | Rule |
| --- | --- | --- |
| Key | `modora.locale` | One origin-scoped browser storage entry. |
| Value | Exact string `en` or `ar` | Ignore all other values. Store only on explicit selection. |

A browser profile can have one stored preference per site origin. An alternate host or port is a different origin. The preference has no workspace, user or session relationship in P0.03.

## Resolution and transitions

| Event | Result |
| --- | --- |
| Open without a readable, valid preference | Examine the browser's ordered languages, using `navigator.language` if the list is unavailable or empty. Validate each tag, then use the first primary subtag matching `ar` or `en`. Use English if none matches. |
| Open with a valid stored preference | Use it before reading the browser preference. |
| Select either supported locale | Update the active locale and page metadata and attempt to store the choice, including if it is already active. Keep focus on the same control and stay at the same address. |
| Preference read fails | Proceed with browser negotiation and the English fallback. |
| Preference write fails | Keep the active choice in the current page. At the next startup, reapply the resolution rules to whatever valid stored value is available. |

One active page applies changes to its own state. Other open tabs pick up the persisted choice at their next startup. Account and workspace state remain outside this model.
