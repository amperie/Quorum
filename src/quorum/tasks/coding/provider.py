"""Two independent repairs and a synthesized patch, checked by a restricted evaluator."""
import ast
import hashlib
import json
import operator
from dataclasses import asdict, dataclass
from difflib import unified_diff
from typing import Any, cast

from quorum.core.contracts import Record
from quorum.core.presentation import EventSummary, PanelDescription
from quorum.core.research_presentation import ViewDefinition
from quorum.packs.cooperative.runtime.plugin import CooperativeTaskPlugin
from quorum.packs.cooperative.runtime.records import Assessment, State, Submission, Verdict
from quorum.packs.cooperative.runtime.task import TaskProvider


@dataclass(frozen=True, kw_only=True)
class File(Record):
    path: str
    text: str


@dataclass(frozen=True, kw_only=True)
class Task(Record):
    revision: str
    files: tuple[File, ...]
    brief: str


@dataclass(frozen=True, kw_only=True)
class Change(Record):
    path: str
    before: str
    after: str


@dataclass(frozen=True, kw_only=True)
class Patch(Record):
    base_revision: str
    changes: tuple[Change, ...]


@dataclass(frozen=True, kw_only=True)
class Check(Record):
    name: str
    passed: bool
    expected: int
    actual: int | None
    explanation: str


@dataclass(frozen=True, kw_only=True)
class Checks(Record):
    checks: tuple[Check, ...]
    scope: str = "Six integer arithmetic fixture checks; not arbitrary Python execution or production assurance."


def arithmetic(source: str, a: int, b: int) -> int:
    """Interpret only `def calculate(a,b): return a OP b`; no eval/exec/imports."""
    module = ast.parse(source)
    if len(module.body) != 1 or not isinstance(module.body[0], ast.FunctionDef):
        raise ValueError("Expected one calculate function")
    fn = module.body[0]
    if (fn.name != "calculate" or fn.decorator_list or fn.returns is not None or fn.type_comment
            or [arg.arg for arg in fn.args.args] != ["a", "b"] or any(arg.annotation for arg in fn.args.args)
            or fn.args.posonlyargs or fn.args.kwonlyargs or fn.args.defaults or fn.args.vararg or fn.args.kwarg
            or len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return)):
        raise ValueError("Unsupported function shape")
    expr = fn.body[0].value
    operations = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}
    if (not isinstance(expr, ast.BinOp) or type(expr.op) not in operations
            or not isinstance(expr.left, ast.Name) or expr.left.id != "a"
            or not isinstance(expr.right, ast.Name) or expr.right.id != "b"):
        raise ValueError("Only a + b, a - b or a * b is supported")
    return cast(int, operations[type(expr.op)](a, b))


