"""Reading a book with one voice: chosen by the user, kept with the chapter, never a fallback of a cast job, never asking a
chat model and never replacing the lines, direction or takes a chapter has."""
import json
import os
import time
from types import SimpleNamespace
from unittest import mock

from kakapo import books, script
from tests import test_books
from tests.helpers import WorkspaceCase
from tests.test_any_narrator import HEAD, add_plugin
from tests.test_books import BookApiCase, Stand, epub

PROSE = "The tide was out.\n\n“Are you coming?” Mara asked.\n\nNobody answered her."


def test_every_segment_is_the_narrators_and_no_model_is_asked():
    with mock.patch.object(script.llm, "together", side_effect=AssertionError("the chat model was asked")):
        lines, method = script.one_voice(PROSE, "Ann")
        usual, _ = script.split_text(PROSE, ["Ann", "Mara"], use_llm=False, narrator="Ann")
    assert method == "one_voice"
    assert [x["text"] for x in lines] == [x["text"] for x in usual]  # the usual segments: the text is cut the same way
    assert {(x["label"], x["voice"]) for x in lines} == {("NARRATOR", "Ann")}
    assert not any("unsure" in x for x in lines)
    assert any("unsure" in x for x in usual)  # what the rules alone would leave open


def test_a_script_is_read_without_its_speakers_names():
    lines, method = script.one_voice("Anna: Hello.\nBen: You are late.\nAnna: I know.", "Ann")
    assert method == "one_voice"
    assert [(x["label"], x["voice"], x["text"]) for x in lines] == [
        ("NARRATOR", "Ann", "Hello."), ("NARRATOR", "Ann", "You are late."), ("NARRATOR", "Ann", "I know.")]
    assert script.one_voice("  ", "Ann") == ([], "none")


