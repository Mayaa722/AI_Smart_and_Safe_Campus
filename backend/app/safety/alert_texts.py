"""Pre-filled campus alert texts. Security can edit them before confirming.

A draft = the opening line for the event type + the instruction for the action type.
"""
from app.safety.models import ActionType, EventType

DEFAULT_ACTION = {
    EventType.FIRE: ActionType.EVACUATE,
    EventType.SMOKE: ActionType.AVOID_AREA,
    EventType.VIOLENCE: ActionType.AVOID_AREA,
}

OPENING = {
    EventType.FIRE: "Fire reported at {location}.",
    EventType.SMOKE: "Smoke reported at {location}.",
    EventType.VIOLENCE: "A security incident is being handled at {location}.",
}

INSTRUCTION = {
    ActionType.EVACUATE: ("If you are in or near {location}, leave now by the nearest safe exit. "
                          "Do not use the lifts. Go to the assembly point and follow security staff "
                          "instructions. Everyone else, stay away from this area."),
    ActionType.AVOID_AREA: "Stay away from this area until further notice and follow security staff instructions.",
    ActionType.SHELTER_IN_PLACE: ("Stay where you are in a safe indoor place, keep doors closed "
                                  "and wait for instructions from security staff."),
}

ALL_CLEAR = "All clear: the incident at {location} is over. You can return to normal activity."


def draft(event_type: EventType, location: str, action_type: ActionType | None = None) -> tuple[ActionType, str]:
    action = action_type or DEFAULT_ACTION[event_type]
    text = f"{OPENING[event_type]} {INSTRUCTION[action]}"
    return action, text.format(location=location)


def all_clear(location: str) -> str:
    return ALL_CLEAR.format(location=location)
