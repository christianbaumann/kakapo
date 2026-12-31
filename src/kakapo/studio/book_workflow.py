"""Connect the book runner to Studio services without HTTP request or response objects."""
import os
import threading

from kakapo import books, director, llm, script
from kakapo.language import book_hint
from kakapo.studio.narration import line_request
from kakapo.studio.voice_jobs import breeze_ready

SCRIPT_MODES = {"auto": None, "script": True, "prose": False}  # a book's text format, as script.split_text takes it
PREVIEW_LINES, PREVIEW_CHARS = 3, 300  # how much of a chapter is heard before it is read with one voice


def casting_of(book):
    """A book's casting (books.py): its own, else "fit" where voices can be designed, else "recorded"."""
    return book.get("casting") or ("fit" if breeze_ready() else "recorded")


def prompting(engine):
    """How the speech model's manifest asks to be told a delivery (director.words_form), None when it cannot be found."""
    try:
        return dict(engine.speech.find().manifest.op("speak/1").prompting)
    except Exception:
        return None


class BookWorkflow:
    """One chapter pipeline for automatic book jobs and the interactive chapter editor.

    The runner owns the queue. Line checks and export also serve manual edits, with the
    same checker, project store and feedback record as background generation.
    """

    def __init__(self, shelf, engine, plans, narration, voice_jobs, takes, *, checker, ensure_llm, story_of, batch_now, levels):
        self.shelf = shelf
        self.engine = engine
        self.plans = plans
        self.narration = narration
        self.voice_jobs = voice_jobs
        self.takes = takes
        self.checker = checker
        self.checker_lock = threading.Lock()
        self.ensure_llm = ensure_llm
        self.story_of = story_of
        self.levels = levels
        self.runner = books.Runner(
            shelf, self.split, narration.book_line, line_request, voices=self.voices, narrator=self.narrator,
            cast=self.cast, check=self if checker else None, export=self.export_book, direct_chapter=self.direct,
            speak_many=narration.book_batch, batch=batch_now, design=self.design, casting=casting_of, split_context=self.split_context,
            one_voice=self.one_voice, only_voice=self.fixed_voice,
            log=lambda m: print(m, flush=True))
        self.checks = books.LineChecks(shelf, self, log=lambda m: print(m, flush=True)) if checker else None

    def fixed_voice(self):
        """The voice of a speech model that has a single one of its own (its facts' `fixed_voice`), else None. It is not a
        voice of the bank, which may be empty, and is never kept as a character's voice."""
        return self.engine.speech.facts().get("fixed_voice")

    def voices(self):
        """The voices a chapter can be read in: the bank's, and the speech model's own when it has just one."""
        fixed = self.fixed_voice()
        return [*self.engine.bank, *([fixed] if fixed and fixed not in self.engine.bank else [])]

    def narrator(self):
        return self.fixed_voice() or self.engine.narrator()

    def close(self):
        """Stop scheduling new checks and let the current one finish before the host stops its pool."""
        self.runner.pause(stop_line=True)
        if self.checks:
            self.checks.close()
        with self.checker_lock:
            self.checker = None

    def checking(self, bid, n):
        # Personal chapters never implicitly start a speech recogniser.
        return self.checks.ask(bid, n) if self.checks and bid != books.OWN else 0

    def save_chapter(self, bid, n, edits, text=None):
        """Validate the whole edit before changing the source text, title or cast.

        Saving an older chapter must not undo a later casting decision. Only a
        change from this chapter's previous voice can replace a known voice.
        """
        lines = []
        for edit in edits:
            try:
                req = line_request(edit)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"a line's request is not valid: {exc}") from exc
            lines.append({**edit, "req": req, "key": books.line_key(req)})

        shelf = self.shelf
        voices, narr = set(self.engine.bank), self.engine.narrator()
        current = books.chapter_voices(lines, voices, narr)
        own = None
        with shelf.lock:
            before = books.chapter_voices(shelf.state(bid, n)["lines"], voices, narr)
            if bid == books.OWN and text is not None:
                first = lines[0].get("text") if lines else ""
                own = shelf.own_text(n, text[:200_000], first or "")
            snapshot = shelf.save_lines(bid, n, lines)
            known = shelf.get(bid)["characters"]
            changed = {c: v for c, v in current.items()
                       if v and known.get(c) != v and (known.get(c) not in voices or (c in before and before[c] != v))}
            if changed:
                known = shelf.update(bid, characters=changed)["characters"]
        result = {"keys": [x["key"] for x in lines], "ids": [x["id"] for x in snapshot["lines"]], "progress": shelf.progress(bid, n),
                  "characters": known, "checking": self.checking(bid, n)}
        if own:
            result["chapter"] = own
        return result

    def split_context(self, model):
        from kakapo import llm

        return self.engine.aliases(), model.identity if model is not None else llm.selection_identity()

    def split(self, text, known, partial, on_chunk, before="", *, brief="", model=None, project=None, script_mode="auto", directions="cue", rules=None):
        if not self.voices():
            raise RuntimeError("this voice bank has no voices yet: add one first")
        options = {"brief": brief, "ensure_llm": self.ensure_llm, "script": SCRIPT_MODES[script_mode],
                   "directions": directions, "rules": rules}
        if model is not None:
            options.update(ensure_llm=None, **self._reader(model, project)["cast"])
        return script.split_text(text, self.engine.bank, alias=self.engine.aliases(), **options,
                                 log=lambda m: print("book:", m, flush=True),
                                 narrator=self.narrator(), known=known, partial=partial, on_chunk=on_chunk, strict=True, before=before)

    def one_voice(self, text, narrator, *, script_mode="auto", directions="cue", rules=None):
        """A chapter's lines for one voice. The chat model is neither loaded nor asked (script.one_voice)."""
        return script.one_voice(text, narrator, script=SCRIPT_MODES[script_mode], directions=directions, rules=rules)

    def one_voice_passage(self, bid, n, narrator=None):
        """The start of a chapter as one voice would read it: the requests of its first lines, the ones a job would make,
        so that audio made to preview them is the job's as well. Nothing of the chapter is read or changed but its text."""
        shelf, runner = self.shelf, self.runner
        with shelf.lock:
            book, voice, text = shelf.get(bid), runner.narrator_of(bid, narrator), shelf.text(bid, n)
            lang = shelf.lang(bid, n)
        lines, _ = self.one_voice(text, voice, **runner.script_options(book))
        passage, chars = [], 0
        for line in lines[:PREVIEW_LINES]:
            if passage and chars + len(line["text"]) > PREVIEW_CHARS:
                break
            hint = book_hint(line["text"], lang) if lang else None
            passage.append(line_request(dict(line, lang=hint) if hint else line))
            chars += len(line["text"])
        return {"narrator": voice, "lines": len(lines), "passage": passage}

    @staticmethod
    def director_ready():
        """True when a chat model that can split, cast and direct a whole book is set up here. It may still have to load:
        asking loads nothing."""
        from kakapo.studio.conversation.director import project_scope

        return llm.ready() or llm.local_completion(project_scope(None)) is not None

    def casting_brief(self, brief, names, bid, *, model=None, project=None):
        """Runner's casting_brief: what the user's brief says of the speakers' voices (casting.cast.requests). A narrator
        it only describes, in a book that has none of its own yet, is the closest voice of the bank."""
        from kakapo.casting import cast

        reader = self._reader(model, project)
        if reader is None:
            return None
        asked = cast.requests(brief, names, list(self.engine.bank), **reader.get("ask", {}))
        told = asked.get("NARRATOR") or {}
        if told.get("wish") and not told.get("voice") and not self.shelf.get(bid).get("narrator"):
            cards = {v: c for v, c in script.read_cards(self.engine.card_files()).items()
                     if v in self.engine.bank and (c.get("designed") or {}).get("book") in (None, bid)}
            if found := cast.closest(told["wish"], cards, **reader.get("ask", {})):
                asked["NARRATOR"] = {**told, **found}
        return asked

    def _reader(self, model, project):
        """The chat model the split and casting steps ask: {} for Studio's own, {ask, cast} arguments for a production's chosen
        Director (never another model in its place), None when Studio's own is not ready."""
        if model is None:
            return {} if self.ensure_llm() else None
        from kakapo.studio.conversation.director import project_scope

        if not model.bind(project_scope(project)).available:
            raise ValueError("The chosen Director is unavailable for this chapter.")
        return {"ask": {"ask": model.structured}, "cast": {"reader": model.structured, "parallel": model.parallel_calls}}

    def direct(self, lines, nums, should_stop, bid=None, chapter=None, brief="", *, model=None):
        """The director on one passage of a chapter, for a book job: as /api/direct with the mode the speech model takes
        (its facts' `direct`: words, a real clip's delivery, or a mood by name). Without asking the chat model, every line
        is `outcome` "unsupported" when the speech model takes none of them: the lines are made as they are. None when there is no chat model. brief: how the
        user wants the whole performance to feel."""
        fx = self.engine.speech.facts()
        if "prompting" not in fx and (form := prompting(self.engine)) is not None:
            fx = {**fx, "prompting": form}
        mode = fx["direct"]
        if not mode:
            return {str(i): {"outcome": "unsupported", "why": "this speech model cannot be directed"} for i in nums}
        options = {}
        if model is None:
            if not self.ensure_llm():
                return None
            story = self.story_of(lines)
        else:
            # Bind before any summary or passage reaches the model. A queue may contain
            # chapters with different project policies, even within the same book.
            _, project = self.shelf._state_and_project(bid, chapter)
            if project is None or not model.bind(project).available:
                raise ValueError("The chosen Director is unavailable for this chapter.")
            story = self.story_of(lines, model=model)
            options = {"ask": model.structured, "parallel": model.parallel_calls}
        if bid and bid != books.OWN:
            from kakapo.book_memory import context
            story = context(story, self.shelf.get(bid), chapter, [lines[i - 1] for i in nums])
        return director.direct(lines, [nums], self.engine.bank, log=lambda m: print("book: direct:", m, flush=True), should_stop=should_stop,
                               mode=mode, story=story, sounds=None if mode == "clips" else director.sounds_for(fx["sounds"]), facts=fx, brief=brief, **options)

    def fit(self, bid, names, mode, design_lines=None):
        """casting.cast's fit arguments for a book: what the whole book says of each character, their lines in it, and
        the voices of its other main characters."""
        from kakapo.casting import design
        from kakapo.casting.cast import is_main

        book, counts = self.shelf.get(bid), self.shelf.character_counts(bid)
        opts = book.get("casting_options")
        evidence = {}
        for c in names:
            own, mentions = design.book_evidence(self.shelf, bid, c)
            evidence[c] = ([x["text"] for x in own], mentions)
        reserved = {v for c, v in book.get("characters", {}).items() if is_main(c, counts.get(c, 0), opts) and c not in names}
        can = breeze_ready()
        return {"rules": True, "design": ("always" if mode == "design" else True) if can else False, "evidence": evidence, "counts": dict(counts),
                "reserved": reserved, "design_lines": design_lines}

    def cast(self, lines, names, have, book=None, design_lines=None, wishes=None, *, model=None, project=None):
        """The characters new to the book (names) get a voice; have: the voices of the book's other characters, which
        are left as they are (the bank's saved choices, made for other texts, are not used for a book). With the book's
        casting "fit" or "design", a character no voice fits comes back as a request to design one ({design, profile, note}),
        unless they have fewer than design_lines lines in the book: then they get the closest voice. wishes: how the
        user's brief says a character should sound."""
        reader = self._reader(model, project)
        if reader is None:
            return {}
        own = self.shelf.get(book) if book else {}
        mode = casting_of(own) if book else "recorded"
        requests = {}
        asked = {k: v for k, v in (("wishes", wishes), ("opts", own.get("casting_options"))) if v}
        if own.get("narrator"):  # the voice that narrates this book speaks for no one else in it
            asked["pool"] = set(self.engine.bank) - {own["narrator"]}
        info, _ = script.cast_unknown(lines, self.engine.bank, self.engine.card_files(), None, log=lambda m: print("book:", m, flush=True),
                                      narrator=self.engine.narrator(), only=names, have=have, book=book,
                                      fit=self.fit(book, names, mode, design_lines) if mode != "recorded" else None, requests=requests,
                                      **asked, **reader.get("cast", {}))
        keep = ("design", "profile", "note", "wish", "uncertain")
        return {**{c: m["voice"] for c, m in info.items()}, **{c: {k: m[k] for k in keep if m.get(k)} for c, m in requests.items()}}

    def design_specs(self, bid, requests, *, model=None, project=None):
        """The voices to design for a book's requests ({character: {design, profile}}): a voice of their own for a main
        character (described by the chat model), the shared extra of their gender and age for a minor one (only once, and
        not when the bank has it). Returns (specs, {character: extra voice name})."""
        from kakapo.casting import design
        from kakapo.casting.cast import is_main
        from kakapo.language import book_hint, script_hint

        book, counts = self.shelf.get(bid), self.shelf.character_counts(bid)
        mains = [v for c, v in book.get("characters", {}).items() if is_main(c, counts.get(c, 0), book.get("casting_options"))]
        mains += [book["narrator"]] if book.get("narrator") else []
        specs, extras = [], {}
        for c, r in requests.items():
            prof = r.get("profile") or {}
            own, mentions = design.book_evidence(self.shelf, bid, c)
            texts = [x["text"] for x in own] + mentions[:10]
            lang = design.lang_of(texts)
            spoken = book_hint(" ".join(texts), self.shelf.lang(bid)) or script_hint(" ".join(texts), lang)  # no detection: no design model declares German
            if r.get("design") == "extra":
                name = design.extra_name(prof.get("gender"), prof.get("age"), lang)
                extras[c] = name
                if name not in self.engine.bank and all(sp.get("name") != name for sp in specs):  # (a character's spec has no name)
                    p = {"gender": prof.get("gender", "不明"), "age": prof.get("age", "不明")}
                    specs.append({"character": name, "name": name, "extra": True, "profile": p, "description": design.template(p, lang),
                                  "lines": [], "lang": lang, "spoken": spoken, "book": None, "avoid": mains})
                continue
            reader, wish = self._reader(model, project), r.get("wish") or ""
            if reader is None:
                desc, samples = f"{design.plain(c, prof)} {wish}".strip(), {}
            else:
                desc = design.describe(c, prof, [x["text"] for x in own], lang, wish=wish, **reader.get("ask", {}))
                samples = design.write_samples(spoken, **reader.get("ask", {}))
            specs.append({"character": c, "description": desc, "profile": prof, "uncertain": r.get("uncertain") or [], "wish": wish, "samples": samples,
                          "lines": own, "lang": lang, "spoken": spoken, "moods": design.moods_of(own) if own else None,
                          "book": bid, "title": book["title"], "avoid": mains})
        return specs, extras

    def design(self, bid, requests, progress, should_stop, *, model=None, project=None):
        """Runner's design: the requested voices designed, each the voice of its character in the book ({character: voice})."""
        specs, extras = self.design_specs(bid, requests, model=model, project=project)
        st = {"stage": "designing", "frac": 0.0, "msg": "", "log": []}
        out = {}
        if specs:
            done = threading.Event()

            def report():
                while not done.wait(1.0):
                    progress(int(st.get("frac", 0) * len(specs)), f"{st.get('stage', '')}: {st.get('msg', '')}"[:200])
            threading.Thread(target=report, daemon=True).start()
            try:
                res = self.voice_jobs.run_design(specs, st, should_stop)
            finally:
                done.set()
            for v in res.get("voices", []):
                if v.get("voice"):
                    out[v["character"]] = v["voice"]
                else:
                    print(f"book: design of {v.get('character')} failed: {v.get('error')}", flush=True)
        voices = set(self.engine.bank)
        out.update({c: name for c, name in extras.items() if name in voices})
        return {c: v for c, v in out.items() if c in requests}

    def check_line(self, path, line, bid, n):
        """Use the chapter's own policy and the same ready, local-only recognisers as Studio Review."""
        from kakapo.language import book_hint, resolve
        from kakapo.runtime.select import DETECT
        from kakapo.speech_models import Scorer, edit_rate, extra_heard
        from kakapo.spoken_words import comparison
        from kakapo.studio.listening import ListeningPass
        from kakapo.tts import lexicon

        req = line.get("req") or line
        text = req["text"]
        lang = resolve(text, req.get("lang"), line.get("lang"), book_hint(text, self.shelf.lang(bid, n)))
        audio = os.path.join(self.engine.root, path)
        details = {}
        with self.checker_lock:
            # A queued check can have passed the fast path while the app was closing.
            checker = self.checker
            if checker is None:
                return None
            if isinstance(checker, Scorer):
                project = self.shelf.chapters.find(bid, n)
                models = {}
                op = "transcribe/1"
                rows = ListeningPass(self.plans, project).run(
                    models, {}, op, [audio], [f"lang:{lang}" if lang else DETECT], step="judge", lang=lang, words=False)
                if not rows:
                    return None
                row = rows[0]
                heard = row.get("text") or " ".join(seg["text"].strip() for seg in row.get("segments") or [])
                details = {"model": models[op], "language": row.get("lang") or lang}
            else:
                # Injected legacy checkers have no capability metadata and only promise Mandarin.
                if lang != "zh":
                    return None
                heard = checker.transcribe(audio)
        said = lexicon.spoken(text, getattr(self.engine, "lexicon_path", None)) if lang == "zh" else text
        ref, hyp, unit = comparison(said, heard, lang)
        if not ref:
            return None
        extra = extra_heard(said, heard) if unit == "characters" else 0
        check = {"cer": round(edit_rate(ref, hyp), 3), "heard": heard, "extra": extra, "unit": unit, **details}
        self.takes.heard(path, check)
        return check

    def export_book(self, book, n, files=None, voices=None):  # the book job's Export step (books.Runner), which names the lines it made
        return self.export_chapter(book["id"], n, "book")["path"]

    def export_chapter(self, bid, n, by="page", *, mix="current", profile="standard"):
        """The chapter's MP3 (chapter_strip.export_chapter): the narration, with the chapter's own tracks mixed under it
        when they hold anything. The book job's Export step, the chapter's Export and Export Again all make it here, so
        the book has one current mix. An explicit narration copy is kept separately."""
        from kakapo.studio import chapter_strip

        r = chapter_strip.export_chapter(self.engine.root, bid, n, self.plans.store, self.engine.pace, self.engine.cache, self.levels, self.plans.registry.plugins(),
                                         log=lambda m: print(f"chapter export: {m}", flush=True), mix=mix, profile=profile)
        self.takes.kept(r["takes"], by, "chapter", r["title"], bid, r["chapter"])
        return r
