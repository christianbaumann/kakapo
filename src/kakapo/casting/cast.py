"""Automatic casting: give every character of a new text that has no voice of its own a fitting voice from the bank.

1. Profile (LLM): what the text says of the character, from their lines and the narration that mentions them. A book job
   gives the lines and mentions from the whole book (every chapter split so far, and up to 40 sentences of its text that
   name the character), so a character is known by more than the chapter they first speak in.
2. Ranking (LLM): the best bank voices for that profile (up to six, best first), by the voice cards (casting/cards.py), with a reason.
3. Assignment (no LLM): characters with more lines choose first; a voice whose own character appears in this text, or that another
   new character already took, is skipped when a lower-ranked choice is free, so people in the same scene sound different.
The narration voice is never given to a character.

What makes a voice suitable is the casting policy's (casting/policy.py): "open" lets the chat model judge free
descriptions, "bands" requires the character's gender and an age band. A book chooses one in its casting_options.

With fit rules (a book whose casting is "fit" or "design", books.py) "nothing suits" has a meaning. A main character
(MAIN_LINES or more lines in the book, unless the options say otherwise) also needs a voice that is free: not the
narration voice, not another main character's in the book, and not speaking in this text. When there is none, they are
designed a voice of their own (casting/design.py); a minor character gets the closest voice, or the policy's shared extra
(both designs only when a design model is ready; else the best of every voice, and the note says so). A job that designs
only for the bigger parts (design_lines: the iPhone's) gives a character with fewer lines the closest voice.

What the user says goes before all of this: options() (the policy, which characters are main ones, whether minor ones may
share a voice, who a character is) and requests() (the voices and the sound a brief asks for).

Results are kept in the voice bank's cast_map.json (studio/custom/ for the
default bank), so a character keeps its voice in later chapters; anything already there (including a manual choice) is left alone unless --recast.
Usage: kakapo cast deliverables/chapter_lines.json [--recast] [--keep_llm]
"""
import argparse
import collections
import json
import os
import re
import time

from kakapo import config, llm
from kakapo.casting import policy as policies
from kakapo.casting.policy import AGE_EN, AGE_ZH, GENDER_EN, GENDER_ZH, UNKNOWN, age_fits, card_value, fits, gender_fits, guessed, tell  # noqa: F401

RANKED = 6  # voices ranked per character: enough that a free one is left when the best choices already speak in the text
MAIN_LINES = 3  # lines in the book that make a main character (fewer: a minor one, who may share a voice)


def sound(s):
    """How a voice card's voice sounds, in words for the casting prompt (an uploaded voice may lack the ratios)."""
    out = [f"音调为旁白的{s['pitch_vs_narration']}倍" if s.get("pitch_vs_narration") else "",
           f"语速为{s['rate_vs_narration']}倍" if s.get("rate_vs_narration") else "", f"参考片段{s.get('clips', 0)}条"]
    return "，".join(x for x in out if x)


def options(given=None, saved=False):
    """A book's casting options, checked and complete: policy (a name of casting/policy.py), main_lines (lines that make a main character), share_minor (minor
    characters may share a voice), importance ({character: "main" | "minor"}, whatever their lines) and profiles
    ({character: {gender, age, identity, speech, voice}}, in place of what the LLM reads; the policy "bands" takes only the
    voice cards' genders and ages). saved: read from a book, not given now: a policy that is no longer registered (its
    plugin is gone) is the default one instead of an error, so the book still opens and casts."""
    given = dict(given or {})
    if unknown := set(given) - {"policy", "main_lines", "share_minor", "importance", "profiles"}:
        raise ValueError(f"unknown casting options: {', '.join(sorted(unknown))}")
    lines, share = given.get("main_lines", MAIN_LINES), given.get("share_minor", True)
    if isinstance(lines, bool) or not isinstance(lines, int) or not 1 <= lines <= 1000 or not isinstance(share, bool):
        raise ValueError("main_lines must be 1 to 1000, and share_minor true or false")
    name = given.get("policy") or policies.DEFAULT
    if saved and name not in policies.POLICIES:
        name = policies.DEFAULT
    policies.get(name)
    importance, profiles = {}, {}
    for c, v in dict(given.get("importance") or {}).items():
        if v not in ("main", "minor"):
            raise ValueError('a character\'s importance is "main" or "minor"')
        importance[str(c)] = v
    for c, p in dict(given.get("profiles") or {}).items():
        if not isinstance(p, dict) or set(p) - {"gender", "age", "identity", "speech", "voice"} or not all(v is None or isinstance(v, str) for v in p.values()):
            raise ValueError(f"describe {c} with gender, age, identity, speech and voice, each in words")
        said = {k: card_value(k, v) for k, v in p.items() if v and v.strip()}
        if name == "bands" and (said.get("gender") not in (None, "不明", *GENDER_EN) or said.get("age") not in (None, "不明", *AGE_EN)):
            raise ValueError(f"choose {c}'s gender and age from those of the voice cards")
        profiles[str(c)] = said
    return {"policy": name, "main_lines": lines, "share_minor": share, "importance": importance, "profiles": profiles}


