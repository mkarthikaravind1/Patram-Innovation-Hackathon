"""Patram 1.5 in 4-bit on one 16 GB GPU."""
import json
import os
import re

import torch
from huggingface_hub import snapshot_download
from transformers import AutoModelForImageTextToText, AutoProcessor, BitsAndBytesConfig

MODEL_ID = "bharatgenai/Patram1.5-7B"
VISION = re.compile("vis|siglip|merger|projector|connector")


def _vision_modules(model_dir):
    with open(os.path.join(model_dir, "model.safetensors.index.json")) as fh:
        keys = json.load(fh)["weight_map"]
    names = set()
    for key in keys:
        for part in key.split(".")[:-1]:
            if part.isdigit():
                break
            if VISION.search(part):
                names.add(part)
    return sorted(names)


class PatramReader:
    def __init__(self, model_id=MODEL_ID, four_bit=True):
        path = snapshot_download(model_id, token=os.environ.get("HF_TOKEN"))
        self.dtype = torch.float16 if four_bit else torch.bfloat16
        kw = {}
        if four_bit:
            # Quantising the vision tower casts pixels to bytes and crashes, so it stays in fp16.
            kw["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=self.dtype,
                llm_int8_skip_modules=_vision_modules(path) + ["lm_head"])
        self.processor = AutoProcessor.from_pretrained(path, trust_remote_code=True)
        self.model = AutoModelForImageTextToText.from_pretrained(
            path, trust_remote_code=True, torch_dtype=self.dtype, device_map={"": 0}, **kw).eval()

    @torch.inference_mode()
    def read(self, image, prompt, max_new_tokens=400):
        messages = [{"role": "user", "content": [{"type": "image", "image": image}, {"type": "text", "text": prompt}]}]
        chat = self.processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.processor(text=[chat], images=[image], return_tensors="pt")
        inputs = {k: (v.to("cuda:0", self.dtype) if v.is_floating_point() else v.to("cuda:0")) if torch.is_tensor(v) else v
                  for k, v in inputs.items()}
        out = self.model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False,
                                  return_dict_in_generate=True, output_scores=True)
        tokens = out.sequences[0, -len(out.scores):]
        decode = self.processor.tokenizer.decode
        spans, end = [], 0
        for i, step in enumerate(out.scores):
            prob = torch.softmax(step[0].float(), -1)[tokens[i]].item()
            new_end = len(decode(tokens[:i + 1], skip_special_tokens=True))
            spans.append((end, new_end, prob))
            end = new_end
        return decode(tokens, skip_special_tokens=True), spans
