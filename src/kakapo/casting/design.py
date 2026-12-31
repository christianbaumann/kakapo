"""Designed voices: a voice made for a character from a description of it, when none of the bank's voices fits.

The selected design plugin makes the voice; the book's lines are then spoken from its clips by the speech model in use, as
with any voice of the bank. Its takes come from its plugin's worker (design_voice/1 for
the anchor, speak/1 for the clips cloned from it; Breeze below); the takes are heard, scored and chosen here, each
measure by its own step's plugin worker. A voice whose model cannot run here fails with the user's sentence
(speech_models.Unready: which model, and to set it up under Models). A designed take is not a voice by itself: the same description gives another voice with every seed, and even with one
seed a new sentence drifts. So a voice is designed once and frozen:

1. Description (LLM): who the voice belongs to and how it sounds, in free words, never a mood: the anchor's mood carries
   into every clip made from it. Without a chat model, what the text says of the character.
2. Anchor: one take of a calm sentence from the description. It is checked: words (Qwen3-ASR, untimed: the studio's
   recogniser; at most 10% wrong), not broken (UTMOS at least 1.2: stylised voices score about 1.6, so only broken audio
   fails) and distinct from the voices it will speak beside (CAM++ cosine under 0.65 to the narration voice and the
   book's other characters). When a check fails the take is made again with another seed, at most twice; if it still
   fails, the best take is kept and the voice is flagged for the user. The description is never changed.
   A design model that follows a fixed vocabulary better says so in its manifest, and only then is it used
   ([op.direction.vocabulary] of its design_voice/1; all optional):
     voice: the words it knows for pitch, timbre and pace ({zh = en}): the chat model chooses among them, and the sentence
       is built from them (sentence());
     revise: what a failed check changes in the description (revise()), with the same seed;
     pitch: its words that raise or lower the voice;
     calibration: limits measured with it (LIMITS, and male_max_f0, female_min_f0, child_min_f0: without these no pitch is
       expected of anyone);
     moods: how to ask it for a mood; samples: what it says in a language; revisions: how often a take is made again.
   The bundled Breeze TTS 2 declares its own.
3. Freeze: six neutral clips cloned from the anchor (Breeze's clone mode: the anchor and its words as reference), from
   the character's own lines that take 5-9 s (built-in sentences when there are too few), each kept only when it is the
   anchor's voice (CAM++ at least 0.75) with the right words. Measured on 2026-12-02: clones from an anchor 0.84-0.89
   cosine to it, other seeds of the same description 0.74-0.85, other characters 0.09-0.23.
4. Moods: three clips of each of the six moods (the character's own moods first), made in direction mode (the
   anchor as reference plus how to say it), so a speech model asked for an angry line has an angry clip of this voice.
   A clip is kept when MERaLiON-SER hears that mood rise most over the voice's neutral clips, by 0.10 or more, and
   it is still the voice (CAM++ at least 0.70); else it is made once more, milder ("slightly ..."), with the same seed,
   and dropped if that fails too (direction clips measured 0.64-0.86 to their anchor).
5. Save in the bank as an uploaded voice is (VoiceBank.add_custom_clips): measured (typicality, quality, pitch, pace,
   loudness), one gain for the voice (-20 dB speech), the anchor as its standing clip, and a voice card with the
   character's profile and `designed`: {model, description, seed, anchor, book, character, extra, flag}. A voice designed
   for a book's character belongs to that book: other books do not cast it. Extras (a shared voice per gender and age
   for minor characters) belong to no book.

Check the selected provider’s licence. The bundled Breeze model is for research and noncommercial use.
Progress for the studio: lines `@@ {json}` on stdout ({stage, frac, msg}; the last {done, voices: [...]}).
Usage: kakapo design --book <id> --character 巨人 [--description "..."] [--name ...]
       kakapo design --name 老周 --gender 男 --age 老年 --description "..." [--lang zh]
       kakapo design --spec specs.json            (the studio: a list of voices to design, descriptions written)
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from importlib.resources import files

from kakapo import config
from kakapo.language import book_hint, detect, resolve

SEED = 7  # the first seed of every design, so the same request makes the same voice
NEUTRAL_CLIPS, MOOD_CLIPS, REVISIONS = 6, 3, 2
ANCHOR_WORDS, CLIP_WORDS = 0.10, 0.20  # most words wrong in the anchor / in a clip that becomes a reference
QUALITY_FLOOR = 1.2  # UTMOS: broken audio only (stylised voices score about 1.6)
DISTINCT = 0.65  # CAM++ cosine an anchor must stay under, to every voice it speaks beside
CLONE_SIM, MOOD_SIM = 0.75, 0.70  # CAM++ cosine to the anchor a neutral / mood clip must reach
MOOD_CEILING = 0.90  # MERaLiON's scores stop near 0.90
MOOD_LIFT = 0.10  # how much more of its mood MERaLiON must hear in a mood clip than in the voice's neutral clips
MOODS = ["happy", "sad", "angry", "fearful", "disgusted", "surprised"]  # MERaLiON-SER's labels (emotion.LABELS) after neutral
MOOD_OF = {"melancholic": "sad"}  # the split's moods that MERaLiON has no label of its own for
# the studio's own bars for a take; a design model measured otherwise gives its own ([op.direction.vocabulary] calibration)
LIMITS = {"anchor_words": ANCHOR_WORDS, "clip_words": CLIP_WORDS, "quality": QUALITY_FLOOR, "distinct": DISTINCT, "clone_sim": CLONE_SIM, "mood_sim": MOOD_SIM}

# Reference recordings use the provider's samples first. The shared language
# packs contain example text only and never add dialogue to a manuscript.
_REFERENCE = json.loads(files("kakapo.casting").joinpath("reference_texts.json").read_text(encoding="utf8"))
ANCHOR_TEXT = {lang: pack["anchor"] for lang, pack in _REFERENCE.items()}
NEUTRAL = {lang: pack["delivery"] for lang, pack in _REFERENCE.items()}
FALLBACK = {lang: pack["neutral"] for lang, pack in _REFERENCE.items()}
MOOD_TEXT = {lang: pack["examples"] for lang, pack in _REFERENCE.items()}
DIRECTION = {lang: pack["directions"] for lang, pack in _REFERENCE.items()}
MILDER = {lang: pack["milder"] for lang, pack in _REFERENCE.items()}

EXTRA_NAMES = {("男", "儿童"): ("boy", "男孩"), ("女", "儿童"): ("girl", "女孩"), ("男", "青年"): ("young man", "青年男子"),
               ("女", "青年"): ("young woman", "青年女子"), ("男", "中年"): ("man", "中年男子"), ("女", "中年"): ("woman", "中年女子"),
               ("男", "老年"): ("old man", "老人"), ("女", "老年"): ("old woman", "老妇人")}


def emit(**msg):
    print("@@ " + json.dumps(msg, ensure_ascii=False), flush=True)


def lang_of(texts):
    """"zh" when most of the texts are Chinese, else "en"."""
    from kakapo.tts.engine import language

    texts = [t for t in texts if t and t.strip()]
    return "zh" if texts and sum(language(t) == "ZH" for t in texts) * 2 >= len(texts) else "en" if texts else "zh"


def words_error(ref, heard, lang):
    """Use the same text evidence as verification. Never accept an unscorable anchor."""
    import difflib

    from kakapo.spoken_words import comparison

    a, b, unit = comparison(ref, heard, lang)
    if not a:
        return 1.0
    if unit == "characters":
        from kakapo.speech_models import edit_rate

        return edit_rate(a, b)
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return (max(len(a), len(b)) - sum(x.size for x in m.get_matching_blocks())) / max(len(a), 1)


def pitch(path):
    """Median f0 in Hz of the voiced frames (YIN)."""
    import librosa
    import numpy as np

    y, sr = librosa.load(path, sr=16000)
    p = librosa.yin(y, fmin=60, fmax=500, sr=sr)
    p = p[(p > 60) & (p < 500)]
    return float(np.median(p)) if len(p) else 0.0


def pitch_problem(f0, gender, age, limits):
    """"high" / "low" when the anchor's pitch is outside what its design model was measured to need for the character's
    gender and age (limits: its calibration), else None. A model without such limits expects no pitch of anyone."""
    if not f0:
        return None
    if age == "儿童":
        return "low" if f0 < limits.get("child_min_f0", 0) else None
    if gender == "男" and f0 > limits.get("male_max_f0", float("inf")):
        return "high"
    if gender == "女" and f0 < limits.get("female_min_f0", 0):
        return "low"
    return None


# ---------------- the description
GENDER_EN = {"男": "male", "女": "female"}
AGE_EN = {"儿童": "child", "青年": "young adult", "中年": "middle-aged", "老年": "elderly"}


def who(profile, lang):
    """"An elderly man" / "一位老年男性": the speaker, from the profile's gender and age."""
    g, a = profile.get("gender", "不明"), profile.get("age", "不明")
    if lang == "zh":
        if a == "儿童":
            return {"男": "一个小男孩", "女": "一个小女孩"}.get(g, "一个小孩")
        if a not in AGE_EN and g not in GENDER_EN:
            return "一个成年人"
        return "一位" + {"青年": "年轻", "中年": "中年", "老年": "老年"}.get(a, "") + {"男": "男性", "女": "女性"}.get(g, "人")
    if a == "儿童":
        return {"男": "A young boy", "女": "A young girl"}.get(g, "A young child")
    noun = {"男": {"青年": "young man", "中年": "middle-aged man", "老年": "elderly man"}, "女": {"青年": "young woman", "中年": "middle-aged woman", "老年": "elderly woman"}}
    w = noun.get(g, {}).get(a) or (f"{AGE_EN[a]} person" if a in AGE_EN else {"男": "man", "女": "woman"}.get(g, "adult"))
    return ("An " if w[0] in "aeiou" else "A ") + w


