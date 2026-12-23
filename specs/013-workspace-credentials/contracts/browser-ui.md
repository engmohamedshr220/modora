# Browser Contract — Workspace API Credentials

## Entry and actions

Add an API credentials section to `/account/workspace` once the existing page confirms the current workspace and session. Use Arabic and English labels with existing document direction support. Expose an issue form with a label and independent read and write scope controls. The paged list shows label, scopes, status and expiry. Provide rotate and revoke for active items with a confirmation that names the credential and explains that the current secret stops working immediately. Keep the existing workspace settings and setup workflows available.

## One-time secret and retry

Show a copyable secret only after the first successful issue or rotation for the current workspace and current browser authority. Keep it in component memory and clear it on dismissal, a new action, scope or authority loss, page hide or visibility loss, and unmount. Never save it in local or session storage, URL, history, React Query cache, telemetry or persistent state. Abort pending requests when scope or visibility changes and ignore late replies even if the browser received them. Use the existing page's authority revalidation and guard against stale async responses. Render secrets and UUIDs in LTR within RTL pages.

Keep the idempotency key and normalized command in memory through a transient failure. Disable duplicate submissions while a request is pending. Retry the same command with the same key after a lost response. On metadata-only replay refresh the list and explain that the owner can rotate the active result if the secret was lost. Avoid automatically changing a key or rotating a credential. Refresh the list after completed mutations or conflicts, retain localized feedback on errors, and honor `Retry-After`. Retrying an unchanged request never displays an earlier secret.
