# Large experiment deletion timeout

The z440 service log identifies the failing statement in the confirmed deletion,
not the dependency preview: `SQLTable.flush_deletes()` deletes event roots, then
the row trigger `quorum_record_links()` deletes each root's reference links.
The large statement times out inside that trigger. PostgreSQL rolls back the
transaction; this is unrelated to MinIO object cleanup.

Migration `0007_bulk_record_link_deletion` replaces only the DELETE triggers with
statement triggers using transition tables. Insert/update reference extraction
is unchanged. Each SQL delete now has at most 1,000 IDs, within the original
transaction. Dependency checks, shared-value retention and atomic rollback remain
unchanged; the fix does not increase statement timeouts.

Apply the new migration and deploy the Python change together. The initial
investigation did not retry deletion or modify production data. After the user
explicitly requested deletion of all but the two newest experiments, migration
0007 was applied to the production database and the verified selection was used
for deletion through the local storage service. PostgreSQL/MinIO regression
validation used disposable schemas and test-owned objects.

The production-sized selection also exposed per-artifact validation and blob
lookups. These now select IDs and blob IDs in batches; missing-item and dependency
checks are retained. The 2,000-object regression asserts that deletion makes no
individual artifact reads, and 26 deletion regressions passed after this change.

Validation:

- 35 deletion SQL, service, dependency, retry and background-cleanup tests passed.
- A separate real PostgreSQL test deleted 50,000 events and 10,000 dependent
  payloads in 3.67 seconds, preserving a surviving run's shared value and reference.
  This is a fixture measurement, not a timing guarantee for the user's full batch.
- 28 migration tests and 20 migration subtests passed, including catalog checks.
- Six browser tests passed across file and PostgreSQL storage: bulk selection,
  confirmation, reload, active-run protection, and retry after a deletion timeout.
- The existing upgrade test verifies preserved shared values after migration of
  a populated schema, followed by complete cleanup when the final owner is deleted.
