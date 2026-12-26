"""What the script splitter takes for granted is a book's to change (script.Rules, a book's script_options)."""
import json
import os

import pytest

from kakapo import books, script
from tests.helpers import WorkspaceCase


def test_the_built_in_rules_are_unchanged_without_options():
    assert script.Rules.of(None) == script.RULES == script.Rules.of({})


def test_words_are_added_and_numbers_replace():
    rules = script.Rules.of({"narrators": ["Erzähler"], "abbreviations": ["Hr."], "script_share": 0.5, "line_length": [80, 200], "moods": []})
    assert "erzähler" in rules.narrators and script.RULES.narrators < rules.narrators and "hr" in rules.abbreviations
    assert (rules.script_share, rules.line_length, rules.moods) == (0.5, (80, 200), ())


@pytest.mark.parametrize("bad", [{"x": 1}, {"narrators": "Erzähler"}, {"moods": ["bored"]}, {"quotes": [["a", "b"]]}, {"quotes": [["‹"]]},
                                 {"script_share": 0}, {"script_share": True}, {"script_lines": 0}, {"line_length": [80]}, {"line_length": [1, 200]}])
def test_wrong_options_are_refused(bad):
    with pytest.raises(ValueError):
        script.Rules.of(bad)


def test_a_script_with_its_own_narrator_name_and_share():
    text = "Erzähler: Es regnet.\nAnna: Komm herein.\nDie Tür fällt zu.\nEs ist still."
    assert script.script_rows(text) is None
    lines, _ = script.split_text(text, [], rules={"narrators": ["Erzähler"], "script_share": 0.5})
    assert [x["label"] for x in lines][:2] == ["NARRATOR", "Anna"]


def test_other_quotation_marks_and_first_person_words():
    rules = script.Rules.of({"quotes": [["‹", "›"]], "first_person": ["je"]})
    segs, quoted = script.segments("Elle dit ‹Viens ici.› et sort.", rules)
    assert quoted and ("quote" in [k for k, _ in segs]) and not script.segments("Elle dit ‹Viens ici.› et sort.")[1]
    told = [("narr", "Je marche."), ("narr", "Puis je dors."), ("quote", "Oui.")]
    assert script.told_by_i(told, True, rules) and not script.told_by_i(told, True)


def test_without_moods_the_director_decides_them():
    asked = []

    def ask(prompt, schema, max_tokens=0, **kw):
        asked.append(schema)
        return {k: {"name": "Anna", "speaker": "O", "sure": "yes"} for k in schema["properties"]}

    labels = script.label_segments([("quote", "Come in.")], True, [], reader=ask, rules=script.Rules.of({"moods": []}))
    assert "mood" not in json.dumps(asked[0]) and labels[0][:2] == ("Anna", "auto")


class SavedBookTest(WorkspaceCase):
    def test_options_are_checked_kept_and_taken_back(self):
        path = os.path.join(self.ws, "b.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("Chapter 1\n\nHello there. It rained all day.\n")
        shelf = books.Shelf(self.ws)
        bid = shelf.add(path, "b.txt")["id"]
        self.assertNotIn("script_options", shelf.get(bid))  # a book saved before has none and is read as before
        shelf.update(bid, script_options={"script_share": 0.5, "narrators": ["Erzähler"]})
        with self.assertRaises(ValueError):
            shelf.update(bid, script_options={"script_share": 7})
        self.assertEqual(shelf.get(bid)["script_options"], {"script_share": 0.5, "narrators": ["Erzähler"]})
        self.assertEqual(shelf.update(bid, script_options={"script_share": None})["script_options"], {"narrators": ["Erzähler"]})
