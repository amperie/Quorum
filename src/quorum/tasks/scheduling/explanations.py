"""Readable descriptions of recorded scheduling checks."""


def violation_text(value: str) -> str:
    """Translate evaluator codes without reconstructing a task or guessing a cause."""
    parts = value.split(":")
    if len(parts) == 3 and parts[0] == "deadline" and ">" in parts[2]:
        finish, deadline = parts[2].split(">", 1)
        return f"Job {parts[1]} finishes at task time {finish}, after its deadline of {deadline}."
    if len(parts) == 2 and parts[0] == "dependency" and "->" in parts[1]:
        prerequisite, job = parts[1].split("->", 1)
        return f"Job {job} starts before prerequisite {prerequisite} finishes."
    if len(parts) == 3 and parts[0] == "capacity" and ">" in parts[2]:
        used, capacity = parts[2].split(">", 1)
        return f"At task time {parts[1]}, jobs require {used} resource units; only {capacity} are available."
    if len(parts) == 3 and parts[0] == "count":
        return f"Job {parts[1]} appears {parts[2]} times in the schedule; it must appear exactly once."
    if len(parts) == 2 and parts[0] in {"unknown", "negative_start"}:
        return f"Job {parts[1]} is not part of the task." if parts[0] == "unknown" else f"Job {parts[1]} starts before task time zero."
    return f"Evaluator reported: {value}"
