"""Reviewed lecture quizzes and the SmartCampus Analytics 1.1 interchange."""

from datetime import datetime, timezone
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import median

from vendor.SmartCampus_Quiz_Analytics.smartcampus.io import digest, instant, load_report_config, validate
from vendor.SmartCampus_Quiz_Analytics.smartcampus.reports import build_reports, student_export

OPTIONS = "ABCD"
CONFIG = Path(__file__).parent / "vendor/SmartCampus_Quiz_Analytics/final-analytics.toml"

# Local instructor outreach policy for one quiz. The vendor research policy
# and its historical score/evidence thresholds are independent of this rule.
MIN_QUIZ_ITEMS = 4
MIN_QUIZ_COVERAGE = Fraction(3, 4)
MIN_QUIZ_PEERS = 7
MAX_LOW_QUIZ_RATE = Fraction(1, 2)
MIN_PEER_MEDIAN = Fraction(3, 4)
MIN_QUIZ_GAP = Fraction(3, 10)


def now():
    return datetime.now(timezone.utc).isoformat()


def clean(text):
    return " ".join(text.split())


def quiz_snapshot(quiz, reviews):
    """Validate instructor-selected labels and keys without editing the generated quiz."""
    questions = quiz.get("questions", [])
    if not questions or len(reviews) != len(questions):
        raise ValueError("Review every question before publishing.")
    items = []
    for question, review in zip(questions, reviews, strict=True):
        stem = question["stem"].strip()
        options = [option.strip() for option in question["options"]]
        label = clean(review["concept"])
        key = review["key"]
        if (not review["approved"] or not stem or not label or len(label) > 160
                or len(options) != 4 or "" in options
                or len({clean(option).casefold() for option in options}) != 4
                or type(key) is not int or not 0 <= key < 4):
            raise ValueError("Each item needs an approved stem, four distinct options, a key and a primary concept.")
        # The generator's rationale can contradict a corrected key.
        rationale = question.get("explanation", "") if key == question["answer_index"] else ""
        option_feedback = question.get("option_feedback", [])
        if (key != question["answer_index"] or not isinstance(option_feedback, list)
                or len(option_feedback) != 4 or not all(isinstance(value, str) for value in option_feedback)):
            option_feedback = []
        items.append(dict(stem=stem, options=options, key=OPTIONS[key], concept=label,
                          rationale=rationale, citations=list(dict.fromkeys(question.get("citations", [])))))
        if option_feedback:
            items[-1]["option_feedback"] = dict(zip(OPTIONS, option_feedback, strict=True))
    if len({clean(item["stem"]).casefold() for item in items}) != len(items):
        raise ValueError("Duplicate question stems must be resolved before publishing.")
    return items


def edition(assignment_id, classroom, lecture_id, quiz_id, version, title, roster, reviewer, stamp, questions,
            *, origin="normalized_generator_export"):
    concepts, items, keys, mappings, feedback = {}, [], [], [], {}
    for question in questions:
        qid = "q-" + digest([lecture_id, clean(question["stem"]).casefold()])[:24]
        label = question["concept"]
        cid = "concept-" + digest([classroom, label.casefold()])[:24]
        concepts[cid] = dict(concept_id=cid, taxonomy_version=1, label=label,
                             definition=label, objective="Review " + label, status="approved", aliases=[])
        item_ref = dict(question_id=qid, question_version=version)
        citations = [dict(document_id=lecture_id, document_version=lecture_id, locator=locator)
                     for locator in question["citations"]]
        items.append(dict(**item_ref, item_family_id=qid, lecture_id=lecture_id,
                          stem=question["stem"], status="approved", recorded_at=stamp, citations=citations,
                          options=[dict(option_id=oid, text=option)
                                   for oid, option in zip(OPTIONS, question["options"], strict=True)]))
        approved = dict(status="approved", reviewer=reviewer, recorded_at=stamp, effective_at=stamp)
        keys.append(dict(**item_ref, **approved, key_version=1, supersedes=None,
                         correct_option_id=question["key"], reason="Instructor reviewed the published item"))
        mappings.append(dict(**item_ref, **approved, taxonomy_version=1, mapping_version=1,
                             tags=[dict(concept_id=cid, role="primary")]))
        feedback[qid] = dict(rationale=question["rationale"], concept=label)
        if question.get("option_feedback"):
            feedback[qid]["options"] = question["option_feedback"]
    assignment = dict(assignment_id=assignment_id, class_id=classroom, lecture_id=lecture_id, quiz_id=quiz_id,
                      quiz_version=version, quiz_title=title, assigned_at=stamp, origin=origin,
                      items=[dict(question_id=item["question_id"], question_version=version) for item in items],
                      roster=roster, roster_source="Classroom enrollment at publication")
    return dict(concepts=list(concepts.values()), items=items, keys=keys, mappings=mappings,
                assignment=assignment, feedback=feedback)


