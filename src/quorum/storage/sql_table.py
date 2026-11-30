"""Transaction-local JSONB rows, fetched on demand and flushed as a delta."""

from collections.abc import MutableMapping
from copy import deepcopy


class SQLTable(MutableMapping):
    def __init__(self, conn, name):
        from psycopg import sql
        self.conn, self.name = conn, sql.Identifier(name)
        self.loaded, self.original, self.deleted = {}, {}, set()
        self.keys_loaded = None

    def __getitem__(self, key):
        from psycopg import sql
        if key in self.deleted:
            raise KeyError(key)
        if key not in self.loaded:
            if key in self.original and self.original[key] is None:
                raise KeyError(key)
            row = self.conn.execute(sql.SQL("SELECT data FROM {} WHERE id=%s").format(self.name), (key,)).fetchone()
            if row is None:
                self.original[key] = None
                raise KeyError(key)
            self.original[key] = row[0]
            self.loaded[key] = deepcopy(row[0])
        return self.loaded[key]

    def __setitem__(self, key, value):
        if key not in self.original and key not in self.loaded:
            try:
                self[key]
            except KeyError:
                self.original[key] = None
        self.deleted.discard(key)
        self.loaded[key] = value

    def prefetch(self, keys):
        from psycopg import sql
        missing = [key for key in keys if key not in self.loaded and key not in self.deleted]
        if missing:
            for identity, row in self.conn.execute(sql.SQL("SELECT id,data FROM {} WHERE id=ANY(%s::uuid[])").format(self.name), (missing,)):
                key = str(identity)
                self.original[key], self.loaded[key] = row, deepcopy(row)

    def __delitem__(self, key):
        self[key]
        self.loaded.pop(key, None)
        self.deleted.add(key)

    def __iter__(self):
        from psycopg import sql
        if self.keys_loaded is None:
            self.keys_loaded = {str(row[0]) for row in self.conn.execute(sql.SQL("SELECT id FROM {}").format(self.name))}
        return iter((self.keys_loaded | self.loaded.keys()) - self.deleted)

    def __len__(self):
        from psycopg import sql
        count = self.conn.execute(sql.SQL("SELECT count(*) FROM {}").format(self.name)).fetchone()[0]
        inserted = sum(self.original.get(key) is None for key in self.loaded)
        removed = sum(self.original.get(key) is not None for key in self.deleted)
        return count + inserted - removed

    def __deepcopy__(self, memo):
        return {key: deepcopy(value, memo) for key, value in self.items()}

    def items(self):
        from psycopg import sql
        if not getattr(self, "all_loaded", False):
            for id, row in self.conn.execute(sql.SQL("SELECT id,data FROM {}").format(self.name)):
                key = str(id)
                if key not in self.loaded and key not in self.deleted:
                    self.original[key], self.loaded[key] = row, deepcopy(row)
            self.all_loaded = True
        return self.loaded.items()

    def values(self):
        self.items()
        return self.loaded.values()

    def find_match(self, criteria):
        from psycopg import sql
        # Honor changes made earlier in this transaction before querying stored rows.
        for row in self.loaded.values():
            if all(row.get(field) == value for field, value in criteria.items()):
                return row
        conditions = sql.SQL(" AND ").join(sql.SQL("{} = %s").format(sql.Identifier(field))
                                            for field in criteria)
        rows = self.conn.execute(sql.SQL("SELECT id FROM {} WHERE {}").format(self.name, conditions),
                                 tuple(criteria.values()))
        for (id,) in rows:
            id = str(id)
            if id not in self.deleted:
                row = self[id]
                if all(row.get(field) == value for field, value in criteria.items()):
                    return row
        return None

    def changes(self):
        return {key: row for key, row in self.loaded.items() if row != self.original.get(key)}

    def flush(self):
        from psycopg import sql
        from psycopg.types.json import Jsonb
        changes = self.changes()
        if changes:
            with self.conn.cursor() as cursor:
                cursor.executemany(sql.SQL("INSERT INTO {} (id,data) VALUES (%s,%s) ON CONFLICT (id) DO UPDATE SET data=excluded.data").format(self.name),
                                   [(key, Jsonb(row)) for key, row in changes.items()])

    def flush_deletes(self):
        from psycopg import sql
        if self.deleted:
            self.conn.execute(sql.SQL("DELETE FROM {} WHERE id=ANY(%s::uuid[])").format(self.name), (list(self.deleted),))