def is_main(c, lines, opts=None):
    """Whether a character with this many lines in the book is a main one: as the user says, else by their lines."""
    opts = opts or {}
    said = (opts.get("importance") or {}).get(c)
    return said == "main" if said else lines >= opts.get("main_lines", MAIN_LINES)


def mentioned(brief, voices):
    """The voices a text names, by their whole name or a word of it."""
    words = set(re.findall(r"\w+", brief.casefold()))
    return [v for v in voices if v.casefold() in brief.casefold() or any(len(w) > 1 and w in words for w in re.findall(r"\w+", v.casefold()))]


REQUESTS = """A producer wrote this brief for an audiobook. Report only what it says about who speaks with which voice. Do not choose voices yourself.

The brief:
{brief}

The speakers (N is the narration, the others are characters):
{names}

The voices the brief may be naming: {voices}

For each speaker, set voice to the voice from the list that the producer chose, or "none".
Set wish to the producer's own words describing how that speaker should sound, or "".
Use "none" and "" for speakers the producer did not mention.
everyone: how it says every character's voice should sound, else ""."""


def requests(brief, names, voices, ask=None):
    """What a brief asks for in the casting: {speaker: {"voice"?, "wish"?}} for those it speaks of. names: the speakers
    (NARRATOR for the narration); voices: the bank's. Only a voice the brief names can be an answer. ask: the chat model
    to use (llm.ask's arguments; None: the one Studio uses)."""
    brief, named = str(brief or "").strip(), mentioned(str(brief or ""), voices)
    if not brief or not names:
        return {}
    codes = {("N" if c == "NARRATOR" else f"C{i}"): c for i, c in enumerate(names, 1)}
    row = llm.obj({"voice": {"type": "string", "enum": ["none", *named]}, "wish": {"type": "string"}})
    res = (ask or llm.ask)(REQUESTS.format(brief=brief, names="\n".join(f"{k}: {'the narrator' if k == 'N' else c}" for k, c in codes.items()),
                                  voices=", ".join(named) or "(none)"),
                  llm.obj({**{k: row for k in codes}, "everyone": {"type": "string"}}), max_tokens=100 + 60 * len(codes))
    everyone, out = _wish(res.get("everyone")), {}
    for k, c in codes.items():
        a = res.get(k) if isinstance(res.get(k), dict) else {}
        voice = a.get("voice") if a.get("voice") in named else None
        wish = "; ".join(x for x in (_wish(a.get("wish")), everyone if c != "NARRATOR" else "") if x)
        if voice or wish:
            out[c] = {**({"voice": voice} if voice else {}), **({"wish": wish} if wish else {})}
    return out


def _wish(x):
    x = " ".join(str(x or "").split())
    return "" if x.lower() in ("", "none", "n/a", "无") else x[:300]


def closest(wish, cards, ask=None):
    """The voice of these cards that sounds most like a wish, with the reason; None when there is none to choose from."""
    if not cards:
        return None
    res = (ask or llm.ask)("Choose the audiobook voice that is closest to this wish.\n" + f"The wish: {wish}\n\nThe voices:\n"
                  + "\n".join(f"- {v}: {tell(c.get('profile'))}; {policies.heard(c.get('sound'))}" for v, c in cards.items()),
                  llm.obj({"voice": {"type": "string", "enum": list(cards)}, "why": {"type": "string"}}), max_tokens=120)
    return {"voice": res["voice"], "why": res.get("why", "")} if res.get("voice") in cards else None


