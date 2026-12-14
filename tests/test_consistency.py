"""The consistency checks: a row only where two forms coexist."""

from nexttex import consistency
from nexttex.prose import mask


def doc(body: str) -> str:
    return "\\documentclass{article}\n\\begin{document}\n" + body + "\n\\end{document}\n"


def kinds(rows):
    return [(row["kind"], row["line"]) for row in rows]


def test_the_mask_keeps_prose_and_its_lines():
    text = doc("We ran it~\\cite{lee} on $x$ % data set\nand \\emph{data set} \\label{s:a}.")
    masked = mask(text)
    assert len(masked) == len(text) and masked.count("\n") == text.count("\n")
    assert "We ran it" in masked and "data set" in masked.split("\n")[3]
    assert "lee" not in masked and "s:a" not in masked and "x" not in masked.split("\n")[2]
    assert "documentclass" not in masked


def test_a_compound_written_two_ways_is_a_row_on_each_and_names_the_other():
    texts = {"a.tex": doc("The data set is here."), "b.tex": "The dataset is there.\n"}
    here = consistency.check(texts, "a.tex")
    assert kinds(here) == [("compound", 3)]
    assert here[0]["message"] == '"data set" here, "dataset" once elsewhere'
    assert here[0]["other"] == {"file": "b.tex", "line": 1}
    there = consistency.check(texts, "b.tex")
    assert there[0]["other"] == {"file": "a.tex", "line": 3}


def test_one_form_throughout_is_quiet():
    assert consistency.check({"a.tex": doc("The data set. The data set again.")}, "a.tex") == []
    assert consistency.check({"a.tex": doc("The dataset. The dataset again.")}, "a.tex") == []


def test_a_phrase_that_is_also_a_word_is_left_alone():
    # "in to" and "into", "may be" and "maybe": both are right where they are.
    assert consistency.check({"a.tex": doc("Give in to it. Go into it. It may be so; maybe.")}, "a.tex") == []


def test_comments_maths_and_commands_are_not_prose():
    text = doc("The data set. % the dataset\n$\\mathrm{dataset}$ \\label{dataset}")
    assert consistency.check({"a.tex": text}, "a.tex") == []


def test_an_abbreviation_beside_its_full_form_mid_sentence():
    text = doc("As in Fig.~\\ref{a}, it rises; as in Figure~\\ref{b}, it falls.")
    rows = consistency.check({"a.tex": text}, "a.tex")
    assert [row["message"] for row in rows] == [
        '"Fig." here, "Figure" once elsewhere mid-sentence',
        '"Figure" here, "Fig." once elsewhere mid-sentence',
    ]


def test_only_the_less_common_form_is_marked():
    # Three "Eq." and one "Equation": the one is the inconsistency, and the
    # three are the writer's convention.
    text = doc("As in Eq.~1, then Eq.~2; as in Eq.~3, and as in Equation~4, so.")
    rows = consistency.check({"a.tex": text}, "a.tex")
    assert [row["message"] for row in rows] == ['"Equation" here, "Eq." 3 times elsewhere mid-sentence']
    assert rows[0]["other"] == {"file": "a.tex", "line": 3}


def test_the_full_form_at_a_sentence_s_start_is_the_style_and_not_counted():
    text = doc("As in Fig.~\\ref{a}, it rises. Figure~\\ref{b} shows the fall. Eq.~(1) and Eqs.~(2).")
    assert consistency.check({"a.tex": text}, "a.tex") == []


def test_us_and_uk_spelling_of_one_word_but_not_of_two():
    assert kinds(consistency.check({"a.tex": doc("The colour. The color.")}, "a.tex")) == [
        ("spelling-variant", 3), ("spelling-variant", 3),
    ]
    # Oxford spelling: British colour, -ize endings. Each word is its own
    # question, and none of them is mixed.
    assert consistency.check({"a.tex": doc("The colour of the organized behaviour.")}, "a.tex") == []


def test_an_acronym_defined_and_never_used():
    rows = consistency.check({"a.tex": doc("We use surface hopping (SH) here.")}, "a.tex")
    assert [row["message"] for row in rows] == ["SH is defined here and never used again"]
    used = doc("We use surface hopping (SH) here. SH works.")
    assert consistency.check({"a.tex": used}, "a.tex") == []


def test_an_acronym_defined_as_a_plural_is_used_in_the_singular():
    text = doc("Conical intersections (CIs) matter; one CI is enough.")
    assert consistency.check({"a.tex": text}, "a.tex") == []


def test_an_undefined_acronym_only_where_the_document_defines_most_of_its_others():
    defined = doc("Density functional theory (DFT) and DFT again, coupled cluster (CC) and CC, and CASSCF and NMR.")
    rows = consistency.check({"a.tex": defined}, "a.tex")
    assert [row["message"] for row in rows] == ["CASSCF is used here without being defined"]
    # A document that defines none of its acronyms is not asked to, nor
    # one that defines a few and names its methods by acronym throughout.
    assert consistency.check({"a.tex": doc("CASSCF and CASPT2 throughout.")}, "a.tex") == []
    few = doc("Density functional theory (DFT), DFT, CASSCF, CASPT2, NEVPT2, ORCA.")
    assert consistency.check({"a.tex": few}, "a.tex") == []


