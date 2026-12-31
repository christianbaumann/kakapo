"""What the user says of the cast goes before what is counted or guessed."""
import pytest

from kakapo import llm
from kakapo.casting import cast, design


def card(gender="男", age="中年"):
    return {"profile": {"gender": gender, "age": age}, "sound": {}}


def test_only_voices_the_brief_names_can_be_assigned(monkeypatch):
    seen = []

    def ask(prompt, schema, **kw):
        seen.append((prompt, schema))
        return {"C1": {"voice": "Old Tom", "wish": ""}, "N": {"voice": "Ann", "wish": "warm"}, "C2": {"voice": "none", "wish": "none"}, "everyone": "Scottish"}
    got = cast.requests("Old Tom reads the captain; a warm narrator, all Scottish.", ["Captain", "Zoe", "NARRATOR"], ["Old Tom", "Ann"], ask=ask)
    assert got == {"Captain": {"voice": "Old Tom", "wish": "Scottish"}, "Zoe": {"wish": "Scottish"}, "NARRATOR": {"wish": "warm"}}
    assert seen[0][1]["properties"]["C1"]["properties"]["voice"]["enum"] == ["none", "Old Tom"]
    assert cast.requests("", ["Zoe"], ["Ann"], ask=ask) == {} and len(seen) == 1


def test_options_are_checked():
    assert cast.options({"profiles": {"Zoe": {"gender": "female", "age": "old"}}})["profiles"] == {"Zoe": {"gender": "女", "age": "老年"}}
    for bad in ({"main_lines": 0}, {"main_lines": True}, {"importance": {"Zoe": "star"}}, {"x": 1}, {"policy": "x"}, {"profiles": {"Zoe": {"hair": "red"}}},
                {"policy": "bands", "profiles": {"Zoe": {"age": "ancient"}}}):
        with pytest.raises(ValueError):
            cast.options(bad)
    assert cast.options()["policy"] == "open" and cast.options({"profiles": {"Zoe": {"age": "ancient"}}})["profiles"] == {"Zoe": {"age": "ancient"}}
    gone = {"policy": "gone", "main_lines": 5}  # saved while a plugin offered it
    assert cast.options(gone, saved=True) == {**cast.options({"main_lines": 5}), "policy": "open"}
    with pytest.raises(ValueError):
        cast.options(gone)
    assert cast.is_main("Zoe", 1, {"importance": {"Zoe": "main"}}) and not cast.is_main("Zoe", 9, {"importance": {"Zoe": "minor"}})
    assert cast.is_main("Zoe", 2, {"main_lines": 2}) and not cast.is_main("Zoe", 2)


def reader(stated, meets="yes", gender="女"):
    prompts = []

    def ask(prompt, schema, **kw):
        prompts.append(prompt)
        fields = schema["properties"]
        if "ranking" in fields:
            pool = fields["ranking"]["items"]["enum"]
            return {"ranking": pool[:fields["ranking"]["minItems"]], "why": "w", **({"meets": meets} if "meets" in fields else {}),
                    **({"suitable": pool if meets == "yes" else []} if "suitable" in fields else {})}
        return {"gender": gender, "age": "青年", "identity": "", "personality": [], "speech": "", "summary": "", "stated": stated}
    return ask, prompts


LINES = [{"label": "Zoe", "voice": "", "text": f"Line {i}."} for i in range(4)]


def test_a_guessed_gender_does_not_rule_out_every_voice():
    cards, run = {"Tom": card()}, lambda stated: cast.cast(LINES, cards, rules=True, design=True, opts={"policy": "bands"}, log=lambda m: None, reader=reader(stated)[0])["Zoe"]
    assert run(["gender", "age"])["design"] == "main"  # the text says so: no voice fits
    got = run([])
    assert (got["voice"], got["uncertain"]) == ("Tom", ["gender", "age"])


def test_the_open_policy_leaves_what_suits_to_the_chat_model():
    """The bank has a man; the text says the character is a woman: only the chat model's answer decides."""
    ask, prompts = reader(["gender", "age"])
    got = cast.cast(LINES, {"Tom": card()}, rules=True, design=True, log=lambda m: None, reader=ask)["Zoe"]
    assert got["voice"] == "Tom" and "male" in prompts[-1]
    ask = reader(["gender"], meets="no")[0]
    assert cast.cast(LINES, {"Tom": card()}, rules=True, design=True, log=lambda m: None, reader=ask)["Zoe"]["design"] == "main"
    small = cast.cast(LINES[:1], {"Tom": card()}, rules=True, design=True, log=lambda m: None, reader=ask)["Zoe"]
    assert small["voice"] == "Tom" and "closest" in small["note"]  # a minor one: no shared extra by gender and age