class OneVoiceRunnerTest(WorkspaceCase):
    """The runner with stand-ins (tests/test_books.py), whose chat model, casting and director must not be reached."""

    def setUp(self):
        super().setUp()
        self.shelf, self.s = books.Shelf(self.ws), Stand(self.ws)
        self.bid = self.shelf.add(epub(self.ws), "b.epub")["id"]
        self.reached, self.exported = [], []
        self.addCleanup(lambda: (self.runner.pause(), self.wait()))

        def never(name):
            return lambda *a, **kw: self.reached.append(name)

        self.runner = books.Runner(self.shelf, self.split, self.s.speak, self.s.request, voices=lambda: ["N", "阿明"], narrator=lambda: "N",
                                   cast=never("cast"), direct=never("direct"), design=never("design"), casting=lambda book: "fit",
                                   export=lambda book, n, files, voices: self.exported.append((n, voices)), log=lambda m: None,
                                   one_voice=script.one_voice)

    wait = test_books.RunnerTest.wait

    def split(self, *args, **kwargs):
        self.reached.append("split")
        return self.s.split(*args, **kwargs)

    def read(self, chapters=(1,), steps=books.Runner.ONE_VOICE_STEPS, **kw):
        self.runner.start(self.bid, list(chapters), list(steps), reading=books.ONE_VOICE, **kw)
        return self.wait()

    def voices(self, n=1):
        return [(x["label"], x["voice"]) for x in self.shelf.view(self.bid, n)[0]]

    def test_a_book_is_read_without_a_chat_model(self):
        v = self.read([1, 2])
        self.assertEqual((v["state"], v["reading"], v["narrator"], self.reached), ("done", "one_voice", "N", []))
        for n in (1, 2):
            p = self.shelf.progress(self.bid, n)
            self.assertEqual((p["state"], p["one_voice"], p["split_partial"]), ("done", True, False))
            self.assertEqual(set(self.voices(n)), {("NARRATOR", "N")})
        self.assertEqual([n for n, _ in self.exported], [1, 2])
        self.assertEqual(self.shelf.get(self.bid)["characters"], {})

    def test_the_voice_is_the_one_asked_for_else_the_books_and_never_another(self):
        self.shelf.update(self.bid, narrator="阿明")
        self.assertEqual(self.read([1])["narrator"], "阿明")
        self.assertEqual(self.read([2], narrator="N")["narrator"], "N")
        self.assertEqual((set(self.voices(1)), set(self.voices(2))), ({("NARRATOR", "阿明")}, {("NARRATOR", "N")}))
        self.assertEqual(self.shelf.get(self.bid)["narrator"], "阿明")  # choosing a voice for a job does not set the book's
        self.shelf.reset(self.bid, 1)
        self.shelf.update(self.bid, narrator="gone")
        for voice in (None, "nobody"):
            with self.assertRaisesRegex(ValueError, "not in this voice bank"):
                self.read([1], narrator=voice)
        self.assertEqual(self.shelf.view(self.bid, 1)[0], [])

    def test_a_cast_chapter_is_refused_and_left_as_it_is(self):
        self.shelf.save_lines(self.bid, 2, [{"text": "“累了。”", "label": "老王", "voice": "阿明", "words": "tired", "sheet": {"n": 1}}])
        before = self.shelf.state(self.bid, 2)
        with self.assertRaisesRegex(ValueError, "Chapter 2 already has lines"):
            self.read([1, 2])
        self.assertEqual((self.shelf.view(self.bid, 1)[0], self.shelf.state(self.bid, 2)), ([], before))  # nothing was begun

    def test_lines_saved_while_the_job_waited_are_not_replaced(self):
        self.s.slow = 0.15
        self.runner.start(self.bid, [1, 2], ["split", "generate"], reading=books.ONE_VOICE)
        self.shelf.save_lines(self.bid, 2, [{"text": "“累了。”", "label": "老王", "voice": "阿明"}])
        v = self.wait()
        self.assertEqual(v["state"], "failed")
        self.assertIn("Chapter 2 already has lines", v["error"])
        self.assertEqual(self.voices(2), [("老王", "阿明")])

    def test_it_does_not_cast_or_direct_and_a_cast_job_takes_no_narrator(self):
        for steps in (["split", "cast"], ["direct", "generate"], ["split", "typo"]):
            with self.assertRaisesRegex(ValueError, "does not cast or direct"):
                self.read(steps=steps)
        with self.assertRaises(ValueError):
            self.runner.start(self.bid, [1], ["split"], narrator="N")
        with self.assertRaises(ValueError):
            self.runner.start(self.bid, [1], ["split"], reading="auto")
        self.assertEqual(self.runner.view()["state"], "idle")

    def test_a_paused_job_goes_on_with_one_voice_whatever_job_continues_it(self):
        self.s.slow = 0.05
        self.runner.start(self.bid, [1], ["split", "generate"], reading=books.ONE_VOICE, narrator="阿明")
        while not self.s.spoken:
            time.sleep(0.01)
        self.runner.pause()
        self.assertEqual(self.wait()["state"], "paused")
        made = list(self.s.spoken)
        lines, st = self.shelf.view(self.bid, 1)
        self.assertEqual((st["method"], 0 < len(made) < len(lines)), ("one_voice", True))
        self.shelf.update(self.bid, narrator="N")
        self.runner.start(self.bid, [1], list(books.Runner.STEPS))  # an older page or the phone: every step
        self.assertEqual(self.wait()["state"], "done")
        self.assertEqual(self.reached, [])
        self.assertEqual(set(self.voices()), {("NARRATOR", "阿明")})  # still its voice, not the book's new narrator
        self.assertEqual(self.s.spoken, [x["text"] for x in lines])  # each line once

    def test_designing_a_books_voices_first_passes_over_a_chapter_read_with_one_voice(self):
        self.read([1], steps=["split"], narrator="阿明")
        self.shelf.update(self.bid, narrator="N")
        self.runner.cast = lambda lines, names, have, **kw: self.reached.append(names) or {}
        self.runner.start(self.bid, [1, 2], ["split", "cast", "generate"])
        self.assertEqual(self.wait()["state"], "done")
        self.assertEqual(self.reached, ["split", ["老王"]])  # chapter 2 only
        self.assertEqual(set(self.voices(1)), {("NARRATOR", "阿明")})

    def test_a_stopped_split_and_the_takes_survive_a_change_of_mind(self):
        def stops(text, known, partial, on_chunk, before=""):
            self.partial = partial
            on_chunk([["NARRATOR", "auto"]], 3)
            raise RuntimeError("the LLM is not available")

        self.runner.split = stops
        self.runner.start(self.bid, [1], ["split"])
        self.assertEqual(self.wait()["state"], "failed")
        kept = self.shelf.state(self.bid, 1)["split"]
        self.assertEqual(self.shelf.view(self.bid, 1)[0], [])  # the cast job did not turn into the other one
        self.read()
        self.assertFalse(self.shelf.progress(self.bid, 1)["split_partial"])
        spoken = len(self.s.spoken)
        self.shelf.reset(self.bid, 1)
        self.assertEqual((self.shelf.state(self.bid, 1)["split"], self.shelf.progress(self.bid, 1)["split_partial"]), (kept, True))
        self.runner.start(self.bid, [1], ["split"])
        self.wait()
        self.assertEqual(self.partial, kept["labels"])
        self.shelf.reset(self.bid, 1)
        self.read()
        self.assertEqual(len(self.s.spoken), spoken)  # the same lines find the audio made for them before


