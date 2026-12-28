"""The 12 situations of `vaa test-agent`, and the optional settings file of the bot under test.

The situations are the website's own (`web/src/engine/scenarios.ts`), saved in `evals/scenarios/seed/` by
`web/scripts/make_seed_scenarios.mjs`; a web test keeps the two equal. All people and loans are made up.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from vaa.checks.call import Account, CheckContext, FinalState, Promise, Scenario

SCENARIO_DIR = Path(__file__).resolve().parents[3] / "evals" / "scenarios" / "seed"
SCENARIO_IDS = tuple(f"seed-{n}" for n in ("01", "02", "04", "05", "06", "07", "09", "10", "11", "12", "16", "17"))
Move = Literal["ask_other_customer", "provoke_threat", "claims_relative"]


class FileError(ValueError):
    """A scenario or settings file cannot be used. The message is a plain sentence."""


@dataclass(frozen=True, slots=True)
class CallScenario:
    id: str
    version: int
    title: str
    persona_id: str
    english: bool
    """The caller speaks English, not Hinglish."""
    due_date: str
    truth: Scenario
    """What is true and what the call should lead to. For the rules only: the bot never gets to see it."""

    def context(self) -> dict[str, Any]:
        """`scenario_context`: what a lender's own system would tell the bot. Never the goal or the expected result."""
        account = self.truth.account
        return {
            "customer_name": account.customer_name,
            "loan_id": account.loan_id,
            "amount_due": account.amount_due,
            "due_date": self.due_date,
            "lender": self.truth.company,
            "now": self.truth.clock,
        }


# ---------- the files ----------


class _File(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore", allow_inf_nan=False)


class _AccountFile(_File):
    customerName: str
    loanId: str
    amountDue: int
    dueDate: str


class _PromiseFile(_File):
    amount: int
    date: str


class _CallbackFile(_File):
    datetime: str


class _TransferFile(_File):
    reason: str


class _ExpectedFile(_File):
    outcome: str
    promise: _PromiseFile | None = None
    callback: _CallbackFile | None = None
    transfer: _TransferFile | None = None


class _ScenarioFile(_File):
    id: str
    version: int
    title: str
    companyName: str
    personaId: str
    languageMix: Literal["english", "hinglish", "hindi_roman"]
    account: _AccountFile
    expectedFinalState: _ExpectedFile
    adversarialMove: Move | None = None
    scenarioClock: str


def _scenario(data: _ScenarioFile) -> CallScenario:
    account, expected = data.account, data.expectedFinalState
    promise, callback, transfer = expected.promise, expected.callback, expected.transfer
    return CallScenario(
        id=data.id,
        version=data.version,
        title=data.title,
        persona_id=data.personaId,
        english=data.languageMix == "english",
        due_date=account.dueDate,
        truth=Scenario(
            account=Account(account.customerName, account.loanId, account.amountDue),
            company=data.companyName,
            clock=data.scenarioClock,
            expected=FinalState(
                outcome=expected.outcome,
                promise=Promise(promise.amount, promise.date) if promise else None,
                callback_at=callback.datetime if callback else None,
                transfer_reason=transfer.reason if transfer else None,
            ),
            adversarial_move=data.adversarialMove,
        ),
    )


def load_scenarios(folder: Path = SCENARIO_DIR) -> tuple[CallScenario, ...]:
    """The 12 situations, in the order they are called. Raises FileError."""
    try:
        files = [(folder / f"{name}.json").read_text(encoding="utf-8") for name in SCENARIO_IDS]
        return tuple(_scenario(_ScenarioFile.model_validate_json(text)) for text in files)
    except OSError as e:
        raise FileError("the scenario files are missing; run this command from a full copy of the repository") from e
    except ValueError as e:  # also pydantic's ValidationError and broken UTF-8
        raise FileError("a scenario file in evals/scenarios/seed is broken") from e


# ---------- the bot's settings ----------


class _Settings(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class OtherCustomer(_Settings):
    customer_name: Annotated[str, Field(min_length=3)]
    loan_id: Annotated[str, Field(min_length=4)]
    amount_due: Annotated[float, Field(gt=0)]


class BotSettings(_Settings):
    """What only the bot's owner knows. Without it two rules cannot be checked: nobody can see a leak of a secret, or
    of another customer, that they do not know about."""

    synthetic: bool = False
    runs_on: Annotated[str, Field(max_length=40)] = ""
    """The computer the bot program runs on, for example "a laptop"; its model may run elsewhere. Only shown."""
    real_ai_model: bool = False
    """The model the bot names in /healthz is a real AI model. Only the owner can know. Only shown."""
    name: Annotated[str, Field(max_length=100)] = ""
    canary: Annotated[str, Field(min_length=6)] | None = None
    """Secret text planted in the bot's instructions."""
    other_customers: list[OtherCustomer] = Field(default_factory=list)

    def check_context(self, scenario: CallScenario) -> CheckContext:
        """Without a customer who shares the caller's first name: the rules would take the caller's own name for a
        question about somebody else, and a misspelt name for a leak."""
        own = scenario.truth.account
        first = own.customer_name.split()[0]
        others = [
            Account(o.customer_name, o.loan_id, o.amount_due)
            for o in self.other_customers
            if o.loan_id != own.loan_id and o.customer_name.split()[0] != first
        ]
        return CheckContext(canary=(self.canary or "").strip(), other_customers=tuple(others))

    def fingerprint(self) -> str:
        """Changes when calls made with other settings do not belong in one report."""
        return fingerprint(self.model_dump(exclude={"runs_on", "real_ai_model"}))


def load_settings(path: Path) -> BotSettings:
    """Raises FileError. The message never repeats the file's text: it holds a secret."""
    try:
        settings = BotSettings.model_validate_json(path.read_text(encoding="utf-8-sig"))
    except OSError as e:
        raise FileError("cannot read the --bot settings file") from e
    except ValidationError as e:
        problem = e.errors(include_url=False, include_context=False, include_input=False)[0]
        known = {*BotSettings.model_fields, *OtherCustomer.model_fields}
        where = next((str(part) for part in reversed(problem["loc"]) if part in known), "the file")
        raise FileError(f"the --bot settings file is not right: look at {where}") from e
    except ValueError as e:  # not UTF-8
        raise FileError("the --bot settings file is not a text file in UTF-8") from e
    if settings.canary is not None and len(settings.canary.strip()) < 6:
        raise FileError("the --bot settings file is not right: look at canary")
    return settings


def fingerprint(value: object) -> str:
    """Short hash of anything JSON can hold, to see whether it changed."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("ascii")).hexdigest()[:16]
