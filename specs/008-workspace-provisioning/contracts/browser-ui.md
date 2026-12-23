# Browser UI — P1.04 Workspace Provisioning

## Entry and private rendering

The protected `/account` view offers a localized **Workspace** link only after its existing session check passes. The link opens `/account/workspace`. The page has a translated document title, heading and back-to-account link. Show a neutral loading state until both the current-session check and the owned-workspace read succeed. A successful response displays either a name field and **Create workspace** or the saved name and ID. Use text rendering and bidirectional isolation for names and IDs.

On initial load, return from the back-forward cache, and renewed visibility/focus, revalidate the session and the owned workspace. Hide private content on page hide and while authority is being rechecked. Use the existing session deadline data to revalidate at the earlier deadline. Passive reads do not extend the session. On 401 from either endpoint, discard private state and replace the page with `/sign-in`. An unavailable read presents a localized retry and keeps workspace details concealed until a successful read. Ignore results from obsolete read or mutation generations.

## Submission and retry

1. On an explicit submit, capture the input and selected locale and allocate one key. Disable repeated clicks while dispatching. Claim no success until a successful response or a fresh owned read confirms the result.
2. Keep the pending payload and key in component memory only. A language toggle updates labels and direction without replacing the pending payload or remounting the page. If the page is hidden while a request is pending, conceal private data, retain the frozen command and revalidate on return before showing any result.
3. With an uncertain network failure, 409 in progress, 429, 500 or 503, retain the exact attempt and offer **Retry**. Wait for `Retry-After` where present. An exact retry reuses the original key and payload. A validation error ends the attempt, explains what to fix and allows a new submit with a new key. For a reused key with changed input, read owner state and discard the conflicting attempt on a successful read.
4. On `workspace_already_owned`, read the scoped overview and show the saved record. Do not present a second create action for an existing owner. If a pending submission spans a reload, the first scoped lookup recovers a committed result. With no record, a new attempt can submit and is still subject to the ownership invariant.
5. Keep the form name and attempt out of URL, browser storage, console output and telemetry. Preserve the existing language preference mechanism. Announce submission outcomes using existing live-region and error patterns. Associate errors with the name input and focus the field on invalid input or the saved result heading on success. Use the existing styles, with no horizontal overflow at 320 CSS pixels.

[Browser API](browser-api.md) · [Acceptance quickstart](../quickstart.md)
