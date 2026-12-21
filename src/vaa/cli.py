"""`vaa` command line.

The v1 commands (run | compare | label | report | serve | check-agent) land in later phases. Until then every
existing command is handled by the legacy CLI, unchanged.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int | None:
    """Entry point for the `vaa` and `voice-agent-audit` scripts."""
    from vaa_legacy import cli as legacy_cli

    args = list(sys.argv[1:] if argv is None else argv)
    result: int | None = legacy_cli.main(args)
    return result


if __name__ == "__main__":
    sys.exit(main())
