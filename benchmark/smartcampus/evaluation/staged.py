"""Independent stages. Callers supply explicit clients. No default network entry point."""
import hashlib
from pathlib import Path
from ..features import quiz
from ..features.explain import answer, ExplanationSession
from ..features.summary import summarize, fit_slides
from ..lecture import Lecture
from ..query import format_history
from ..verify import blind_solve, review_item, claim_check, coverage_check, mode_check, quiz_item_valid
from .plan import digest, ARMS
from .metrics import recall_at_k
from .journal import StopRun


class SharedSearch:
    def __init__(self, journal, base, signature):
        self.journal, self.base, self.signature = journal, base, signature

    def search_many(self, queries):
        key = "search/" + digest([self.signature, queries])
        return self.journal.once(key, lambda: self.base.retriever.search_many(queries))


class Experiment:
    def __init__(self, journal, base, questions, points, n=8, *, frozen=False, replay=None):
        from ..describe import needs_description
        from ..checks import description_findings
        if frozen:
            from .assets import PIN, fingerprint
            import json
            if json.loads(PIN.read_text())[base.doc_id]["evidence"] != fingerprint(base.document):
                raise StopRun("Frozen evidence mismatch")
        for slide in base.document["pages"]:
            if not frozen and needs_description(slide) and (not slide.get("description") or
                    description_findings(slide["description"],slide["source_id"])):
                raise StopRun("Incomplete or invalid visual evidence")
        if base.document.get("undescribed") or not points or n <= 0:
            raise StopRun("Incomplete lecture or references")
        self.journal, self.base, self.questions, self.points, self.n = journal, base, questions, points, n
        if len({q["id"] for q in questions}) != len(questions):
            raise ValueError("Duplicate benchmark IDs")
        images = [hashlib.sha256(Path(p["image"]).read_bytes()).hexdigest()
                  for p in base.document["pages"] if p.get("image")]
        self.sig = digest([base.document, images, base.settings, questions, points, n])
        if journal.once("freeze/" + base.doc_id, lambda: self.sig) != self.sig:
            raise StopRun("Evidence changed")
        self.replay = replay
        self.search = replay if replay is not None else SharedSearch(journal, base, self.sig)

    def generate(self, writer, version, query, prices=None, *, advisory=None):
        arm = writer.spec["model"]
        if (arm, version) not in ARMS or not writer.vision:
            raise StopRun("Expected one of the six vision-capable arms")
        query_spec = {"frozen": digest(self.replay.data)} if self.replay is not None else query.spec
        for name, spec in ((arm, writer.spec), ("query/" + self.base.doc_id, query_spec)):
            if self.journal.once("client/" + name, lambda: digest(spec)) != digest(spec):
                raise StopRun("Model configuration changed")
        prefix = f"{self.base.doc_id}/{arm}/{version}/"
        for q in self.questions + [dict(id="@summary"), dict(id="@quiz")]:
            key = prefix + q["id"]

            def produce():
                llms = dict(generator=self.journal.client(writer, key, prices),
                            query=self.replay if self.replay is not None else
                            self.journal.client(query, self.sig + "/rewrite/" + q["id"]))
                lecture = Lecture(self.base.document, self.base.settings, llms)
                lecture._retriever = self.search
                if q["id"] == "@summary":
                    return summarize(lecture, version, verify=False, first_pass=True)
                if q["id"] == "@quiz":
                    return quiz.generate(lecture, self.n, version, verify=False, first_pass=True)
                session = ExplanationSession(history=list(q.get("history", [])))
                turn = answer(lecture, session, q["question"], q.get("mode","direct"), version,
                              verify=False, first_pass=True)
                selected = (turn.get("retrieval") or {}).get("selected", [])
                turn["selected_ids"] = [s["source_id"] for s in selected]
                delivered = turn["evidence_slides"] if turn.get("generation") else []
                turn["delivered_ids"] = delivered
                turn["delivered_recall"] = (recall_at_k([lecture.page(s)["page"] for s in delivered],
                                             q["gold_pages"], len(delivered)) if q.get("gold_pages") else None)
                return turn
            record = self.journal.once("writer/" + key, produce)
            if advisory is not None:
                from ..advisory import inspect_record
                self.journal.once("local/" + key, lambda: inspect_record(self.base, record, advisory))

    def score(self, arm, version, judge, solver, rates=None, *, judge_only=False):
        """A missing solver selects the single-judge protocol. Only dual runs defer scoring."""
        if solver is None and judge_only:
            raise StopRun("Cannot defer scoring without a solver")
        specs = [judge.spec] + ([solver.spec] if solver is not None else [])
        roles = [spec["model"] for spec in specs]
        if len(set([arm, *roles])) != 1 + len(roles):
            raise StopRun("Writer and evaluators must use distinct models")
        if self.journal.once("evaluators", lambda: digest(specs)) != digest(specs):
            raise StopRun("Evaluator changed")
        prefix = f"{self.base.doc_id}/{arm}/{version}/"
        rates = rates or {}
        rows = []
        for q in self.questions + [dict(id="@summary"), dict(id="@quiz")]:
            key = prefix + q["id"]
            record = self.journal.read("writer/" + key)
            if record is None:
                raise StopRun("Missing writer item " + key)
            def assess():
                j = self.journal.client(judge, key, rates.get(roles[0]))
                if q["id"] == "@quiz":
                    if solver is None:
                        return score_single_quiz(self.base, record, j)
                    # Reconstruct individual decisions from the request journal on resume.
                    s = None if judge_only else self.journal.client(solver, key, rates.get(roles[1]))
                    return score_quiz(self.base, record, j, s, self.journal.read("pending_solver/" + key))
                output = record.get("output")
                if not output:
                    return {"writer_error": record.get("error") or "Missing output"}
                summary = q["id"] == "@summary"
                slides = self.base.pages(record["evidence_slides"])
                if summary:
                    slides, _ = fit_slides(self.base.name, slides, self.base.settings["summary"]["max_evidence_chars"])
                result = {}
                if slides and output.get("covered_by_lecture") != "no":
                    kind, text = ("summary",output["body"]) if summary else ("explanation",output["answer"])
                    result["C1"] = claim_check(j,self.base.name,slides,text,kind)
                    refs = self.points if summary else [
                        dict(id=f"k{i}", point=t, slide_ids=record["evidence_slides"])
                        for i,t in enumerate(q.get("key_points", []),1)]
                    if refs:
                        result["C2"] = coverage_check(j,self.base.name,slides,refs,text,kind)
                if not summary and (q.get("mode","direct") != "direct" or
                                    q.get("type") in ("followup","multi","out_of_scope")):
                    result["C5"] = mode_check(j,self.base.name,slides,format_history(q.get("history", [])),
                        dict(mode=q.get("mode","direct"),message=q["question"],answer=output["answer"],
                             covered_by_lecture=output["covered_by_lecture"]))
                row = dict(checks=result, judge_errors=[k for k,c in result.items() if not c["ok"]],
                           status=record["status"], findings=record.get("code_findings", []))
                if q.get("type") == "out_of_scope":
                    row["abstain_correct"] = output["covered_by_lecture"] == "no"
                return row
            stage = "score/" + key
            if judge_only and q["id"] == "@quiz" and self.journal.read(stage) is None:
                stage = "pending_solver/" + key
            rows.append(dict(id=q["id"], **self.journal.once(stage, assess)))
        return rows


