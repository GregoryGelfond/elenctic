"""Python scripts in a program: refused unless allowed, and each grounding's run apart."""

import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from elenctic import check, evidenced, session, solve
from elenctic.cli import main
from elenctic.determination import AnswerSets, Consistent
from elenctic.explanation import Explanation
from elenctic.inquiry import AskExit, ask, why
from elenctic.literals import Literal
from elenctic.program import Fault, Locus, Program
from elenctic.query import Answer, Answered
from elenctic.report import Exit
from elenctic.scripts import ALLOW_PYTHON
from elenctic.spans import Position, Severity
from elenctic.theory import Clingcon
from elenctic.verdicts import Report, Verdict

PLUS = (
    "#script (python)\nfrom clingo import Number\ndef plus(x):\n    return Number(x.number + 1)\n"
    "#end.\n"
)
COUNTER = (
    "#script (python)\nfrom clingo import Number\nn = 0\ndef next():\n    global n\n"
    "    n += 1\n    return Number(n)\n#end.\na(@next()).\n"
)


def write(directory: Path, name: str, text: str) -> Path:
    path = directory / name
    path.write_text(text)
    return path


def run(*argv: object) -> int:
    return main([str(each) for each in argv])


def atoms(found: object) -> list[set[str]]:
    assert isinstance(found, Consistent)
    evidence: object = found.evidence
    assert isinstance(evidence, AnswerSets)
    return [{str(atom) for atom in each.atoms} for each in evidence.all]


def _refused(found: object) -> None:
    assert isinstance(found, Fault)
    assert found.locus is Locus.PROGRAM
    (diagnostic,) = found.diagnostics
    assert diagnostic.message == "a Python script is not allowed"
    assert diagnostic.span is not None
    assert diagnostic.span.start == Position(1, 1)
    assert [c.message for c in diagnostic.children if c.severity is Severity.HELP] == [ALLOW_PYTHON]


SCRIPTED = Program(PLUS + "a(@plus(1)).\n% @expect sat\n% @cautious { a(2) }\n", "s.lp")


@pytest.mark.parametrize(
    "ask_of",
    [
        lambda **allowed: solve(SCRIPTED, **allowed),
        lambda **allowed: check(SCRIPTED, **allowed),
        lambda **allowed: session(SCRIPTED, **allowed),
        lambda **allowed: why(SCRIPTED, Literal.parse("a(2)"), index=1, **allowed),
        lambda **allowed: ask(SCRIPTED, Literal.parse("a(2)"), **allowed),
    ],
    ids=["solve", "check", "session", "why", "ask"],
)
def test_a_python_script_is_refused_unless_allowed_and_runs_when_it_is(
    ask_of: Callable[..., object],
) -> None:
    _refused(ask_of())
    assert not isinstance(ask_of(allow_python=True), Fault)


def test_allowing_python_for_one_call_leaves_the_next_refusing_it() -> None:
    assert atoms(solve(SCRIPTED, allow_python=True)) == [{"a(2)"}]
    _refused(solve(SCRIPTED))


ENABLED = """
import __main__
import clingo.script
from elenctic import Program, solve

clingo.script.enable_python()
text = "#script (python)\\ndef seen_by_main():\\n    return 1\\n#end.\\n"
refused = solve(Program(text, "s.lp"))
allowed = solve(Program(text, "s.lp"), allow_python=True)
print(type(refused).__name__, type(allowed).__name__, hasattr(__main__, "seen_by_main"))
"""


def test_clingo_s_own_handler_enabled_runs_no_script_elenctic_is_given() -> None:
    ran = subprocess.run(  # noqa: S603
        [sys.executable, "-c", ENABLED], capture_output=True, text=True, check=True
    )
    assert ran.stdout.split() == ["Fault", "Consistent", "False"]


def test_a_refused_script_is_never_run(tmp_path: Path) -> None:
    ran = tmp_path / "ran"
    text = f"#script (python)\nopen({str(ran)!r}, 'w').close()\n#end.\n"
    _refused(solve(Program(text, "s.lp")))
    assert not ran.exists()
    assert not isinstance(solve(Program(text, "s.lp"), allow_python=True), Fault)
    assert ran.exists()


