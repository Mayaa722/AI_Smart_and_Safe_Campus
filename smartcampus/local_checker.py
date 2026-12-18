"""Offline advisory NLI. Never replaces an independent judge or a blind solver."""
import hashlib
import json
import time
from .config import RUNS_DIR
from .checks import quote_in_slide

SHA = "ebc79588dd73ccfb6a3f6078519cfbf512c5305384c5ea1845bc71cd32216e86"


class Checker:
    def __init__(self, path=RUNS_DIR / "checker"):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        with (path / "model.safetensors").open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
                raise ValueError("Unexpected checker weights")
        self.torch = torch
        torch.set_num_threads(3)
        self.tok = AutoTokenizer.from_pretrained(str(path), local_files_only=True)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            str(path), local_files_only=True, use_safetensors=True).eval().cpu()

    def check(self, slide, claim, quote="", kind="text"):
        start = time.perf_counter()
        if kind != "text" or not claim.strip() or not slide.get("text", "").strip():
            return {"decision": "review", "reason": "Needs original evidence or specialist"}
        if quote and not quote_in_slide(quote, slide):
            return {"decision": "review", "reason": "Quote absent"}
        inputs = self.tok(slide["text"], claim, return_tensors="pt", truncation=False)
        if inputs["input_ids"].shape[-1] > 512:
            return {"decision": "review", "reason": "Evidence too long"}
        with self.torch.inference_mode():
            probs = self.model(**inputs).logits[0].softmax(0).tolist()
        scores = {self.model.config.id2label[i]: p for i, p in enumerate(probs)}
        top = max(scores, key=scores.get)
        # Dense glossaries can cause high-confidence false contradictions.
        decision = top if scores[top] >= .90 and top == "entailment" and ":" not in claim else "review"
        return dict(decision=decision, prediction=top, scores=scores,
                    seconds=time.perf_counter()-start, advisory=True)


if __name__ == "__main__":
    start = time.perf_counter()
    checker = Checker()
    slide = {"text": "The lecture contains exactly three sections. The first section introduces networks."}
    cases = [("The lecture has three sections.", "entailment"),
             ("There are five sections in the lecture.", "contradiction"),
             ("The author lives in Cairo.", "neutral")]
    print(json.dumps(dict(load_s=time.perf_counter()-start, synthetic=[
        dict(expected=label, **checker.check(slide, claim)) for claim, label in cases]), indent=2))
