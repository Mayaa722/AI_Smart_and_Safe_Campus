"""Shadow trials only. Singletons remain the production reference."""
from collections import Counter
from jsonschema import validate, ValidationError
from .. import schemas
from ..checks import description_findings
from ..verify import validate_review


def shadow(task, items, dispatch, size=2):
    """items maps ID to slide or keyed question. dispatch receives isolated batches.
    It returns rows of {id, output}. Never share blind solver contexts.
    """
    if task not in ("describe", "C4") or size not in (1,2,4):
        raise ValueError("Unsupported trial")
    accepted, issues = {}, []
    def send(ids):
        rows = dispatch(task, {key: items[key] for key in ids})
        if not isinstance(rows, list):
            rows = []
            issues.append("Malformed batch")
        rows = [r for r in rows if isinstance(r, dict) and isinstance(r.get("id"),str)]
        counts = Counter(r["id"] for r in rows)
        if set(counts) != set(ids) or any(n != 1 for n in counts.values()):
            issues.append({"expected": ids, "received": dict(counts)})
        for r in rows:
            key = r["id"]
            if key not in ids or counts[key] != 1:
                continue
            out = r.get("output")
            try:
                validate(out, schemas.DESCRIPTION if task=="describe" else schemas.C4)
            except ValidationError:
                issues.append({"invalid": key})
                continue
            valid = (not description_findings(out,key) if task=="describe"
                     else validate_review(items[key],out,"shadow")["ok"])
            if valid:
                accepted[key] = out
    keys = list(items)
    for i in range(0,len(keys),size):
        group = keys[i:i+size]
        send(group)
        if len(group)>1:
            for key in group:
                if key not in accepted:
                    send([key])
    return dict(accepted=accepted, unresolved=sorted(set(keys)-accepted.keys()), issues=issues)
