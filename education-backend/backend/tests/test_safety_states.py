"""SM-S01: every one of the 81 state pairs is either allowed or refused, exactly as drawn."""
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.safety import states
from app.safety.models import IncidentStatus as S, MedicalStatus as M

ALLOWED = {
    (S.DETECTED, S.LOGGED), (S.DETECTED, S.PENDING_REVIEW),
    (S.PENDING_REVIEW, S.FOOTAGE_REVIEW), (S.FOOTAGE_REVIEW, S.PENDING_REVIEW),
    (S.PENDING_REVIEW, S.DISMISSED), (S.PENDING_REVIEW, S.CONFIRMED),
    (S.CONFIRMED, S.MEDICAL_RESPONSE), (S.CONFIRMED, S.RESPONDING),
    (S.MEDICAL_RESPONSE, S.RESPONDING), (S.RESPONDING, S.CLOSED),
}


@pytest.mark.parametrize("current", list(S))
@pytest.mark.parametrize("target", list(S))
def test_every_state_pair_follows_sm_s01(current, target):
    incident = SimpleNamespace(status=current.value, incident_id=uuid.uuid4())
    db = MagicMock()

    if (current, target) in ALLOWED:
        states.move(db, incident, target, performed_by=None)
        assert incident.status == target.value
        db.add.assert_called_once()  # the change is written to the audit log
    else:
        with pytest.raises(states.InvalidTransition):
            states.move(db, incident, target, performed_by=None)
        assert incident.status == current.value
        db.add.assert_not_called()


def test_final_states_have_no_way_out():
    for final in (S.LOGGED, S.DISMISSED, S.CLOSED):
        assert not any(states.can_move(final, target) for target in S)


def test_medical_requests_only_move_one_step_forward():
    assert states.MEDICAL_NEXT == {M.PENDING: M.ACKNOWLEDGED, M.ACKNOWLEDGED: M.DISPATCHED,
                                   M.DISPATCHED: M.HANDLED}