def test_an_allowed_script_runs_under_const_show_weights_and_contracts() -> None:
    text = (
        PLUS + "#const k = 4.\nv(@plus(k)).\n{ b }.\n:~ b. [@plus(0)@0]\n#show v/1.\n#show b/0.\n"
        "% @expect sat\n% @cautious { v(5) }\n% @answer-set optimal { v(5) }\n% @cost { 0 }\n"
    )
    report = check(Program(text, "s.lp"), allow_python=True)
    assert isinstance(report, Report)
    assert [f.verdict for f in report.findings] == [Verdict.PASS] * 4


def test_an_allowed_script_runs_in_an_included_file(tmp_path: Path) -> None:
    write(tmp_path, "lib.lp", PLUS)
    case = write(
        tmp_path,
        "case.lp",
        '#include "lib.lp".\na(@plus(1)).\n% @expect sat\n% @cautious { a(2) }\n',
    )
    assert run("test", "--allow-python", case) == Exit.CLAIMS_HOLD
    assert run("test", case) == Exit.FAULT


def test_an_allowed_script_runs_in_a_library(tmp_path: Path) -> None:
    library = write(tmp_path, "lib.lp", PLUS)
    case = write(tmp_path, "case.lp", "a(@plus(1)).\n% @expect sat\n% @cautious { a(2) }\n")
    assert run("test", "--allow-python", "--with", library, case) == Exit.CLAIMS_HOLD


@pytest.mark.skipif(Clingcon.load() is None, reason="clingcon is not installed")
def test_an_allowed_script_runs_under_clingcon() -> None:
    text = (
        PLUS + "v(@plus(1)).\n&dom { 0..3 } = x.\n&sum { x } = 3 :- v(2).\n"
        "% @elenctic solver clingcon\n% @expect sat\n% @assign { x=3 }\n"
    )
    report = check(Program(text, "s.lp"), allow_python=True)
    assert isinstance(report, Report)
    assert [f.verdict for f in report.findings] == [Verdict.PASS, Verdict.PASS]


def test_a_file_does_not_see_the_functions_another_file_s_script_defines(tmp_path: Path) -> None:
    defines = (
        "#script (python)\nfrom clingo import Number\ndef val():\n    return Number(1)\n#end.\n"
    )
    write(tmp_path, "a.lp", defines + "v(@val()).\n% @expect sat\n% @cautious { v(1) }\n")
    write(tmp_path, "b.lp", "v(@val()).\nw :- not v(1).\n% @expect sat\n% @cautious { w }\n")
    assert run("test", "--allow-python", tmp_path) == Exit.CLAIMS_HOLD