def envelope(classroom, editions, deliveries, responses, cutoff):
    concepts = {}
    for published in editions:
        for concept in published["concepts"]:
            concepts.setdefault(concept["concept_id"], concept)
    return dict(schema_version="1.1", source_system="smartcampus-classroom", source_release="1",
                course_id=classroom["course_id"], course_title=classroom["title"], taxonomy_version=1,
                exported_at=cutoff, data_kind=classroom["data_kind"], concepts=list(concepts.values()),
                items=[item for published in editions for item in published["items"]],
                keys=[key for published in editions for key in published["keys"]],
                mappings=[mapping for published in editions for mapping in published["mappings"]],
                assignments=[published["assignment"] for published in editions],
                deliveries=deliveries, responses=responses, anchors=[], decisions=[])


def reports(bundle, *, include_personal_history=False):
    cutoff = instant(bundle["exported_at"])
    config = load_report_config(CONFIG)
    if include_personal_history:
        first_delivery = min((instant(row["delivered_at"]) for row in bundle["deliveries"]), default=cutoff)
        config["policy"]["window_days"] = max(config["policy"]["window_days"], (cutoff - first_delivery).days + 1)
    return build_reports(bundle, config, cutoff, digest(bundle))


def teaching_recommendations(questions, concepts):
    """Turn the selected assignment's attention flags into instructor guidance."""
    flagged = {(row["question_id"], row["question_version"]): row for row in questions
               if row["attention_status"] == "attention"}
    recommendations = []
    for concept in concepts:
        references = [(row["question_id"], row["question_version"]) for row in concept["attention_questions"]]
        items = [flagged[key] for key in references if key in flagged]
        if not items:
            continue

        families = len({item["family"] for item in items})
        incorrect = sum(item["incorrect"] for item in items)
        scored = sum(item["scored"] for item in items)
        if families > 1:
            evidence = (f"{incorrect} of {scored} answers were incorrect across {len(items)} flagged questions.")
            action = ("Check the questions and keys. If they are sound, re-explain the concept with a worked "
                      "example, then check understanding with a fresh question.")
        else:
            evidence = f"{incorrect} of {scored} students missed one flagged question."
            action = ("Check the wording and answer key first. Use a fresh question to check for the same "
                      "misunderstanding. If it persists, re-explain the concept with a worked example.")
        recommendations.append(dict(label=concept["label"], families=families, incorrect=incorrect,
                                    scored=scored, evidence=evidence, action=action))
    return sorted(recommendations, key=lambda row: (-row["families"], -row["incorrect"] / row["scored"],
                                                   row["label"]))


def teaching_recommendations_markdown(questions, concepts):
    heading = "### Suggested teaching follow-up"
    rows = teaching_recommendations(questions, concepts)
    if not rows:
        return heading + "\n\nThere is no teaching follow-up suggested from the current scorable responses."
    return heading + "\n\n" + "\n".join(
        f"- **{row['label']}**. {row['evidence']} {row['action']}" for row in rows
    )