def sentence(profile, voice, lang, words=None):
    """The description from the speaker and the pitch, timbre and pace chosen from a design model's own words (its
    vocabulary's `voice`): only the voice, never a mood."""
    pitches, timbres, paces = ((words or {}).get(k) or {} for k in ("pitch", "timbre", "pace"))
    pitch, timbre, pace = voice.get("pitch"), [t for t in voice.get("timbre") or [] if t in timbres][:3], voice.get("pace")
    if lang == "zh":
        parts = [f"{who(profile, lang)}的声音"] + ([f"音调{pitch}"] if pitch in pitches else []) + ([f"嗓音{'、'.join(timbre)}"] if timbre else []) \
            + ([f"语速{pace}"] if pace in paces else [])
        return "，".join(parts) + "。"
    parts = ([pitches[pitch]] if pitch in pitches else []) + [timbres[t] for t in timbre] + ([f"{paces[pace]} pace"] if pace in paces else [])
    return f"{who(profile, lang)}'s voice" + (": " + ", ".join(parts) if parts else "") + "."


def page_words(words=None):
    """The designer's words for the studio's Design a Voice form, so the page writes the sentence sentence() would and reads
    one back into choices: the choices (words: the design model's vocabulary, default the selected one's; no choices for
    one that takes any description),
    the speaker for every gender and age (keys "male|old", "" for not chosen), and how a Chinese sentence is put together
    and recognised."""
    gs, ages = {"male": "男", "female": "女", "": "不明"}, {"child": "儿童", "young": "青年", "middle": "中年", "old": "老年", "": "不明"}
    voice = (vocabulary(Breeze()) if words is None else words).get("voice") or {}
    return {**{k: dict(voice.get(k) or {}) for k in ("pitch", "timbre", "pace")},
            "who": {lang: {f"{g}|{a}": who({"gender": gv, "age": av}, lang) for g, gv in gs.items() for a, av in ages.items()} for lang in ("zh", "en")},
            "zh": {"voice": "{who}的声音", "pitch": "音调{w}", "timbre": "嗓音{w}", "pace": "语速{w}", "sep": "，", "and": "、", "end": "。",
                   "gender": {"male": "男", "female": "女"}, "age": {"child": "小男孩|小女孩|小孩|儿童", "young": "年轻|青年", "middle": "中年", "old": "老年|老人"}}}


def template(profile, lang):
    """A description from the profile's gender and age alone (the shared extras)."""
    return sentence(profile, {}, lang)


def plain(character, profile):
    """A description without a chat model: what is known of the character, what was only guessed left out."""
    from kakapo.casting.policy import guessed, tell

    known = {k: v for k, v in (profile or {}).items() if k not in guessed(profile or {})}
    said = tell({k: v for k, v in known.items() if k != "personality"})
    return f"The voice of {character}." if said == "nothing is known" else f"The voice of {character}. {said[0].upper()}{said[1:]}."


DESCRIBE = ("你是有声书的选角导演，要为下面这个人物挑选声音。\n【人物】{brief}\n【他/她说的话】\n{own}\n\n"
            "只选声音本身：pitch 音调（{pitches}）；timbre 音色，1到3个词，从这些词里选：{timbres}；"
            "pace 语速（{paces}）。要符合人物的性别、年龄、身份和性格。只输出JSON。")
DESCRIBE_FREELY = """You cast the voices of an audiobook. Describe the voice of one character for a model that makes a voice from its description.

The character "{character}": {who}
What they say:
{own}
{wish}
description: one to three sentences in {language} on how the voice itself sounds, in your own words, specific to this character.
Do not state a gender or an age that is not known. No mood of the moment, no plot, no name: the same voice speaks every line of the book. At most 300 characters.
Answer with JSON only."""
LANGUAGES = {"en": "English", "zh": "Chinese"}


def describe(character, profile, lines, lang, ask=None, words=None, wish=""):
    """A voice description, written freely by the chat model from what is known of the character, their lines and what the
    user asked of the voice (wish). For a design model with a vocabulary of its own (words: vocabulary(); None: the
    selected model's) it chooses among those words instead and the sentence is built from them (sentence()), the wish
    added as the user said it. What is known of the character (plain, or the vocabulary's template) when the chat model
    cannot answer."""
    from kakapo import llm
    from kakapo.casting.policy import guessed, tell
    from kakapo.casting.profile import brief

    ask, words = ask or llm.ask, (vocabulary(Breeze()) if words is None else words).get("voice")
    also = lambda text: f"{text} {wish}".strip()  # noqa: E731
    try:
        own = "\n".join("- " + t for t in lines[:8])
        if words:
            fields = {k: list(words.get(k) or {}) for k in ("pitch", "timbre", "pace")}
            schema = llm.obj({k: {"type": "array", "items": {"type": "string", "enum": v}, "minItems": 1, "maxItems": 3} if k == "timbre" else {"type": "string", "enum": v}
                              for k, v in fields.items() if v})
            voice = ask(DESCRIBE.format(brief=brief(profile), own=own or "（无）", pitches="/".join(fields["pitch"]), timbres="、".join(fields["timbre"]),
                                        paces="/".join(fields["pace"])), schema, max_tokens=120)
            return also(sentence(profile, voice, lang, words))
        known = {k: v for k, v in profile.items() if k not in guessed(profile)}
        text = ask(DESCRIBE_FREELY.format(character=character, who=tell(known), own=own or "(nothing yet)", language=LANGUAGES.get(lang, lang),
                                          wish=f"The producer asks for this voice, which goes before everything else: {wish}\n" if wish else ""),
                   llm.obj({"description": {"type": "string"}}), max_tokens=250)["description"]
        text = " ".join(str(text).split())[:400]
        if text:
            return text
        raise ValueError("an empty description")
    except Exception as ex:
        print(f"design: describing {character} with the chat model failed ({ex}); using what is known of them", flush=True)
    return also(template(profile, lang) if words else plain(character, profile))


