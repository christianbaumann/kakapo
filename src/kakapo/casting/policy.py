"""How a character is described and which voices may play them: named policies, chosen per book (casting_options "policy").

"open" (the default) describes a character in free words, says only what the text says, and lets the chat model judge
whether a voice suits them. No gender, age or language decides anything by itself.
"bands" is the earlier fixed rule, for a bank whose cards state both: a voice must have the character's gender and the
same or the next adult age band, and minor characters nothing fits share one designed extra per gender and age.

Another policy is a subclass of Open given to register(); cast.cast() asks it for everything that is a matter of taste.
"""
from kakapo import llm
from kakapo.casting.profile import PROFILE, PROFILE_ASK, brief

UNKNOWN = (None, "", "不明")
ADULT = ["青年", "中年", "老年"]
GENDER_EN = {"男": "male", "女": "female"}
AGE_EN = {"儿童": "child", "青年": "young", "中年": "middle-aged", "老年": "old"}
GENDER_ZH = {v: k for k, v in GENDER_EN.items()}
AGE_ZH = {v: k for k, v in AGE_EN.items()}
CARD_WORDS = {"gender": GENDER_ZH, "age": AGE_ZH}  # words that mean what a voice card already has a value for
OPEN = llm.obj({**{k: {"type": "string"} for k in ("gender", "age", "identity", "speech", "voice")},
                "personality": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
                "stated": {"type": "array", "items": {"type": "string", "enum": ["gender", "age"]}, "maxItems": 2}})


def gender_fits(a, b):
    return a in UNKNOWN or b in UNKNOWN or a == b


def age_fits(a, b):
    """Same band, or the next adult band; a child only fits a child (不明 fits anything)."""
    if a in UNKNOWN or b in UNKNOWN or a == b:
        return True
    if a not in ADULT or b not in ADULT:
        return False
    return abs(ADULT.index(a) - ADULT.index(b)) <= 1


def fits(card, prof):
    p = (card or {}).get("profile") or {}
    return gender_fits(p.get("gender"), prof.get("gender")) and age_fits(p.get("age"), prof.get("age"))


def guessed(prof):
    """Which of a profile's gender and age the text does not state (none for a profile that does not say)."""
    stated = prof.get("stated")
    return [k for k in ("gender", "age") if stated is not None and k not in stated and prof.get(k) not in UNKNOWN]


def card_value(key, word):
    """A gender or age in the voice cards' own value when they have one for it, else as it was said."""
    word = " ".join(str(word or "").split())[:100]
    return CARD_WORDS[key].get(word.lower(), word) if key in CARD_WORDS else word


def tell(prof):
    """A profile in plain words for a prompt, with what is not known left out."""
    said = {**{k: p for k, p in (prof or {}).items() if p not in UNKNOWN and k != "summary"}}
    for key, words in (("gender", GENDER_EN), ("age", AGE_EN)):
        if key in said:
            said[key] = words.get(said[key], said[key])
    said["personality"] = ", ".join(said.get("personality") or [])
    return "; ".join(f"{k}: {said[k]}" for k in ("gender", "age", "identity", "personality", "speech", "voice") if said.get(k)) or "nothing is known"


def heard(sound):
    """How a voice card's voice measures beside the narration voice, for a prompt."""
    s = sound or {}
    out = [f"{label} {s[k]}x the narrator's" for k, label in (("pitch_vs_narration", "pitch"), ("rate_vs_narration", "pace")) if s.get(k)]
    return ", ".join(out)


