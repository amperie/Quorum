"""Physical evidence is owned by one experiment (or one standalone analysis)."""
from uuid import UUID

from .errors import DependencyConflict


def owner_location(state, owner):
    kind, identity = owner["kind"], str(UUID(owner["id"]))
    if kind == "run":
        experiment = state["runs"][identity]["experiment_id"]
        return experiment, f"experiments/{experiment}/runs/{identity}"
    if kind == "experiment":
        return identity, f"experiments/{identity}/artifacts"
    if kind == "analysis":
        return None, f"analyses/{identity}"
    raise DependencyConflict("Unknown evidence owner")


def blob_location(state, owner):
    experiment, prefix = owner_location(state, owner)
    return {"experiment_id": experiment, "owner_prefix": prefix}


def check_dependencies(state, owner, dependencies):
    experiment, prefix = owner_location(state, owner)
    for identity in dependencies:
        other, other_prefix = owner_location(state, state["artifacts"][identity]["owner"])
        if (experiment, prefix if experiment is None else None) != (other, other_prefix if other is None else None):
            raise DependencyConflict("Artifacts cannot share evidence across experiments")


def own_row(state, table, row):
    if table not in {"runs", "episodes"} and row.get("run_id"):
        row = {**row, "experiment_id": state["runs"][row["run_id"]]["experiment_id"]}
    if table == "artifacts":
        row = {**row, **blob_location(state, row["owner"])}
    return row


def scope_tables(tables, contents):
    """Normalize legacy portable data before publication; logical hashes stay intact."""
    from copy import deepcopy
    from uuid import NAMESPACE_URL, uuid5

    from .references import RecordPool

    source = RecordPool(tables["record_payloads"])
    nodes, pools = {}, {}
    for table in ("events", "run_commits"):
        for identity, row in tables[table].items():
            row = own_row(tables, table, row)
            if row.get("record_encoding") == 1:
                experiment = row["experiment_id"]
                pool = pools.setdefault(experiment, RecordPool(nodes, experiment_id=experiment))
                field = "payload_json" if table == "events" else "record_json"
                source.prepare(row[field])
                row[field] = pool.rescope(row[field], source)
            tables[table][identity] = row
    tables["record_payloads"] = nodes
    for table, rows in tables.items():
        if table not in {"record_payloads", "blobs"}:
            for identity, row in list(rows.items()):
                rows[identity] = own_row(tables, table, row)
    blobs, payloads = {}, {}
    for artifact in tables["artifacts"].values():
        location = blob_location(tables, artifact["owner"])
        previous = artifact["blob_id"]
        identity = str(uuid5(NAMESPACE_URL, location["owner_prefix"] + ":" + previous))
        blobs[identity] = {**deepcopy(tables["blobs"][previous]), **location, "id": identity}
        payloads[identity] = contents[previous]
        artifact["blob_id"] = identity
        check_dependencies(tables, artifact["owner"], artifact["dependencies"])
    tables["blobs"] = blobs
    return payloads
