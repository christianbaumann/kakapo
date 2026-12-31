"""Offline image questions in a managed runtime. The model supplies weights, never a loader or code."""
import base64
import io
import json
import os
from pathlib import Path

from kakapo_plugin._vs_worker import Cancelled, Worker

from kakapo import config, llm_builtin
from kakapo.runtime import chat_runtimes


class MlxVision:
    def __init__(self, root, cfg):
        from mlx_vlm import load

        self.model, self.processor = load(str(root), trust_remote_code=False)
        self.cfg = cfg

    def answer(self, images, prompt, schema, limit, checkpoint):
        from mlx_vlm import stream_generate
        from mlx_vlm.prompt_utils import apply_chat_template

        text = apply_chat_template(self.processor, self.cfg, prompt, num_images=len(images), enable_thinking=False)
        if text == apply_chat_template(self.processor, self.cfg, prompt, num_images=0, enable_thinking=False):
            raise ValueError("The selected template did not include the images.")
        # The processor expands the placeholder tokens while encoding the frames.
        # Only decoder output after that prefix should be fed to the JSON grammar.
        grammar = _grammar(self.processor, self.cfg, schema)
        mask = None

        def constrain(tokens, logits):
            nonlocal mask
            checkpoint()
            if mask is None:
                mask = llm_builtin._Mask(grammar, grammar.tokenizer_info.vocab_size, tokens.size)
            return mask(tokens, logits)

        result = stream_generate(self.model, self.processor, prompt=text, image=images, max_tokens=limit, temperature=0, repetition_penalty=1.1,
                                 logits_processors=[constrain] if grammar else None)
        chunks = []
        for step in result:
            checkpoint()
            chunks.append(step.text)
        return "".join(chunks)


class TransformersVision:
    def __init__(self, root, cfg):
        from transformers import AutoModelForImageTextToText, AutoProcessor

        self.processor = AutoProcessor.from_pretrained(root, local_files_only=True, trust_remote_code=False)
        self.model = AutoModelForImageTextToText.from_pretrained(root, local_files_only=True, trust_remote_code=False, use_safetensors=True,
                                                                 dtype="auto").to(config.device()).eval()
        self.cfg = cfg

    def answer(self, images, prompt, schema, limit, checkpoint):
        import torch
        from transformers import StoppingCriteria

        class Stop(StoppingCriteria):
            def __call__(self, *args, **kwargs):
                checkpoint()
                return False

        parts = [dict(type="image", image=im) for im in images] + [dict(type="text", text=prompt)]
        batch = self.processor.apply_chat_template([dict(role="user", content=parts)], add_generation_prompt=True, tokenize=True,
                                                   enable_thinking=False, return_dict=True, return_tensors="pt").to(self.model.device)
        if "pixel_values" not in batch:
            raise ValueError("The selected processor did not encode the images.")
        prefix = batch["input_ids"].shape[1]
        grammar = _grammar(self.processor, self.cfg, schema)
        processors = [llm_builtin._TorchMask(grammar, prefix)] if grammar else None
        with torch.inference_mode():
            tokens = self.model.generate(**batch, do_sample=False, max_new_tokens=limit, stopping_criteria=[Stop()], logits_processor=processors)
        return self.processor.decode(tokens[0, prefix:], skip_special_tokens=True)


def _grammar(processor, cfg, schema):
    """A model may have a tokenizer not supported by xgrammar. Studio validates either way."""
    import xgrammar

    try:
        size = (cfg.get("text_config") or cfg).get("vocab_size")
        info = xgrammar.TokenizerInfo.from_huggingface(processor.tokenizer, vocab_size=size)
        return xgrammar.GrammarCompiler(info).compile_json_schema(json.dumps(schema), any_whitespace=False, strict_mode=True)
    except (ValueError, TypeError, RuntimeError, AttributeError):
        return None


LOADERS = {"mlx-vlm": MlxVision, chat_runtimes.TORCH: TransformersVision}


class VisionWorker(Worker):
    plugin = "kakapo.local-vision@1"
    variant = os.environ.get("KAKAPO_CHAT_RUNTIME", "")
    ops = ["see/1"]
    interrupt_on_cancel = False

    def load(self, weights, cache, tmp, options, progress):
        root = Path(weights["main"])
        cfg = chat_runtimes.metadata(root / "config.json")
        if cfg.get("model_file") or not cfg.get("vision_config"):
            raise ValueError("Choose a checkpoint with a supported image encoder.")
        self.provider = LOADERS[self.variant](root, cfg)
        return {"runtime": self.variant}

    def check(self):
        if self.cancelled():
            raise Cancelled()

    def run_item(self, op, item, options, progress):
        from PIL import Image

        images = []
        for encoded in item["images"]:
            self.check()
            with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True)), formats=["JPEG"]) as image:
                image.thumbnail((512, 512))
                images.append(image.convert("RGB"))
        answer = self.provider.answer(images, item["prompt"], item["schema"], item["max_tokens"], self.check)
        return {"text": answer}


if __name__ == "__main__":
    VisionWorker().serve()