def score_single_quiz(base, record, judge):
    """Use the same blind C3 and keyed C4 checks, without claiming two-model agreement."""
    n = record["requested"]
    items = score_quiz(base, record, judge, None)["reviews"]
    for item in items:
        solve, review = item["solves"][0], item["review"]
        error = not (solve["ok"] and review["ok"])
        item["evaluator_error"] = error
        item["valid"] = None if error else (solve["key_confirmed"] and review["verdict"] == "pass")
    errors = sum(t["evaluator_error"] for t in items)
    return dict(metric="single_judge_c3_c4_v3", judge_model=judge.spec["model"],
                items=items, requested=n, released=len(items), missing=n-len(items),
                generation_errors=sum(not p["generation"]["ok"] for p in record["parts"]),
                evaluator_errors=errors,
                single_judge_pass_per_requested=None if errors else sum(t["valid"] for t in items)/n)


def score_quiz(base, record, judge, solver, pending=None):
    n = record["requested"]
    if len(record["questions"]) > n:
        raise StopRun("Excess released items")
    items = pending["reviews"] if pending else []
    if pending and (pending["requested"] != n or len(items) != len(record["questions"])):
        raise StopRun("Partial review mismatch")
    for i, q in enumerate([] if pending else record["questions"]):
        slides = base.pages(q["citations"])
        first = blind_solve(judge, base.name, slides, q, seed=11)
        review = review_item(judge, base.name, slides, q)
        items.append(dict(slot=i, solves=[first], review=review))
    if solver is None:
        return dict(pending_solver=True, requested=n, released=len(items), reviews=items)
    for item, q in zip(items, record["questions"]):
        # No judge answer or review goes into the independent solver prompt.
        second = blind_solve(solver, base.name, base.pages(q["citations"]), q, seed=12)
        item["solves"].append(second)
        item.update(valid=quiz_item_valid(item["solves"], item["review"]),
                    evaluator_error=not all(c["ok"] for c in [*item["solves"], item["review"]]))
        if item["evaluator_error"]:
            item["valid"] = None
    errors = sum(t["evaluator_error"] for t in items)
    return dict(items=items, requested=n, released=len(items), missing=n-len(items),
                generation_errors=sum(not p["generation"]["ok"] for p in record["parts"]),
                evaluator_errors=errors,
                confirmed_per_requested=None if errors else sum(t["valid"] for t in items)/n)
