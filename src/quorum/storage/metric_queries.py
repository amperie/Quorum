"""Bounded chart samples, preserving endpoints, extrema, and missing data."""
from .errors import InvalidQuery


def significant(row):
    value = row["value"]
    return value is None or (row.get("expected_low") is not None
        and not row["expected_low"] <= value <= row["expected_high"])


def reduce_samples(rows, points, exact):
    count = len(rows)
    if count <= points:
        return rows, count
    if exact:
        raise InvalidQuery("Exact series exceeds point budget; narrow the range")
    buckets = max(1, points // 4)
    groups = {}
    selected = {i for i, row in enumerate(rows) if significant(row)}
    for i, row in enumerate(rows):
        groups.setdefault(i * buckets // count, []).append(i)
    for indices in groups.values():
        selected.update((indices[0], indices[-1]))
        measured = [i for i in indices if rows[i]["value"] is not None]
        if measured:
            selected.update((min(measured, key=lambda i: (rows[i]["value"], i)),
                             max(measured, key=lambda i: (rows[i]["value"], -i))))
    if len(selected) > points:
        raise InvalidQuery("Significant metric points exceed budget; narrow the range")
    return [rows[i] for i in sorted(selected)], count


def sql_samples(table, run_id, metric_key, version, participant, start, end, points, exact, boundary):
    from psycopg import sql

    params = [run_id, metric_key, version, participant, start, boundary]
    conditions = "run_id=%s AND metric_key=%s AND metric_version=%s AND participant IS NOT DISTINCT FROM %s AND time_us >= %s AND (data->>'source_commit_seq')::bigint <= %s"
    if end is not None:
        conditions += " AND time_us <= %s"
        params.append(end)
    # The database scans the selected index range; application memory and wire
    # traffic are bounded by the requested chart budget, not the run length.
    query = sql.SQL("""
        WITH ordered AS (
            SELECT data, time_us, id, (data->>'value')::numeric AS value,
                row_number() OVER (ORDER BY time_us,id)-1 AS ordinal,
                count(*) OVER () AS total
            FROM {table} WHERE {conditions}
        ), bucketed AS (
            SELECT *, floor(ordinal::numeric * %s / total) AS bucket FROM ordered
        ), ranked AS (
            SELECT *, row_number() OVER (PARTITION BY bucket ORDER BY ordinal) AS first,
                row_number() OVER (PARTITION BY bucket ORDER BY ordinal DESC) AS last,
                row_number() OVER (PARTITION BY bucket ORDER BY value ASC NULLS LAST,ordinal) AS low,
                row_number() OVER (PARTITION BY bucket ORDER BY value DESC NULLS LAST,ordinal) AS high
            FROM bucketed
        )
        SELECT data,total FROM ranked WHERE total <= %s OR %s OR first=1 OR last=1 OR low=1 OR high=1
            OR value IS NULL OR value < (data->>'expected_low')::numeric OR value > (data->>'expected_high')::numeric
        ORDER BY time_us,id LIMIT %s
    """).format(table=table.name, conditions=sql.SQL(conditions))
    params.extend((max(1, points // 4), points, exact, points + 1))
    result = list(table.conn.execute(query, params))
    if len(result) > points:
        raise InvalidQuery("Metric points exceed budget; narrow the range")
    return [r[0] for r in result], result[0][1] if result else 0
