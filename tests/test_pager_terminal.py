"""The pager on a pseudo-terminal, as a person runs elenctic: POSIX only, so apart."""

import fcntl
import os
import select
import signal
import struct
import subprocess
import sys
import termios
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from paging import CHAIN, MISSING, SCRIPT, command


def on_a_terminal(
    argv: list[str],
    environment: dict[str, str],
    *,
    rows: int,
    during: Callable[[subprocess.Popen[bytes]], None] = lambda _process: None,
) -> tuple[int, str]:
    """Run elenctic with stdin, stdout and stderr on one pseudo-terminal: its exit code, output."""
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, 200, 0, 0))
    env = {"PATH": os.environ["PATH"], "TERM": "xterm-256color", "LINES": str(rows)}
    env |= {"COLUMNS": "200", **environment}
    if "PYTHONPATH" in os.environ:
        env["PYTHONPATH"] = os.environ["PYTHONPATH"]
    process = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "elenctic", *argv], stdin=slave, stdout=slave, stderr=slave, env=env
    )
    chunks: list[bytes] = []
    try:
        during(process)
        while True:
            if select.select([master], [], [], 0.1)[0]:
                chunks.append(os.read(master, 65536))
            elif process.poll() is not None:
                break
    finally:
        code = process.wait()
        os.close(slave)
        os.close(master)
    return code, b"".join(chunks).decode().replace("\r\n", "\n")


def test_diagnostics_come_before_the_pager_and_the_note_after_it() -> None:
    echoing = command(
        sys.executable, "-c", "import sys; sys.stdout.write('<pager>\\n' + sys.stdin.read())"
    )
    code, shown = on_a_terminal(["test", MISSING, "--color", "never"], {"PAGER": echoing}, rows=1)
    order = [
        shown.find(each) for each in ("error: cannot read", "<pager>\n0/1 passed", "note: paged")
    ]
    assert (code, order == sorted(order), -1 in order) == (2, True, False)


@pytest.mark.skipif(not hasattr(signal, "SIGPIPE"), reason="SIGPIPE is not on this platform")
def test_quitting_the_pager_early_leaves_the_exit_code_the_run_has(tmp_path: Path) -> None:
    claims = [f"% @query yes {{ p({n}) }}" for n in range(1, 3001)]
    big = tmp_path / "big.lp"
    big.write_text("\n".join(["p(1..3000).", "% @expect sat", *claims, ""]), encoding="utf-8")
    quitting = command(sys.executable, "-c", "pass")
    code, shown = on_a_terminal(
        ["test", "-v", str(big), "--root", str(tmp_path), "--color", "never"],
        {"PAGER": quitting},
        rows=10,
    )
    assert (code, "note: paged long output" in shown) == (0, True)


@pytest.mark.skipif(not hasattr(signal, "SIGPIPE"), reason="SIGINT cannot be sent here")
def test_ctrl_c_however_often_while_the_pager_runs_is_the_pagers_to_take(tmp_path: Path) -> None:
    started, done = tmp_path / "started", tmp_path / "done"
    slow = (
        "import pathlib, sys, time; sys.stdin.read(); "
        f"pathlib.Path({str(started)!r}).touch(); time.sleep(1); "
        f"pathlib.Path({str(done)!r}).touch()"
    )

    def interrupt(process: subprocess.Popen[bytes]) -> None:
        deadline = time.monotonic() + 30
        while not started.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        for _ in range(2):
            process.send_signal(signal.SIGINT)
            time.sleep(0.1)

    code, _ = on_a_terminal(
        ["explain", CHAIN, "--format", "text"],
        {"PAGER": command(sys.executable, "-c", slow)},
        rows=5,
        during=interrupt,
    )
    assert (code, done.exists()) == (1, True)


def test_on_a_terminal_the_pager_is_shown_the_text_and_the_screen_only_the_note(
    tmp_path: Path,
) -> None:
    script = tmp_path / "pager.py"
    script.write_text(SCRIPT, encoding="utf-8")
    out = tmp_path / "shown"
    code, screen = on_a_terminal(
        ["explain", CHAIN, "--format", "text", "--color", "always"],
        {"PAGER": command(sys.executable, script, out)},
        rows=5,
    )
    text = out.read_text(encoding="utf-8")
    assert (code, "\x1b[1m" in text, "reach(c)" in text) == (1, True, True)
    assert ("reach(c)" in screen, "paged long output" in screen) == (False, True)
