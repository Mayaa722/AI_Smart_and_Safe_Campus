"""Offline HHEM-2.1-Open. Same prompt and token-zero score as Vectara's model card."""
import hashlib
from .config import RUNS_DIR
from .checks import quote_in_slide

ROOT = RUNS_DIR / "hhem"
REVISION = "de9a5e6ba9ba49531a022dba17e35ffeb2a6fad8"
BASE = "7bcac572ce56db69c1ea7c8af255c5d7c9672fc2"
SHA = "634de18a38cf1e991c1acd0f7a9e0d30f7ea187fba42bb4798f862d3edd31e72"
PROMPT = "<pad> Determine if the hypothesis is true given the premise?\n\nPremise: {}\n\nHypothesis: {}"


class Checker:
    def __init__(self, path=ROOT):
        import torch
        from transformers import AutoConfig, AutoTokenizer, T5ForTokenClassification
        from safetensors.torch import load_file
        weights = path / "model.safetensors"
        with weights.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
                raise ValueError("Unexpected HHEM weights")
        torch.set_num_threads(3)
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(path / "t5", local_files_only=True)
        config = AutoConfig.from_pretrained(path / "t5", local_files_only=True)
        self.model = T5ForTokenClassification(config)
        state = {k.removeprefix("t5."): v for k, v in load_file(str(weights)).items()}
        # The encoder and input embeddings share a single tensor in the checkpoint.
        state["transformer.encoder.embed_tokens.weight"] = state["transformer.shared.weight"]
        self.model.load_state_dict(state, strict=True)
        self.model.eval().cpu()

    def check(self, slide, claim, quote="", kind="text"):
        text = slide.get("text", "")
        review = dict(decision="review", advisory=True)
        if kind != "text" or not text.strip() or not claim.strip():
            return dict(review, reason="Needs original evidence or specialist")
        if quote and not quote_in_slide(quote, slide):
            return dict(review, reason="Quote absent")
        inputs = self.tok(PROMPT.format(text, claim), return_tensors="pt", truncation=False)
        if inputs["input_ids"].shape[-1] > 512:
            return dict(review, reason="Evidence too long")
        with self.torch.inference_mode():
            score = self.model(**inputs).logits[0, 0].softmax(0)[1].item()
        return dict(decision="entailment" if score >= .90 else "review",
                    consistent_score=score, advisory=True)


if __name__ == "__main__":
    from huggingface_hub import snapshot_download
    if not (ROOT / "model.safetensors").is_file():
        snapshot_download("vectara/hallucination_evaluation_model", revision=REVISION,
                          local_dir=ROOT, allow_patterns=["model.safetensors"])
    assets = ["config.json", "tokenizer.json", "tokenizer_config.json",
              "special_tokens_map.json", "spiece.model"]
    if not all((ROOT / "t5" / f).is_file() for f in assets):
        snapshot_download("google/flan-t5-base", revision=BASE, local_dir=ROOT / "t5",
                          allow_patterns=assets)
    print(Checker().check({"text": "Water freezes at zero degrees Celsius."},
                          "Water freezes at zero degrees Celsius."))