class Open:
    """Free descriptions, and the chat model's judgement of what suits a character."""
    judges = True  # rank() can say which of its voices suit the character

    def profile(self, character, own, about, ask=None):
        prompt = ("Describe a character of a story for someone who will choose the voice that plays them.\n"
                  "Use the language of the text. Say only what the text supports, and leave a field empty where it says nothing. Do not infer "
                  "gender or age from a name, an occupation or a manner of speaking.\n"
                  "identity: who they are. personality: up to four words. speech: how they talk. voice: what the text says of how their voice "
                  "sounds. stated: which of gender and age the text says outright.\n\n"
                  f"The character: “{character}”\n\nWhat they say:\n" + "\n".join("- " + s for s in own[:20])
                  + "\n\nWhat the text says of them:\n" + "\n".join("- " + s for s in about[:40]) + "\n\nAnswer with JSON only.")
        prof = dict((ask or llm.ask)(prompt, OPEN, max_tokens=400))
        return {**prof, **{k: card_value(k, prof.get(k)) for k in CARD_WORDS}}

    def pool(self, voices, cards, prof):
        """The voices worth ranking for a character."""
        return list(voices)

    def suits(self, card, prof):
        return True

    def rank(self, character, prof, cards, pool, wish, n, ask=None, judge=False):
        """{ranking, why} of the pool's best n voices; when asked to judge, with `suitable`: those of them that will do, and
        they come first."""
        menu = "\n".join(f"- {v}: {tell(cards[v].get('profile'))}" + (f"; {heard(cards[v].get('sound'))}" if heard(cards[v].get("sound")) else "") for v in pool)
        prompt = (f"Choose a voice for a character of an audiobook. Each voice is listed with the part it was recorded for and how it measures.\n"
                  f"The character “{character}”: {tell(prof)}\n" + (f"The producer asks for: {wish}\n" if wish else "") + f"\nThe voices:\n{menu}\n\n"
                  f"ranking: the {n} most suitable voices, best first. " + ("What the producer asks for goes before everything else. " if wish else "")
                  + "Judge the whole description. Treat what is not known as open, not as a reason against a voice.\nwhy: one short sentence on the first choice."
                  + (("\nsuitable: every voice of your ranking that " + ("sounds as the producer asks." if wish else
                      "can play this character. Leave one out only when something the text says of them speaks against it.")) if judge else "")
                  + "\nAnswer with JSON only.")
        res = (ask or llm.ask)(prompt, _ranking(pool, n, {"suitable": {"type": "array", "items": {"type": "string", "enum": list(pool)}, "maxItems": n}} if judge else {}),
                               max_tokens=300)
        if not judge:
            return res
        good = [v for v in res["ranking"] if v in (res.get("suitable") or ())]
        return {**res, "suitable": good, "ranking": [*good, *(v for v in res["ranking"] if v not in good)]}

    def unmet(self, prof, free=True):
        """Why no voice was chosen, for the note."""
        return "no voice of the bank suits this character"

    shares_extra = False  # a minor character nothing suits gets the closest voice, not a designed one


class Bands(Open):
    """Gender and age bands decide before the chat model does."""
    judges = False
    shares_extra = True

    def profile(self, character, own, about, ask=None):
        schema = llm.obj({**PROFILE["properties"], "stated": OPEN["properties"]["stated"]})
        return (ask or llm.ask)(
            f"下面是一部小说的片段。请据此描述人物“{character}”。\n{PROFILE_ASK}stated 列出原文明确写出的项（gender、age），推测的不列。\n\n【{character}说的话】\n"
            + "\n".join("- " + s for s in own[:20]) + f"\n\n【旁白提到{character}的句子】\n" + "\n".join("- " + s for s in about[:40]) + "\n\n只输出JSON。",
            schema, max_tokens=320)

    def pool(self, voices, cards, prof):
        """Those that fit; when none does, those that fit once what was only guessed counts as unknown."""
        found = [v for v in voices if fits(cards[v], prof)]
        if not found and guessed(prof):
            found = [v for v in voices if fits(cards[v], {**prof, **{k: "不明" for k in guessed(prof)}})]
        return found

    def suits(self, card, prof):
        return fits(card, prof)

    def rank(self, character, prof, cards, pool, wish, n, ask=None, judge=False):
        from kakapo.casting.cast import sound

        menu = "\n".join(f"- {v}：{brief(cards[v]['profile'])}；声音：{sound(cards[v]['sound'])}" for v in pool)
        prompt = (f"为有声书的新人物“{character}”从声音库选配音。每个声音列出它原本演播的角色的特点和声音特点。\n"
                  f"【新人物】{brief(prof)}\n" + (f"【制作人对这个声音的要求】{wish}\n" if wish else "") + f"【声音库】\n{menu}\n\n按合适程度排出{n}个声音："
                  + ("先看制作人的要求，" if wish else "先看") + "性别和年龄段，再看性格和说话方式。"
                  "只输出JSON：ranking 为声音名称，why 一句话说明第一选择（不超过20字）" + ("，meets 第一选择是否符合制作人的要求。" if judge else "。"))
        res = (ask or llm.ask)(prompt, _ranking(pool, n, {"meets": {"type": "string", "enum": ["yes", "no"]}} if judge else {}), max_tokens=200)
        return {**res, "suitable": [] if res.get("meets") == "no" else list(res["ranking"])} if judge else res

    def unmet(self, prof, free=True):
        """What no voice of the bank was: "no free female child voice"."""
        words = [GENDER_EN.get(prof.get("gender"), ""), AGE_EN.get(prof.get("age"), "")]
        return "no " + " ".join(w for w in ["free" if free else ""] + words if w) + " voice"


def _ranking(pool, n, more):
    return llm.obj({"ranking": {"type": "array", "items": {"type": "string", "enum": list(pool)}, "minItems": n, "maxItems": n}, "why": {"type": "string"}, **more})


DEFAULT = "open"
POLICIES = {}


def register(name, policy):
    """Offer a policy under a name that a book's casting_options can choose."""
    POLICIES[name] = policy


def get(name=None):
    try:
        return POLICIES[name or DEFAULT]
    except KeyError:
        raise ValueError(f"unknown casting policy {name!r}: choose one of {', '.join(sorted(POLICIES))}") from None


register("open", Open())
register("bands", Bands())
