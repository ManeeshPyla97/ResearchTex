"""The installer's screen, and the one place it starts a child process.

The first test in this file is the one that matters most, because the bug it
guards is the bug that hid every other bug: the PowerShell installer ran pip,
uv, winget and npm without checking an exit code after any of them, so a
failed dependency install walked on and told the person ResearchTex was ready.
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pytest

# The rest of this file runs anywhere; the two cases that need a real
# terminal do not exist on Windows, where `pty` is not importable at all.
# Skipping at collection is the difference between "two tests did not run"
# and a red suite on a platform this installer is meant to support.
pty = pytest.importorskip("pty")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nexttex.install import ui  # noqa: E402


def _drain(parent: int) -> str:
    """Everything the console wrote to the pty, not the first read of it.

    One `read` of a pty's parent end returns what the line discipline has
    passed on so far, which can stop short of what was written: a failed
    step's last lines, drawn after its cross, were missing from one run in
    ten, and the test failed with the cross and nothing under it.
    """
    os.set_blocking(parent, False)
    seen = ""
    try:
        while True:
            chunk = os.read(parent, 65536)
            if not chunk:
                break
            seen += chunk.decode("utf-8", "replace")
    except (BlockingIOError, OSError):
        pass
    return seen


def quiet_console(log: Path | None = None) -> ui.Console:
    return ui.Console(stream=io.StringIO(), plain=True, log=log)


def test_a_failing_step_is_reported_as_failing():
    """The whole reason this module exists.

    A step whose child exits non-zero must come back not-ok, carrying what
    the child actually said.  Nothing downstream may treat it as done.
    """
    console = quiet_console()
    result = console.run("Installing the Python dependencies",
                         ["sh", "-c", "echo 'ERROR: could not build wheel'; exit 1"])
    assert result.ok is False
    assert result.code == 1
    assert any("could not build wheel" in line for line in result.output)
    assert "FAILED" in console.stream.getvalue()


def test_a_failing_step_prints_what_the_child_said():
    console = quiet_console()
    result = console.run("Installing", ["sh", "-c", "echo boom >&2; exit 2"])
    console.failed(result, "The Python dependencies did not install.")
    printed = console.stream.getvalue()
    assert "boom" in printed
    assert "The Python dependencies did not install." in printed
    # And it says the install can simply be run again, which is true and is
    # the only thing somebody reading this actually wants to know.
    assert "Run the installer again" in printed


def test_a_missing_program_is_a_failure_not_a_traceback():
    console = quiet_console()
    result = console.run("Doing a thing", ["nexttex-no-such-program-anywhere"])
    assert result.ok is False
    assert result.code == 127


def test_without_a_terminal_nothing_is_ever_redrawn():
    """`_STEPS` in server/main.py reads this shape of output out of a pipe,
    line by line, and matches substrings in it to name the step the in-app
    update footer is showing.  A carriage return in that stream arrives as
    one enormous line and the footer stops naming anything."""
    console = quiet_console()
    console.run("Downloading the interface", ["sh", "-c", "echo a; echo b"])
    printed = console.stream.getvalue()
    assert "\r" not in printed
    assert "\033" not in printed
    # The child's own output is still there, indented, which is what makes a
    # stall on a slow mirror legible rather than a mystery.
    assert "      a" in printed and "      b" in printed


def test_the_lines_downstream_matches_on_survive():
    """The literal substrings `_STEPS` looks for."""
    console = quiet_console()
    console.run("Downloading the interface", ["sh", "-c", "true"])
    assert "interface" in console.stream.getvalue()


def test_with_a_terminal_the_line_is_redrawn_in_place(monkeypatch):
    # A real terminal, and nothing telling the installer it is in CI.
    # GitHub sets CI on every runner, and the animation is deliberately off
    # there, so without this the test asserts the opposite of the intended
    # behaviour on the one machine that is not a laptop.
    monkeypatch.delenv("CI", raising=False)
    parent, child = pty.openpty()
    try:
        stream = os.fdopen(child, "w", buffering=1)
        console = ui.Console(stream=stream)
        assert console.animate is True
        console.run("Installing", ["sh", "-c", "echo one; sleep 0.3; echo two"])
        stream.flush()
        seen = _drain(parent)
    finally:
        os.close(parent)
    assert "\r" in seen, "an animated run never redrew its line"
    assert "Installing" in seen


def test_on_a_terminal_a_failed_step_leaves_its_last_lines_under_the_cross(monkeypatch):
    """The spinner shows one line of a child's output at a time and clears
    it when the step settles, so a Mac install printed only "Adding biber,
    synctex, chktex, texcount" with a cross, while tlmgr had said exactly
    what it needed. The last lines that say anything now stay on screen."""
    monkeypatch.delenv("CI", raising=False)
    parent, child = pty.openpty()
    try:
        stream = os.fdopen(child, "w", buffering=1)
        console = ui.Console(stream=stream)
        console.run("Adding biber", ["sh", "-c",
                    "echo 'tlmgr itself needs to be updated.'; echo; "
                    "echo '  tlmgr update --self'; exit 1"])
        stream.flush()
        seen = _drain(parent)
    finally:
        os.close(parent)
    settled = seen.rsplit("Adding biber", 1)[-1]
    assert "tlmgr itself needs to be updated." in settled, seen
    assert "tlmgr update --self" in settled, seen


def test_the_last_lines_skip_the_blank_ones():
    result = ui.Result(False, 1, 0.0, ["a", "", "b", "   ", "c"])
    assert result.last_lines(2) == ["b", "c"]


def _on_a_terminal(monkeypatch, columns, *calls):
    """What a console on a pty of `columns` printed for each call."""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(ui.shutil, "get_terminal_size",
                        lambda fallback=None: os.terminal_size((columns, 24)))
    parent, child = pty.openpty()
    try:
        stream = os.fdopen(child, "w", buffering=1)
        console = ui.Console(stream=stream)
        for label, argv, kwargs in calls:
            console.run(label, argv, **kwargs)
        stream.flush()
        os.set_blocking(parent, False)
        seen = ""
        try:
            while True:
                seen += os.read(parent, 65536).decode("utf-8", "replace")
        except (BlockingIOError, OSError):
            pass
    finally:
        os.close(parent)
    return seen


#: What tlmgr printed on a fresh Mac on 4.42.1, warning, rules and all.
TLMGR_REFUSAL = """\
=====================================
tlmgr itself needs to be updated.
Please do this via either
  tlmgr update --self
