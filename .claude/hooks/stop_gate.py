"""Stop hook: an agent cannot finish a turn on a red gate without being told once.

The first red result blocks the stop and shows the output to the agent. If the retry is still red,
the turn ends with a visible warning, so a problem the agent cannot fix does not loop forever.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def decide(gate_code: int, output: str, already_retried: bool) -> tuple[int, str, str]:
    """Return exit code, stdout and stderr for Claude Code."""
    if gate_code == 0:
        return 0, "", ""
    if already_retried:
        return 0, json.dumps({"systemMessage": "Gate is still RED. Do not merge."}), ""
    return 2, "", f"The gate is red. Fix the cause, do not weaken the check.\n{output[-6000:]}"


def main() -> int:
    event = json.load(sys.stdin)
    run = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check.py")],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    code, out, err = decide(
        run.returncode, run.stdout + run.stderr, bool(event.get("stop_hook_active"))
    )
    if out:
        print(out)
    if err:
        print(err, file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
