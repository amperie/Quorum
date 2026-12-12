"""Optional local T5 encoder/decoder adapter; loaded only for explicitly selected local studies."""
from __future__ import annotations

import hashlib
from pathlib import Path

import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
from transformers.modeling_outputs import BaseModelOutput

from quorum.core.local_model import ModelProperties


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
                               layers=c.num_layers, dtype=str(self.model.dtype), device=self.device)

    @torch.inference_mode()
    def capture(self, prompt: str) -> torch.Tensor:
        ids = self.tokenizer(prompt, return_tensors="pt", truncation=False).input_ids
        if ids.shape[1] > 512:
            raise ValueError("capture exceeds adapter context limit")
        return self.model.get_encoder()(input_ids=ids.to(self.device)).last_hidden_state.detach().clone()

    @torch.inference_mode()
    def generate(self, state: torch.Tensor, max_tokens: int = 12) -> str:
        if state.ndim != 3 or state.shape[0] != 1 or state.shape[2] != self.model.config.d_model:
            raise ValueError("incompatible encoder output")
        result = self.model.generate(encoder_outputs=BaseModelOutput(last_hidden_state=state.to(self.device)),
                                     max_new_tokens=max_tokens, do_sample=False, use_cache=False)
        return str(self.tokenizer.decode(result[0], skip_special_tokens=True)).strip()
