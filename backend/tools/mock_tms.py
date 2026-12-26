"""The simulated TMS as a server, for local work without the sandbox: python -m tools.mock_tms ndr_events.jsonl"""

import json
import sys

from app.sim_tms import MockTMS, fresh

__all__ = ["MockTMS", "fresh"]

if __name__ == "__main__":
    import uvicorn

    with open(sys.argv[1], encoding="utf-8") as fh:
        seed = fresh([json.loads(line) for line in fh])
    uvicorn.run(MockTMS(seed, fail_before=0.08, fail_after=0.05).app(), port=8099, log_level="warning")
