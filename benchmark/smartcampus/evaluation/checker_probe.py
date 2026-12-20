"""Exploratory reference fragments only. No academic acceptance or API usage."""
from collections import Counter
import json
import pymupdf
from .plan import inventory
from ..local_checker import Checker
from ..config import DATA_DIR, RUNS_DIR


def run():
    rows = []
    model = Checker()
    for doc in inventory()["documents"]:
        name = doc["lecture"]
        data = json.loads((DATA_DIR/"testsets"/"m2_10"/(name+".json")).read_bytes())
        sample = [q for q in data["questions"] if len(q["gold_pages"]) == 1
                  and q["type"] in ("keyword","paraphrase")][:2]
        with pymupdf.open(DATA_DIR/"lectures"/data["lecture_file"]) as pdf:
            for q in sample:
                page = q["gold_pages"][0]
                slide = {"text":pdf[page-1].get_text()}
                for i,point in enumerate(q["key_points"][:2]):
                    rows.append(dict(lecture=name, page=page, question=q["id"], point=i+1,
                                     **model.check(slide,point)))
    return rows


if __name__ == "__main__":
    rows = run()
    print(len(rows), Counter(r["decision"] for r in rows))
    print("Raw predictions",Counter(r.get("prediction","skipped") for r in rows))
    folder = RUNS_DIR/"v2"
    folder.mkdir(parents=True,exist_ok=True)
    (folder/"checker_advisory.json").write_text(json.dumps(rows,indent=2),encoding="utf8")