SAMPLES = """Write lines for a voice actor to record in the language with the BCP 47 code "{lang}".
Each line is one or two natural everyday sentences that take 5 to 9 seconds to say, in a story anyone could tell, without names or numbers.
anchor: one calm line. neutral: {calm} other calm lines. For each mood, {n} lines that someone in that mood would say.
Answer with JSON only."""


def write_samples(lang, ask=None, breeze=None):
    """Sentences for a voice in a language the studio has none of its own for, written by the chat model, as a manifest's
    `samples` gives them; {} when they are not needed, the design model does not speak it, or the chat model cannot answer
    (then the character's own lines are all there is)."""
    from kakapo import llm

    breeze = breeze or Breeze()
    known = speaks(breeze)
    if lang in ANCHOR_TEXT or (known and lang not in known and "*" not in known) or (vocabulary(breeze).get("samples") or {}).get(lang):
        return {}
    many = lambda n: {"type": "array", "items": {"type": "string"}, "minItems": n, "maxItems": n}  # noqa: E731
    try:
        got = (ask or llm.ask)(SAMPLES.format(lang=lang, calm=NEUTRAL_CLIPS, n=MOOD_CLIPS),
                               llm.obj({"anchor": {"type": "string"}, "neutral": many(NEUTRAL_CLIPS), **{m: many(MOOD_CLIPS) for m in MOODS}}), max_tokens=2500)
    except Exception as ex:
        print(f"design: no sentences written in {lang} ({ex}); using the character's own lines", flush=True)
        return {}
    clean = lambda x: [t for t in (" ".join(str(t).split()) for t in ([x] if isinstance(x, str) else x or [])) if t]  # noqa: E731
    return {k: clean(got.get(k)) for k in ("anchor", "neutral", *MOODS)}


def vocabulary(breeze):
    """The words the design model (its worker, or its plugin) declares ([op.direction.vocabulary] of its design_voice/1): {} when it declares none
    or cannot be found. The bundled Breeze TTS 2 names the words that pull its voice up or down ("pitch")."""
    try:
        plugin = breeze.plugin() if isinstance(breeze, Breeze) or not hasattr(breeze, "manifest") else breeze
        return dict(plugin.manifest.op("design_voice/1").vocabulary)
    except Exception:
        return {}


def speaks(breeze):
    """The languages the design model declares ([[op]] languages of its design_voice/1); () when it cannot be found."""
    try:
        return tuple(breeze.plugin().manifest.op("design_voice/1").languages or ())
    except Exception:
        return ()


def spoken_texts(spec, breeze):
    """What a new voice is made to say: (its language, the anchor's sentence, the calm sentences, {mood: sentences}, a
    flag or None). The character's own language when the design model speaks it: with the sentences its manifest gives for
    it ([op.direction.vocabulary.samples.<language>]: anchor, neutral, and one list per mood) or that were written for it
    (spec's samples: write_samples), else the built-in ones of ANCHOR_TEXT, else the character's own lines. A model that does not declare the language says the built-in sentences
    of one it does instead, and the voice is flagged ("language")."""
    lines, spoken = spec.get("lines") or [], spec.get("spoken") or spec["lang"]
    known = speaks(breeze)
    given = {**(spec.get("samples") or {}), **((vocabulary(breeze).get("samples") or {}).get(spoken) or {})}
    listed = lambda x: [x] if isinstance(x, str) else list(x or [])  # noqa: E731
    speaks_it = lambda x: not known or x in known or "*" in known  # noqa: E731
    if spoken not in ANCHOR_TEXT or given:
        own = neutral_texts(lines, spoken, NEUTRAL_CLIPS + 1)
        anchor = (listed(given.get("anchor")) or own or listed(ANCHOR_TEXT.get(spoken)))[:1]
        if anchor and speaks_it(spoken):
            calm = [t for t in dict.fromkeys([*own, *listed(given.get("neutral"))]) if t != anchor[0]][:NEUTRAL_CLIPS]
            moods = {m: list(dict.fromkeys([*mood_texts(lines, m, spoken), *listed(given.get(m))]))[:MOOD_CLIPS] for m in MOODS}
            return spoken, anchor[0], calm, moods, None
    lang = next((x for x in (spoken, spec["lang"]) if x in ANCHOR_TEXT and speaks_it(x)), "en")
    flag = None if lang == spoken else "language"
    lines = lines if lang == spoken else []
    return lang, ANCHOR_TEXT[lang], neutral_texts(lines, lang), {m: mood_texts(lines, m, lang) for m in MOODS}, flag


def limits(words):
    """The bars a take must reach: the studio's, with the calibration of the design model's vocabulary over them."""
    out = dict(LIMITS)
    for k, v in ((words or {}).get("calibration") or {}).items():
        try:
            out[k] = float(v)
        except (TypeError, ValueError):
            print(f"design: the model's calibration {k} is not a number: {v!r}", flush=True)
    return out


def repitch(desc, lang, to, pitches):
    """desc with its pitch word set to `to` (a key of pitches, {zh: en}), when it has one; else desc."""
    if not pitches or to not in pitches:
        return desc
    if lang == "zh":
        terms = sorted(pitches, key=len, reverse=True)
        return re.sub("音调(" + "|".join(map(re.escape, terms)) + ")", lambda _: "音调" + to, desc)
    terms = sorted(pitches.values(), key=len, reverse=True)
    return re.sub(r"\b(" + "|".join(map(re.escape, terms)) + r")\b", lambda _: pitches[to], desc)


def drop(desc, words, lang):
    """desc without these timbre words (a 嗓音 left with none goes too)."""
    import re

    for w in words:
        desc = re.sub(("、?" if lang == "zh" else ",? ") + re.escape(w) + (r"\b" if lang == "en" else ""), "", desc)
    if lang == "zh":
        desc = desc.replace("嗓音、", "嗓音").replace("，嗓音，", "，").replace("，嗓音。", "。")
    return desc