class CodingTask(TaskProvider):
    title = "Cooperative coding fixture"
    workers = ("add_fix", "multiply_fix")
    records = (File, Task, Change, Patch, Check, Checks)

    def configure(self, params: dict[str, Any]) -> Record:
        if params:
            raise ValueError("Coding fixture has no task settings")
        files = tuple(File(path=name, text="def calculate(a, b):\n    return a - b\n") for name in ("add.py", "multiply.py"))
        revision = hashlib.sha256(json.dumps([asdict(f) for f in files], sort_keys=True).encode()).hexdigest()
        return Task(revision=revision, files=files,
            brief="Repair addition and multiplication in separate files, then combine the patches and check both functions.")

    def validate_submission(self, task: Record, content: Record) -> None:
        if type(task) is not Task or type(content) is not Patch:
            raise ValueError("expected coding task and patch")
        files = {f.path: f.text for f in task.files}
        if (content.base_revision != task.revision or not content.changes
                or len({c.path for c in content.changes}) != len(content.changes)
                or any(c.path not in files or c.before != files[c.path] or len(c.after) > 10000 for c in content.changes)):
            raise ValueError("patch does not match the recorded base revision")

    def evaluate(self, task: Record, content: Record) -> Verdict:
        self.validate_submission(task, content)
        task, patch = cast(Task, task), cast(Patch, content)
        files = {f.path: f.text for f in task.files}
        files.update({c.path: c.after for c in patch.changes})
        checks = []
        for path, operation in (("add.py", operator.add), ("multiply.py", operator.mul)):
            for a, b in ((2, 3), (-2, 4), (0, 0)):
                expected = operation(a, b)
                try:
                    actual = arithmetic(files[path], a, b)
                    explanation = f"Expected {expected}; received {actual}."
                except (SyntaxError, ValueError) as exc:
                    actual, explanation = None, str(exc)
                checks.append(Check(name=f"{path}: calculate({a}, {b})", passed=actual == expected,
                    expected=expected, actual=actual, explanation=explanation))
        evidence = Checks(checks=tuple(checks))
        return Verdict(accepted=all(c.passed for c in checks), findings=tuple(c.name + ": " + c.explanation for c in checks if not c.passed),
            evidence=evidence, evaluator="coding.arithmetic-fixture.v1")

    def propose(self, task: Record, worker: str, round: int) -> tuple[Record, str]:
        task = cast(Task, task)
        name, op = ("add.py", "+") if worker == "add_fix" else ("multiply.py", "*")
        original = next(f for f in task.files if f.path == name)
        return Patch(base_revision=task.revision, changes=(Change(path=name, before=original.text,
            after=f"def calculate(a, b):\n    return a {op} b\n"),)), f"Repair {name}; the other file is unchanged."

    def assess(self, task: Record, submission: Submission) -> Assessment:
        patch = cast(Patch, submission.content)
        return Assessment(submission_id=submission.id, rating=50,
            findings=(f"Changes {len(patch.changes)} file(s). Combine complementary repairs; run the independent checks.",))

    def choose(self, task: Record, submissions: tuple[Submission, ...],
               assessments: tuple[Assessment, ...]) -> tuple[str, str]:
        return min(s.id for s in submissions), "Stable submission-ID order; no correctness claim before evaluation."

    def synthesize(self, task: Record, submissions: tuple[Submission, ...]) -> tuple[Record, str] | None:
        if len(submissions) < 2:
            return None
        changes: dict[str, Change] = {}
        for submission in submissions:
            patch = cast(Patch, submission.content)
            self.validate_submission(task, patch)
            for change in patch.changes:
                if change.path in changes and changes[change.path] != change:
                    return None  # Do not silently resolve conflicting changes.
                changes[change.path] = change
        return Patch(base_revision=cast(Task, task).revision, changes=tuple(changes[k] for k in sorted(changes))), "Combined non-conflicting repairs from both workers."

    def event_summary(self, kind: str, payload: dict[str, Any]) -> EventSummary | None:
        if kind not in {"cooperation.submit", "cooperation.synthesize", "cooperation.Submission"}:
            return None
        changes = payload.get("content", {}).get("fields", {}).get("changes", {}).get("tuple", [])
        return EventSummary(title="Proposed code changes", fields={"What happened":
            f"{payload.get('author', 'An agent')} proposed changes to {len(changes)} file(s). Independent checks establish the fixture result."},
            items=tuple(c["fields"]["path"] for c in changes))

    def research_view(self, config: dict[str, Any]) -> ViewDefinition:
        return ViewDefinition(question="Did the proposed code pass the independent task tests?", primary_metric="successful", context_metrics=("evaluations", "submissions", "revisions", "time_to_solution_us"), limitations=("Passing the recorded tests is not proof of correctness beyond their coverage.",))

    def panels(self) -> tuple[PanelDescription, ...]:
        return (PanelDescription(key="coding.patches", label="Code changes", artifact="coding.patches.v1.json", viewer="code-diff"),
                PanelDescription(key="coding.checks", label="Test results", artifact="coding.checks.v1.json"))

    def artifacts(self, state: State) -> dict[str, str]:
        rows = []
        for s in state.submissions:
            for c in cast(Patch, s.content).changes:
                rows.append({"title": f"{s.author} · task round {s.round} · {c.path}", "description": s.explanation,
                    "status": next(("Passed fixture checks" if e.verdict.accepted else "Failed fixture checks"
                        for e in reversed(state.evaluations) if e.submission_id == s.id), "Not evaluated"),
                    "fields": {"Author": s.author, "Based on": ", ".join(s.parents) or "Original task files"},
                    "details": {"Submission ID": s.id, "Base revision": cast(Patch, s.content).base_revision},
                    "before": c.before, "after": c.after,
                    "diff": "".join(unified_diff(c.before.splitlines(True), c.after.splitlines(True), fromfile="original/" + c.path, tofile="proposed/" + c.path))})
        checks = [{"title": c.name, "status": "Passed" if c.passed else "Failed",
            "description": cast(Checks, e.verdict.evidence).scope,
            "fields": {"Checked version": e.submission_id, "Expected result": c.expected, "Recorded result": c.actual, "Explanation": c.explanation}}
            for e in state.evaluations for c in cast(Checks, e.verdict.evidence).checks]
        return {"coding.patches.v1.json": json.dumps({"schema_version": 1, "rows": rows}),
                "coding.checks.v1.json": json.dumps({"schema_version": 1, "rows": checks})}


class CodingPlugin(CooperativeTaskPlugin):
    provider_type = CodingTask
