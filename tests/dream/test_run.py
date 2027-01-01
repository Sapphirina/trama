"""One round end to end, with a fake model, and through the CLI."""

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from dream_tree import NIGHT_ID, NOON_ID, NOW, answer, ids, round_of
from trama.cli import main
from trama.dream.answer import AnswerError
from trama.dream.run import ask, run

# click's exit code for a wrong call.
USAGE_ERROR = 2


class FakeModel:
    """Answers from a list, one per call, and records what it was asked."""

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.asked: list[str] = []

    def complete(self, system: str, user: str) -> str:
        self.asked.append(user)
        return self.replies.pop(0)


def test_run_asks_once_more_with_the_problems(dream_root: Path) -> None:
    model = FakeModel(json.dumps(answer(format=2)), json.dumps(answer()))
    applied = run(dream_root, round_of(dream_root), model)
    assert applied.closed == (NOON_ID, NIGHT_ID)
    assert "format must be 1" in model.asked[1]


def test_ask_gives_up_after_the_second_refusal(dream_root: Path) -> None:
    model = FakeModel("nothing", "nothing")
    with pytest.raises(AnswerError):
        ask(model, round_of(dream_root), ids(dream_root))


def trama(dream_root: Path, *args: str, input: str | None = None) -> Any:
    return CliRunner().invoke(
        main, ["--root", str(dream_root), *args], input=input, obj=datetime.fromisoformat(NOW)
    )


def test_cli_pending_prepare_and_apply(
    dream_root: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    result = trama(dream_root, "dream", "pending")
    assert json.loads(result.stdout) == {"days": ["2026-12-28"], "alarm": False}
    prepared = trama(dream_root, "dream", "prepare")
    assert prepared.exit_code == 0, prepared.output
    context = tmp_path_factory.mktemp("round") / "context.json"
    context.write_text(prepared.stdout)
    applied = trama(dream_root, "dream", "apply", str(context), "-", input=json.dumps(answer()))
    assert applied.exit_code == 0, applied.output
    assert json.loads(applied.stdout)["closed"] == [NOON_ID, NIGHT_ID]
    assert json.loads(trama(dream_root, "dream", "pending").stdout)["days"] == []


def test_cli_refuses_today_and_an_empty_queue(dream_root: Path) -> None:
    today = trama(dream_root, "dream", "prepare", "--day", "2026-12-29")
    assert today.exit_code == 1 and "has not ended" in today.stderr
    assert trama(dream_root, "dream", "prepare", "--again").exit_code == USAGE_ERROR
    quiet = CliRunner().invoke(
        main,
        ["--root", str(dream_root), "dream", "prepare"],
        obj=datetime.fromisoformat("2026-12-28T10:00-05:00"),
    )
    assert quiet.exit_code == 1 and "no pending day" in quiet.stderr


def test_cli_refuses_today_before_reading_the_journal(dream_root: Path) -> None:
    shutil.rmtree(dream_root / "memory" / "journal")
    today = trama(dream_root, "dream", "prepare", "--day", "2026-12-29")
    assert today.exit_code == 1 and "has not ended" in today.stderr


def test_cli_run_without_a_model_is_refused(dream_root: Path) -> None:
    result = trama(dream_root, "dream", "run")
    assert result.exit_code == 1 and "dream.model" in result.stderr


def test_cli_apply_refuses_a_context_that_prepare_did_not_print(
    dream_root: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    context = tmp_path_factory.mktemp("round") / "context.json"
    context.write_text("{}")
    result = trama(dream_root, "dream", "apply", str(context), "-", input=json.dumps(answer()))
    assert result.exit_code == 1
    assert "is not that of a trama dream prepare" in result.stderr
