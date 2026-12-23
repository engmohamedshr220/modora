# Browser UI Contract for Workspace Settings

## Entry and display

- Keep the route `/account/workspace` and the existing Account link. Keep the creation view when no workspace is owned.
- For an owned workspace, resolve the session and ownership via the existing flow, then GET current settings with that workspace UUID. Repeat scope verification after a successful creation before showing settings. Display the existing workspace overview and private settings only after the scoped request succeeds. On `404` or `403`, show a localized unavailable state with a link back to Account and conceal the private data. On `401`, clear it and redirect to `/sign-in`.
- Show the three labeled values in a summary with an Edit button. Show clear localized labels for every supported option in the [data model](../data-model.md#workspace). Keep a legacy value visible if present. For a legacy value offer a current-value entry and supported replacements. Use `bdi` or an explicit LTR span for machine identifiers where displayed.
- Editing opens three labeled native select inputs and Save/Cancel actions. Focus the first select when editing starts. Cancel restores the saved summary and focus to Edit. Changing interface language updates labels and layout direction while keeping the selected settings.

## Save and recovery

1. Derive a patch from fields different from the last reviewed snapshot. Disable Save when there are no changes or while checking, submitting or in cooldown. Use the snapshot's ETag, the existing CSRF helper, same-origin credentials and `cache: no-store`. Prevent parallel submissions.
2. On `200`, replace the saved snapshot and ETag, close the form and announce the success using a localized status message. Move focus to the settings heading.
3. On validation errors, associate localized field feedback with its input, focus the first affected input and preserve the draft. On `429`, keep the draft and show localized cooldown feedback. Honor `Retry-After` and restore Save when elapsed.
4. On `412`, GET the latest settings and display the newest values alongside the intended changes. Keep the draft available until the owner chooses to apply those intended changes to the latest snapshot or cancel. Updating the draft base requires a deliberate review action. It never sends a PATCH. The owner must separately press Save. Fields changed only in the other tab remain at their latest values.
5. On a network failure, unexpected server error, aborted in-flight save or unparseable successful PATCH response, mark the outcome unknown. Re-read before allowing another save. If all submitted values match the read, show the saved state. Otherwise show the same review state as a stale write. A failed re-read leaves the draft in memory and offers Retry check. A known `503` with a valid problem response keeps the draft and cooldown if supplied. Revalidate the snapshot before the next attempt.
6. Reuse the page's visibility, focus, back-forward restoration and expiry gates. Conceal private state during revalidation and ignore responses from older generations. Keep an in-memory draft only for the same account and workspace, clearing it on authority loss, scope change or reload. If revalidation shows a newer version while dirty, enter the review flow. If a PATCH was aborted during revalidation, use the uncertain outcome flow from step 5. A discarded or delayed response must never restore prior account data.

Check keyboard order, localized accessible names and status messages, and legibility at 320 and 1280 CSS pixels in LTR and RTL.
