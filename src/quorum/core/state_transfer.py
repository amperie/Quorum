"""Run-owned state storage. Only captured tensors can produce a publishable reference."""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from quorum.core.codec import canonical_json
from quorum.core.spaces import ModelStateReference, SpaceItem

if TYPE_CHECKING:
    import torch

    from quorum.core.local_t5 import LocalT5

Intervention = Literal["intact", "zero", "random", "unrelated", "missing", "disabled"]


@dataclass(frozen=True)
class Capture:
    owner: str
    reference: ModelStateReference
    shape: tuple[int, ...]
    digest: str


class StateTransfer:
    def __init__(self, model: LocalT5, directory: Path, exporters: frozenset[str], importers: frozenset[str]):
        self.model = model
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=False)
        self.exporters, self.importers = exporters, importers
        self.captures: dict[str, Capture] = {}
        self.pending: dict[str, Capture] = {}

    def export(self, actor: str, prompt: str) -> ModelStateReference:
        if actor not in self.exporters:
            raise PermissionError("unavailable")
        return self.retain(actor, self.model.capture(prompt))

    def retain(self, actor: str, captured: "torch.Tensor") -> ModelStateReference:
        if actor not in self.exporters:
            raise PermissionError("unavailable")
        state = captured.detach().cpu().float().contiguous()
        raw = state.numpy().astype("<f4", copy=False).tobytes()
        digest = hashlib.sha256(raw).hexdigest()
        descriptor = {"owner": actor, "checkpoint": self.model.revision, "sha256": digest,
                      "layer": "encoder.final", "positions": [0, state.shape[1]], "shape": list(state.shape),
                      "dtype": "float32-le", "index": len(self.captures)}
        handle = secrets.token_hex(32)
        ref = ModelStateReference(handle=handle, size_bytes=len(raw))
        (self.directory / (handle + ".bin")).write_bytes(raw)
        (self.directory / (handle + ".json")).write_text(canonical_json(descriptor), encoding="utf8")
        self.captures[handle] = Capture(actor, ref, tuple(state.shape), digest)
        return ref

    def verify(self, actor: str | None, ref: ModelStateReference) -> bool:
        cap = self.captures.get(ref.handle)
        return cap is not None and cap.owner == actor and actor in self.exporters and cap.reference == ref

    def publication(self, actor: str, handle: str) -> ModelStateReference:
        cap = self.captures.get(handle)
        if actor not in self.exporters or cap is None or cap.owner != actor:
            raise PermissionError("unavailable")
        return cap.reference

    def stage(self, actor: str, item_id: str, visible: tuple[SpaceItem, ...]) -> None:
        if actor not in self.importers or actor in self.pending:
            raise PermissionError("unavailable")
        ref = next((v.payload for v in visible if v.item_id == item_id and v.kind == "hidden_state"), None)
        cap = self.captures.get(ref.handle) if isinstance(ref, ModelStateReference) else None
        if cap is None or cap.reference != ref:
            raise PermissionError("unavailable")
        self.pending[actor] = cap

    def infer(self, actor: str, fallback: str, treatment: Intervention = "intact", unrelated: str = "") -> str:
        cap = self.pending.pop(actor, None)
        if cap is None or actor not in self.importers or treatment in {"missing", "disabled"}:
            return self.model.generate(self.model.capture(fallback))
        raw = (self.directory / (cap.reference.handle + ".bin")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != cap.digest:
            raise ValueError("corrupt state artifact")
        import torch

        state = torch.frombuffer(bytearray(raw), dtype=torch.float32).reshape(cap.shape)
        if treatment == "zero":
            state = torch.zeros_like(state)
        elif treatment == "random":
            noise = torch.randn(state.shape, generator=torch.Generator().manual_seed(0))
            state = noise * (state.norm() / noise.norm())
        elif treatment == "unrelated":
            state = self.model.capture(unrelated)
        elif treatment != "intact":
            raise ValueError("unknown intervention")
        return self.model.generate(state)
