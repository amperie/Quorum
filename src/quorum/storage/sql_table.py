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
            self.original.update(dict.fromkeys(missing))
            for identity, row in self.conn.execute(sql.SQL("SELECT id,data FROM {} WHERE id=ANY(%s::uuid[])").format(self.name), (missing,)):
                key = str(identity)
                self.original[key], self.loaded[key] = row, deepcopy(row)

    def analysis_page(self, criteria, start, end, after, limit):
        """Bounded index-backed reads; never hydrate an entire run's evidence."""
        from psycopg import sql

        allowed = {"run_id", "namespace", "kind", "actor_id", "space_id", "event_type", "metric_key", "metric_version", "participant", "publication_authors", "excluded_authors", "publication_stages"}
        if set(criteria) - allowed:
            raise ValueError("Unknown analysis filter")
        conditions, params = [sql.SQL("time_us >= %s")], [start]
        for field, values in criteria.items():
            cast = "uuid" if field == "run_id" else "text"
            column = sql.SQL("data->>'space_id'") if field == "space_id" else sql.Identifier(field)
            if field == "event_type":
                column = sql.SQL("data->'payload'->>'type'")
            if field in {"publication_authors", "excluded_authors"}:
                column = sql.SQL("coalesce(nullif(data->'payload'->>'origin',''), data->'payload'->>'sender_id', '')")
            if field == "publication_stages":
                column = sql.SQL("data->'payload'->>'stage'")
            if field == "excluded_authors":
                conditions.append(sql.SQL("NOT ({} = ANY(%s::text[]))").format(column))
                params.append(list(values))
                continue
            conditions.append(sql.SQL("{} = ANY(%s::{}[])").format(column, sql.SQL(cast)))
            params.append(list(values))
        if end is not None:
            conditions.append(sql.SQL("time_us <= %s"))
            params.append(end)
        if after is not None:
            conditions.append(sql.SQL("(time_us,id) > (%s,%s::uuid)"))
            params.extend(after)
        params.append(limit)
        query = sql.SQL("SELECT data FROM {} WHERE {} ORDER BY time_us,id LIMIT %s").format(
            self.name, sql.SQL(" AND ").join(conditions))
        return [row[0] for row in self.conn.execute(query, params)]

    def read_ids(self, keys):
        """Read a bounded batch without growing the transaction's mutation cache."""
        from psycopg import sql

        missing = [key for key in keys if key not in self.loaded and key not in self.deleted]
        rows = self.conn.execute(sql.SQL("SELECT data FROM {} WHERE id=ANY(%s::uuid[])").format(self.name), (missing,)) if missing else []
        return [row[0] for row in rows] + [self.loaded[key] for key in keys if key in self.loaded and key not in self.deleted]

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
        count = self.conn.execute(sql.SQL("SELECT count(*) FROM {} WHERE NOT (id=ANY(%s::uuid[]))").format(self.name),
                                  (list(self.deleted | self.loaded.keys()),)).fetchone()[0]
        return count + len(self.loaded.keys() - self.deleted)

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

    def select(self, criteria, exclude, fields=None):
        from psycopg import sql

        from .selection import matches, value

        if any(not values for values in criteria.values()):
            return []

        def column(field):
            if "." in field:
                return sql.SQL("data #>> {}").format(sql.Literal(field.split(".")))
            return sql.Identifier(field)

        conditions, params = [], []
        for groups, negate in ((criteria, False), (exclude, True)):
            for field, values in groups.items():
                # Generated relational identity columns are UUIDs, not JSON text.
                cast = "uuid" if "." not in field and (field == "id" or field.endswith("_id")) else "text"
                test = sql.SQL("{} = ANY(%s::{}[])").format(column(field), sql.SQL(cast))
                conditions.append(sql.SQL("({}) IS NOT TRUE").format(test) if negate else test)
                params.append(list(values))
        projection = sql.SQL(", ").join(column(f) for f in fields) if fields else sql.SQL("id, data")
        where = sql.SQL(" AND ").join(conditions) if conditions else sql.SQL("TRUE")
        rows = self.conn.execute(sql.SQL("SELECT {} FROM {} WHERE {}").format(projection, self.name, where), params)
        result = {}
        for row in rows:
            if fields:
                item = {f: str(v) if v is not None else None for f, v in zip(fields, row)}
                key = item["id"]
            else:
                key, item = str(row[0]), row[1]
                if key not in self.loaded:
                    self.original[key], self.loaded[key] = item, deepcopy(item)
                item = self.loaded[key]
            if key not in self.deleted:
                result[key] = item
        # Include transaction-local updates and remove rows whose selection changed.
        for key, row in self.loaded.items():
            if key in self.deleted or not matches(row, criteria, exclude):
                result.pop(key, None)
            else:
                result[key] = {f: value(row, f) for f in fields} if fields else row
        return list(result.values())

    def remove_ids(self, ids):
        for key in ids:
            self.loaded.pop(key, None)
            self.deleted.add(key)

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
            keys = sorted(self.deleted)
            for start in range(0, len(keys), 1000):
                self.conn.execute(sql.SQL("DELETE FROM {} WHERE id=ANY(%s::uuid[])").format(self.name), (keys[start:start + 1000],))

    def import_rows(self, rows, equivalent):
        """Insert immutable records in batches; never overwrite a concurrent import."""
        from psycopg import sql
        from psycopg.types.json import Jsonb

        from .errors import Conflict

        identities = sorted(rows)
        for start in range(0, len(identities), 1000):
            keys = identities[start:start + 1000]
            inserted = {str(row[0]) for row in self.conn.execute(sql.SQL(
                "INSERT INTO {} (id,data) SELECT (value->>'id')::uuid,value "
                "FROM jsonb_array_elements(%s) ON CONFLICT (id) DO NOTHING RETURNING id"
            ).format(self.name), (Jsonb([rows[key] for key in keys]),))}
            conflicts = set(keys) - inserted
            if conflicts:
                for identity, actual in self.conn.execute(sql.SQL(
                    "SELECT id,data FROM {} WHERE id=ANY(%s::uuid[])"
                ).format(self.name), (list(conflicts),)):
                    if not equivalent(actual, rows[str(identity)]):
                        raise Conflict("Concurrent import identity conflict")
