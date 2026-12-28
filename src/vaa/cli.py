"""`vaa` command line.

`check-agent` is the first v1 command. The others (run | compare | label | report | serve) land in later phases; until
then every other command is handled by the legacy CLI, unchanged.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import NoReturn

DEFAULT_REPORT = Path("reports") / "check-agent.html"
MAX_TIMEOUT = 3600.0


def _timeout(text: str | float) -> float:
    value = float(text)
    if not math.isfinite(value) or not 0 < value <= MAX_TIMEOUT:
        raise ValueError("timeout out of range")
    return value


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        """argparse's own messages repeat what was typed, and that may be an address with a password in it."""
        self.usage_error("expected one URL and only the options shown above")

    def usage_error(self, message: str) -> NoReturn:
        super().error(message)


def _say(text: str) -> None:
    """Print without ever failing on a console that cannot show a character (e.g. Windows cp1252)."""
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "backslashreplace").decode(encoding))


def _prepare_output(path: Path) -> None:
    """Make sure the report can be written before we spend time calling the bot. Leaves an existing file as it is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    existed = path.exists()
    with path.open("ab"):
        pass
    if not existed:
        path.unlink()


def check_agent_command(argv: Sequence[str]) -> int:
    """`vaa check-agent URL`: exit code 0 ready, 1 not ready, 2 usage error."""
    from vaa.adapter.client import DEFAULT_TIMEOUT, AddressError, AgentClient, parse_address
    from vaa.adapter.conformance import check_agent
    from vaa.adapter.report import render_html, render_text

    parser = _Parser(prog="vaa check-agent", description="Check that a bot is ready to be tested.", allow_abbrev=False)
    parser.add_argument("url", metavar="URL", help="address of the bot, for example http://localhost:8080")
    parser.add_argument("--timeout", default=DEFAULT_TIMEOUT, metavar="SECONDS", help="limit per reply (default 30)")
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_REPORT, metavar="PATH", help=f"HTML report (default {DEFAULT_REPORT})"
    )
    try:
        args = parser.parse_args(argv)
        out: Path = args.out
        try:
            timeout = _timeout(args.timeout)
        except ValueError:
            parser.usage_error("--timeout must be a number of seconds, above 0 and at most 3600")
        try:
            address = parse_address(args.url)
            _prepare_output(out)
        except AddressError as e:
            parser.usage_error(str(e))
        except (OSError, ValueError):
            parser.usage_error("cannot write the report to the --out path")
        result = check_agent(AgentClient(address, timeout=timeout))
        try:
            out.write_text(render_html(result, datetime.now().astimezone()), encoding="utf-8", newline="\n")
        except OSError:
            parser.usage_error("cannot write the report to the --out path")
    except SystemExit as e:  # argparse: 0 after --help, 2 on a usage error
        return e.code if isinstance(e.code, int) else 2
    _say(render_text(result))
    _say(f"\nReport: {out.resolve()}")
    return 0 if result.ready else 1


def main(argv: Sequence[str] | None = None) -> int | None:
    """Entry point for the `vaa` and `voice-agent-audit` scripts."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["check-agent"]:
        return check_agent_command(args[1:])

    from vaa_legacy import cli as legacy_cli

    result: int | None = legacy_cli.main(args)
    return result


if __name__ == "__main__":
    sys.exit(main())
