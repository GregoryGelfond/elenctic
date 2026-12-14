import pytest
from capture_examples import EXAMPLES, ROOT, TARGET, asked, capture, command, narrowed, render

NEEDS_CLINGCON = {"clingcon.lp", "late.lp"}
EXIT_CODES = {
    "absent.lp": 1,
    "blame.lp": 1,
    "chain.lp": 1,
    "clingcon.lp": 0,
    "consequences.lp": 1,
    "hidden-contrary.lp": 0,
    "laptop.lp": 1,
    "late.lp": 1,
    "no-objective.lp": 2,
    "optimum-wrong.lp": 1,
    "optimum.lp": 0,
    "orders.lp": 1,
    "ruled-out.lp": 1,
    "team.lp": 1,
    "theory-atoms.lp": 2,
    "why-not.lp": 1,
}


@pytest.mark.parametrize("name", sorted(EXIT_CODES))
def test_an_example_exits_as_the_documentation_says(name: str) -> None:
    if name in NEEDS_CLINGCON:
        pytest.importorskip("clingcon")
    code, _ = capture(command(EXAMPLES / name))
    assert code == EXIT_CODES[name]


def test_an_example_asked_answers_with_exit_zero() -> None:
    assert [capture(words)[0] for words in asked(EXAMPLES / "absent.lp")] == [0, 0]


def test_an_example_narrowed_to_the_shown_atoms_exits_as_the_example_does() -> None:
    assert [capture(words)[0] for words in narrowed(EXAMPLES / "orders.lp")] == [1]


def test_the_tutorial_explains_the_orders_example() -> None:
    tutorial = (ROOT / "docs" / "tutorial" / "first-explanation.md").read_text()
    assert (EXAMPLES / "orders.lp").read_text() in tutorial


def test_the_readme_image_is_the_snapshot_of_the_chain_layout() -> None:
    image = (ROOT / "docs" / "images" / "explain-chain.svg").read_bytes()
    snapshots = ROOT / "tests" / "__snapshots__" / "test_tui"
    snapshot = snapshots / "test_the_layout_is_unchanged[always-explain-docs_examples_chain.lp].svg"
    refresh = f"copy {snapshot.relative_to(ROOT)} to docs/images/explain-chain.svg"
    assert image == snapshot.read_bytes(), f"the README's image is stale; {refresh}"


def test_every_example_is_listed() -> None:
    assert {path.name for path in EXAMPLES.glob("*.lp")} == set(EXIT_CODES)


def test_the_examples_page_is_what_the_examples_print() -> None:
    pytest.importorskip("clingcon")
    assert TARGET.read_text() == render()