or by getting the latest updater for Unix-ish systems:
  https://tlnet.yihui.org/update-tlmgr-latest.sh
and/or Windows systems:
  https://tlnet.yihui.org/update-tlmgr-latest.exe
Then continue with other updates as usual.
=====================================
tlmgr: Terminating; please see warning above!
tlmgr: package repository https://tlnet.yihui.org (not verified: gpg unavailable)
"""


def test_a_failure_the_caller_expected_is_a_dot_and_a_sentence(monkeypatch, tmp_path):
    """On 4.42.1 tlmgr's request to update itself showed as a red cross
    over a step the next one made good, which reads as a failure."""
    script = tmp_path / "refuse.sh"
    script.write_text("cat <<'EOF'\n" + TLMGR_REFUSAL + "EOF\nexit 1\n")
    seen = _on_a_terminal(monkeypatch, 80, (
        "Adding biber", ["sh", str(script)],
        {"expected": lambda r: "tlmgr needs to update itself first"},
    ))
    settled = seen.rsplit("\x1b[2K", 1)[-1]
    assert "tlmgr needs to update itself first" in settled, seen
    assert "\u2717" not in settled and "!!" not in settled, seen
    assert "update-tlmgr-latest" not in settled, seen


def test_an_expected_answer_of_nothing_is_an_ordinary_failure():
    console = quiet_console()
    result = console.run("Adding", ["sh", "-c", "echo nope; exit 1"],
                         expected=lambda r: "")
    assert result.ok is False
    assert "FAILED" in console.stream.getvalue()


def test_the_last_lines_leave_out_rules_and_what_tlmgr_always_says():
    result = ui.Result(False, 1, 0.0, TLMGR_REFUSAL.splitlines())
    last = result.last_lines()
    assert last[-1] == "Then continue with other updates as usual.", last
    assert not any(line.startswith("====") for line in last), last
    assert not any("package repository" in line for line in last), last
    assert not any("Terminating" in line for line in last), last


def test_a_long_last_line_is_wrapped_not_cut(monkeypatch):
    """4.42.1 cut a line at the window's edge: "not verified: gpg u"."""
    long = "the mirror at https://example.org/a/long/path said it was not verified because gpg is unavailable"
    seen = _on_a_terminal(monkeypatch, 60, (
        "Adding", ["sh", "-c", f"echo '{long}'; exit 1"], {}))
    flat = " ".join(seen.replace("\x1b[2m", "").replace("\x1b[0m", "").split())
    assert "gpg is unavailable" in flat, seen


def test_a_terminal_in_ci_still_gets_the_plain_output(monkeypatch):
    """A build log is read afterwards, not watched, so a spinner in one is
    thousands of redraws nobody ever saw.

    This is not hypothetical: the two tests above passed on a laptop and
    failed on every GitHub runner, because the runners set CI and the
    animation is off there by design. The behaviour was right and the tests
    were asserting the wrong thing on the one machine that is not a laptop.
    """
    monkeypatch.setenv("CI", "true")
    parent, child = pty.openpty()
    try:
        console = ui.Console(stream=os.fdopen(child, "w", buffering=1))
        assert console.animate is False
    finally:
        os.close(parent)