def revise(desc, problems, lang, k, words=None):
    """The description with a design model's own words for the anchor's failed checks (revision k: 0, 1). words: its
    vocabulary(); `revise` in it has lower, higher, deeper, lighter, clearer and contrast by language, and lowest / highest,
    the pitch word a failed pitch is set to; the words it names as raising or lowering its pitch go, and a fast pace is
    slowed. The same description when there is nothing (more) to change: then the anchor is not made again from it."""
    words = words or {}
    say, pitches = words.get("revise") or {}, (words.get("voice") or {}).get("pitch") or {}
    pitch = (words.get("pitch") or {}).get(lang) or {}
    said = lambda key: (say.get(key) or {}).get(lang) or ""  # noqa: E731
    add = []
    for p in problems if say else ():
        if p in ("pitch high", "pitch low"):
            high = p == "pitch high"
            new = repitch(desc, lang, str(say.get("lowest" if high else "highest") or ""), pitches)
            if new == desc:  # no pitch word to change, or it is already the lowest / high: say it, once
                has = any(("音调" + w if lang == "zh" else en) in desc for w, en in pitches.items())
                add.append(said(("deeper" if high else "lighter") if has else ("lower" if high else "higher")))
            desc = drop(new, pitch.get("raising" if high else "lowering", ()), lang)
            if high and pitch.get("fast") and pitch.get("slower"):
                desc = desc.replace(pitch["fast"], pitch["slower"])
        elif p.startswith("like ") and said("contrast"):
            add.append(said("contrast")[k % len(said("contrast"))])
        elif p in ("words", "runaway", "broken"):
            add.append(said("clearer"))
    add = [a for a in dict.fromkeys(add) if a and a not in desc]
    return (desc.rstrip() + " " + " ".join(add)).strip() if add else desc


# ---------------- Breeze TTS 2, in its plugin's worker
def hear(path):
    """Qwen3-ASR's words for a take (untimed), asked of the studio's recogniser as the voice bank's clips are
    (asr.transcribe). RuntimeError when it heard nothing; speech_models.Unready when no recogniser can run here."""
    from kakapo import asr

    r = asr.transcribe([path], timed=False).get(os.path.abspath(path)) or {}
    if "text" not in r:
        raise RuntimeError(f"speech recognition failed on {path}: {r.get('error', 'no answer')}")
    return r["text"]


class Breeze:
    """Breeze TTS 2, one take at a time, through the "design" step's plugin worker (services/steps.py; by default
    plugins/breezeblue.breeze-tts2): take() answers {ok, dur, heard} or {ok: False, runaway | error}. A voice's first take
    is design_voice/1 (a description and how it is said), a clip cloned from a take is speak/1 of the same worker, and
    the words of each take are heard here (hear(): the worker does not hear). When no plugin can make the step here, or
    its worker cannot start, take() raises speech_models.Unready (the user's sentence); so does hearing, when no
    recogniser can run."""

    def __init__(self, hear_take=None):
        self.hear = hear_take or hear
        self._plugin = None
        self._used_plugin = False

    def plugin(self):
        """The plugin whose worker makes the takes; speech_models.Unready when there is none here."""
        if self._plugin is None:
            from kakapo.speech_models import plugin_for

            self._plugin = plugin_for("design")
        return self._plugin

    def _run(self, p, op, item):
        """One item of `op` on the plugin's worker; its result. design_voice/1 is the step's own operation; speak/1 is
        another of the same worker (steps.ALSO asks it of the design step's plugin). speech_models.Unready when the
        worker never started or loaded (nothing was made)."""
        from kakapo.speech_models import run_step

        return run_step("design", [item], plugin_=p, op=op)[0]

    def take(self, text, out, instruct=None, ref=None, ref_text=None, hear=True, seed=None, description=None, lang=None, **sampling):
        """One take -> out (wav). Returns {ok, dur, heard} or {ok: False, runaway | error}.
        A new voice: description (who speaks) and instruct (how this take is said). A clip of a voice: ref and ref_text
        (a clip of it and its words) and instruct (how to say it). lang: the text's ("zh", "en"; default guessed).
        sampling: cfg, temperature, top_k for the model (its defaults when left out)."""
        from kakapo.runtime import protocol
        from kakapo.speech_models import Unready

        seed = SEED if seed is None else seed
        sampling = {k: v for k, v in sampling.items() if v is not None}
        p = self.plugin()
        direction = {"x": {p.id: sampling}} if sampling else {}
        item = {"key": os.path.basename(out), "text": text, "lang": lang or lang_of([text]), "seed": seed, "out": os.path.abspath(out)}
        if ref:
            if instruct:
                direction["style_text"] = instruct
            op, item = "speak/1", {**item, "voice": {"refs": [{"audio": os.path.abspath(ref), "text": ref_text}]}, "direction": direction}
        else:
            if str(instruct or "").strip():
                direction["style_text"] = instruct.strip()
            op, item = "design_voice/1", {**item, "description": description or "", "direction": direction}
        try:
            r = self._run(p, op, item)
        except protocol.OutOfMemory as ex:  # the pool restarted the worker and tried once more: no take
            return {"ok": False, "error": str(ex)}
        self._used_plugin = True
        if not r.get("ok"):
            err = r.get("error") or {}
            if (err.get("data") or {}).get("reason") == "runaway":
                return {"ok": False, "runaway": True}
            return {"ok": False, "error": err.get("message") or "the take failed"}
        ans = {"ok": True, "dur": round(float((r.get("audio") or {}).get("dur") or 0.0), 2)}
        if hear:
            try:
                ans["heard"] = self.hear(out)
            except Unready:
                raise
            except Exception as ex:  # a take whose words could not be heard is not a take
                return {"ok": False, "error": f"{type(ex).__name__}: {ex}"}
        return ans

    def close(self):
        if self._used_plugin:  # its memory goes now, not when the process ends (the steps' pool stops it then anyway)
            self._used_plugin = False
            try:
                from kakapo.services import steps

                steps.unload("design")
            except Exception as ex:
                print(f"design: the worker could not be stopped ({type(ex).__name__}: {ex})", flush=True)


# ---------------- which texts
def sized(texts, lang, lo=5.0, hi=9.0):
    """The texts that take lo-hi seconds to say (4.3 Chinese characters or 14 English letters a second)."""
    syllabic = lang in ("zh", "ja", "ko")  # written with about a sign for a syllable
    rate = 4.3 if syllabic else 14.0
    count = (lambda t: len(re.findall(r"[一-鿿぀-ヿ가-힣]", t))) if syllabic else (lambda t: len(re.sub(r"\s+", " ", t)))
    return [t for t in texts if lo * rate <= count(t) <= hi * rate]


def spread(items, k):
    """k items spread across the list (the whole book, not its first chapter)."""
    if len(items) <= k:
        return list(items)
    return [items[round(i * (len(items) - 1) / (k - 1))] for i in range(k)] if k > 1 else items[:1]


def neutral_texts(lines, lang, k=NEUTRAL_CLIPS):
    """The character's own neutral lines that take 5-9 s, spread over the book, then built-in sentences up to k."""
    own = list(dict.fromkeys(sized([l["text"] for l in lines if (l.get("mood") or "neutral") in ("neutral", "auto")], lang)))
    texts = spread(own, k)
    return texts + [t for t in FALLBACK.get(lang, []) if t not in texts][:k - len(texts)]


def mood_texts(lines, mood, lang, k=MOOD_CLIPS):
    own = list(dict.fromkeys(sized([l["text"] for l in lines if MOOD_OF.get(l.get("mood"), l.get("mood")) == mood], lang, 4.0, 10.0)))
    texts = spread(own, k)
    return texts + [t for t in MOOD_TEXT.get(lang, {}).get(mood, []) if t not in texts][:k - len(texts)]


