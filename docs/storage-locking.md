# Deletion and concurrent run writes

The December 8 incident was an unreferenced-record sweep inside the deletion
transaction. Each batch searched the whole shared payload graph again. The
transaction retained the exclusive schema advisory lock for the entire sweep,
so creating an unrelated experiment waited until its statement timed out.

Migration `0008_record_gc_queue` replaces the sweep with a durable candidate
queue. Deleting root records atomically queues the targets of their removed
reference edges. Logical deletion and dependency validation remain atomic.
Payload reclamation runs **after that transaction commits**:

- Each transaction examines at most 256 queued IDs using indexed lookups.
- It obtains the existing writer lock without waiting; busy writers defer cleanup.
- Each SQL statement has a two-second timeout. Failed batches roll back their
  queue removals, and the lock is released between successful batches.
- Only records with no incoming links are removed. Removing a parent queues its
  children, including children already examined in that batch.
- Each maintenance tick handles at most 64 batches. The queue survives restarts
  and is drained even after the logical deletion operation has completed.

Normal metadata writes and the atomic root-deletion transaction still use the
store lock. This change removes long shared-payload reclamation from that lock's
lifetime; it does not make all storage operations lock-free. Existing in-flight
transactions keep their old behavior until they end.

Apply the migration and Python changes together. On the Linux deployment:

```bash
git pull --ff-only
bash setup.sh --migrate-only
```

The setup command applies migration 0008, grants runtime access to the new queue,
and restarts the UI/cleanup worker. Applying SQL alone does not replace an already
running Python cleanup loop. No increase to the ordinary statement timeout is
required. Interrupted logical deletions roll back; retry them only when intended.

Validation uses disposable PostgreSQL schemas and test-owned objects. It covers
a new engine run completing and replaying while deletion is paused between
reclamation transactions; new references to shared values; active-writer priority;
batch rollback; bounded work; and restart recovery. Broader deletion/import and
upgrade tests retain dependency, idempotency and shared-record checks.


Validation results: 55 PostgreSQL/deletion/import regressions passed; 28 migration
tests and 20 migration subtests passed. A final 17-test concurrency/upgrade sweep
passed against the committed storage baseline, loading unrelated modules in memory
to exclude concurrent unfinished blob-ownership edits without changing them on disk.
The bounded-work test confirms exactly 256 candidates per batch and maintenance
continuation with no pending logical deletion. Ruff and mypy passed for the fix.
The production blocker had ended before cancellation was attempted; a follow-up
query found no active transactions or advisory locks. The deletion was not restarted.
Migration 0008 has been tested on disposable schemas, not applied to production.
