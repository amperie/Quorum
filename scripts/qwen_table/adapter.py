from pathlib import Path
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, DynamicCache
from quorum.core.local_model import ModelProperties
from quorum.core.state_transfer import StatePayload

class Qwen:
    def __init__(self, checkpoint, device):
        self.device=device
        self.revision=(checkpoint/"revision.txt").read_text().strip()
        self.tok=AutoTokenizer.from_pretrained(checkpoint,local_files_only=True)
        self.model=AutoModelForCausalLM.from_pretrained(checkpoint,local_files_only=True,torch_dtype=torch.float32,attn_implementation="eager").to(device).eval()

    def properties(self):
        c=self.model.config
        return ModelProperties(checkpoint=self.revision,architecture=c.model_type,hidden_width=c.hidden_size,layers=c.num_hidden_layers,dtype="float32",device=self.device)

    def mechanisms(self):
        return {"kv_cache":("prefix",)}

    def chat(self,prompt):
        return self.tok.apply_chat_template([{"role":"user","content":prompt}],tokenize=False,add_generation_prompt=True)

    @torch.inference_mode()
    def decode(self,prompt,max_tokens=96,cache=None):
        ids=self.tok(self.chat(prompt),return_tensors="pt").input_ids.to(self.device)
        cache=DynamicCache() if cache is None else cache
        result=[]
        for _ in range(max_tokens):
            out=self.model(input_ids=ids,past_key_values=cache,use_cache=True)
            cache=out.past_key_values
            ids=out.logits[:,-1,:].argmax(-1,keepdim=True)
            t=ids.item()
            if t in self.tok.all_special_ids: break
            result.append(t)
        return self.tok.decode(result,skip_special_tokens=True).strip()

    def respond(self,prompt):
        return self.decode(prompt)

    @torch.inference_mode()
    def extract(self,prompt,representation):
        assert representation=="kv_cache"
        # The sender's complete observation forms a prefix; only attention keys and values cross sessions.
        ids=self.tok(prompt+"\n",return_tensors="pt").input_ids.to(self.device)
        cache=self.model(input_ids=ids,use_cache=True).past_key_values
        data=torch.stack([torch.stack([k,v]) for k,v in cache.to_legacy_cache()]).half().cpu().contiguous()
        return StatePayload(data.numpy().tobytes(),{"shape":list(data.shape),"dtype":"float16"})

    @torch.inference_mode()
    def integrate(self,payload,representation,method,prompt,treatment,unrelated):
        assert (representation,method)==("kv_cache","prefix")
        if treatment=="unrelated": payload=self.extract(unrelated,representation)
        data=torch.frombuffer(bytearray(payload.raw),dtype=torch.float16).reshape(payload.layout["shape"]).float()
        if treatment=="zero": data.zero_()
        elif treatment=="random":
            noise=torch.randn(data.shape,generator=torch.Generator().manual_seed(0))
            data=noise*(data.norm()/noise.norm())
        data=data.to(self.device)
        cache=DynamicCache.from_legacy_cache(tuple((pair[0],pair[1]) for pair in data))
        return self.decode(prompt,cache=cache)