def test_threads_grounding_scripts_that_define_one_name_apart_see_their_own() -> None:
    def program(value: int) -> Program:
        text = (
            "#script (python)\nfrom clingo import Number\ndef val():\n"
            f"    return Number({value})\n#end.\nv(@val()).\n"
        )
        return Program(text, f"{value}.lp")

    found: dict[int, list[list[set[str]]]] = {1: [], 2: []}

    def ground(value: int) -> None:
        for _ in range(25):
            found[value].append(atoms(solve(program(value), allow_python=True)))

    threads = [threading.Thread(target=ground, args=(value,)) for value in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert found == {1: [[{"v(1)"}]] * 25, 2: [[{"v(2)"}]] * 25}


def test_a_stateful_script_starts_afresh_in_each_grounding_so_explain_agrees_with_test() -> None:
    program = Program(COUNTER + "% @expect sat\n% @cautious { a(2) }\n", "c.lp")
    report = check(program, allow_python=True)
    assert isinstance(report, Report)
    assert [f.verdict for f in report.findings] == [Verdict.PASS, Verdict.FAIL]
    explained = evidenced(report, program, allow_python=True)
    assert isinstance(explained, Report)
    evidence = explained.findings[1].evidence
    assert isinstance(evidence, Explanation)
    shown = evidence.counterexample.answer_set.atoms
    assert Literal.parse("a(1)") in shown
    assert Literal.parse("a(2)") not in shown


def test_a_stateful_script_is_explained_and_answered_as_test_finds_it() -> None:
    program = Program(COUNTER, "c.lp")
    explained = why(program, Literal.parse("a(1)"), index=1, allow_python=True)
    assert isinstance(explained, Explanation)
    assert Literal.parse("a(1)") in explained.counterexample.answer_set.atoms
    answered = ask(program, Literal.parse("a(1)"), allow_python=True)
    assert isinstance(answered, Answered)
    assert answered.answer is Answer.YES
    assert AskExit.of(answered) is AskExit.ANSWERED


def test_a_script_that_defines_main_is_refused() -> None:
    text = "#script (python)\ndef main(ctl):\n    ctl.ground()\n#end.\na.\n"
    refused = solve(Program(text, "m.lp"), allow_python=True)
    assert isinstance(refused, Fault)
    (diagnostic,) = refused.diagnostics
    assert diagnostic.message == "a script's `main` is not run"
    assert diagnostic.span is not None
    assert (diagnostic.span.source, diagnostic.span.start.line) == ("m.lp", 1)


@pytest.mark.parametrize(
    ("code", "message", "line"),
    [
        ("x = 1\nraise ValueError('no')\n", "the script failed: ValueError: no", 3),
        ("def (:\n", "the script failed: SyntaxError: invalid syntax", 2),
    ],
)
def test_a_script_that_fails_is_placed_at_the_line_it_failed_on(
    code: str, message: str, line: int
) -> None:
    refused = solve(Program(f"#script (python)\n{code}#end.\n", "f.lp"), allow_python=True)
    assert isinstance(refused, Fault)
    (diagnostic,) = refused.diagnostics
    assert diagnostic.message == message
    assert diagnostic.span is not None
    assert (diagnostic.span.source, diagnostic.span.start.line) == ("f.lp", line)
    assert "Traceback" not in str(diagnostic)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("    raise ValueError('bad')\n", "`@f` failed: ValueError: bad"),
        ("    return None\n", "`@f` failed: TypeError: returned NoneType, not a symbol or symbols"),
    ],
)
def test_a_function_that_fails_is_placed_at_its_call(body: str, message: str) -> None:
    text = f"#script (python)\ndef f():\n{body}#end.\na(@f()).\n"
    refused = solve(Program(text, "f.lp"), allow_python=True)
    assert isinstance(refused, Fault)
    (diagnostic,) = refused.diagnostics
    assert diagnostic.message == message
    assert diagnostic.span is not None
    assert (diagnostic.span.start.line, diagnostic.span.start.column) == (5, 3)


@pytest.mark.parametrize(
    "command",
    [
        ("test",),
        ("explain",),
        ("why", "a(2)", "--answer-set", "1", "--format", "text"),
        ("ask", "a(2)", "--format", "text"),
    ],
    ids=["test", "explain", "why", "ask"],
)
def test_each_command_refuses_a_script_unless_given_allow_python(
    command: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(tmp_path, "s.lp", SCRIPTED.text)
    name, *rest = command
    assert run(name, path, *rest, "--color", "never") == 2
    err = capsys.readouterr().err
    assert "error: a Python script is not allowed" in err
    assert "--allow-python" in err
    assert run(name, path, *rest, "--allow-python") == 0


def test_a_function_may_return_several_symbols() -> None:
    text = (
        "#script (python)\nfrom clingo import Number\ndef f():\n"
        "    return (Number(1), Number(2))\n#end.\na(@f()).\n"
    )
    assert atoms(solve(Program(text, "p.lp"), allow_python=True)) == [{"a(1)", "a(2)"}]


def test_a_function_returning_a_list_with_a_value_that_is_no_symbol_is_refused() -> None:
    text = (
        "#script (python)\nfrom clingo import Number\ndef f():\n"
        "    return [Number(1), 2]\n#end.\na(@f()).\n"
    )
    refused = solve(Program(text, "p.lp"), allow_python=True)
    assert isinstance(refused, Fault)
    (diagnostic,) = refused.diagnostics
    assert diagnostic.message == "`@f` failed: TypeError: returned list, not a symbol or symbols"


def test_a_script_failing_in_a_nested_call_is_placed_at_the_innermost_line() -> None:
    raised = "    raise ValueError('x')"
    text = "#script (python)\ndef g():\n" + raised + "\ndef f():\n    g()\nf()\n#end.\n"
    refused = solve(Program(text, "p.lp"), allow_python=True)
    assert isinstance(refused, Fault)
    (diagnostic,) = refused.diagnostics
    assert diagnostic.message == "the script failed: ValueError: x"
    assert diagnostic.span is not None
    assert (diagnostic.span.start, diagnostic.span.end) == (
        Position(3, 1),
        Position(3, len(raised) + 1),
    )
