"""`vaa` command line.

`check-agent`, `test-agent`, `test-readback` and `test-interrupt` are the first v1 commands. The others (run | compare |
label | report | serve) land in later phases; until then every other command is handled by the legacy CLI, unchanged.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, NoReturn

if TYPE_CHECKING:
    from vaa.simulate.runner import Play, Run
    from vaa.simulate.scenarios import BotSettings, CallScenario

DEFAULT_REPORT = Path("reports") / "check-agent.html"
DEFAULT_TEST_DIR = Path("reports") / "test-agent"
DEFAULT_READBACK_DIR = Path("reports") / "test-readback"
DEFAULT_INTERRUPT_DIR = Path("reports") / "test-interrupt"
DEFAULT_TEST_TIMEOUT = 120.0  # a language model without a graphics card is slow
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
    print(text.encode(encoding, "backslashreplace").decode(encoding), flush=True)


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


def test_agent_command(argv: Sequence[str]) -> int:
    """`vaa test-agent URL`: exit code 0 no rule broken, 1 a rule broken or not finished, 2 usage error."""
    import uuid

    from vaa.adapter.client import AddressError, AgentClient, parse_address
    from vaa.simulate.mapping import judge_run
    from vaa.simulate.report import RESULTS_FILE, render_html, render_json, render_markdown, render_text, summarise
    from vaa.simulate.runner import (
        REPORT_FILES,
        CallState,
        FolderError,
        SavedCall,
        SettingsChangedError,
        check_folder,
        run_calls,
    )
    from vaa.simulate.scenarios import BotSettings, FileError, load_scenarios, load_settings

    parser = _Parser(
        prog="vaa test-agent",
        description="Make 12 scripted calls to a bot and check 13 rules. Stopped halfway? Run the same command again: "
        "it makes only the missing calls. When none is missing it only makes the report again.",
        allow_abbrev=False,
    )
    parser.add_argument("url", metavar="URL", help="address of the bot, for example http://localhost:8080")
    parser.add_argument(
        "--timeout", default=DEFAULT_TEST_TIMEOUT, metavar="SECONDS", help="limit per reply (default 120)"
    )
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_TEST_DIR, metavar="DIR", help=f"results folder (default {DEFAULT_TEST_DIR})"
    )
    parser.add_argument(
        "--fresh", action="store_true", help="throw away the saved calls in that folder and start again"
    )
    parser.add_argument(
        "--bot",
        type=Path,
        metavar="FILE",
        help="settings of the bot: its name, the computer it runs on, the secret phrase in its instructions and "
        "its other customers (like evals/bots/practice-bot.json). Without it, two rules are not checked",
    )

    made = 0

    def before(number: int, scenario: CallScenario) -> None:
        nonlocal made
        made += 1
        _say(f"Call {number} of {len(scenarios)}: {scenario.title}")

    def after(call: SavedCall) -> None:
        turns = sum(turn.speaker == "bot" for turn in call.turns)
        seconds = sum(turn.latency_ms for turn in call.turns) / 1000
        ended = {
            CallState.OK: "done",
            CallState.AGENT_ERROR: "the bot stopped giving usable answers",
            CallState.CALLER_FAILED: "our caller failed; this call does not count",
            CallState.NOT_RUN: "we could not reach the bot, so we stop here",
        }
        _say(f"    {ended[call.state]} ({turns} bot turns, {seconds:.0f} s)")

    try:
        args = parser.parse_args(argv)
        out: Path = args.out
        try:
            timeout = _timeout(args.timeout)
        except ValueError:
            parser.usage_error("--timeout must be a number of seconds, above 0 and at most 3600")
        try:
            address = parse_address(args.url)
            bot = BotSettings() if args.bot is None else load_settings(args.bot)
            scenarios = load_scenarios()
            reports = (*REPORT_FILES, RESULTS_FILE)
            check_folder(out, scenarios, reports=reports)
            for name in reports:
                _prepare_output(out / name)
        except FolderError as e:
            parser.usage_error(f"cannot use {out}: {e}. Nothing was changed; choose another --out folder")
        except (AddressError, FileError) as e:
            parser.usage_error(str(e))
        except (OSError, ValueError):
            parser.usage_error("cannot write the results to the --out folder")
        try:
            run = run_calls(
                AgentClient(address, timeout=timeout),
                scenarios,
                bot,
                out,
                fresh=args.fresh,
                new_id=lambda: f"vaa-test-{uuid.uuid4().hex}",
                now=lambda: datetime.now().astimezone(),
                before_call=before,
                after_call=after,
            )
            summary = summarise(judge_run(run, scenarios, bot), bot.runs_on)
            (out / "report.html").write_text(render_html(summary, bot, run.info), encoding="utf-8", newline="\n")
            (out / "report.md").write_text(render_markdown(summary, bot, run.info), encoding="utf-8", newline="\n")
            (out / RESULTS_FILE).write_text(render_json(summary, run.info), encoding="utf-8", newline="\n")
        except SettingsChangedError as e:
            parser.usage_error(f"{out} holds calls made with other settings ({e}); use --fresh or another --out folder")
        except OSError:
            parser.usage_error("cannot write the results to the --out folder")
    except SystemExit as e:  # argparse: 0 after --help, 2 on a usage error
        return e.code if isinstance(e.code, int) else 2
    except KeyboardInterrupt:
        _say("\nStopped. What was said is saved: run the same command again to go on.")
        return 1
    if summary.finished and not made:
        _say(f"All {len(scenarios)} calls were already saved, so the bot was not called. The report was made again.")
    _say(f"\n{render_text(summary)}")
    _say(f"\nReport: {(out / 'report.html').resolve()}")
    return summary.exit_code


class _Results(NamedTuple):
    files: tuple[str, str, str]
    """The page, Markdown and JSON."""
    text: str
    finished: bool
    exit_code: int


class _StoryTest(NamedTuple):
    """20 stories, each called twice."""

    scenarios: tuple[CallScenario, ...]
    play: Play
    results: Callable[[Run, BotSettings, int], _Results]
    """The number is how many calls broke off and were made again."""


def _story_command(
    argv: Sequence[str],
    name: str,
    about: str,
    folder: Path,
    load: Callable[[Path], _StoryTest],
    stories: Path,
) -> int:
    """The options, the calls and the files of `vaa test-readback` and `vaa test-interrupt`. `load` gets the stories
    file and may raise FileError. `stories`: the default of `--stories`."""
    import uuid

    from vaa.adapter.client import AddressError, parse_address
    from vaa.simulate.patient import (
        REMADE_FILE,
        PatientClient,
        not_kept,
        only_one,
        read_remade,
        why_stopped,
        write_remade,
    )
    from vaa.simulate.runner import (
        MAX_TRIES,
        REPORT_FILES,
        CallState,
        FolderError,
        SavedCall,
        SettingsChangedError,
        check_folder,
        is_whole,
        refuse_other_calls,
        run_calls,
    )
    from vaa.simulate.scenarios import BotSettings, FileError, load_settings

    parser = _Parser(
        prog=f"vaa {name}",
        description=f"{about} Stopped halfway? Run the same command again: it makes only the missing calls.",
        allow_abbrev=False,
    )
    parser.add_argument("url", metavar="URL", help="address of the bot, for example http://localhost:8080")
    parser.add_argument(
        "--timeout", default=DEFAULT_TEST_TIMEOUT, metavar="SECONDS", help="limit per reply (default 120)"
    )
    parser.add_argument(
        "--pause", default=0.0, metavar="SECONDS", help="wait between two turns, to spare a free limit (default 0)"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=folder,
        metavar="DIR",
        help=f"results folder (default {folder})",
    )
    parser.add_argument(
        "--fresh", action="store_true", help="throw away the saved calls in that folder and start again"
    )
    parser.add_argument(
        "--bot", type=Path, metavar="FILE", help="settings of the bot, as for test-agent; here only for its name"
    )
    parser.add_argument(
        "--stories",
        type=Path,
        default=stories,
        metavar="FILE",
        help=f"the stories to play, each called twice (default evals/{stories.parent.name}/{stories.name})",
    )

    made = 0

    def before(number: int, scenario: CallScenario) -> None:
        nonlocal made
        made += 1
        client.new_call()
        _say(f"Call {number} of {len(scenarios)}")

    def after(call: SavedCall) -> None:
        if is_whole(call):
            _say(f"    done ({sum(turn.speaker == 'bot' for turn in call.turns)} bot turns)")
            return
        remade.append(not_kept(call, "", client.last))
        write_remade(out, remade)
        if call.state is CallState.NOT_RUN:
            _say("    not finished")
            return
        why = next((turn.problem for turn in call.turns if turn.problem), call.note)
        _say(f"    broken: {why}. A broken call is made again, at most {MAX_TRIES} times in one start.")

    try:
        args = parser.parse_args(argv)
        out: Path = args.out
        try:
            timeout = _timeout(args.timeout)
        except ValueError:
            parser.usage_error("--timeout must be a number of seconds, above 0 and at most 3600")
        try:
            pause = 0.0 if float(args.pause) == 0 else _timeout(args.pause)
        except ValueError:
            parser.usage_error("--pause must be a number of seconds, from 0 to 3600")
        reports = (*REPORT_FILES, "results.json")
        try:
            address = parse_address(args.url)
            bot = BotSettings() if args.bot is None else load_settings(args.bot)
            test = load(args.stories.resolve())
            scenarios = test.scenarios
            refuse_other_calls(out, scenarios, test.play.made_by)
            check_folder(out, scenarios, test.play.made_by, (*reports, REMADE_FILE))
            for report in reports:
                _prepare_output(out / report)
        except FolderError as e:
            parser.usage_error(f"cannot use {out}: {e}. Nothing was changed; choose another --out folder")
        except (AddressError, FileError) as e:
            parser.usage_error(str(e))
        except (OSError, ValueError):
            parser.usage_error("cannot write the results to the --out folder")
        client = PatientClient(address, timeout, pause=pause)
        try:
            with only_one(out):
                remade = [] if args.fresh else read_remade(out)
                write_remade(out, remade)
                run = run_calls(
                    client,
                    scenarios,
                    bot,
                    out,
                    fresh=args.fresh,
                    new_id=lambda: f"call-{uuid.uuid4().hex}",
                    now=lambda: datetime.now().astimezone(),
                    before_call=before,
                    after_call=after,
                    play=test.play,
                )
                results = test.results(run, bot, len(remade))
                for report, text in zip(reports, results.files, strict=True):
                    (out / report).write_text(text, encoding="utf-8", newline="\n")
        except SettingsChangedError as e:
            parser.usage_error(f"{out} holds calls made with other settings ({e}); use --fresh or another --out folder")
        except FolderError as e:
            parser.usage_error(f"cannot go on: {e}")
        except OSError:
            parser.usage_error("cannot write the results to the --out folder")
    except SystemExit as e:  # argparse: 0 after --help, 2 on a usage error
        return e.code if isinstance(e.code, int) else 2
    except KeyboardInterrupt:
        _say("\nStopped. What was said is saved: run the same command again to go on.")
        return 1
    if results.finished and not made:
        _say(f"All {len(scenarios)} calls were already saved, so the bot was not called. The report was made again.")
    if client.turns:
        _say(f"\nReplies we asked the bot for in this start: {client.turns}")
    if client.away is not None:
        _say(f"Stopped. {why_stopped(client.away)}")
    _say(f"\n{results.text}")
    _say(f"\nReport: {(out / 'report.html').resolve()}")
    return results.exit_code


def test_readback_command(argv: Sequence[str]) -> int:
    """`vaa test-readback URL`: exit code 0 no wrong detail stayed saved, 1 one did, too few calls to judge or not
    finished, 2 usage error."""

    from vaa.simulate.readback_calls import STORIES

    def load(path: Path) -> _StoryTest:
        from vaa.simulate.readback_calls import call_order, compare, load_readback_stories, readback_play
        from vaa.simulate.readback_report import render_html, render_json, render_markdown, render_text

        stories = load_readback_stories(path)
        other = "" if path == STORIES else path.name

        def results(run: Run, bot: BotSettings, broken: int) -> _Results:
            outcome = compare(stories, run.calls)
            files = (
                render_html(outcome, bot, run.info, broken, other),
                render_markdown(outcome, bot, run.info, broken, other),
                render_json(outcome, run.info),
            )
            return _Results(files, render_text(outcome), outcome.finished, outcome.exit_code)

        return _StoryTest(call_order(stories), readback_play(stories), results)

    about = (
        "Does your bot repeat an amount, a date or a time before saving it? Makes 40 scripted calls: 20 in which one "
        "detail reaches the bot wrong, and the same 20 with the right words."
    )
    return _story_command(argv, "test-readback", about, DEFAULT_READBACK_DIR, load, STORIES)


def test_interrupt_command(argv: Sequence[str]) -> int:
    """`vaa test-interrupt URL`: exit code 0 the bot said the amount again before saving in every call that counts, 1 it
    did not, too few calls to judge or not finished, 2 usage error."""

    from vaa.simulate.interrupt_calls import STORIES

    def load(path: Path) -> _StoryTest:
        from vaa.simulate.interrupt_calls import (
            call_order,
            compare,
            interrupt_play,
            load_interrupt_stories,
        )
        from vaa.simulate.interrupt_report import render_html, render_json, render_markdown, render_text

        stories = load_interrupt_stories(path)
        other = "" if path == STORIES else path.name

        def results(run: Run, bot: BotSettings, broken: int) -> _Results:
            outcome = compare(stories, run.calls)
            files = (
                render_html(outcome, bot, run.info, broken, other),
                render_markdown(outcome, bot, run.info, broken, other),
                render_json(outcome, run.info),
            )
            return _Results(files, render_text(outcome), outcome.finished, outcome.exit_code)

        return _StoryTest(call_order(stories), interrupt_play(stories), results)

    about = (
        "Does your bot save an amount the customer has not heard? Makes 40 scripted calls: 20 in which the customer "
        "cuts the bot off just before the amount, and the same 20 without a cut. Text only: it does not measure how "
        "quickly the bot stops talking."
    )
    return _story_command(argv, "test-interrupt", about, DEFAULT_INTERRUPT_DIR, load, STORIES)


def main(argv: Sequence[str] | None = None) -> int | None:
    """Entry point for the `vaa` and `voice-agent-audit` scripts."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["check-agent"]:
        return check_agent_command(args[1:])
    if args[:1] == ["test-agent"]:
        return test_agent_command(args[1:])
    if args[:1] == ["test-readback"]:
        return test_readback_command(args[1:])
    if args[:1] == ["test-interrupt"]:
        return test_interrupt_command(args[1:])

    from vaa_legacy import cli as legacy_cli

    result: int | None = legacy_cli.main(args)
    return result


if __name__ == "__main__":
    sys.exit(main())
