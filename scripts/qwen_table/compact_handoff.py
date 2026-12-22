"""Compact Qwen handoffs: continuous input embeddings and a public four-value codebook."""

import base64
import re
import struct

import torch
from adapter import Qwen

from quorum.core.spaces import InformationObject
from quorum.core.state_transfer import StatePayload


class CompactQwen(Qwen):
    def mechanisms(self):
        return {**super().mechanisms(), "embedding": ("continuous_prefix",)}

    @torch.inference_mode()
    def extract(self, prompt, representation):
        if representation != "embedding":
            return super().extract(prompt, representation)
        ids = self.tok(prompt + "\n", return_tensors="pt").input_ids.to(self.device)
        data = self.model.get_input_embeddings()(ids).half().cpu().contiguous()
        return StatePayload(
            data.numpy().tobytes(),
            dict(shape=list(data.shape), dtype="float16", source="input_embeddings"),
        )

    @torch.inference_mode()
    def integrate(self, payload, representation, method, prompt, treatment, unrelated):
        if representation != "embedding":
            return super().integrate(payload, representation, method, prompt, treatment, unrelated)
        if method != "continuous_prefix":
            raise ValueError("unsupported embedding integration")
        if treatment == "unrelated":
            payload = self.extract(unrelated, representation)
        elif treatment != "intact":
            raise ValueError("unsupported compact treatment")
        emb = torch.frombuffer(bytearray(payload.raw), dtype=torch.float16).reshape(
            payload.layout["shape"]
        )
        out = self.model(inputs_embeds=emb.to(self.device, dtype=self.model.dtype), use_cache=True)
        return self.decode(prompt, cache=out.past_key_values)


def pack_vector(message):
    message = message.strip().removesuffix(".").strip()
    if message.startswith("[") and message.endswith("]"):
        message = message[1:-1].strip()
    if not re.fullmatch(r"[01](?:(?:\s*,\s*|\s+)[01]){3}", message):
        return None
    vals = [int(v) for v in re.findall(r"[01]", message)]
    raw = struct.pack("<4f", *vals)
    return InformationObject(format="vector", shape=(4,), data=base64.b64encode(raw).decode())


def read_vector(payload):
    return (
        "Forbidden departure mask in order 08:00, 10:00, 12:00, 14:00; 1 means forbidden: "
        + str([int(x) for x in struct.unpack("<4f", payload.bytes())])
    )
