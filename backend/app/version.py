"""Which version of the agent decided something. The hash changes when the code or the prompt behind it changes."""

import hashlib
from pathlib import Path

HERE = Path(__file__).parent


def digest(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:8]


def source(*names: str) -> str:
    return digest(*((HERE / n).read_text(encoding="utf-8") for n in names))


AGENT = source("engine.py", "actions.py", "schedule.py", "copy.py", "disputes.py")
RULES = source("nlu.py", "consent.py", "reader.py")