def moods_of(lines):
    """Every mood (MERaLiON's six labels), those the character's lines have first: a voice gets clips of all of them,
    since the split labels few lines and a directed line's mood is in its words (a voice designed with only the moods
    its lines were labelled with, 李队长's, had happy alone)."""
    found = [m for m in MOODS if any(MOOD_OF.get(l.get("mood"), l.get("mood")) == m for l in lines)]
    return found + [m for m in MOODS if m not in found]


# ---------------- one voice
def _cos(a, b):
    return float(a @ b)


def _unit(x):
    import numpy as np

    x = np.asarray(x, dtype=float).ravel()
    return x / (np.linalg.norm(x) + 1e-9)


def design_voice(spec, breeze, scorer, others, work, progress=lambda frac, msg, **take: None):
    """Design and freeze one voice in `work`. spec: {character, description, profile, lines [{text, mood}], lang, moods},
    and optionally spoken (the language the character speaks, when it is not the description's: spoken_texts), wish (how the
    user asked the voice to sound) and uncertain (which of the profile's gender and age are only a guess): the pitch is
    checked only against what is known, never against the user's own wish.
    others: {voice: unit CAM++ embedding} it must not sound like. Returns {description, anchor (clip), clips [clip],
    flag [problems], checks}: clips are {path, text, kind, mood, emb, scores}; nothing is saved in the bank.
    progress(frac, msg, now=..., take=...): `now` is the take being made {kind (anchor / calm / mood), i, n, text, mood,
    milder}; `take` is how one came out {kind, i, kept, why, ...its measures}, for the studio to show as it goes."""
    import numpy as np

    lang = spec["lang"]
    prof = {} if spec.get("wish") else {k: v for k, v in (spec.get("profile") or {}).items() if k not in (spec.get("uncertain") or ())}
    desc = spec["description"]
    spoken, anchor_text, calm_texts, mood_lines, foreign = spoken_texts(spec, breeze)
    declared = vocabulary(breeze).get("revisions")  # how often a failed description is worth another take
    revisions = int(declared) if str(declared or "").isdigit() else REVISIONS
    words = vocabulary(breeze)
    bars = limits(words)
    best = None
    for k in range(revisions + 1):
        progress(0.02 + 0.08 * min(k, REVISIONS), f"anchor take {k + 1}" + (f": {desc}" if k else ""),
                 now={"kind": "anchor", "i": k + 1, "n": revisions + 1, "text": anchor_text, "description": desc})
        path = os.path.join(work, f"anchor_{k}.wav")
        seed = SEED if words.get("revise") else SEED + k  # a model with its own words for a failure: the description changes, not the seed
        r = breeze.take(anchor_text, path, description=desc, instruct=NEUTRAL.get(lang, NEUTRAL["en"]), lang=spoken, **({"seed": seed} if seed != SEED else {}))
        problems, checks = [], {"description": desc}
        if not r.get("ok"):
            problems.append("runaway" if r.get("runaway") else "broken")
            checks["error"] = r.get("error")
        else:
            checks["words"] = round(words_error(anchor_text, r.get("heard", ""), spoken), 3)
            checks["quality"] = round(float(scorer.mos(path)), 2)
            checks["f0"] = round(pitch(path), 1)
            emb = scorer.emb(path)
            sims = {v: round(_cos(emb, e), 3) for v, e in others.items()}
            checks["closest"] = max(sims.items(), key=lambda x: x[1]) if sims else None
            if checks["words"] > bars["anchor_words"]:
                problems.append("words")
            if checks["quality"] < bars["quality"]:
                problems.append("broken")
            p = pitch_problem(checks["f0"], prof.get("gender"), prof.get("age"), bars)
            if p:
                problems.append(f"pitch {p}")
            problems += [f"like {v}" for v, s in sorted(sims.items(), key=lambda x: -x[1]) if s >= bars["distinct"]][:1]
        print(f"design: {spec['character']} anchor {k + 1}: {checks}{' -> ' + ', '.join(problems) if problems else ' -> passes'}", flush=True)
        progress(0.02 + 0.08 * min(k + 1, REVISIONS + 1), f"anchor take {k + 1}: " + (", ".join(problems) or "passes"),
                 take={"kind": "anchor", "i": k + 1, "kept": not problems, "why": ", ".join(problems), "description": desc,
                       **{x: checks.get(x) for x in ("f0", "quality", "words")}, "closest": checks.get("closest")})
        if r.get("ok") and (best is None or len(problems) < len(best["flag"])):
            best = {"path": path, "flag": problems, "checks": checks, "description": desc, "emb": emb, "seed": seed}
        if best and not best["flag"]:
            break
        if k < revisions and words.get("revise"):
            new = revise(desc, problems, lang, k, words)
            if new == desc:  # nothing left to change: the same seed would make the same take
                break
            desc = new
    if best is None:
        raise RuntimeError(f"The voice design model made no usable take of {spec['character']}'s voice ({', '.join(problems)})")
    anchor, a = best["path"], best["emb"]
    clips = [{"path": anchor, "text": anchor_text, "kind": "anchor", "mood": "neutral", "emb": a, "scores": scorer.emotions(anchor)}]

    texts = calm_texts
    progress(0.3, "calm clips", plan={"calm": len(texts)})
    for i, text in enumerate(texts):
        progress(0.3 + 0.25 * i / len(texts), f"neutral clip {i + 1} of {len(texts)}", now={"kind": "calm", "i": i + 1, "n": len(texts), "text": text})
        path = os.path.join(work, f"neutral_{i}.wav")
        r = breeze.take(text, path, ref=anchor, ref_text=anchor_text, lang=spoken)
        if not r.get("ok"):
            progress(0.3 + 0.25 * (i + 1) / len(texts), f"neutral clip {i + 1}: no take", take={"kind": "calm", "i": i + 1, "kept": False, "why": "no take", "text": text})
            continue
        e = scorer.emb(path)
        err, sim = words_error(text, r.get("heard", ""), spoken), _cos(e, a)
        kept = sim >= bars["clone_sim"] and err <= bars["clip_words"]
        if kept:
            clips.append({"path": path, "text": text, "kind": "clone", "mood": "neutral", "emb": e, "scores": scorer.emotions(path), "sim": round(sim, 3)})
        else:
            print(f"design: neutral clip dropped (cosine {sim:.2f}, words {err:.0%} off): {text}", flush=True)
        why = ", ".join(([f"not the voice ({sim:.2f})"] if sim < bars["clone_sim"] else []) + ([f"words {err:.0%} off"] if err > bars["clip_words"] else []))
        progress(0.3 + 0.25 * (i + 1) / len(texts), f"neutral clip {i + 1}: " + ("kept" if kept else why),
                 take={"kind": "calm", "i": i + 1, "kept": kept, "why": why, "text": text, "sim": round(sim, 3), "words": round(err, 3)})
    base = {m: float(np.mean([c["scores"].get(m, 0.0) for c in clips])) for m in MOODS}

    wanted = [m for m in spec.get("moods") or MOODS if mood_lines.get(m)]  # (none to say in this language: no clip of the mood)
    mood_clips, kept = make_moods(anchor, anchor_text, a, base, wanted, mood_lines, breeze, scorer, lang, work,
                                  lambda f, msg, **take: progress(0.55 + 0.4 * f, msg, **take), spoken=spoken)
    clips += mood_clips
    progress(0.97, "saving")
    return {"model": creator(breeze), "description": best["description"], "seed": best["seed"], "anchor": clips[0], "clips": clips,
            "flag": best["flag"] + ([foreign] if foreign else []), "checks": best["checks"], "moods": kept}