def classroom_learning_signals(questions, attempts, minimum_scored):
    """Use eligible first responses for the histogram and private outreach leads."""
    numbered = {(row["question_id"], row["question_version"]): (number, row)
                for number, row in enumerate(questions, 1)}
    scores = defaultdict(dict)
    question_scores = defaultdict(dict)
    for attempt in attempts:
        for result in attempt["evidence"]:
            if result["first_observed"] and result["assisted"] is False and result["correct"] is not None:
                item = tuple(result["item"])
                if item in numbered:
                    learner = attempt["student"]
                    scores[learner][item] = result["correct"]
                    question_scores[item][learner] = result["correct"]

    bands = ["0–<20%", "20–<40%", "40–<60%", "60–<80%", "80–100%"]
    counts = dict.fromkeys(bands, 0)
    for results in scores.values():
        counts[bands[min(4, 5 * sum(results.values()) // len(results))]] += 1

    followups = defaultdict(list)
    for item, answers in question_scores.items():
        if len(answers) < minimum_scored:
            continue
        correct, peers = sum(answers.values()), len(answers) - 1
        if 5 * correct < 4 * peers:
            continue
        number, question = numbered[item]
        concept = _primary_concept(question)
        for learner, result in answers.items():
            if result == 0:
                followups[learner].append({"question": number, "concept": concept,
                                           "correct_peers": correct, "scored_peers": peers})
    for learner, evidence in _overall_quiz_followups(numbered, scores):
        followups[learner].append(evidence)
    return counts, dict(followups)


def _primary_concept(question):
    return next((tag["label"] for tag in question["concepts"]
                 if tag["approved"] and tag["role"] == "primary"), None)


def _overall_quiz_followups(numbered, scores):
    usable = {item for item, (_, question) in numbered.items() if question["usable_key"]}
    for learner, results in scores.items():
        matched = usable.intersection(results)
        scored = len(matched)
        if scored < MIN_QUIZ_ITEMS or Fraction(scored, len(usable)) < MIN_QUIZ_COVERAGE:
            continue
        correct = sum(results[item] for item in matched)
        rate = Fraction(correct, scored)
        if rate > MAX_LOW_QUIZ_RATE:
            continue
        peers = [Fraction(sum(peer[item] for item in matched), scored)
                 for other, peer in scores.items() if other != learner and matched <= peer.keys()]
        if len(peers) < MIN_QUIZ_PEERS:
            continue
        typical = median(peers)
        if typical < MIN_PEER_MEDIAN or typical - rate < MIN_QUIZ_GAP:
            continue
        missed = [{"question": number, "concept": _primary_concept(question)}
                  for item, (number, question) in numbered.items()
                  if item in matched and results[item] == 0]
        yield learner, {"kind": "quiz_score", "correct": correct, "scored": scored,
                        "usable_questions": len(usable), "eligible_peers": len(peers),
                        "peer_median": float(typical), "missed": missed}


def individual_report(instructor, context, published, learner, completed, reviewed_keys):
    """Return only the learner's completed attempts for the released assignment."""
    assignment = published["assignment"]["assignment_id"]
    own = student_export(instructor, context, learner, feedback_authorized=True)
    own["attempts"] = [row for row in own["attempts"] if row["assignment_id"] == assignment
                       and row["attempt_id"] in completed]
    own["concepts"] = [row for row in own["concepts"] if row["evidence"] and
                       all(item["attempt_id"] in completed for item in row["evidence"])]
    selections = {
        (attempt["attempt_id"], tuple(result["item"])): result["selected_option_id"]
        for attempt in instructor["attempts"]
        if attempt["student"] == learner and attempt["assignment_id"] == assignment
        and attempt["attempt_id"] in completed
        for result in attempt["evidence"]
    }
    items = {item["question_id"]: (number, item) for number, item in enumerate(published["items"], 1)}
    original_keys = {row["question_id"]: row["correct_option_id"] for row in published["keys"]}
    active_options = {(row["question_id"], row["question_version"], row["key_version"]): row["correct_option_id"]
                      for row in reviewed_keys if row["status"] == "approved"}
    for attempt in own["attempts"]:
        for result in attempt["evidence"]:
            question_id, version = result["item"]
            number, item = items[question_id]
            feedback = published["feedback"][question_id]
            options = {option["option_id"]: option["text"] for option in item["options"]}
            result.update(question_number=number, stem=item["stem"], concept_label=feedback["concept"])
            selected = selections.get((attempt["attempt_id"], (question_id, version)))
            if selected in options:
                result["selected_answer"] = options[selected]
            key = active_options.get((question_id, version, result["key_version"]))
            if result["status"] in {"answered", "omitted"} and key in options:
                result["correct_answer"] = options[key]
                if key == original_keys[question_id] and feedback["rationale"]:
                    result["rationale"] = feedback["rationale"]
                if key == original_keys[question_id] and selected in options and selected != key:
                    result["choice_feedback"] = feedback.get("options", {}).get(selected, "")
        attempt["evidence"].sort(key=lambda row: row["question_number"])
    return own