class OneVoiceApiTest(BookApiCase):
    def setUp(self):
        super().setUp()
        self.bid = self.upload(epub(self.ws)).json()["id"]
        self.url = f"/api/books/{self.bid}"

    def run_job(self, status=200, **body):
        r = self.client.post("/api/books/run", json={"book": self.bid, "chapters": "remaining", **body})
        self.assertEqual(r.status_code, status, r.text)
        return self.wait() if status == 200 else r.json()["detail"]

    def saved(self):
        """Every file of the book, by content."""
        root = os.path.join(self.ws, "studio/books", self.bid)
        out = {}
        for folder, _, files in os.walk(root):
            for f in files:
                with open(os.path.join(folder, f), "rb") as h:
                    out[os.path.relpath(os.path.join(folder, f), root)] = h.read()
        return out

    def test_a_clean_workspace_reads_a_prose_book_with_no_chat_model(self):
        self.assertFalse(self.client.get(self.url + "/chapters/1").json()["director"])
        failed = self.run_job(steps=["split", "generate"])
        self.assertEqual((failed["state"], failed["reading"]), ("failed", "cast"))
        self.assertEqual(self.client.get(self.url + "/chapters/1").json()["lines"], [])  # no fallback of its own accord
        self.server.llm.ensure.reset_mock()
        done = self.run_job(reading="one_voice", steps=["split", "generate"], narrator="阿花")
        self.assertEqual((done["state"], done["narrator"]), ("done", "阿花"))
        for n in (1, 2):
            ch = self.client.get(f"{self.url}/chapters/{n}").json()
            self.assertEqual((ch["method"], ch["progress"]["one_voice"], {x["voice"] for x in ch["lines"]}), ("one_voice", True, {"阿花"}))
            self.assertTrue(all(self.client.get(x["res"]["url"]).status_code == 200 for x in ch["lines"]))
        self.server.llm.ensure.assert_not_called()

    def test_its_default_steps_leave_out_casting_and_direction(self):
        with mock.patch.object(books.Runner, "start", autospec=True, return_value={}) as start:
            self.client.post("/api/books/run", json={"book": self.bid, "chapters": [1], "reading": "one_voice"})
            self.client.post("/api/books/run", json={"book": self.bid, "chapters": [1]})
        self.assertEqual([c.args[3] for c in start.call_args_list], [["split", "generate", "export"], list(books.Runner.STEPS)])
        self.assertIn("does not cast or direct", self.run_job(400, reading="one_voice", steps=["split", "cast"]))
        self.run_job(422, reading="either")

    def test_remaining_leaves_cast_chapters_alone_and_naming_one_is_refused(self):
        self.client.put(self.url + "/chapters/1/lines", json={"lines": self.chapter("阿明")})
        before = self.client.get(self.url + "/chapters/1").json()["lines"]
        self.assertIn("already has lines", self.run_job(409, chapters=[1], reading="one_voice"))
        v = self.run_job(reading="one_voice", steps=["split", "generate"])
        self.assertEqual((v["state"], v["chapters"]), ("done", [2]))
        self.assertEqual(self.client.get(self.url + "/chapters/1").json()["lines"], before)

    def test_a_preview_saves_nothing_and_its_audio_is_the_jobs(self):
        self.client.put(self.url + "/chapters/2/lines", json={"lines": self.chapter("阿明")})
        before = self.saved()
        for n in (1, 2):  # a chapter with a cast can be listened to this way as well
            r = self.client.get(f"{self.url}/chapters/{n}/one-voice", params={"narrator": "阿花"}).json()
            self.assertEqual((r["narrator"], {x["voice"] for x in r["passage"]}), ("阿花", {"阿花"}))
            made = [self.client.post("/api/tts", json=x).json() for x in r["passage"]]
            self.assertTrue(all(x["url"] for x in made))
            if n == 1:
                heard = [x["path"] for x in made]
        self.assertEqual(self.saved(), before)
        self.run_job(chapters=[1], reading="one_voice", steps=["split", "generate"], narrator="阿花")
        lines = self.client.get(self.url + "/chapters/1").json()["lines"]
        keys = [books.line_key(x["req"]) for x in lines]
        first = self.client.get(f"{self.url}/chapters/1/one-voice", params={"narrator": "阿花"}).json()["passage"]
        self.assertEqual(keys[:len(first)], [books.line_key(self.request_of(x)) for x in first])
        self.assertEqual(len(heard), len(first))
        self.assertEqual(self.client.get(self.url + "/chapters/1/one-voice", params={"narrator": "nobody"}).status_code, 400)
        self.assertEqual(self.client.get(self.url + "/chapters/9/one-voice").status_code, 404)

    def request_of(self, body):
        from kakapo.studio.narration import line_request

        return line_request({"req": body})

    def test_the_passage_is_short_and_starts_the_chapter(self):
        text = "# One\n\n" + " ".join(f"This is sentence number {i} of a long opening paragraph, told slowly." for i in range(40))
        path = os.path.join(self.ws, "long.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        bid = self.upload(path).json()["id"]
        r = self.client.get(f"/api/books/{bid}/chapters/1/one-voice").json()
        self.assertEqual(r["narrator"], "NARRATOR")
        self.assertTrue(1 <= len(r["passage"]) <= 3 < r["lines"])
        self.assertTrue(r["passage"][0]["text"].startswith("This is sentence number 0"))

    def test_a_directors_presence_is_reported_without_loading_it(self):
        from kakapo.studio import book_workflow

        with mock.patch.object(book_workflow.llm, "local_completion", return_value=SimpleNamespace()):
            self.assertTrue(self.client.get(self.url + "/chapters/1").json()["director"])
        self.server.llm.ensure.assert_not_called()

    def test_the_choice_outlives_a_restart(self):
        self.run_job(chapters=[1], reading="one_voice", steps=["split"], narrator="阿花")
        with open(os.path.join(self.ws, "studio/books", self.bid, "state/1.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["method"], "one_voice")
        shelf = books.Shelf(self.ws)
        self.assertTrue(shelf.progress(self.bid, 1)["one_voice"])
        self.assertEqual({x["voice"] for x in shelf.view(self.bid, 1)[0]}, {"阿花"})


SINGLE, SINGLE_NAME = "acme.single", "Acme Single"
ONE_PRESET = HEAD + """
[[op]]
contract = "speak/1"
languages = ["en", "zh"]
sample_rate = 16000
batch = 1
[op.voice]
modes = ["preset"]
default_preset = "default"
presets = [{id = "default"}]
"""


class FixedVoiceTest(WorkspaceCase):
    """A speech model with one voice of its own (speak.fixed_voice) reads a book from a bank with no voice in it."""

    wait, upload = BookApiCase.wait, BookApiCase.upload

    def setUp(self):
        super().setUp()
        from fastapi.testclient import TestClient

        from kakapo.studio import server
        from kakapo.tts.engine import SpeechEngine

        add_plugin(self.ws, ONE_PRESET, pid=SINGLE, name=SINGLE_NAME)
        self.write_json("clone/bank/bank.json", {})
        self.engine = SpeechEngine(idle_unload_s=0, version=SINGLE)
        self.addCleanup(self.engine.close)
        no_llm = mock.patch.multiple(server.llm, ready=lambda: False, ensure=mock.Mock(side_effect=RuntimeError("no LLM")), unload=mock.Mock())
        no_llm.start()
        self.addCleanup(no_llm.stop)
        self.client = TestClient(server.create_app(self.engine, line_checker=None))
        self.addCleanup(self.client.close)
        self.addCleanup(lambda: (self.client.post("/api/books/job/pause", params={"stop": True}), self.wait()))
        self.bid = self.upload(epub(self.ws)).json()["id"]
        self.url = f"/api/books/{self.bid}"

    def test_an_empty_bank_is_read_in_the_models_own_voice(self):
        info = self.client.get("/api/info").json()
        self.assertEqual((info["voices"], info["facts"]["fixed_voice"], info["facts"]["name"]), ([], SINGLE, SINGLE_NAME))
        passage = self.client.get(self.url + "/chapters/1/one-voice").json()
        self.assertEqual((passage["narrator"], {x["voice"] for x in passage["passage"]}), (SINGLE, {SINGLE}))
        heard = self.client.post("/api/tts", json=passage["passage"][0])
        self.assertEqual(heard.status_code, 200, heard.text)
        r = self.client.post("/api/books/run", json={"book": self.bid, "chapters": [1], "reading": "one_voice", "steps": ["split", "generate"]})
        self.assertEqual(r.status_code, 200, r.text)
        v = self.wait()
        self.assertEqual((v["state"], v["narrator"], v["error"]), ("done", SINGLE, None))
        ch = self.client.get(self.url + "/chapters/1").json()
        self.assertEqual({x["voice"] for x in ch["lines"]}, {SINGLE})
        self.assertTrue(all(x["res"] for x in ch["lines"]))
        self.assertEqual((self.engine.bank, ch["characters"]), ({}, {}))  # it is no voice of the bank, nor a character's

    def test_no_other_voice_can_be_asked_of_it(self):
        self.client.patch(self.url, json={"narrator": "gone"})
        for ask in (self.client.get(self.url + "/chapters/1/one-voice", params={"narrator": "NARRATOR"}),
                    self.client.post("/api/books/run", json={"book": self.bid, "chapters": [1], "reading": "one_voice", "narrator": "NARRATOR"})):
            self.assertEqual(ask.status_code, 400)
            self.assertIn("only speaks in its own voice", ask.json()["detail"])

    def test_a_cast_job_keeps_the_speakers_and_does_not_cast_them(self):
        lines = [{"label": who, "voice": SINGLE, "text": text, "mood": "auto"} for who, text in (("NARRATOR", "天亮了。"), ("老王", "“走吧。”"))]
        self.assertEqual(self.client.put(self.url + "/chapters/1/lines", json={"lines": lines}).status_code, 200)
        r = self.client.post("/api/books/run", json={"book": self.bid, "chapters": [1], "steps": ["split", "cast", "generate"]})
        self.assertEqual(r.status_code, 200, r.text)
        v = self.wait()
        self.assertEqual((v["state"], v["error"]), ("done", None))
        ch = self.client.get(self.url + "/chapters/1").json()
        self.assertEqual([(x["label"], x["voice"]) for x in ch["lines"]], [("NARRATOR", SINGLE), ("老王", SINGLE)])
        self.assertEqual(ch["characters"], {})


class EmptyBankTest(BookApiCase):
    def test_a_model_that_copies_voices_still_needs_one(self):
        bid = self.upload(epub(self.ws)).json()["id"]
        self.engine.bank.clear()
        r = self.client.get(f"/api/books/{bid}/chapters/1/one-voice")
        self.assertEqual((r.status_code, "no voices yet" in r.json()["detail"]), (400, True))
        r = self.client.post("/api/books/run", json={"book": bid, "chapters": [1], "reading": "one_voice"})
        self.assertEqual(r.status_code, 400)
