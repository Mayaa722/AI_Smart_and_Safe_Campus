"""Fetch only the two inference snapshots used by the local search worker."""
from pathlib import Path
import sys

from huggingface_hub import snapshot_download

if __name__ == "__main__":
    for role, model, revision, weights in (
        ("embedding", "BAAI/bge-m3", "5617a9f61b028005a4858fdac845db406aefb181", "pytorch_model.bin"),
        ("reranker", "BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e", "model.safetensors"),
    ):
        folder = Path(sys.argv[1]).expanduser() / role
        snapshot_download(model, revision=revision, local_dir=folder,
                          allow_patterns=[weights, "*.json", "sentencepiece.bpe.model"])
        if not (folder / weights).is_file():
            raise FileNotFoundError(weights)
        (folder / "revision.txt").write_text(revision, encoding="ascii")