def by_profile(profiles, cards, taken=(), counts=None):
    """Cast characters whose gender and age are already known (a template says who its speakers are), with no LLM.
    profiles: {character: {gender: "male" | "female", age: "child" | "young" | "middle-aged" | "old"}}; cards: the voices
    that may be chosen (as for cast); taken: voices that already speak for someone else here. A character with more lines
    chooses first (counts: {character: lines}); each gets a free voice that fits (module text): one of the same age band
    before the next band, one whose card gives the gender before one that does not, then by name. A character no free
    voice fits gets none: a woman is not given a man's voice to fill a gap. Returns ({character: {voice, reason, note}},
    [characters left without a voice])."""
    taken, out, left = set(taken), {}, []
    order = sorted(profiles, key=lambda c: (-(counts or {}).get(c, 0), c))
    for c in order:
        prof = {"gender": GENDER_ZH.get(profiles[c].get("gender"), "不明"), "age": AGE_ZH.get(profiles[c].get("age"), "不明")}
        free = [v for v, card in cards.items() if v not in taken and not card.get("reserved") and fits(card, prof)]
        if not free:
            left.append(c)
            continue
        card = lambda v: (cards[v] or {}).get("profile") or {}  # noqa: E731
        voice = min(free, key=lambda v: (card(v).get("age") != prof["age"], card(v).get("gender") != prof["gender"], v))
        taken.add(voice)
        words = " ".join(w for w in (profiles[c].get("age"), profiles[c].get("gender")) if w)
        out[c] = {"voice": voice, "reason": f"a {words} voice, as the template describes {c}", "note": ""}
    return out, left


def profile_of(c, own, about, ask=None, policy=None):
    """The LLM's profile of character c from their lines and sentences that mention them, as the casting policy asks for it,
    with `stated`: which of gender and age the text says outright."""
    return policies.get(policy).profile(c, own, about, ask)


