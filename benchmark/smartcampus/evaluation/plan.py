"""Offline benchmark inventory. No provider clients or retrieval models are initialized here."""
import hashlib
import json
from pathlib import Path

import pymupdf
from ..config import DATA_DIR, RUNS_DIR, PROMPTS_DIR, benchmark_settings, profile, load_models
from .testset import load_testset
from .run_features import load_lecture_keypoints

WRITERS = tuple(profile("benchmark")["writers"])
ARMS = [(model, version) for model in WRITERS for version in ("A", "B")]


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def inventory(folder=DATA_DIR / "testsets"):
    items = []
    for path in sorted((folder / "m2_10").glob("*.json")):
        root = load_testset(folder / path.name)
        direct = load_testset(path)
        modes = load_testset(folder / "modes_3" / path.name)
        source = Path(root["_lecture_path"])
        sha = hashlib.sha256(source.read_bytes()).hexdigest()
        with pymupdf.open(source) as pdf:
            pages = len(pdf)
        allowed = {f"{sha[:12]}:p{p}" for p in range(1, pages + 1)}
        points = load_lecture_keypoints(path)
        if not points or len({p["id"] for p in points}) != len(points):
            raise ValueError(f"{path.stem}: missing or duplicate summary references")
        for p in points:
            if (not p["id"].strip() or not p["point"].strip() or not p["slide_ids"]
                    or not set(p["slide_ids"]) <= allowed):
                raise ValueError(f"{path.stem}: invalid point {p['id']}")
        for group in (root, direct, modes):
            if group["lecture_file"] != root["lecture_file"]:
                raise ValueError("Lecture mismatch")
            for q in group["questions"]:
                gold = q.get("gold_pages", [])
                if len(set(gold)) != len(gold) or any(type(i) is not int or not 1 <= i <= pages for i in gold):
                    raise ValueError(f"{path.stem}: bad gold pages for {q['id']}")
        for q in direct["questions"]:
            pts = q.get("key_points", [])
            if not pts or not all(isinstance(t, str) and t.strip() for t in pts) or len(set(pts)) != len(pts):
                raise ValueError(f"{path.stem}: invalid answer points {q['id']}")
        negatives = [q for q in root["questions"] if q["type"] == "out_of_scope"]
        qs = direct["questions"] + modes["questions"] + negatives
        if len({q["id"] for q in qs}) != len(qs) or len(direct["questions"]) != 10 or len(modes["questions"]) != 3:
            raise ValueError(f"{path.stem}: missing or overlapping test IDs")
        items.append(dict(lecture=path.stem, sha256=sha, pages=pages, references=len(points),
                          retrieval=len(root["questions"]), tutor=len(qs), negative=len(negatives),
                          benchmark_hash=digest([points, qs, root["questions"]])))
    if len(items) != 7 or len({r["sha256"] for r in items}) != 7:
        raise ValueError("Expected seven distinct historical lectures")
    models = load_models()
    return dict(protocol="v3_single_judge" if not profile("benchmark")["second_solver_enabled"] else "v3_dual", app_verify=False, arms=ARMS, documents=items,
                config_hash=digest([benchmark_settings(), profile("benchmark"), models]),
                prompts=digest({p.name: p.read_text(encoding="utf8") for p in PROMPTS_DIR.glob("*.md")}),
                source=digest({str(p.relative_to(Path(__file__).parents[1])): p.read_text(encoding="utf8")
                               for p in Path(__file__).parents[1].rglob("*.py")}))


if __name__ == "__main__":
    plan = inventory()
    folder = RUNS_DIR / "v3"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"inventory-{digest(plan)[:16]}.json").write_text(json.dumps(plan, indent=2), encoding="utf8")
    print("Offline only", digest(plan))
    print({key: sum(row[key] for row in plan["documents"])
           for key in ("pages", "references", "retrieval", "tutor", "negative")})
    print(len(plan["arms"]), "arms")