def test_only_the_file_asked_about_gets_rows():
    texts = {"a.tex": doc("The data set."), "b.tex": "The dataset.\n", "c.tex": "Nothing.\n"}
    assert consistency.check(texts, "c.tex") == []
    assert consistency.check(texts, "notes.md") == []


# The lint read every word's line by counting newlines from the top of its
# file, which made a pass quadratic: 3.4 s a lint on a 1.2 MB paper in
# December 2026. These hold the faster reading to what the slow one said.

def test_a_line_is_counted_from_one_at_either_end_of_a_file():
    from nexttex.prose import line_at, newlines

    text = "first\nsecond\n\nlast"
    lines = newlines(text)
    for offset in range(len(text) + 1):
        assert line_at(lines, offset) == text.count("\n", 0, offset) + 1
    assert line_at(newlines(""), 0) == 1
    assert line_at(newlines("no newline"), 9) == 1


def test_rows_far_down_a_long_file_name_their_own_line():
    filler = "Plain words in a sentence.\n" * 3000
    texts = {"a.tex": doc(filler + "The data set here."), "b.tex": filler + "The dataset there.\n"}
    rows = consistency.check(texts, "a.tex")
    assert kinds(rows) == [("compound", 3003)]
    assert rows[0]["other"] == {"file": "b.tex", "line": 3001}


def test_definitions_are_found_where_the_full_scan_finds_them():
    from nexttex.prose import mask

    long_word = "x" * 900
    text = doc(
        "Surface hopping (SH) and (XY) alone, then two at once: ab cd (AB) ef gh (EF). "
        "One two three four five six seven eight nine ten (OTTF). "
        f"A {long_word} {long_word} word (AWW). Not here(NH), nor here, (NH2). "
        "Conical intersections (CIs) and ( TDDFT ) and (Toolong12345)."
    )
    masked = mask(text)
    full = [(m.span(), m.group(1), m.group(2)) for m in consistency.DEFINED.finditer(masked)]
    fast = [(m.span(), m.group(1), m.group(2)) for m in consistency._definitions(masked)]
    assert fast == full and len(full) >= 5


def test_a_sentence_start_looks_back_past_white_space_only():
    start = consistency._sentence_start
    assert start("Figure", 0)
    assert start("Done.  \n Figure", 9)
    assert start("Why?\tFigure", 5)
    assert not start("as in Figure", 6)
    assert start("Results\n\nFigure", 9)
    assert start("Results\n  \t\n  Figure", 13)
    assert not start("Results\nFigure", 8)


def test_a_paragraph_that_opens_with_the_full_word_is_not_a_mix():
    # The blank-line test ran after the white space was stripped, so it
    # never held, and this paragraph's opening "Figure" was marked beside
    # the "Fig." used mid-sentence everywhere else.
    text = doc(
        "\\section{Results}\n\nFigure~\\ref{f:a} shows it. As Fig.~\\ref{f:a} and Fig.~\\ref{f:b} show."
    )
    assert consistency.check({"a.tex": text}, "a.tex") == []
    mixed = doc("As Fig.~\\ref{f:a} and Figure~\\ref{f:b} show.")
    assert kinds(consistency.check({"a.tex": mixed}, "a.tex")) == [("abbreviation", 3)] * 2


def test_an_unchanged_file_is_masked_once(monkeypatch):
    seen = []
    real = consistency.mask
    monkeypatch.setattr(consistency, "mask", lambda text: (seen.append(text), real(text))[1])
    texts = {"a.tex": doc("The data set."), "b.tex": "The dataset.\n"}
    consistency.check(texts, "a.tex", "one-unchanged")
    consistency.check(texts, "b.tex", "one-unchanged")
    assert len(seen) == 2
    consistency.check({**texts, "b.tex": "The dataset, changed.\n"}, "a.tex", "one-unchanged")
    assert len(seen) == 3


def test_two_projects_files_of_one_name_are_remembered_apart(monkeypatch):
    # Keyed by name alone, each project's main.tex replaced the other's at
    # every lint, and each project's sweep dropped the other's files.
    seen = []
    real = consistency.mask
    monkeypatch.setattr(consistency, "mask", lambda text: (seen.append(text), real(text))[1])
    one = {"main.tex": doc("The data set."), "intro.tex": "The dataset.\n"}
    two = {"main.tex": doc("Something else entirely.")}
    for _ in range(3):
        consistency.check(one, "main.tex", "project-one")
        consistency.check(two, "main.tex", "project-two")
    assert len(seen) == 3
