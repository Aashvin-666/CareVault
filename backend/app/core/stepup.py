"""Step-up re-authentication state. Pure logic: the route layer verifies the password (or passkey) and
calls grant(); high-risk routes call require(). Destructive scopes are single use."""
import time

SCOPES = {"export", "key_rotation", "crypto_erase", "security_settings"}
SINGLE_USE = {"key_rotation", "crypto_erase"}
MAX_AGE = {"export": 300, "security_settings": 300, "key_rotation": 120, "crypto_erase": 120}


class StepUpRequired(Exception):
    def __init__(self, scope: str):
        super().__init__(f"Re-enter your password to continue ({scope})")
        self.scope = scope


def grant(state: dict, scope: str, now: float | None = None) -> None:
    if scope not in SCOPES:
        raise ValueError(f"unknown scope {scope}")
    state[scope] = time.time() if now is None else now


def require(state: dict, scope: str, now: float | None = None) -> None:
    if scope not in SCOPES:
        raise ValueError(f"unknown scope {scope}")
    t = state.get(scope)
    now = time.time() if now is None else now
    if t is None or now - t > MAX_AGE[scope] or now < t:
        state.pop(scope, None)
        raise StepUpRequired(scope)
    if scope in SINGLE_USE:
        state.pop(scope, None)
