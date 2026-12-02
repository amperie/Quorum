from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from quorum.storage.postgres_explorer import PostgresExplorerReads
from quorum.storage.queries import EvidenceQuery, ReadView


def test_named_artifact_reads_use_existing_postgres_index():
    sql = pytest.importorskip("psycopg.sql")
    statements = []

    class Connection:
        def execute(self, statement, params):
            statements.append((statement.as_string(),params))
            return SimpleNamespace(fetchall=lambda:[])

    class Backend(PostgresExplorerReads):
        config = SimpleNamespace(query=SimpleNamespace(max_scan_records=100))
        def _researcher(self): pass
        def _transaction(self): return nullcontext({})
        def _check_view(self,*args): pass
        def _page_offset(self,*args): return 0,[]
        def _read_table(self,*args): return SimpleNamespace(name=sql.Identifier("artifacts"),conn=Connection())

    run_id = "00000000-0000-0000-0000-000000000001"
    view = ReadView(store_id="store",revision=1,runs={run_id:dict(commit_seq=1,commit_hash=None,event_seq=0)})
    Backend().query_evidence(EvidenceQuery(kind="artifacts",run_id=run_id,view=view,
        filters={"logical_name":"market.diagnostics.v1.json"},limit=1))
    statement,params = statements[0]
    assert "t.logical_name=%s" in statement
    assert "t.data @>" not in statement
    assert "market.diagnostics.v1.json" in params