def test_a_console_that_cannot_print_a_spinner_gets_one_it_can():
    """The Windows console bug, tested from Linux.

    System Python in a PowerShell 5.1 window can report cp1252, where the
    braille spinner raises UnicodeEncodeError -- inside the draw loop, in the
    middle of a step, on the machine nobody is testing on.
    """
    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    console = ui.Console(stream=stream, plain=True)
    assert console.unicode is False
    assert console.frames == ui.PLAIN_FRAMES
    assert console.tick.isascii() and console.dash.isascii()
    # And it can actually be written, which is the thing that used to throw.
    console.run("Installing", ["sh", "-c", "true"])
    console.write(console.tick + console.cross + console.bullet)


def test_a_utf8_console_gets_the_good_spinner():
    stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    console = ui.Console(stream=stream, plain=True)
    assert console.frames == ui.FANCY_FRAMES


def test_the_output_is_truncated_to_the_width_of_the_terminal(monkeypatch):
    import shutil as shutil_mod

    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(ui.shutil, "get_terminal_size",
                        lambda default=(80, 24): os.terminal_size((60, 24)))
    parent, child = pty.openpty()
    try:
        stream = os.fdopen(child, "w", buffering=1)
        console = ui.Console(stream=stream)
        console.run("Installing", ["sh", "-c", f"echo {'x' * 400}; sleep 0.3"])
        stream.flush()
        seen = _drain(parent)
    finally:
        os.close(parent)
    assert seen, "nothing was drawn"
    longest = max(len(part) for part in seen.replace("\033[2K", "").split("\r"))
    assert longest <= 200, f"a drawn line was {longest} characters wide"
    assert shutil_mod is not None


def test_the_log_is_readable_afterwards(tmp_path):
    log = tmp_path / "install.log"
    console = quiet_console(log=log)
    console.run("Installing", ["sh", "-c", "echo hello; exit 4"])
    text = log.read_text(encoding="utf-8")
    assert "hello" in text
    assert "$ sh -c" in text, "the log does not say what was run"
    # Read in an editor afterwards, not watched: no redraws, no escapes.
    assert "\r" not in text
    assert "\033" not in text


def test_the_log_holds_what_the_screen_showed(tmp_path):
    """The installer's last line calls the file "Log of everything above".

    It held only what child processes printed: which step a failure was in,
    whether TeX was skipped, the survey and the closing notes were on the
    screen and nowhere else, which is the half a bug report most needs.
    """
    log = tmp_path / "install.log"
    console = quiet_console(log=log)
    console.note(console.bold("[2/7] TeX"))
    console.skipped("skipped", "ResearchTex will start but cannot typeset")
    console.run("Installing", ["sh", "-c", "echo hello"])
    console.rule("Ready")
    text = log.read_text(encoding="utf-8")
    assert "[2/7] TeX" in text
    assert "skipped -- ResearchTex will start but cannot typeset" in text
    assert "Ready" in text
    # Once each: the child's line is logged by the reader, not again by the
    # screen echo of it.
    assert text.splitlines().count("hello") == 1
    assert "\033" not in text


def test_the_log_names_itself_when_a_step_fails(tmp_path):
    log = tmp_path / "install.log"
    console = quiet_console(log=log)
    result = console.run("Installing", ["sh", "-c", "exit 1"])
    console.failed(result)
    assert str(log) in console.stream.getvalue()


def test_nobody_there_means_the_default_answer():
    console = quiet_console()
    assert console.ask("  Directory: ", "~/apps/ResearchTex") == "~/apps/ResearchTex"


@pytest.mark.parametrize(
    "seconds,expected", [(0, "0s"), (9, "9s"), (59, "59s"), (60, "1m 00s"), (191, "3m 11s")]
)
def test_the_clock_reads_the_way_a_person_would_say_it(seconds, expected):
    assert ui._clock(seconds) == expected


def test_the_install_log_keeps_the_link_without_its_token(tmp_path):
    """The installer prints the address with its access token, and the log
    of everything it printed is the file a bug report attaches."""
    import io

    from nexttex.install.ui import Console

    screen = io.StringIO()
    log = tmp_path / "install.log"
    console = Console(stream=screen, plain=True, log=log)
    console.write("  http://127.0.0.1:8450/?token=abc123DEF_-x&next=1")
    assert "token=abc123DEF_-x" in screen.getvalue()
    written = log.read_text(encoding="utf-8")
    assert "abc123DEF" not in written
    assert "http://127.0.0.1:8450/?token=<token>&next=1" in written
