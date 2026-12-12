"""Optional local T5 encoder/decoder adapter; loaded only for explicitly selected local studies."""
from __future__ import annotations

import hashlib
from pathlib import Path

import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
from transformers.modeling_outputs import BaseModelOutput

from quorum.core.local_model import ModelProperties
from quorum.core.state_transfer import Intervention, StatePayload


class LocalT5:
    def __init__(self, checkpoint: Path, device: str = "cpu") -> None:
        self.tokenizer = AutoTokenizer.from_pretrained(checkpoint, local_files_only=True)
        self.model = AutoModelForSeq2SeqLM.from_pretrained(checkpoint, local_files_only=True).to(device).eval()
        if self.model.config.model_type != "t5":
            raise ValueError("this adapter requires a T5 checkpoint")
        self.device = device
        digest = hashlib.sha256()
        for path in sorted(p for p in checkpoint.iterdir() if p.suffix in {".bin", ".safetensors", ".json"}):
            digest.update(path.name.encode())
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1048576), b""):
                    digest.update(chunk)
        self.revision = digest.hexdigest()

    def properties(self) -> ModelProperties:
        c = self.model.config
        return ModelProperties(checkpoint=self.revision, architecture=c.model_type, hidden_width=c.d_model,
                               layers=c.num_layers, dtype=str(self.model.dtype), device=self.device, context_limit=512,
                               tokenizer=type(self.tokenizer).__name__, quantization=getattr(self.model, "quantization_method", None))

    def capture(self, prompt: str) -> torch.Tensor:
        with torch.inference_mode():
            ids = self.tokenizer(prompt, return_tensors="pt", truncation=False).input_ids
            if ids.shape[1] > 512:
                raise ValueError("capture exceeds adapter context limit")
            return self.model.get_encoder()(input_ids=ids.to(self.device)).last_hidden_state.detach().clone()

    def generate(self, state: torch.Tensor, max_tokens: int = 12) -> str:
        with torch.inference_mode():
            if state.ndim != 3 or state.shape[0] != 1 or state.shape[2] != self.model.config.d_model:
                raise ValueError("incompatible encoder output")
            result = self.model.generate(encoder_outputs=BaseModelOutput(last_hidden_state=state.to(self.device)),
                                         max_new_tokens=max_tokens, do_sample=False, use_cache=False)
            return str(self.tokenizer.decode(result[0], skip_special_tokens=True)).strip()

    def mechanisms(self) -> dict[str, tuple[str, ...]]:
        return {"hidden_state": ("decoder_cross_attention",), "embedding": ("continuous_input",)}

    def respond(self, prompt: str) -> str:
        return self.generate(self.capture(prompt), max_tokens=128)

    @staticmethod
    def pack(state: torch.Tensor, layer: str) -> StatePayload:
        return StatePayload(state.detach().cpu().float().numpy().astype("<f4").tobytes(),
            {"shape": list(state.shape), "dtype": "float32-le", "positions": [0, state.shape[1]], "layer": layer})

    def respond_captured(self, prompt: str) -> tuple[str, dict[str, StatePayload]]:
        with torch.inference_mode():
            ids = self.tokenizer(prompt, return_tensors="pt").input_ids
            if ids.shape[1] > 512:
                raise ValueError("capture exceeds adapter context limit")
            embeddings = self.model.get_input_embeddings()(ids.to(self.device))
            hidden = self.model.get_encoder()(inputs_embeds=embeddings).last_hidden_state
            answer = self.generate(hidden, max_tokens=128)
            return answer, {"embedding": self.pack(embeddings, "input_embeddings"), "hidden_state": self.pack(hidden, "encoder.final")}

    def extract(self, prompt: str, representation: str) -> StatePayload:
        with torch.inference_mode():
            if representation == "hidden_state":
                state, layer = self.capture(prompt), "encoder.final"
            elif representation == "embedding":
                ids = self.tokenizer(prompt, return_tensors="pt").input_ids
                if ids.shape[1] > 512:
                    raise ValueError("capture exceeds adapter context limit")
                state, layer = self.model.get_input_embeddings()(ids.to(self.device)), "input_embeddings"
            else:
                raise ValueError("unsupported representation")
            return self.pack(state, layer)

    def integrate(self, payload: StatePayload, representation: str, method: str, prompt: str,
                  treatment: Intervention, unrelated: str) -> str:
        with torch.inference_mode():
            if method not in self.mechanisms().get(representation, ()):
                raise ValueError("incompatible method")
            if treatment == "unrelated":
                payload = self.extract(unrelated, representation)
            shape = payload.layout["shape"]
            if not isinstance(shape, list) or len(shape) != 3 or shape[0] != 1 or shape[2] != self.model.config.d_model:
                raise ValueError("incompatible layout")
            state = torch.frombuffer(bytearray(payload.raw), dtype=torch.float32).reshape(shape)
            if treatment == "zero":
                state = torch.zeros_like(state)
            elif treatment == "random":
                noise = torch.randn(state.shape, generator=torch.Generator().manual_seed(0))
                state = noise * (state.norm() / noise.norm())
            elif treatment not in {"intact", "unrelated"}:
                raise ValueError("unknown intervention")
            if method == "continuous_input":
                state = self.model.get_encoder()(inputs_embeds=state.to(self.device)).last_hidden_state
            return self.generate(state)
