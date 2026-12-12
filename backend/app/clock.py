"""Server clock. Exposed as FastAPI dependencies so tests can freeze time."""
import time
from collections.abc import Callable


def now_ms() -> int:
    """Current server time in epoch milliseconds."""
    return int(time.time() * 1000)


def get_clock() -> Callable[[], int]:
    """The clock itself, for code that needs the time more than once (demo scenarios)."""
    return now_ms