def cast(lines, cards, known=None, recast=False, log=print, only=None, rules=False, design=False, evidence=None, counts=None, reserved=(),
         design_lines=None, wishes=None, opts=None, reader=None, parallel=None):
    """lines: [{label, voice, text}] of the new text. Returns {character: {voice, profile, ranking, reason}} for characters without a bank voice.
    cards: the voices that may be chosen. only: the characters to cast (default: every character without a card of its own).
    rules: only voices the policy admits are ranked (module text). design: a voice can be designed when none fits (Breeze TTS 2 is
    installed; "always": for every main character, fitting or not); then such a character's answer has voice None and
    "design": "main" (a voice of their own) or "extra" (the policy's shared extra). evidence: {character: (own lines, sentences naming them)} from the whole book,
    in place of this text's. counts: {character: lines in the whole book} (default: in this text). reserved: the voices of
    the book's other main characters (a main character is not given one, while another is left). design_lines: a character
    with fewer lines in the book is never designed a voice (nor the shared extra): they get the closest voice there is.
    wishes: {character: how the user wants them to sound}, before what the text suggests. opts: options(). An answer has
    `uncertain` when the character's gender or age is only inferred. reader, parallel: the chat model to ask, and how many
    requests it takes at once (None: the one Studio uses)."""
    reader = reader or llm.ask
    wishes, opts = wishes or {}, options(opts, saved=True)
    policy = policies.get(opts["policy"])
    known = dict(known or {})
    count = collections.Counter(l.get("label") or l["voice"] for l in lines)
    wanted = (lambda c: c in only) if only is not None else (lambda c: c not in cards and c != "NARRATOR")
    new = [c for c, _ in count.most_common() if wanted(c) and (recast or c not in known)]
    present = {c for c in count if c in cards and c != "NARRATOR"}  # bank characters that speak in this text keep their own voice
    taken = {m["voice"] for c, m in known.items() if c in count and c not in new}
    names = [v for v, c in cards.items() if not c.get("reserved")]

    reserved = set(reserved)
    main = lambda c: is_main(c, (counts or {}).get(c, count[c]), opts) or not opts["share_minor"]  # noqa: E731  (a voice of their own)
    few = lambda c: bool(design_lines) and (counts or {}).get(c, count[c]) < design_lines and opts["importance"].get(c) != "main"  # noqa: E731  (not designed: the closest voice)

    def ask(c):  # the character's profile, then the voices that fit it: neither depends on another character's answer
        if evidence and c in evidence:
            own, about = evidence[c]
        else:
            own = [l["text"] for l in lines if (l.get("label") or l["voice"]) == c]
            about = [l["text"] for l in lines if (l.get("label") or l["voice"]) == "NARRATOR" and c in l["text"]]
        prof = policy.profile(c, own, about, reader)
        if said := opts["profiles"].get(c):
            prof = {**prof, **said, **({"stated": [*prof["stated"], *said]} if prof.get("stated") is not None else {})}
        wish = wishes.get(c) or ""
        if rules and design == "always" and main(c) and not few(c):  # the book designs a voice for every main character
            return prof, None
        pool = names
        if rules:
            free = [v for v in names if not (main(c) and v in reserved)]
            pool = free if wish else policy.pool(free, cards, prof)  # a wish may well be against what the text suggests
            if not pool and few(c):  # not designed: another main character's voice that suits, rather than none
                pool = [v for v in names if policy.suits(cards[v], prof)]
            if not pool and (not design or few(c)):  # nothing fits and nothing is designed: every voice is ranked, as without the rules
                pool = names
        if not pool:
            return prof, None
        judge = bool(wish) or rules and policy.judges
        res = policy.rank(c, prof, cards, pool, wish, min(RANKED, len(pool)), reader, judge)
        if judge and not res["suitable"] and rules and design and main(c) and not few(c):
            return prof, None  # none suits: designed
        return prof, res

    out = {}
    for (prof, res), c in zip(llm.together(ask, new, parallel), new):  # asked several at once; a voice is given in the characters' order
        ranking = list(dict.fromkeys(res["ranking"])) if res else []
        free = [v for v in ranking if v not in present and v not in taken]
        good = (res or {}).get("suitable", ranking)
        if rules and good:
            free = [v for v in free if v in good]  # rather shared, or designed, than one that does not suit
        if rules and design and not few(c) and (not ranking or (main(c) and not free)):  # nothing fits: designed (main) or the extra (minor)
            kind = "main" if main(c) or not policy.shares_extra else "extra"
            why = "the book designs a voice for every main character" if design == "always" and kind == "main" else \
                "no voice sounds as the brief asks" if wishes.get(c) and not ranking else \
                policy.unmet(prof, free=kind == "main") + (" (the ones that fit already speak in this text)" if ranking else "")
            out[c] = {"voice": None, "design": kind, "profile": prof, "ranking": ranking, "reason": "", "lines": count[c], "note": why,
                      **({"wish": wishes[c]} if wishes.get(c) else {}), **({"uncertain": guessed(prof)} if guessed(prof) else {})}
            log(f"{c} ({count[c]} lines): {tell(prof)}\n   -> {'a designed voice' if kind == 'main' else 'the shared extra'}: {why}")
            continue
        voice = (free or ranking)[0]
        taken.add(voice)
        note = "shares this voice with another speaker of this text: none of the voices ranked is free" if not free else \
            "" if voice == ranking[0] else f"first choice {ranking[0]} is already speaking in this text"
        if wishes.get(c) and voice not in good:
            note = "no voice of the bank sounds as the brief asks; this is the closest" + (f" · {note}" if note else "")
        if wishes.get(c):
            pass  # chosen by the wish: the text's guess at gender and age has no say
        elif rules and voice not in good:
            note = policy.unmet(prof, free=False) + "; this is the closest" + ("" if design else ". Set up a voice design model in Models to create one.")
        elif rules and not design and not any(policy.suits(cards[v], prof) for v in ranking):
            note = policy.unmet(prof, free=False) + " fits. Set up a voice design model in Models to create one."
        elif rules and design and few(c) and (not free or (main(c) and voice in reserved) or not policy.suits(cards[voice], prof)):
            note = f"the closest voice: fewer than {design_lines} lines in the book, so none is designed"
        out[c] = {"voice": voice, "profile": prof, "ranking": ranking, "reason": res["why"], "lines": count[c], "note": note,
                  **({"uncertain": guessed(prof)} if guessed(prof) else {})}
        log(f"{c} ({count[c]} lines): {tell(prof)}\n   -> {voice}  (ranking {ranking}; {res['why']}){' · ' + note if note else ''}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kakapo cast", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lines", help="line list of the new text: [{label, voice, text}]")
    ap.add_argument("--recast", action="store_true", help="cast again even when the character already has a saved voice")
    ap.add_argument("--keep_llm", action="store_true", help="leave the LLM loaded (another LLM step follows)")
    args = ap.parse_args(argv)
    config.enter_workspace()
    config.require({args.lines: "the studio's split, or your own line list"})
    from kakapo.tts.base import VoiceBank

    bank = VoiceBank()
    cards = {}
    for path in bank.card_files():  # only voices of the bank in use, and never its narration voice
        if os.path.exists(path):
            cards.update({v: c for v, c in json.load(open(path)).items() if v in bank.bank and v != bank.narrator()})
    if not cards:
        raise SystemExit(f"the voice bank {bank.bank_name!r} has no voice cards: run `kakapo cards`, or add voices with a gender in the studio")
    MAP = bank.cast_map
    lines = json.load(open(args.lines))
    known = json.load(open(MAP)) if os.path.exists(MAP) else {}
    t0 = time.time()
    llm.ensure()
    res = cast(lines, cards, known, args.recast, lambda m: print(m, flush=True))
    known.update(res)
    os.makedirs(os.path.dirname(MAP), exist_ok=True)
    json.dump(known, open(MAP, "w"), ensure_ascii=False, indent=1)
    print(f"cast {len(res)} new characters in {time.time() - t0:.0f}s · {llm.STATS['calls']} LLM calls -> {os.path.relpath(MAP)}", flush=True)
    if not args.keep_llm:
        llm.unload()


if __name__ == "__main__":
    main()
