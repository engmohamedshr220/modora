# Tasks for dashboard appointment entry

- [x] T001 [P] Add the private create wrapper in `frontend/src/workspaces/appointmentReservationApi.ts`. Check that the returned identifier, setting, customer and instant match the intent. Reuse P4.05 and its CSRF contract.
- [x] T002 After T001 implement customer selection and mutation states in `frontend/src/workspaces/WorkspaceAppointmentBooking.tsx`, connect the slot selector and refresh in `frontend/src/workspaces/WorkspaceAppointmentAvailability.tsx`, and localize in `frontend/src/i18n/messages.ts` and `frontend/src/styles.css`. Verify focus, offsets, language direction and bounded pages.
- [x] T003 After T002 verify retries, single submission, conflict refresh and Arabic mobile flow in `frontend/tests/workspace-appointment-availability.spec.ts`. Run frontend gates.
- [x] T004 [P] Route the existing customers API through `deploy/staging/nginx.conf` and extend `tests/test_staging_contract.py`. Add live UI creation and UI/API contention in `frontend/tests/workspace-schedule-live.spec.ts` and supply isolated scheduling cases from `tests/staging_schedule_fixture.py` and `scripts/verify-staging-local.py`.
- [x] T005 After T003–T004 run the backend and staging gates and independent defensive review of the exposed staging route and UI authority handling. Record accepted evidence in `docs/project-status.md`.
