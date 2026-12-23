# Test-data purge: who can run it

`onvizitctl test-data purge [--before DATE] [--label PREFIX] [--dry-run]` deletes the acceptance test rows
(`is_test` pre-visits, their revisions and the sessions tied to them) after a simulation round.
`onvizitctl acceptance-patient remove` does the same for one test patient. See docs/contracts/onprem-v1.md,
section 5.4.

## Who can purge

- The command runs on the pod as the service account, through the admin tool (`onvizit-admin test-data
  purge`), with the pod's database login. That login owns the tables: `onvizitctl migrate` creates every
  object with it (owner decision 67).
- The append-only triggers on `events`, `consent_ledger`, `pii_vault` and `previsit_revision` stay on during
  a purge. Migration 0035 lets them pass one kind of DELETE only: inside a transaction that set
  `onvizit.purge_test_data = on`, of a row the database itself sees as a test visit's. That means the
  session's start event says `test`, it names an `is_test` row, and no real row is bound to or written by
  that session. Every other change is refused, with that setting or without it. With the setting on, a real
  `previsit_record` row is refused too.
- Migration 0035 gives the table owner back DELETE on `events`, `consent_ledger` and `pii_vault`; 0007 had
  taken it. Those triggers are what decide. An owner could always grant itself a privilege or switch a
  trigger off, so this adds no power the owner did not already have.

## The api's own login

On the pod the api connects with that same login (owner decision 67: the database is handed over empty and
the pod's one login creates and owns everything). So today there is no separate runtime role without
DELETE. What stops the api from removing a real row is the trigger together with the row's `is_test` mark, which is set in the INSERT that makes the row and never changes (migration 0035a refuses any UPDATE of it); a one-time token would add nothing, since the same login could write it. The trigger is tested as the owning
application role (`tests/test_migrations.py`, `tests/test_test_data.py`). The api code never sets
`onvizit.purge_test_data`; only `onvizit_api.test_data` does.

Splitting the logins would need roles the pod's login cannot create (it is neither a superuser nor allowed
to create roles), so it is the database administrator's job. The pod's login would stay the owner, used by
migrations and this command. The api would connect with a second login that has SELECT, INSERT and UPDATE
and no DELETE on those four tables. That is an open owner decision.
