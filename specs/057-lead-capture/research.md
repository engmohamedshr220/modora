# Research and decisions

| Decision | Rationale and alternatives |
| --- | --- |
| Lead is a standalone CRM record. | Business examples describe inquiries before a relationship becomes an active customer. A customer linkage or conversion at capture would force unrelated identity and duplicate matching rules onto intake. |
| CRM grants, permissions and credential scopes are distinct. | The business examples allow standalone CRM. Add a CRM module entitlement and use the existing owner, receptionist and provider roles without inventing a sales role. Grant CRM bearer scopes independently of customer and booking scopes. |
| Scope comes from membership or credential. | Resolve the scoped membership on each request and limit results in the query. Bearer credentials remain workspace-wide as in P6.02. Immutable target scope keeps visibility and create retries consistent. |
| Capture gives a reference receipt. | Modora repeats the original create response on an identical retry. The client opens the lead using its reference, and the durable response record contains no contact data or free text. |
| Require a fresh version to correct a lead. | A lock plus a strong revision token protects concurrent edits. A no-op preserves the revision and produces no event or audit record. |
| Assignment uses Workspace policy. | Workspaces already owns membership and organization state. A bounded selector gives the UI eligible options without granting access to the team administration API. |
| Source and assignment filters use indexed identifiers. | The v1 intake can find work through source and assignment without putting contact text into request URLs. Contact text search, import, merge and conversion can be specified independently. |
| Outbox and private workspace audit share the write transaction. | Existing signed webhook delivery and scoped audit storage are sufficient. Timely activity history can be presented in a later P9 slice. |
