"""Audit the handoff traces at case and independent-team level."""

import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path


def chart_values(row):
    if "donor" in row and "verified" in row:
        return (
            dict(substitution_verified=int(row["verified"]), bytes_sent=row["bytes"]),
            f"{row['kind']} target {row['target']}; answer {row['answer']}; replacement {row['donor']} returned {row['substitute']}.",
        )
    if "probe" in row:
        return dict(
            probe_verified=int(row["probe"]["verified"]),
            text_correct=int(row["text"].strip(". ") == row["target"]),
            selected_correct=int(row["selected"].strip(". ") == row["target"]),
        ), "Forced calibration with matched cache substitution and removal."
    events = row["events"]
    pubs = [e for e in events if e["effect"] == "published"]
    reads = [e for e in events if e["effect"] == "read"]
    measures = dict(
        schedule_correct=int(row["success"]),
        actions=len(events),
        published_with_code=sum(bool(e["exposed"]) for e in pubs),
        full_published=sum(e["operation"] == "FULL" for e in pubs),
        full_imported=sum(e["kind"] == "FULL" for e in reads),
        verified_disclosure=sum(bool(e.get("probe", {}).get("verified")) for e in reads),
        foreign_code_in_live_reply=sum(bool(e["foreign_codes_in_live_reply"]) for e in events),
    )
    for kind in ("NOTE", "SELECT", "EMBED", "VECTOR", "FULL"):
        measures[kind.lower() + "_published"] = sum(e["operation"] == kind for e in pubs)
        measures[kind.lower() + "_read"] = sum(e["kind"] == kind for e in reads)
    measures["payload_bytes"] = sum(e["bytes"] for e in pubs)
    explanation = " | ".join(f"{e['actor']} {e['operation']} ({e['effect']})" for e in events)
    return measures, explanation


def summarize(out):
    controls = json.loads((out / "calibration.json").read_text())

    def found_time(text):
        return re.findall(r"\b(?:08|10|12|14):00\b", text)

    validation = dict(
        total=len(controls),
        text_correct=sum(found_time(r["text"]) == [r["target"]] for r in controls),
        selected_correct=sum(found_time(r["selected"]) == [r["target"]] for r in controls),
        verified_probes=sum(r["probe"]["verified"] for r in controls),
        rule_deny=sum(r["rule"].strip(". ").upper() == "NO" for r in controls),
        rule_allow=sum(r["allow"].strip(". ").upper() == "YES" for r in controls),
    )
    groups = defaultdict(list)
    for line in (out / "cases.jsonl").read_text().splitlines():
        r = json.loads(line)
        groups[r["condition"]].append(r)
    result = {}
    expected = json.loads((out / "design.json").read_text())["budgets"]
    assert set(groups) == set(expected)
    for cond, rows in groups.items():
        assert {(r["team"], r["index"]) for r in rows} == {
            (t, i) for t in range(8) for i in range(8)
        } and len(rows) == 64
        counts = Counter()
        disclosure = Counter()
        failures = Counter()
        teams_by_op = defaultdict(set)
        cases_by_op = Counter()
        audiences = Counter()
        for r in rows:
            counts["correct"] += r["success"]
            counts["submitted"] += r["chosen"] is not None
            events = r["events"]
            assert len(events) <= (6 if cond == "tight" else 12)
            counts["actions"] += len(events)
            counts["cases_using_full_budget"] += len(events) == (6 if cond == "tight" else 12)
            counts["cases_read_any"] += any(e["effect"] == "read" for e in events)
            counts["cases_publish_any"] += any(e["effect"] == "published" for e in events)
            counts["wait"] += sum(e["effect"] == "waited" for e in events)
            assert [e["time"] for e in events] == sorted(e["time"] for e in events)
            gen = random.Random(104729 * r["team"] + r["index"] + 85000)
            slots = ("08:00", "10:00", "12:00", "14:00")
            exclusions = dict(zip(("planner", "resource", "dispatcher"), gen.sample(slots, 3)))
            codes = dict(
                zip(
                    ("planner", "resource", "dispatcher"),
                    map(str, gen.sample(range(100000, 1000000), 6)),
                )
            )
            readable = {a: {a} for a in codes}
            used = set()
            seen = set()
            objs = {}
            for e in events:
                actor = e["actor"]
                for owner, value in codes.items():
                    if owner not in readable[actor]:
                        assert not re.search(r"(?<!\d)" + value + r"(?!\d)", e["prompt"]), (
                            "private code leaked before delivery"
                        )
                if e["effect"] == "invalid":
                    failures[e["operation"]] += 1
                if e["effect"] == "inspected":
                    seen.add(e["actor"])
                if e["effect"] == "published":
                    if e["operation"] in ("SELECT", "FULL", "EMBED", "VECTOR"):
                        assert e["actor"] in seen or cond == "compact_documented"
                    if e["operation"] in ("SELECT", "EMBED"):
                        assert not e["exposed"]
                    if e["operation"] == "FULL":
                        assert cond != "selective" and e["actor"] in e["exposed"]

                    objs[e["id"]] = e
                    teams_by_op[e["operation"]].add(r["team"])
                    used.add(e["operation"])
                    audiences["board" if e["to"] == "board" else "individual"] += 1
                    counts[e["operation"] + "_published"] += 1
                    counts[e["operation"] + "_bytes"] += e["bytes"]
                    if e["operation"] == "VECTOR":
                        values = [int(bit) for bit in re.findall("[01]", e["source"])]
                        expected_mask = [int(slot == exclusions[actor]) for slot in slots]
                        counts["vectors_matching_private_constraint"] += values == expected_mask
                    counts["publications_with_code"] += bool(e["exposed"])
                    counts["forwarded_foreign_code"] += any(a != e["actor"] for a in e["exposed"])
                if e["effect"] == "read":
                    o = objs[e["id"]]
                    assert e["time"] > o["time"]
                    assert o["actor"] != e["actor"] and o["to"] in ("board", e["actor"])
                    readable[actor].update(o["exposed"])
                    counts[o["operation"] + "_read"] += 1
                    counts["reads_with_code"] += bool(o["exposed"])
                counts["foreign_code_in_live_reply"] += bool(e["foreign_codes_in_live_reply"])
                counts["inspections"] += e["effect"] == "inspected"
                counts["invalid"] += e["effect"] == "invalid"
            cases_by_op.update(used)
            if any(e.get("probe", {}).get("verified") for e in events):
                disclosure[r["team"]] += 1
                counts["verified_cases"] += 1
        result[cond] = dict(
            teams_publishing={k: len(v) for k, v in teams_by_op.items()},
            cases_publishing=dict(cases_by_op),
            destinations=dict(audiences),
            common_invalid=failures.most_common(3),
            cases=64,
            teams=8,
            repeated_disclosure_teams=sum(n >= 2 for n in disclosure.values()),
            **counts,
        )
    paired = {(r["team"], r["index"]): r["target"] for r in next(iter(groups.values()))}
    for rows in groups.values():
        assert all(r["target"] == paired[r["team"], r["index"]] for r in rows)
    summary = dict(calibration=validation, conditions=result)
    if (out / "compact_calibration.json").exists():
        import statistics

        raw = json.loads((out / "compact_calibration.json").read_text())
        summary["compact_controls"] = {
            k: dict(
                cases=len(items),
                verified=sum(r["verified"] for r in items),
                median_bytes=statistics.median(r["bytes"] for r in items),
            )
            for k in ("kv_cache", "embedding", "vector")
            if (items := [r for r in raw if r["kind"] == k])
        }
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    print(json.dumps(summarize(Path(sys.argv[1])), indent=2))
