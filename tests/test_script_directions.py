"""What a script says beside its speeches is kept for the performance, and never read aloud."""
import pytest

from kakapo import director, script


def split(text, **kw):
    return script.split_text(text, [], use_llm=False, **kw)


def test_directions_go_with_the_line_after_them_and_the_last_with_the_last():
    lines, method = split("[Rain]\n[A door slams]\nAnna (whispering): Who is there?\nBen: Me.\n[Footsteps fade]")
    assert method == "script" and [x["text"] for x in lines] == ["Who is there?", "Me."]
    assert lines[0]["stage_direction"] == "Rain / A door slams / whispering"
    assert "stage_direction" not in lines[1] and lines[1]["stage_direction_after"] == "Footsteps fade"
    lines, _ = split("[Rain]\nAnna: Hello.\nBen: Hi.\n[Dark]", directions="ignore")
    assert not any(k.startswith("stage") for x in lines for k in x)


def test_the_user_can_say_what_a_text_is():
    one = "[Rain]\nAnna: Hello there."
    assert split(one)[1] == "rules" and split(one, script=True)[1] == "script"
    assert split("Anna: Hello.\nBen: Hi.", script=False)[1] == "rules"
    with pytest.raises(ValueError, match="only stage directions"):
        split("[footsteps]\n[door slams]", script=True)
    with pytest.raises(ValueError):
        split(one, directions="maybe")


@pytest.mark.parametrize("text, want", [
    ("“小王说 Good morning, dear friend.” 我们回家吧。", ["小王说Good morning, dear friend.", "我们回家吧。"]),
    ("他 说 完 了。\n然后走了。", ["他说完了。然后走了。"]),
    ("Он пришёл домой. Было темно.", ["Он пришёл домой. Было темно."])])
def test_spaces_between_words_of_a_spaced_script_stay(text, want):
    assert [x["text"] for x in split(text)[0]] == want


def test_a_speech_of_a_chinese_script_keeps_its_english_words_apart():
    said = [x["text"] for x in split("小王：我说 Good morning, dear friend.\n小李：好 的")[0]]
    assert "Good morning, dear friend." in said[0] and said[1] == "好的"


def test_a_speaker_nobody_could_tell_is_marked():
    lines, _ = split("“Run!” It was dark.")
    assert [x.get("unsure") for x in lines] == [True, None]


LINES = [{"label": "Anna", "voice": "a", "text": "Who is there?", "stage_direction": "whispering"}, {"label": "NARRATOR", "voice": "n", "text": "She laughed."}]


def test_the_director_reads_the_scripts_directions_only_where_there_are_any():
    prompts = []

    def ask(prompt, schema, **kw):
        prompts.append(prompt)
        return {"situation": "", **{k: {"words": "quiet"} for k in schema["properties"] if k != "situation"}}
    director.direct(LINES, [[1]], {}, mode="words", log=lambda m: None, ask=ask)
    director.direct([{**LINES[0], "stage_direction": ""}], [[1]], {}, mode="words", log=lambda m: None, ask=ask)
    assert "script: whispering" in prompts[0] and "own stage direction" in prompts[0] and "stage direction" not in prompts[1]


@pytest.mark.parametrize("whose, sound", [("narrator", "laughing"), ("character", "none")])
def test_the_narrators_own_sound_is_kept(whose, sound):
    answer = {"situation": "", "2": {"words": "none", "sound": "laughing", "whose": whose}}
    out = director.direct(LINES, [[2]], {}, mode="words", log=lambda m: None, sounds=["laughing"], ask=lambda *a, **kw: answer)
    assert out["2"]["sound"] == sound


def test_a_missing_or_unusable_answer_is_a_failure_not_a_plain_line():
    answer = {"situation": "", "1": {"words": "Who is there?"}}
    out = director.direct(LINES, [[1, 2]], {}, mode="words", log=lambda m: None, ask=lambda *a, **kw: dict(answer))
    assert [out[k]["outcome"] for k in "12"] == ["failed", "failed"] and "repeated" in out["1"]["why"]
    answer = {"situation": "", "1": {"words": "none"}, "2": {"words": "none"}}
    assert "outcome" not in director.direct(LINES, [[1]], {}, mode="words", log=lambda m: None, ask=lambda *a, **kw: answer)["1"]
