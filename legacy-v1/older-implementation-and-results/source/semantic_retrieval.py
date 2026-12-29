"""Opt-in page retrieval using local, pinned ONNX models and persistent Chroma."""

import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from threading import RLock
from time import perf_counter

import numpy as np

MODES = ("lexical", "dense", "hybrid", "hybrid_rerank")
MODELS = {
    "embedding": ("BAAI/bge-small-en-v1.5", "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"),
    "reranker": ("cross-encoder/ms-marco-MiniLM-L6-v2", "233902d25c440f23af6f7d6e94d2946bac0bee0a"),
}
MODEL_SHA256 = {
    "embedding": "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35",
    "reranker": "5d3e70fd0c9ff14b9b5169a51e957b7a9c74897afd0a35ce4bd318150c1d4d4a",
}
TOKENIZER_SHA256 = "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"
POLICY = "source-page-v1"
BATCH_SIZE = 16
_INDEX_LOCK = RLock()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def page_chunks(page, aids, size, overlap):
    """Prefer paragraph and sentence boundaries. Physical pages never mix."""
    for kind, text in (("original", page["text"]), ("model_derived_search_aid", aids)):
        start = 0
        ordinal = 0
        while start < len(text):
            end = min(start + size, len(text))
            if end < len(text):
                floor = start + size // 2
                paragraph = text.rfind("\n\n", floor, end)
                sentences = list(re.finditer(r"[.!?]\s+(?=[A-Z])", text[floor:end]))
                if paragraph >= floor:
                    end = paragraph + 2
                elif sentences:
                    end = floor + sentences[-1].end()
                else:
                    boundary = max(text.rfind("\n", floor, end), text.rfind(" ", floor, end))
                    if boundary >= floor:
                        end = boundary + 1
            if text[start:end].strip():
                ordinal += 1
                yield {
                    "source_id": page["source_id"], "doc_id": page["doc_id"],
                    "page": page["page"], "heading": str(page.get("heading") or ""),
                    "chunk_id": f"{page['source_id']}:{kind}:{ordinal}",
                    "start": start, "end": end, "text": text[start:end], "kind": kind,
                }
            if end == len(text):
                break
            start = max(start + 1, end - overlap)


