"""When a violence score counts. The numbers come from .env and are the same in the backend,
which applies the people rule and the fire rule again before it creates an incident.

Score (calibrated)      2 or more people
below 0.37              nothing
0.37 to 0.53            borderline, needs review
0.53 to 0.80            borderline in one window, violence from the second window in a row
0.80 and higher         violence at once
With 1 person only scores from 0.59 count, with 0 people only scores from 0.80.
"""
from dataclasses import dataclass

# The last window of a video can overlap the one before it. Closer than this it shows the same moment,
# so it is not a second window (the notebook moves its window by half a second).
NEW_WINDOW_SECONDS = 0.5

VIOLENCE, BORDERLINE, NO_VIOLENCE = "Violence", "Borderline, needs review", "No violence"
TOO_FEW = "Too few people, only logged"


@dataclass(frozen=True)
class Rules:
    floor: float = 0.37
    alert: float = 0.53
    fast: float = 0.80
    nobody: float = 0.80
    one_person: float = 0.59

    @classmethod
    def of(cls, settings):
        return cls(settings.violence_normal_floor, settings.violence_alert_threshold, settings.violence_fast_alert,
                   settings.violence_0person_override, settings.violence_1person_override)

    def needed(self, people: int) -> float:
        """The score from which this window shows violence."""
        return max(self.alert, {0: self.nobody, 1: self.one_person}.get(people, self.alert))

    def state(self, score: float, people: int, confirmed: bool) -> str:
        if score < self.floor:
            return NO_VIOLENCE
        if people < 2 and score < self.needed(people):
            return TOO_FEW
        return VIOLENCE if confirmed else BORDERLINE


class Confirmation:
    """Follows the windows of one video. add() is True when the violence is confirmed: a very high score,
    or the second window in a row with violence."""

    def __init__(self, rules: Rules):
        self.rules, self.streak, self.last = rules, 0, None

    def add(self, score: float, people: int, offset: float) -> bool:
        if score < self.rules.needed(people):
            self.streak, self.last = 0, None
            return False
        if self.last is None or offset - self.last >= NEW_WINDOW_SECONDS:
            self.streak, self.last = self.streak + 1, offset
        return score >= self.rules.fast or self.streak >= 2
