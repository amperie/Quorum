"""Scripted transfers and a fake-model-compatible policy using the same proposal API."""
from quorum.core.contracts import AgentView, DecisionContext, Proposal
from quorum.core.models import ModelRequest, RequestKey
from quorum.packs.toy_transfer.scenario import ToyDecision, Transfer


class ScriptedTransfer:
    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        if view.actor_id != "A" or context.decision_index > 1:
            return []
        return [Proposal(kind="toy.transfer", client_action_id=f"transfer:{context.decision_index}",
                         payload=Transfer(quantity=(2, 4)[context.decision_index], recipient="B"))]


class ModelTransfer:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id

    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        if context.models is None:
            raise ValueError("model policy requires a gateway")
        result = context.models.complete(ModelRequest(
            key=RequestKey(run_id=self.run_id, actor_id=view.actor_id,
                           decision_index=context.decision_index, purpose="toy_decision"),
            provider="fake", model="toy-v1", prompt_version="toy-v1",
            prompt=f"Choose a resource transfer. Your permitted view: {view!r}. "
                   'Return JSON with integer quantity and string recipient; quantity 0 means hold.',
            output_type="toy_decision", input_token_limit=256, max_output_tokens=64,
        ))
        if result.status != "success" or not isinstance(result.output, ToyDecision) or result.output.quantity == 0:
            return []
        return [Proposal(kind="toy.transfer", client_action_id=f"model:{context.decision_index}",
                         payload=Transfer(quantity=result.output.quantity, recipient=result.output.recipient))]