def test_a_policy_can_be_added(monkeypatch):
    from kakapo.casting import policy

    class Last(policy.Open):
        judges = False

        def rank(self, character, prof, cards, pool, wish, n, ask=None, judge=False):
            return {"ranking": sorted(pool, reverse=True)[:n], "why": "the last by name"}

    monkeypatch.setattr(policy, "POLICIES", dict(policy.POLICIES))
    policy.register("last", Last())
    got = cast.cast(LINES, {"Ann": card(), "Tom": card()}, rules=True, log=lambda m: None, opts={"policy": "last"}, reader=reader([])[0])["Zoe"]
    assert (got["voice"], got["reason"]) == ("Tom", "the last by name")


def test_a_wish_leads_the_choice_or_the_design():
    ask, prompts = reader(["gender"], meets="no")
    got = cast.cast(LINES, {"Tom": card()}, rules=True, design=True, log=lambda m: None, wishes={"Zoe": "a gravelly bass"}, reader=ask)["Zoe"]
    assert (got["design"], got["wish"]) == ("main", "a gravelly bass") and "a gravelly bass" in prompts[-1]
    got = cast.cast(LINES, {"Tom": card()}, rules=True, log=lambda m: None, wishes={"Zoe": "a gravelly bass"}, reader=ask)["Zoe"]
    assert got["voice"] == "Tom" and "closest" in got["note"]


def test_the_chosen_reader_is_the_only_one_asked(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **kw: pytest.fail("another model was asked"))
    assert cast.cast(LINES, {"Ann": card("女", "青年")}, rules=True, log=lambda m: None, reader=reader(["gender"])[0], parallel=1)["Zoe"]["voice"] == "Ann"
    assert cast.closest("warm", {"Ann": card()}, ask=lambda *a, **kw: {"voice": "Ann", "why": ""})["voice"] == "Ann"


class Designer:
    def __init__(self, languages, vocabulary=None):
        op = type("Op", (), {"languages": languages, "vocabulary": vocabulary or {}})
        self.plugin = lambda: type("P", (), {"manifest": type("M", (), {"op": staticmethod(lambda name: op)})})


OWN = [{"text": f"Je marche lentement vers le village, et je pense encore à la lettre numéro {i}.", "mood": "neutral"} for i in range(9)]


def test_a_voice_is_designed_in_the_language_it_will_speak():
    spec = {"lang": "en", "spoken": "fr", "lines": OWN}
    lang, anchor, calm, moods, flag = design.spoken_texts(spec, Designer(["fr", "en"]))
    assert (lang, flag, len(calm)) == ("fr", None, design.NEUTRAL_CLIPS) and anchor in {x["text"] for x in OWN} and anchor not in calm
    assert not any(moods.values())  # nothing to say in that mood in French: no English clip instead
    given = {"samples": {"fr": {"anchor": "Bonjour à tous.", "happy": ["Quelle joie !"]}}}
    lang, anchor, _, moods, _ = design.spoken_texts(spec, Designer(["fr"], given))
    assert (anchor, moods["happy"]) == ("Bonjour à tous.", ["Quelle joie !"])


def test_a_design_model_without_the_language_is_said_so():
    lang, anchor, calm, _, flag = design.spoken_texts({"lang": "en", "spoken": "fr", "lines": OWN}, Designer(["zh", "en"]))
    assert (lang, anchor, flag) == ("en", design.ANCHOR_TEXT["en"], "language") and not {x["text"] for x in OWN} & set(calm)
    assert design.spoken_texts({"lang": "zh", "lines": []}, Designer(["zh", "en"]))[:2] == ("zh", design.ANCHOR_TEXT["zh"])


def test_a_german_voice_says_the_german_sentences_when_the_model_speaks_german():
    lang, anchor, calm, moods, flag = design.spoken_texts({"lang": "en", "spoken": "de", "lines": []}, Designer(["zh", "en", "de"]))
    assert (lang, anchor, flag) == ("de", design.ANCHOR_TEXT["de"], None)
    assert calm == design.FALLBACK["de"] and moods["angry"] == design.MOOD_TEXT["de"]["angry"]


def test_built_in_sentences_are_not_said_by_a_model_without_their_language():
    for lang in ("en", "de"):  # the description's language, or one the user asked for
        got = design.spoken_texts({"lang": lang, "spoken": "de", "lines": []}, Designer(["zh", "en"]))
        assert (got[0], got[1], got[4]) == ("en", design.ANCHOR_TEXT["en"], "language")
    got = design.spoken_texts({"lang": "zh", "spoken": "de", "lines": []}, Designer(["zh", "en"]))
    assert (got[0], got[1], got[4]) == ("zh", design.ANCHOR_TEXT["zh"], "language")
