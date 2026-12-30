"""What the script splitter takes for granted is a book's to change (script.Rules, a book's script_options)."""
import json
import os

import pytest

from kakapo import books, script
from tests.helpers import WorkspaceCase


def test_the_built_in_rules_are_unchanged_without_options():
    assert script.Rules.of(None) == script.RULES == script.Rules.of({})


@pytest.mark.parametrize("text", ["Er wohnt in Haus Nr. 5 am Markt.", "Er sucht eine Wohnung bzw. Haus.", "Sie kam am 23. Mai an.",
                                  "Das war im 12. Jahrhundert.", "Er wohnt im 3. Stock.", "Lies das 2. Kapitel.", "Ich rufe zum 5. Mal an.",
                                  "Es kostet ca. 20 Euro.", "Er wohnt in der Kant Str. 4 oben.", "Nimm Obst, z.B. Äpfel.",
                                  "Am Ende des 19. Jahrhunderts begann es.",
                                  "Am 3. October reisten wir ab.", "Sie gehört zur 7. Feldkompagnie.", "Er starb am 1. Sept. 1870 dort.",
                                  "Es war sein 50. Geburtstag.", "Sie kämpften im 2. Jägerbataillon.",
                                  "Er starb im 34. Lebensjahre in Rom.", "Das war unter der 12. Dynastie.",
                                  # two digits: one digit never ends a sentence anyway
                                  "Er wohnt im 13. Stock.", "Lies das 12. Kapitel.", "Ich rufe zum 10. Mal an.",
                                  "Im 20. Jh. Berlins wuchs viel.", "Am 12. Jan. 1870 ging er.", "Am 12. Feb. 1870 ging er.",
                                  "Am 12. Aug. 1870 ging er.", "Am 12. Nov. 1870 ging er.", "Am 12. Septbr. 1870 ging er.",
                                  "Er wohnt in der Hauptstr. 4 oben.", "Dann kam Hr. Meier herein.", "Dann kam Fr. Meier herein.",
                                  "Das steht in Bd. 12 der Ausgabe."])
def test_german_abbreviations_and_ordinals_do_not_end_a_sentence(text):
    assert script.sentences(text, True) == [text]


@pytest.mark.parametrize("text, cut", [("Es war 1989. Dann ging er.", ["Es war 1989.", "Dann ging er."]),
                                       ("Er zählte bis 12. Dann ging er.", ["Er zählte bis 12.", "Dann ging er."]),
                                       ("Das war 1914. August war heiß.", ["Das war 1914.", "August war heiß."]),
                                       ("Er ist 12. Maier lacht.", ["Er ist 12.", "Maier lacht."]),
                                       ("Er zahlte 3,50. August kam.", ["Er zahlte 3,50.", "August kam."]),
                                       ("Es war 10:15. April begann.", ["Es war 10:15.", "April begann."]),
                                       ("I met Jan. He left.", ["I met Jan.", "He left."]),
                                       ("It took one hr. Then we left.", ["It took one hr.", "Then we left."])])
def test_a_sentence_ending_in_a_number_still_ends(text, cut):
    assert script.sentences(text, True) == cut


def test_a_german_story_told_as_ich_is_first_person():
    segs, quoted = script.segments("Ich ging nach Hause. „Komm“, rief sie laut. Das war mir neu.")
    assert quoted and script.told_by_i(segs, quoted)
    for text in ("Mich fror.", "Mir war kalt.", "Dann ging ich."):
        assert script.RULES.tells_i(text), text
    assert not script.RULES.tells_i("Er ging nach Hause und sah sich um.")


def test_german_pronouns_are_not_characters():
    assert {"ich", "wir", "ihr", "mich", "ihn", "ihm"} <= script.RULES.pronouns
    assert not {"du", "er", "es", "sie", "mir"} & script.RULES.pronouns  # names elsewhere: pronouns in German text only


@pytest.mark.parametrize("text, name, offered, label", [
    ("Er ging nicht nach Hause und sie sah ihm nach.", "er", False, "er"),
    ("Du went home, and she watched him leave.", "Er", True, "Anna"),
    ("小杜回家了，她看着他走远。", "er", True, "Anna")])
def test_du_er_and_sie_are_pronouns_in_german_text_only(text, name, offered, label):
    prompts = []

    def ask(prompt, schema, max_tokens=0, **kw):
        prompts.append(prompt)
        return {k: {"name": name, "speaker": "O", "mood": "neutral", "sure": "yes"} for k in schema["properties"]}

    got = script.label_segments([("narr", text), ("quote", "Ja.")], True, ["Du"], alias={name: "Anna"}, first_person=False, reader=ask)
    assert ("=Du" in prompts[0]) is offered and got[1][0] == label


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