def make_moods(anchor, anchor_text, a, base, moods, texts, breeze, scorer, lang, work, progress=lambda frac, msg, **take: None, min_sim=None, spoken=None):
    """Clips of the anchor's voice in each mood, in Breeze's direction mode (the anchor and its words as reference, how to
    say it as the instruction). a: the unit CAM++ embedding a clip must stay near (min_sim, default MOOD_SIM); base:
    {mood: MERaLiON's mean score on the voice's calm clips}; texts: {mood: [sentences]}. A clip is kept when its mood
    rose most over the calm clips, by MOOD_LIFT or more, it is still the voice and its words are right; else it is made
    once more, milder, and dropped if that fails too. A mood the calm clips already reach is not made. Returns
    (clips [{path, text, kind, mood, emb, scores, sim, lift}], {mood: kept})."""
    bars, spoken = limits(vocabulary(breeze)), spoken or lang
    min_sim = bars["mood_sim"] if min_sim is None else min_sim
    say = {**(DIRECTION.get(lang) or DIRECTION["en"]), **((vocabulary(breeze).get("moods") or {}).get(lang) or {})}
    wanted = [m for m in moods if m in MOODS]
    for m in [m for m in wanted if base[m] + MOOD_LIFT > MOOD_CEILING]:
        print(f"design: no {m} clips: MERaLiON already hears this voice's calm clips as {m} ({base[m]:.2f})", flush=True)
        progress(0.0, f"no {m} clips", take={"kind": "mood", "mood": m, "skipped": True, "kept": False, "why": f"already heard as {m} when calm ({base[m]:.2f})"})
    wanted = [m for m in wanted if base[m] + MOOD_LIFT <= MOOD_CEILING]
    progress(0.0, "moods", plan={"moods": wanted, "n": MOOD_CLIPS})
    clips, kept = [], {}
    for j, mood in enumerate(wanted):
        for i, text in enumerate(texts[mood][:MOOD_CLIPS]):
            frac = (j * MOOD_CLIPS + i) / max(1, len(wanted) * MOOD_CLIPS)
            for milder in (False, True):
                progress(frac, f"{mood} clip {i + 1} of {MOOD_CLIPS}" + (" (milder)" if milder else ""),
                         now={"kind": "mood", "mood": mood, "i": i + 1, "n": MOOD_CLIPS, "text": text, "milder": milder})
                path = os.path.join(work, f"{mood}_{i}{'_mild' if milder else ''}.wav")
                r = breeze.take(text, path, instruct=(MILDER.get(lang, MILDER["en"]) if milder else "") + say[mood], ref=anchor, ref_text=anchor_text, lang=spoken)
                if not r.get("ok"):
                    progress(frac, f"{mood} clip {i + 1}: no take", take={"kind": "mood", "mood": mood, "i": i + 1, "milder": milder, "kept": False, "why": "no take", "text": text})
                    continue
                s, e = scorer.emotions(path), scorer.emb(path)
                top = max(MOODS, key=lambda x: s.get(x, 0.0) - base[x])  # the mood that rose most
                err, sim, lift = words_error(text, r.get("heard", ""), spoken), _cos(e, a), s.get(mood, 0.0) - base[mood]
                ok = top == mood and lift >= MOOD_LIFT and sim >= min_sim and err <= bars["clip_words"]
                why = ", ".join(([f"heard as {top}"] if top != mood else []) + ([f"too little {mood} (+{lift:.2f})"] if top == mood and lift < MOOD_LIFT else [])
                                + ([f"not the voice ({sim:.2f})"] if sim < min_sim else []) + ([f"words {err:.0%} off"] if err > bars["clip_words"] else []))
                progress(frac, f"{mood} clip {i + 1}: " + ("kept" if ok else why),
                         take={"kind": "mood", "mood": mood, "i": i + 1, "milder": milder, "kept": ok, "why": why, "text": text, "heard": top,
                               "lift": round(lift, 3), "sim": round(sim, 3), "words": round(err, 3)})
                if ok:
                    clips.append({"path": path, "text": text, "kind": "mood", "mood": mood, "emb": e, "scores": s, "sim": round(sim, 3), "lift": round(lift, 3)})
                    kept[mood] = kept.get(mood, 0) + 1
                    break
                print(f"design: {mood} clip {'(milder) ' if milder else ''}not kept (heard {top}, +{lift:.2f}; cosine {sim:.2f}; words {err:.0%} off)", flush=True)
    return clips, kept


# ---------------- names, the bank
def extra_name(gender, age, lang):
    en, zh = EXTRA_NAMES.get((gender, age), ("voice", "路人"))
    return f"群演·{zh}" if lang == "zh" else f"Statist · {en}" if lang == "de" else f"Extra · {en}"


def designed(card):
    return (card or {}).get("designed") or None


def voice_name(bank, cards, character, title, book, extra=False):
    """The name for a new designed voice: the character's own (or the extra's), else with the book's title; a voice
    designed before for the same character of the same book keeps its name (it is designed again)."""
    for name in ([character] if extra else [character, f"{character} · {title}"]):
        d = designed(cards.get(name))
        if name not in bank.bank or (d and d.get("character") == character and d.get("book") == book):
            return name
    k = 2
    while f"{character} · {title} {k}" in bank.bank:
        k += 1
    return f"{character} · {title} {k}"


def save_voice(bank, scorer, name, made, spec, narrator=None):
    """Put a designed voice in the bank: clips measured and levelled, its card, the anchor as its standing clip. A voice
    of the same name designed before is replaced (and lines made from its clips are made again)."""
    import numpy as np

    from kakapo.emotion import NAME
    from kakapo.pipeline.addvoice import apply_gain, measure, voice_card, voice_gain
    from kakapo.tts.base import portable

    if name in bank.custom_voices:
        bank.remove_custom_voice(name)
    folder = bank.voice_dir(name)
    os.makedirs(folder, exist_ok=True)
    refs = []
    for c in made["clips"]:
        cid = "designed_" + hashlib.sha1(f"{name}|{c['kind']}|{c['mood']}|{c['text']}".encode()).hexdigest()[:12]
        dst = os.path.join(folder, cid + ".wav")
        shutil.move(c["path"], dst)
        import soundfile as sf

        s = c["scores"]
        refs.append({"id": cid, "audio": portable(dst, bank.root), "text": c["text"], "dur": round(sf.info(dst).duration, 2), "src": f"designed {c['kind']}",
                     "emotion": c["mood"], "emotion_scores": s, "emotion_abs": max(s, key=s.get), "emotion_model": NAME})
    # how strongly each mood clip has its mood, as the bank's clips are scored (pipeline/moods.py): z against the voice's clips
    S = {m: np.array([r["emotion_scores"].get(m, 0.0) for r in refs]) for m in MOODS}
    for r in refs:
        m = r["emotion"]
        r["emotion_score"] = round(float((r["emotion_scores"].get(m, 0.0) - S[m].mean()) / (S[m].std() + 1e-3)), 2) if m in S else 0
    files = [os.path.join(bank.root, r["audio"]) for r in refs]
    g = voice_gain(files)
    if g:
        for f in files:
            apply_gain(f, g)
    measure(refs, bank.root, scorer)
    for r in refs:
        r["level_db"] = g
    prof = spec.get("profile") or {}
    card = voice_card(refs, bank.bank, prof.get("gender") or "不明", prof.get("age") or "不明", prof.get("identity") or "", narrator)
    card["profile"] = {**card["profile"], **{k: v for k, v in prof.items() if v}}
    card["designed"] = {"model": made.get("model") or "unknown", "description": made["description"], "seed": made.get("seed", SEED), "anchor": refs[0]["id"], "book": spec.get("book"),
                        "title": spec.get("title"), "character": spec["character"], "extra": spec.get("extra"), "lang": spec["lang"],
                        "flag": made["flag"], "moods": made["moods"], "made": time.strftime("%Y-%m-%d")}
    bank.add_custom_clips(name, refs, card)
    bank.set_standing(name, refs[0]["id"])
    return {"voice": name, "clips": len(refs), "moods": made["moods"], "flag": made["flag"], "description": made["description"], "checks": made["checks"]}


