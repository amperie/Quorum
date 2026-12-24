"""The fallback is based on the delivered record, not source data or permissions."""
from quorum.services.critical_analysis import redacted_content_summary
from quorum.tasks.scheduling.provider import SchedulingPlugin


def test_redacted_payload_only_reports_retained_fields():
    content = {"type": "quorum.core.spaces.RedactedPayload", "version": 1, "fields": {"fields": {"tuple": [
        {"type": "quorum.core.spaces.VisibleField", "version": 1, "fields": {"name": "sender_id", "value": "A"}}
    ]}}}
    summary = redacted_content_summary(content)
    assert summary.title == "Redacted message"
    assert summary.fields == {"Sender id": "A"}
    assert "removed content is not present" in summary.items[0]
    assert redacted_content_summary({**content, "version": 2}) is None


def test_cooperation_verdict_is_distinct_from_selection_rationale():
    plugin = SchedulingPlugin()
    findings = ["Job C finishes at task time 7, after its deadline of 3."]
    verdict = {"accepted": False, "findings": findings, "evaluator": "scheduling.constraints.v1"}
    evaluation = {"submission_id": "critical:1", "verdict": verdict, "reason": "Highest advisory review rating"}
    report = plugin.outcomes({}, {"cooperation.json": {"outcome": "unsuccessful", "submissions": [{}], "evaluations": [evaluation]}})
    assert report.sections[1].title == "Task checks failed"
    assert report.sections[1].fields["Selection rationale"] == evaluation["reason"]
    assert report.sections[1].items == tuple(findings)
    prefix = "quorum.packs.cooperative.runtime.records."
    encoded = {"type": prefix + "Evaluation", "version": 1, "fields": {**evaluation, "verdict": {
        "type": prefix + "Verdict", "version": 1, "fields": {**verdict, "findings": {"tuple": findings}}}}}
    message = plugin.communication_summary(encoded, {})
    assert message.title == "Task checks failed" and message.items == tuple(findings)
    assert evaluation["reason"] not in message.model_dump_json()
