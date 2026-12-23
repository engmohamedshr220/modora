# UI Contract — P0.03 Bilingual React Shell

## Home shell

| Surface | English | Arabic |
| --- | --- | --- |
| Entry URL | `/` | `/` |
| Page language and direction | `lang="en" dir="ltr"` | `lang="ar" dir="rtl"` |
| Document title | Modora \| Home | Modora \| الرئيسية |
| Visible level-one heading | Home | الرئيسية |
| Language group name | Language | اللغة |
| Product identity | Modora | Modora |

The header renders the product identity at inline-start and the language controls at inline-end at 1280 CSS pixels. At 320 CSS pixels the header may wrap. Both choices and the heading must fit without clipping or horizontal overflow at either width. Use one header and main landmark, one level-one heading and logical properties for spacing and alignment.

## Language selection

- Render the choices English and العربية as native buttons in a group with the localized accessible name shown above. Mark each native label with its language and direction. Use the same language label as the button's accessible name.
- Exactly one button has `aria-pressed="true"` and a visible selected style. Keep both buttons mounted and operable. Tab and Shift+Tab traverse them in DOM order. Enter and Space activate the focused choice. Keep focus on that button when the layout changes.
- Initialize the title, document language and base direction from the selected locale before rendering the first shell. On later changes, update those attributes and all localizable copy and state in the same interaction. Keep the URL and rendered page mounted.
- Persist only the explicit selected locale under `modora.locale`. See the [preference rules](../data-model.md) for startup and unavailable storage.

## Shared frontend conventions

- Use stable typed message keys based on purpose and maintain an Arabic and English translation for each shell message. Mark embedded text of a different known language with its own language. Use inline direction isolation for mixed-direction values as product features introduce them.
- Use `lang` and `dir` for document metadata and logical layout properties for spacing and alignment. Keep DOM order meaningful in both directions.
- For future product values, format dates with the active display locale and the relevant explicit time zone. Apply an explicitly supplied calendar when the use case requires one. Format monetary values with the supplied ISO 4217 currency and preserve the precision of the decimal amount received from the API. Keep formatting at the display boundary.
- For future shared API interactions, send the active `ar` or `en` in `Accept-Language` where appropriate. Map stable Problem Details `code` values to client messages. Use a localized generic message for unrecognized codes and preserve the request identifier for diagnostics. [Modora contract conventions](../../../docs/contract-conventions.md#7-errors)

The shell exposes only the local browser UI. OpenAPI, events and webhooks apply when a feature adds a product operation or state transition.