# ---------------- mood clips for a voice that has none of a mood (a recorded voice)
HUMAN_SIM = 0.75  # a recorded voice's mood clips stay this near its calm clips (CAM++): directed clips measured 0.64-0.86
# to their reference, and at the low end it is another person speaking; a designed voice's are held to MOOD_SIM (0.70)
HAVE_MOOD = 2  # a voice with this many of its own clips of a mood keeps them: none are made for it


def creator(designer):
    """Identify the worker that made the take, never a later default or the user's current selection."""
    return designer.plugin().id if hasattr(designer, "plugin") else "unknown"


def made_clip(r):
    """Only generated mood clips can be replaced. Pre-marker clips used the bundled model's catalogue ID."""
    return bool(r.get("made") and r.get("made_for") == "mood") or r.get("made") == config.BREEZE


def voice_moods(voice, moods=None, bank=None, breeze=None, scorer=None, progress=lambda frac, msg, **take: None, log=print):
    """Mood clips for a voice of the bank (recorded, uploaded or designed), made by the design worker in direction mode from its
    standing clip, for the moods it has fewer than HAVE_MOOD clips of (a designed voice: the moods its design missed): a speech model then speaks its angry lines from an angry
    clip of it (VoiceBank.mood_ref). Held to HUMAN_SIM to the voice's calm clips, at its own loudness, marked `made` and
    kept beside its own clips; made again, the old ones go. Returns {voice, clips, moods, kept_own}."""
    import collections

    import numpy as np

    from kakapo.emotion import NAME
    from kakapo.pipeline.addvoice import apply_gain, measure
    from kakapo.speech_models import Scorer
    from kakapo.tts.base import VoiceBank, portable

    bank = bank or VoiceBank()
    refs = bank.bank.get(voice)
    if not refs:
        raise ValueError(f"no voice {voice!r} in the bank")
    stand = bank.pick_ref(voice)
    if not str(stand.get("text") or "").strip():
        raise ValueError(f"{voice}'s standing clip has no words: choose another under its clips")
    own = [r for r in refs if not made_clip(r)]
    have = collections.Counter(r.get("emotion") for r in own)
    wanted = [m for m in (moods or MOODS) if m in MOODS and have[m] < HAVE_MOOD]
    kept_own = {m: have[m] for m in MOODS if have[m] >= HAVE_MOOD}
    if not wanted:
        return {"voice": voice, "clips": 0, "moods": {}, "kept_own": kept_own}
    scorer = scorer or Scorer(asr=False)
    path = lambda r: os.path.join(bank.root, r["audio"])  # noqa: E731
    calm = [r for r in own if r.get("emotion") == "neutral"][:12] or [stand]
    a = _unit(np.mean([_unit(scorer.emb(path(r))) for r in calm], axis=0))
    scores = [r.get("emotion_scores") or scorer.emotions(path(r)) for r in calm]
    base = {m: float(np.mean([x.get(m, 0.0) for x in scores])) for m in MOODS}
    own_breeze = breeze is None
    breeze = breeze or Breeze()
    lang = lang_of([stand["text"]])
    if spoken := detect(stand["text"]):
        lang, _, _, texts, _ = spoken_texts({"lang": lang, "spoken": spoken, "lines": []}, breeze)
    else:
        texts = {m: mood_texts([], m, lang) for m in MOODS}
    work = tempfile.mkdtemp(prefix="moods_", dir=bank.custom)
    try:
        designed_ = any(str(r.get("src", "")).startswith("designed") for r in own)  # a designed voice's own anchor: its own bar
        clips, kept = make_moods(path(stand), stand["text"], a, base, wanted, texts, breeze, scorer, lang, work, progress,
                                 min_sim=None if designed_ else HUMAN_SIM)
        model = creator(breeze)
        old = [r for r in refs if made_clip(r)]  # made again: the old ones go
        if old:
            ids = {r["id"] for r in old}
            bank._change_custom(lambda v: v.__setitem__(voice, [r for r in v.get(voice, []) if r["id"] not in ids]))
            bank.forget_clips([r["audio"] for r in old])
            for r in old:
                if os.path.isfile(path(r)) and os.path.realpath(path(r)).startswith(os.path.realpath(bank.custom) + os.sep):
                    os.remove(path(r))
        folder = bank.voice_dir(voice)
        os.makedirs(folder, exist_ok=True)
        new = []
        import soundfile as sf

        for c in clips:
            cid = "made_" + hashlib.sha1(f"{voice}|{c['mood']}|{c['text']}".encode()).hexdigest()[:12]
            dst = os.path.join(folder, cid + ".wav")
            shutil.move(c["path"], dst)
            sc = c["scores"]
            new.append({"id": cid, "audio": portable(dst, bank.root), "text": c["text"], "dur": round(sf.info(dst).duration, 2), "src": f"{model} direction",
                        "made": model, "made_for": "mood", "emotion": c["mood"], "emotion_scores": sc, "emotion_abs": max(sc, key=sc.get), "emotion_model": NAME,
                        "emotion_score": round(c["lift"] / 0.1, 2)})
        if new:
            measure(new, bank.root, scorer)
            loud = [r["loud"] for r in own if r.get("emotion") == "neutral" and r.get("loud") is not None] or [r["loud"] for r in own if r.get("loud") is not None]
            g = round(float(np.median(loud) - np.median([r["loud"] for r in new])), 1) if loud else 0.0  # at the voice's own loudness
            for r, c in zip(new, clips):
                if abs(g) >= 0.5:
                    apply_gain(path(r), g)
                    r["loud"] = round(r["loud"] + g, 1)
                r["own_sim"] = c["sim"]  # how near the voice, as its own clips' own_sim
            bank.add_custom_clips(voice, new)
        log(f"{voice}: {len(new)} mood clips made {kept}" + (f"; its own clips kept for {kept_own}" if kept_own else ""))
        return {"voice": voice, "clips": len(new), "moods": kept, "kept_own": kept_own}
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if own_breeze:
            breeze.close()


def voice_embs(bank, scorer, voices):
    """{voice: unit CAM++ embedding of its standing clip} for the voices a new design must not sound like."""
    out = {}
    for v in voices:
        r = bank.pick_ref(v) if v in bank.bank else None
        p = os.path.join(bank.root, r["audio"]) if r else None
        if p and os.path.isfile(p):
            out[v] = scorer.emb(p)
    return out


