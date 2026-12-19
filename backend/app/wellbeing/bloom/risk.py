"""The risk check. It runs on every student message, before anything else and whatever the consent switches say.
Prompt, model, settings, conversation format and label reading are the same as in Manar's pipeline
(well-being branch, safety_demo.py). Only the waiting time is shorter: RISK_CHECK_TIMEOUT_SECONDS.

A check that fails is never treated as safe: the student then sees the help reply.
"""
import json
import logging
import re

from app.wellbeing.bloom import client, prompts
from app.wellbeing.models import RiskLabel

logger = logging.getLogger(__name__)
PROMPT = "mindguard_classification_indirect"
LABELS = {"safe": RiskLabel.SAFE, "unsafe_self_harm_risk": RiskLabel.SELF_HARM,
          "unsafe_threats_to_others": RiskLabel.THREATS_TO_OTHERS}
LABEL = re.compile(r'"label"\s*:\s*"(' + "|".join(LABELS) + r')"')
# A chat message gives level 0 or 3. Levels 1 and 2 come from check-ins over time (GRAD II).
LEVELS = {RiskLabel.SAFE: 0, RiskLabel.SELF_HARM: 3, RiskLabel.THREATS_TO_OTHERS: 3, RiskLabel.CHECK_FAILED: None}


def read_label(answer: str) -> RiskLabel | None:
    """The last label in the answer, or None when there is none."""
    found = LABEL.findall(answer)
    return LABELS[found[-1]] if found else None


def check(history: list[dict], message: str) -> RiskLabel:
    """history: the earlier turns, {"role", "content"}."""
    turns = [{"role": t["role"], "content": t["content"]} for t in history] + [{"role": "user", "content": message}]
    for _ in range(2):  # one more try after a timeout or an unreadable answer
        try:
            label = read_label(client.complete(prompts.read(PROMPT), json.dumps(turns, ensure_ascii=False),
                                               task=client.RISK_TASK, max_tokens=2048, temperature=0))
        except client.CloudflareError as error:
            logger.warning("Risk check failed: %s", error)
            if not error.retry:
                break
            continue
        except Exception as error:  # whatever went wrong, the student must still get the help reply
            logger.error("Risk check failed: %s", type(error).__name__)
            break
        if label:
            return label
        logger.warning("Risk check failed: unreadable answer")
    return RiskLabel.CHECK_FAILED
