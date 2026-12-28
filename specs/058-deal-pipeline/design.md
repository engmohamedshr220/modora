# P9.02 Stitch Design Notes

**Project**: Modora · Appointment scheduling (existing Stitch project)  
**Generated screens**:

- Desktop Deals Pipeline: projects/10084543633488553359/screens/d6d8be9fae124b68a9683b40991de4fe
- Mobile Deals Pipeline, designed at 320px: projects/10084543633488553359/screens/52ac98a855a04cd7916eb4a8a706a519
- Source CRM Leads screens remain in the same project for style reference.

## Direction for implementation

- Keep the existing Modora workspace shell, Inter type, light lavender/white surfaces, indigo primary color, and subtle borders.
- Desktop uses a five-stage board with title, localized stage, update date, explicit move buttons, and a deal detail/activity panel.
- Mobile uses one selected-stage list, one-column cards, Load more, a detail/activity view, and keyboard-operated configuration controls.
- Use native buttons and select elements; provide move-up/down buttons for stage order. Do not require drag-and-drop.
- Respect the P9.02 contract: stage is the only deal-list filter. Deal responses do not contain lead name or assignee labels. Show title, stage, and update date; source lead is a related reference that opens existing Lead detail only under lead-read access.
- Keep the lead conversion action in the selected Lead detail. Use explicit owner/credential pipeline access.
- Implement separate localized English and Arabic messages and CSS logical layout rules, including denial, empty, stale, and occupied-stage conflict states.

Stitch is a visual reference. Implement the UI using the existing React components, transport, and styles rather than using generated standalone HTML.