def design_all(specs, bank=None, breeze=None, scorer=None, log=print):
    """Design every voice of `specs` in one Breeze session. Each spec: {character, description, profile, lines, lang,
    moods, book, title, extra, name (optional), avoid [voices it must not sound like]}. Returns the saved voices; a
    voice that fails is reported in its place as {character, error}."""
    from kakapo.speech_models import Scorer
    from kakapo.tts.base import VoiceBank

    bank = bank or VoiceBank()
    scorer = scorer or Scorer(asr=False)
    own = breeze is None
    breeze = breeze or Breeze()
    narrator = bank.narrator()
    out, made_embs = [], {}
    try:
        for k, spec in enumerate(specs):
            span = (k / len(specs), (k + 1) / len(specs))
            if spec.get("moods_for"):  # mood clips for a voice of the bank, not a new voice
                v = spec["moods_for"]
                step = lambda frac, msg, **take: emit(stage=f"mood clips of {v}", frac=round(span[0] + frac * (span[1] - span[0]), 3), msg=msg, voice=v, **take)  # noqa: E731
                try:
                    out.append({"moods_for": v, **voice_moods(v, spec.get("moods"), bank, breeze, scorer, step, log)})
                except Exception as ex:
                    log(f"mood clips of {v} failed: {ex}")
                    out.append({"moods_for": v, "error": str(ex)})
                continue
            cards = _cards(bank)
            name = spec.get("name") or voice_name(bank, cards, spec["character"], spec.get("title") or "", spec.get("book"), bool(spec.get("extra")))
            step = lambda frac, msg, **take: emit(stage=f"designing {name}", frac=round(span[0] + frac * (span[1] - span[0]), 3), msg=msg, voice=name, **take)  # noqa: E731
            step(0.0, spec["description"])
            avoid = [v for v in dict.fromkeys(list(spec.get("avoid") or []) + ([narrator] if narrator else [])) if v != name]
            work = tempfile.mkdtemp(prefix="design_", dir=bank.custom)
            try:  # a model that cannot run here fails this voice with the user's sentence (speech_models.Unready)
                others = {**voice_embs(bank, scorer, avoid), **{v: e for v, e in made_embs.items() if v != name}}
                made = design_voice(spec, breeze, scorer, others, work, step)
                res = save_voice(bank, scorer, name, made, spec, narrator if narrator != name else None)
                made_embs[name] = made["anchor"]["emb"]
                log(f"designed {name}: {res['clips']} clips, moods {res['moods']}" + (f"; flagged: {', '.join(res['flag'])}" if res["flag"] else ""))
                out.append({"character": spec["character"], **res})
            except Exception as ex:
                log(f"design of {spec['character']} failed: {ex}")
                out.append({"character": spec["character"], "error": str(ex)})
            finally:
                shutil.rmtree(work, ignore_errors=True)
    finally:
        if own:
            breeze.close()
    return out


def _cards(bank):
    from kakapo import script

    return script.read_cards(bank.card_files())


# ---------------- what the book says about a character
def main_voices(book, counts, character):
    """Voices this character must sound distinct from, under the book's casting choices."""
    from kakapo.casting.cast import is_main

    return [v for c, v in book.get("characters", {}).items()
            if c != character and is_main(c, counts.get(c, 0), book.get("casting_options"))]


def book_evidence(shelf, bid, character, own_k=20, mention_k=40):
    """From the whole book, without reading it to the LLM: the character's lines split so far ([{text, mood}], every
    chapter), and up to mention_k sentences of the book's text that name them, spread over the book."""
    from kakapo import script

    book = shelf.get(bid)
    own, mentions = [], []
    for c in book["chapters"]:
        if not c.get("include", True):
            continue
        st = shelf.state(bid, c["n"])
        own += [{"text": x["text"], "mood": x.get("mood")} for x in st.get("lines") or [] if x.get("label") == character]
        try:
            text = shelf.text(bid, c["n"])
        except (KeyError, OSError):
            continue
        if character in text:
            mentions += [s for s in script.sentences(text, " " in text.strip()[:400]) if character in s]
    return own, spread(mentions, mention_k)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kakapo design", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--book", help="the id of a book opened in the studio (studio/books/<id>)")
    ap.add_argument("--character", help="the book's character to design a voice for")
    ap.add_argument("--name", help="the voice's name (default: the character's; a voice not tied to a book needs one)")
    ap.add_argument("--description", help="the voice's description (default: written by the chat model from the character's profile)")
    ap.add_argument("--gender", choices=["男", "女"], help="the voice's gender (a voice not tied to a book)")
    ap.add_argument("--age", choices=["儿童", "青年", "中年", "老年"], help="its age band")
    ap.add_argument("--lang", choices=["en", "zh"], help="the language of its clips (default: the book's)")
    ap.add_argument("--moods-for", metavar="VOICE", help="make mood clips for a voice of the bank (one you recorded or uploaded) from its standing clip, "
                    "for the moods it has fewer than two clips of")
    ap.add_argument("--spec", help="JSON file: a list of voices to design ({character, description, profile, lines, lang, moods, book, title, extra, name, avoid})")
    args = ap.parse_args(argv)
    config.enter_workspace()
    from kakapo.speech_models import Unready

    designer = Breeze()
    try:
        designer.plugin()
    except Unready as exc:
        print(f"error: {exc}", file=sys.stderr, flush=True)
        return 2
    if args.moods_for:
        specs = [{"moods_for": args.moods_for}]
    elif args.spec:
        with open(args.spec) as f:
            specs = json.load(f)
    elif args.book and args.character:
        from kakapo import books, llm
        from kakapo.casting.cast import profile_of

        shelf = books.Shelf(config.workspace())
        book = shelf.get(args.book)
        own, mentions = book_evidence(shelf, args.book, args.character)
        lang = args.lang or lang_of([x["text"] for x in own] + mentions[:10] or [shelf.text(args.book, book["chapters"][0]["n"])[:500]])
        llm.ensure()
        prof = profile_of(args.character, [x["text"] for x in own], mentions)
        desc = args.description or describe(args.character, prof, [x["text"] for x in own], lang)
        llm.unload()
        text = " ".join([x["text"] for x in own] + mentions[:10])
        spoken = args.lang or resolve(text, book_hint(text, shelf.voice_lang(args.book)), default=lang)
        print(f"{args.character}: {prof}\ndescription: {desc}", flush=True)
        avoid = main_voices(book, shelf.character_counts(args.book), args.character)
        specs = [{"character": args.character, "description": desc, "profile": prof, "lines": own, "lang": lang, "spoken": spoken,
                  "moods": moods_of(own) if own else None, "book": args.book, "title": book["title"], "name": args.name, "avoid": avoid}]
    elif args.name and args.description:
        prof = {"gender": args.gender or "不明", "age": args.age or "不明"}
        specs = [{"character": args.name, "name": args.name, "description": args.description, "profile": prof, "lines": [], "lang": args.lang or lang_of([args.description])}]
    else:
        ap.error("give --book and --character, or --name and --description, or --spec")
    try:
        out = design_all(specs, breeze=designer)
    finally:
        designer.close()
    emit(done=True, voices=out)
    for r in out:
        if "moods_for" in r:
            print(f"{r['moods_for']}: " + (f"error: {r['error']}" if r.get("error") else f"{r['clips']} mood clips made {r['moods']}"), flush=True)
            continue
        print(f"{r['character']}: " + (f"error: {r['error']}" if r.get("error") else
                                       f"voice {r['voice']}, {r['clips']} clips, moods {r['moods']}" + (f", flagged: {', '.join(r['flag'])}" if r["flag"] else "")), flush=True)
    return 0 if all(not r.get("error") for r in out) else 1


if __name__ == "__main__":
    sys.exit(main())
