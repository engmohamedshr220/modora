# P9.03 Stitch Design References

**Stitch project**: Modora · Appointment scheduling (`projects/10084543633488553359`)  
**Design system**: Modora Admin (`assets/768270f88f7747929d2540625fad1a7b`)

- Desktop follow-up queue: `projects/10084543633488553359/screens/15a4e3db2ea6479989f4280be4d93683` — queue, status/assigned filters, earliest-due list, selected detail and edit/create form.
- 320px Arabic RTL queue: `projects/10084543633488553359/screens/144d440f0cfe47b38c2131edf6286320` — one-column queue, compact filters and touch/keyboard-friendly create form.
- Existing CRM lead and deal screens in the same project provide shell, typography, colors and card references.

## Implementation direction

Use the design as a visual reference. Implement with Modora's existing React workspace shell, native accessible form controls, shared message catalog and logical CSS properties. Do not embed generated HTML. Preserve clear overdue/unavailable/conflict text; avoid icon-only actions. The inline Deal panel reuses the same follow-up form and item rows as the queue.