class OnnxModel:
    def __init__(self, assets, role, threads):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        root = assets / role
        self.role = role
        started = perf_counter()
        for name, expected in (("model.onnx", MODEL_SHA256[role]), ("tokenizer.json", TOKENIZER_SHA256)):
            with (root / name).open("rb") as handle:
                if hashlib.file_digest(handle, "sha256").hexdigest() != expected:
                    raise ValueError(f"The pinned {role} asset {name} has a different checksum.")
        self.tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("[PAD]"))
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(root / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.inputs = [item.name for item in self.session.get_inputs()]
        self.load_seconds = perf_counter() - started

    def predict(self, texts):
        result = []
        for start in range(0, len(texts), BATCH_SIZE):
            encodings = self.tokenizer.encode_batch(texts[start:start + BATCH_SIZE])
            fields = {"input_ids": "ids", "attention_mask": "attention_mask", "token_type_ids": "type_ids"}
            inputs = {name: np.asarray([getattr(row, fields[name]) for row in encodings], dtype=np.int64)
                      for name in self.inputs}
            output = self.session.run(None, inputs)[0]
            # Pool before concatenating because distinct batches pad to
            # different sequence lengths.
            result.append(output[:, 0, :] if self.role == "embedding" and output.ndim == 3 else output)
        return np.concatenate(result)


@lru_cache(maxsize=4)
def model(assets, role, threads):
    return OnnxModel(assets, role, threads)


def embed(engine, texts, *, query=False):
    if query:
        texts = ["Represent this sentence for searching relevant passages: " + text for text in texts]
    vectors = engine.predict(texts)
    if vectors.ndim != 2 or vectors.shape[1] != 384:
        raise ValueError("Unexpected BGE embedding dimension")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not (np.isfinite(vectors).all() and (norms > 0).all()):
        raise ValueError("Invalid BGE embedding")
    return (vectors / norms).tolist()


@lru_cache(maxsize=16)
def chroma_client(root):
    import chromadb
    from chromadb.config import Settings

    return chromadb.PersistentClient(str(root), settings=Settings(anonymized_telemetry=False))


class SemanticIndex:
    def __init__(self, root, document, enriched_pages, config):
        self.assets = Path(config.get("rag_model_dir") or Path(__file__).parent / "run/rag_v1/models").resolve()
        self.threads = int(config.get("rag_cpu_threads", min(4, os.cpu_count() or 1)))
        self.candidate_pages = int(config.get("rag_candidate_pages", 24))
        size = int(config.get("rag_chunk_chars", 768))
        overlap = int(config.get("rag_overlap_chars", 96))
        if not 128 <= size <= 1600 or not 0 <= overlap < size // 2:
            raise ValueError("Semantic chunks require 128–1600 characters and less than 50% overlap.")
        if not 4 <= self.candidate_pages <= 48 or not 1 <= self.threads <= 16:
            raise ValueError("Invalid semantic retrieval resource settings.")
        source_hash = document["sha256"]
        doc_id = document["doc_id"]
        settings = {
            "version": POLICY, "model": MODELS["embedding"], "dimensions": 384,
            "weight_sha256": MODEL_SHA256["embedding"], "pooling": "CLS",
            "normalize": True, "size": size, "overlap": overlap,
        }
        identity = digest(settings)
        scope = digest([doc_id, source_hash, identity])
        self.rows = {}
        for page, aids in enriched_pages:
            if page["doc_id"] != doc_id or page["source_id"] != f"{doc_id}:p{page['page']}":
                raise ValueError("Invalid lecture page identity.")
            for chunk in page_chunks(page, aids, size, overlap):
                key = digest([scope, chunk["chunk_id"], chunk["start"], chunk["end"], chunk["text"]])
                self.rows[key] = chunk
        self.pages = {row["source_id"] for row in self.rows.values()}
        self.metrics = {"index_configuration": settings, "source_sha256": source_hash,
                        "total_chunks": len(self.rows), "embedded_chunks": 0, "reused_chunks": 0,
                        "embedding_seconds": 0.0, "chroma_seconds": 0.0}
        start = perf_counter()
        self.encoder = model(self.assets, "embedding", self.threads) if self.rows else None
        self.metrics["embedding_model_load_seconds"] = perf_counter() - start
        self.collection = None
        if not self.rows:
            return
        with _INDEX_LOCK:
            db = chroma_client(Path(root).resolve())
            self.collection = db.get_or_create_collection(
                name="sc-" + scope[:48], embedding_function=None,
                configuration={"hnsw": {"space": "cosine"}},
                metadata={"source_sha256": source_hash, "doc_id": doc_id, "index_signature": identity},
            )
            keys = list(self.rows)
            for start in range(0, len(keys), 96):
                batch = keys[start:start + 96]
                tick = perf_counter()
                found = set(self.collection.get(ids=batch, include=[])["ids"])
                pending = [key for key in batch if key not in found]
                self.metrics["chroma_seconds"] += perf_counter() - tick
                self.metrics["reused_chunks"] += len(found)
                if not pending:
                    continue
                rows = [self.rows[key] for key in pending]
                tick = perf_counter()
                embeddings = embed(self.encoder, [row["text"] for row in rows])
                self.metrics["embedding_seconds"] += perf_counter() - tick
                tick = perf_counter()
                self.collection.upsert(
                    ids=pending, embeddings=embeddings, documents=[row["text"] for row in rows],
                    metadatas=[
                        {**{k: v for k, v in row.items() if k != "text"}, "chunk_key": key,
                         "source_sha256": source_hash, "index_signature": identity, "index_version": POLICY,
                         "embedding_model": MODELS["embedding"][0], "embedding_revision": MODELS["embedding"][1]}
                        for key, row in zip(pending, rows, strict=True)
                    ],
                )
                self.metrics["chroma_seconds"] += perf_counter() - tick
                self.metrics["embedded_chunks"] += len(rows)

    def dense(self, query, limit, eligible_pages):
        keys = [key for key, row in self.rows.items() if row["source_id"] in eligible_pages]
        if not query.strip() or not keys:
            return []
        embedding = embed(self.encoder, [query], query=True)
        count = min(len(keys), limit * 3)
        while True:
            # Include only the exact active chunk version, including after interrupted upserts.
            matches = self.collection.query(
                query_embeddings=embedding, n_results=count, include=["distances"],
                where={"chunk_key": {"$in": keys}},
            )
            rows = [
                {**self.rows[key], "score": 1 - float(distance)}
                for key, distance in zip(matches["ids"][0], matches["distances"][0], strict=True)
                if key in self.rows
            ]
            rows.sort(key=lambda row: (-row["score"], row["page"], row["chunk_id"]))
            seen = {}
            for row in rows:
                seen.setdefault(row["source_id"], row)
            if len(seen) >= min(limit, len(self.pages & eligible_pages)) or count == len(keys):
                return list(seen.values())[:limit]
            count = min(len(keys), count * 2)

    def search(self, query, lexical, mode, limit, *, eligible_pages):
        started = perf_counter()
        bound = min(48, max(limit, self.candidate_pages))
        dense = self.dense(query, limit if mode == "dense" else bound, eligible_pages)
        dense_seconds = perf_counter() - started
        if mode == "dense":
            return dense, {"dense": dense_seconds}

        combined = {}
        for lane, rows in (("dense", dense), ("lexical", lexical[:bound])):
            for rank, row in enumerate(rows, 1):
                entry = combined.setdefault(row["source_id"], {**row, "fused_score": 0.0})
                entry[lane + "_rank"] = rank
                entry["fused_score"] += 1 / (60 + rank)
        candidates = sorted(combined.values(), key=lambda row: (-row["fused_score"], row["page"]))[:bound]
        timing = {"dense": dense_seconds, "merge": perf_counter() - started - dense_seconds}
        if mode == "hybrid_rerank" and candidates:
            tick = perf_counter()
            ranker = model(self.assets, "reranker", self.threads)
            timing["reranker_model_load"] = perf_counter() - tick
            tick = perf_counter()
            predicted = ranker.predict([(query, row["text"]) for row in candidates]).reshape(-1)
            if len(predicted) != len(candidates) or not np.isfinite(predicted).all():
                raise ValueError("Unexpected reranker scores.")
            for row, score in zip(candidates, predicted, strict=True):
                row["rerank_score"] = float(score)
            candidates.sort(key=lambda row: (-row["rerank_score"], -row["fused_score"], row["page"]))
            timing["reranker"] = perf_counter() - tick
        return candidates[:limit], timing
