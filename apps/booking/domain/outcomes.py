from datetime import datetime

OUTCOME_ACTIONS = ("check_in", "complete", "no_show")


def validate_outcome_transition(
    status: str, starts_at: datetime, now: datetime, action: str
) -> str:
    if action == "check_in":
        if status != "confirmed":
            raise ValueError("invalid_state_transition")
        return "checked_in"
    if action == "complete":
        if status != "checked_in":
            raise ValueError("invalid_state_transition")
        return "completed"
    if action == "no_show":
        if status != "confirmed" or now < starts_at:
            raise ValueError("invalid_state_transition")
        return "no_show"
    raise ValueError("action")
