"""A project as one .vsproj file (project/archive.py) and its routes (studio/archive_api.py), in a temporary workspace."""
import hashlib
import importlib.util
import io
import json
import os
import unittest
import unittest.mock
import zipfile

import numpy as np
import soundfile as sf

from kakapo.project import archive
from kakapo.project.artifacts import ArtifactStore
from kakapo.project.model import ProjectError
from kakapo.project.store import ProjectStore
from tests.helpers import WorkspaceCase

HAVE_WEB = bool(importlib.util.find_spec("fastapi") and importlib.util.find_spec("httpx"))
SR = 22050
MISSING = "f" * 64


def wav_bytes(secs=0.5, freq=440.0):
    t = np.arange(int(secs * SR)) / SR
    buf = io.BytesIO()
    sf.write(buf, (0.2 * np.sin(2 * np.pi * freq * t)).astype(np.float32), SR, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def comparable(view):
    v = json.loads(json.dumps(view))
    for k in ("id", "created", "updated"):
        v.pop(k, None)
    return v


class ArchiveCase(WorkspaceCase):
    def setUp(self):
        super().setUp()
        self.art = ArtifactStore(self.ws)
        self.store = ProjectStore(self.ws, self.art)
        self.out = os.path.join(self.ws, "out")

    def build(self):
        """Three tracks, trimmed and levelled clips, a clip with three takes (the last made from an artifact that is no
        take), a reference, and an input no longer in the store."""
        s, a = self.store, self.art
        p = s.create("Interview clean-up")
        pid = p.id
        self.video = a.put_bytes(b"not really a video", "mp4", name="/Users/someone/Movies/clip.mp4", origin="imported")
        s.set_reference(pid, self.video, "video", "clip.mp4")
        t1 = s.add_track(pid, "Speech")[1].id
        t2 = s.add_track(pid, "Music", "music")[1].id
        t3 = s.add_track(pid, "Flow", "dialogue", "flow")[1].id
        k1 = a.put_bytes(wav_bytes(1.0, 220), "wav", name="speech.wav")
        k2 = a.put_bytes(wav_bytes(1.0, 330), "wav", name="music.wav")
        c1 = s.add_clip(pid, t1, [k1], name="speech", start_s=0.5)[1].id
        s.change_clip(pid, c1, trim={"start_s": 0.1, "end_s": 0.8}, gain_db=-3.0)
        c2 = s.add_clip(pid, t2, [k2], name="music", start_s=0.0)[1].id
        s.change_clip(pid, c2, gain_db=4.5)
        self.source = a.put_bytes(wav_bytes(0.5, 500), "wav", name="source.wav")  # an input, not a take
        k_t1 = a.put_bytes(wav_bytes(0.5, 600), "wav", name="take1.wav")
        k_t2 = a.put_bytes(wav_bytes(0.5, 700), "wav", name="take2.wav", origin="made", plugin="acme.voice", inputs=[MISSING],
                           licence={"outputs": "unrestricted", "commercial_use": "no"})
        k_t3 = a.put_bytes(wav_bytes(0.5, 800), "wav", name="take3.wav", origin="made", plugin="acme.voice@1.2.0",
                           inputs=[self.source], weights=os.path.join(self.ws, "models", "w.safetensors"),
                           args={"prompt": "/Users/someone/voice.wav", "text": "hello"})
        takes = [k_t1, k_t2, k_t3]
        c3 = s.add_clip(pid, t3, [takes[0]], name="three takes")[1].id
        s.add_take(pid, c3, takes[1])
        s.add_take(pid, c3, takes[2], choose=False)
        s.add_clip(pid, t3, [k1], name="flow two", gap_s=0.3)
        self.takes, self.c3, self.k1, self.k2 = takes, c3, k1, k2
        return pid

    def write(self, pid, takes="all", name="p.vsproj"):
        return archive.write(pid, self.store, self.art, os.path.join(self.out, name), takes=takes)

    def hostile(self, entries, name="bad.vsproj"):
        path = os.path.join(self.ws, name)
        with zipfile.ZipFile(path, "w") as z:
            for n, data in entries:
                z.writestr(n, data if isinstance(data, bytes) else json.dumps(data))
        return path

    def minimal(self, extra=(), project=None, facts=None):
        wav = wav_bytes(0.2)
        k = sha(wav)
        project = project or {"schema": 1, "id": "p-aaaa", "name": "Hostile", "tracks": [{"id": "t1", "clips": ["c1"]}],
                              "clips": {"c1": {"id": "c1", "track": "t1", "takes": [k]}}}
        rec = {"key": k, "ext": "wav", "origin": "imported", "inputs": []}
        entries = [("archive.json", facts or {"format": 1}), ("project.json", project),
                   (f"artifacts/{k[:2]}/{k}.wav", wav), (f"artifacts/{k[:2]}/{k}.json", rec), *extra]
        return entries, k


class RoundTripTest(ArchiveCase):
    def test_round_trip_keeps_everything(self):
        pid = self.build()
        before = self.store.view(self.store.load(pid))
        facts = self.write(pid)
        path = facts["path"]
        self.assertTrue(path.endswith(".vsproj"))
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            for info in z.infolist():
                if info.filename.endswith(".wav"):
                    self.assertEqual(info.compress_type, zipfile.ZIP_STORED)
            blob = b"".join(z.read(n) for n in names if n.endswith(".json"))
            rec3 = json.loads(z.read(f"artifacts/{self.takes[2][:2]}/{self.takes[2]}.json"))
            vrec = json.loads(z.read(f"artifacts/{self.video[:2]}/{self.video}.json"))
        self.assertIn("archive.json", names)
        self.assertIn("project.json", names)
        self.assertNotIn(self.ws.encode(), blob)
        self.assertNotIn(b"/Users/someone", blob)
        self.assertEqual(rec3["weights"], "models/w.safetensors")
        self.assertEqual(rec3["args"], {"prompt": "voice.wav", "text": "hello"})
        self.assertEqual(vrec["name"], "clip.mp4")
        self.assertIn("record.weights", facts["paths_treated"])
        # the input of take 3 is carried; the missing input of take 2 is only named
        self.assertIn(self.source, facts["artifacts"]["included"])
        self.assertEqual(facts["artifacts"]["named"], [MISSING])
        self.assertEqual(facts["counts"], {"tracks": 3, "clips": 4, "takes": 6, "artifacts": 7, "named": 1})
        self.assertEqual(facts["format"], 1)
        self.assertEqual([(e["id"], e["version"]) for e in facts["plugins"]], [("acme.voice", None), ("acme.voice", "1.2.0")])
        self.assertEqual(facts["plugins"][0]["licence"], [{"outputs": "unrestricted", "commercial_use": "no"}])
        self.assertEqual(facts["bytes"], sum(self.art.path(k).stat().st_size for k in facts["artifacts"]["included"]))

        # open it in another workspace: a new project equal to the original but for id and times
        other = os.path.join(self.ws, "other")
        art2 = ArtifactStore(other)
        store2 = ProjectStore(other, art2)
        new = archive.read(path, store2, art2)
        self.assertNotEqual(new, pid)
        after = store2.view(store2.load(new))
        self.assertEqual(comparable(after), comparable(before))
        self.assertEqual(after["name"], "Interview clean-up")
        self.assertEqual(art2.record(self.source)["name"], "source.wav")
        self.assertEqual(art2.record(self.takes[2])["inputs"], [self.source])
        self.assertEqual(art2.path(self.k1).read_bytes(), self.art.path(self.k1).read_bytes())
        self.assertFalse(art2.exists(MISSING))

    def test_chosen_leaves_other_takes_out(self):
        pid = self.build()
        facts = self.write(pid, takes="chosen")
        with zipfile.ZipFile(facts["path"]) as z:
            names = z.namelist()
        self.assertFalse(any(self.takes[0] in n for n in names))
        self.assertFalse(any(self.takes[2] in n for n in names))
        self.assertFalse(any(self.source in n for n in names))  # an input of an unchosen take goes with it
        self.assertTrue(any(self.takes[1] in n for n in names))
        self.assertEqual(facts["counts"]["takes"], 4)
        new = archive.read(facts["path"], self.store, self.art)
        c = self.store.view(self.store.load(new))["clips"][self.c3]
        self.assertEqual((c["takes"], c["chosen"]), ([self.takes[1]], 0))  # one take left, chosen
        orig = self.store.view(self.store.load(pid))["clips"][self.c3]
        self.assertEqual((c["start_s"], c["dur_s"]), (orig["start_s"], orig["dur_s"]))

    def test_same_archive_twice_two_projects_one_set_of_artifacts(self):
        pid = self.build()
        path = self.write(pid)["path"]
        other = os.path.join(self.ws, "other")
        art2 = ArtifactStore(other)
        store2 = ProjectStore(other, art2)
        a = archive.read(path, store2, art2)
        keys = art2.keys()
        b = archive.read(path, store2, art2)
        self.assertNotEqual(a, b)
        self.assertEqual(art2.keys(), keys)
        self.assertEqual(sorted(p.name for p in store2.list()), ["Interview clean-up", "Interview clean-up 2"])
        c = archive.read(path, store2, art2, name="Mine")
        self.assertEqual(store2.load(c).name, "Mine")

    def test_existing_artifact_keeps_the_stores_record(self):
        pid = self.build()
        path = self.write(pid)["path"]
        rec = self.art.record(self.k1)
        archive.read(path, self.store, self.art)
        self.assertEqual(self.art.record(self.k1), rec)
        self.assertEqual(len(self.store.list()), 2)

    def test_duplicate_shares_artifacts(self):
        pid = self.build()
        keys = self.art.keys()
        new = archive.duplicate(pid, self.store)
        self.assertNotEqual(new, pid)
        self.assertEqual(self.store.load(new).name, "Interview clean-up 2")
        self.assertEqual(comparable(self.store.view(self.store.load(new)))["clips"],
                         comparable(self.store.view(self.store.load(pid)))["clips"])
        self.assertEqual(self.art.keys(), keys)
        self.store.rename(new, "Copy")
        self.assertEqual(self.store.load(pid).name, "Interview clean-up")
        self.assertEqual(self.store.load(archive.duplicate(pid, self.store, "Named")).name, "Named")
        with self.assertRaises(ProjectError):
            archive.duplicate("p-nope", self.store)


class RefusalTest(ArchiveCase):
    def refused(self, path, words, **kw):
        before_keys = self.art.keys()
        before_projects = [p.id for p in self.store.list()]
        with self.assertRaises(archive.ArchiveError) as cm:
            archive.read(path, self.store, self.art, **kw)
        msg = str(cm.exception)
        self.assertIn(words, msg)
        self.assertTrue(msg.endswith("."), msg)
        self.assertEqual(self.art.keys(), before_keys)
        self.assertEqual([p.id for p in self.store.list()], before_projects)
        tmp = os.path.join(self.ws, "studio", "tmp")
        self.assertEqual(os.listdir(tmp) if os.path.isdir(tmp) else [], [])
        return msg

    def test_only_media_artifacts_can_be_imported(self):
        for ext in ("html", "svg"):
            entries, _ = self.minimal()
            self.refused(self.hostile([(n.replace(".wav", "." + ext), data) for n, data in entries]), "unsupported media")

    def test_metadata_limit_is_cumulative(self):
        entries, _ = self.minimal()
        total = sum(len(json.dumps(body)) for name, body in entries if name.endswith(".json"))
        self.refused(self.hostile(entries), "metadata", max_metadata=total - 1)

    def test_cancelling_before_commit_rolls_back_artifacts(self):
        from threading import Event
        from unittest.mock import patch

        from kakapo import cancellation

        entries, k = self.minimal()
        cancelled = Event()
        put = self.art.put

        def cancel_after_put(*args, **kwargs):
            result = put(*args, **kwargs)
            cancelled.set()
            return result

        with self.assertRaises(cancellation.Stopped), cancellation.using(cancelled), patch.object(self.art, "put", cancel_after_put):
            archive.read(self.hostile(entries), self.store, self.art)
        self.assertFalse(self.art.exists(k))
        self.assertFalse(self.store.list())

    def test_a_good_minimal_archive_opens(self):
        entries, k = self.minimal()
        pid = archive.read(self.hostile(entries), self.store, self.art)
        self.assertEqual(self.store.load(pid).clips["c1"].takes, [k])

    def test_not_an_archive(self):
        path = os.path.join(self.ws, "x.vsproj")
        with open(path, "wb") as f:
            f.write(b"hello")
        self.refused(path, "not a Kakapo project archive")
        self.refused(self.hostile([("readme.txt", b"hi")]), "not a Kakapo project archive")
        self.refused(self.hostile([("archive.json", b"{nope"), ("project.json", {})]), "not a Kakapo project archive")

    def test_newer_format(self):
        entries, _ = self.minimal(facts={"format": 2})
        self.refused(self.hostile(entries), "newer Kakapo (format 2)")

    def test_entry_leaving_the_archive(self):
        for bad in ("../evil.wav", "/etc/passwd", "artifacts/../../x", "C:\\x.wav", "a\\..\\b"):
            entries, _ = self.minimal(extra=[(bad, b"x")])
            self.refused(self.hostile(entries, name="leave.vsproj"), "path leaves it")

    def test_entry_too_large(self):
        entries, _ = self.minimal()
        self.refused(self.hostile(entries), "larger than the 1000-byte limit", max_entry=1000)

    def test_total_too_large(self):
        entries, _ = self.minimal(extra=[("pad1", b"0" * 6000), ("pad2", b"0" * 6000)])
        self.refused(self.hostile(entries), "unpacks to more than 15000 bytes", max_total=15000)

    def test_bytes_not_matching_key(self):
        entries, k = self.minimal()
        wav = entries[2][1]
        entries[2] = (entries[2][0], wav[:-2] + b"\x00\x01")
        self.refused(self.hostile(entries), f"artifact {k} does not match its key")

    def test_mismatch_after_a_good_artifact_leaves_nothing(self):
        entries, k = self.minimal()
        bad = wav_bytes(0.3, 900)
        kb = sha(bad)
        entries[1] = ("project.json", {"schema": 1, "id": "p-aaaa", "name": "H", "tracks": [{"id": "t1", "clips": ["c1", "c2"]}],
                                       "clips": {"c1": {"id": "c1", "track": "t1", "takes": [k]},
                                                 "c2": {"id": "c2", "track": "t1", "takes": [kb]}}})
        entries += [(f"artifacts/{kb[:2]}/{kb}.wav", bad[:-1] + b"\x07"), (f"artifacts/{kb[:2]}/{kb}.json", {"key": kb})]
        self.refused(self.hostile(entries), "does not match its key")

    def test_missing_artifact(self):
        entries, k = self.minimal()
        self.refused(self.hostile([e for e in entries if not e[0].endswith(".wav")]), f"artifact {k}, which the archive does not hold")
        project = {"schema": 1, "id": "p-aaaa", "name": "H", "reference": {"artifact": MISSING, "kind": "video", "name": "v"},
                   "tracks": [], "clips": {}}
        entries, _ = self.minimal(project=project)
        self.refused(self.hostile(entries), f"artifact {MISSING}, which the archive does not hold")

    def test_a_clip_placed_absurdly_far_out(self):
        wav = wav_bytes(0.2)
        k = sha(wav)
        for start, words in ((1e6, "longer than 24 hours"), (86400.5, "longer than 24 hours"), (-1, "not a number of seconds")):
            project = {"schema": 1, "id": "p-aaaa", "name": "Far", "tracks": [{"id": "t1", "clips": ["c1"]}],
                       "clips": {"c1": {"id": "c1", "track": "t1", "takes": [k], "placement": {"start_s": start}}}}
            entries, _ = self.minimal(project=project)
            self.refused(self.hostile(entries), words)
        # json writes Infinity, and Python's json reads it back
        entries, _ = self.minimal(project={"schema": 1, "id": "p-aaaa", "name": "Far", "tracks": [{"id": "t1", "clips": ["c1"]}],
                                           "clips": {"c1": {"id": "c1", "track": "t1", "takes": [k], "placement": {"start_s": float("inf")}}}})
        self.refused(self.hostile(entries), "not a number of seconds")


class ReceivedDecisionsTest(ArchiveCase):
    def test_what_the_sender_decided_is_not_kept(self):
        wav = wav_bytes(0.2)
        k = sha(wav)
        project = {"schema": 1, "id": "p-aaaa", "name": "Sent", "policy": "commercial-safe", "remote": True,
                   "attested": [{"condition": "acme.voice", "attested": "2026-12-05T10:00:00Z"}],
                   "tracks": [{"id": "t1", "clips": ["c1"]}], "clips": {"c1": {"id": "c1", "track": "t1", "takes": [k]}}}
        rec = {"key": k, "ext": "wav", "origin": "made", "plugin": "acme.voice", "inputs": [],
               "rights": {"basis": "mine", "note": "", "attested": "2026-12-05T10:00:00Z"}, "attested": ["acme.voice"],
               "licence": {"commercial_use": "yes", "outputs": "unrestricted", "verified": True}}
        entries = [("archive.json", {"format": 1}), ("project.json", project),
                   (f"artifacts/{k[:2]}/{k}.wav", wav), (f"artifacts/{k[:2]}/{k}.json", rec)]
        pid = archive.read(self.hostile(entries), self.store, self.art)
        got = self.art.record(k)
        self.assertNotIn("rights", got)
        self.assertNotIn("attested", got)
        self.assertIs(got["licence"]["verified"], False)
        self.assertEqual(got["licence"]["commercial_use"], "yes")  # the facts are kept, only not trusted
        p = self.store.load(pid)
        self.assertFalse(p.remote)
        self.assertNotIn("attested", p.extra)
        self.assertEqual(p.policy, "commercial-safe")
        from kakapo.runtime import policy

        self.assertFalse(policy.check_project(p, self.art)["ok"])  # the licence counts as unverified here

    def test_duplicate_keeps_them(self):
        p = self.store.create("Mine")
        p.remote = True
        p.extra["attested"] = [{"condition": "acme.voice", "attested": "2026-12-05T10:00:00Z"}]
        self.store.save(p)
        q = self.store.load(archive.duplicate(p.id, self.store))
        self.assertTrue(q.remote)
        self.assertEqual(q.extra["attested"], p.extra["attested"])


@unittest.skipUnless(HAVE_WEB, "needs fastapi and httpx")
class ArchiveApiTest(ArchiveCase):
    def setUp(self):
        super().setUp()
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from kakapo.studio import archive_api, projects_api

        app = FastAPI()
        app.include_router(projects_api.make_router(self.ws))
        app.include_router(archive_api.make_router(self.ws))
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        super().tearDown()

    def err(self, r, status):
        self.assertEqual(r.status_code, status, r.text)
        d = r.json()["detail"]
        self.assertIsInstance(d, str)
        self.assertTrue(d.endswith("."), d)

    def test_legacy_artifacts_have_passive_response_headers(self):
        key = self.art.put_bytes(b"legacy", "html")
        response = self.client.get(f"/api/artifacts/{key}/audio")
        self.assertEqual(response.headers["content-type"], "application/octet-stream")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertIn("sandbox", response.headers["content-security-policy"])

    def test_routes(self):
        pid = self.build()
        r = self.client.get(f"/api/projects/{pid}/archive?takes=all")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("Interview%20clean-up.vsproj", r.headers["content-disposition"])
        data = r.content
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(data)))
        self.assertEqual(os.listdir(os.path.join(self.ws, "studio", "tmp")), [])
        chosen = self.client.get(f"/api/projects/{pid}/archive?takes=chosen")
        self.assertLess(len(chosen.content), len(data))
        self.err(self.client.get(f"/api/projects/{pid}/archive?takes=some"), 400)
        self.err(self.client.get("/api/projects/p-nope/archive"), 404)

        r = self.client.post("/api/projects/open-archive", files={"file": ("x.vsproj", data)})
        self.assertEqual(r.status_code, 200, r.text)
        opened = r.json()
        self.assertEqual(opened["name"], "Interview clean-up 2")
        self.assertEqual(opened, self.client.get(f"/api/projects/{opened['id']}").json())
        self.assertEqual(comparable(opened) | {"name": "x"}, comparable(self.store.view(self.store.load(pid))) | {"name": "x"})
        self.err(self.client.post("/api/projects/open-archive", files={"file": ("x.vsproj", b"nope")}), 400)
        self.err(self.client.post("/api/projects/open-archive"), 400)

        r = self.client.post(f"/api/projects/{pid}/duplicate", json={"name": "Copy"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["name"], "Copy")
        self.assertEqual(r.json(), self.client.get(f"/api/projects/{r.json()['id']}").json())
        r = self.client.post(f"/api/projects/{pid}/duplicate")
        self.assertEqual(r.json()["name"], "Interview clean-up 3")
        self.err(self.client.post("/api/projects/p-nope/duplicate"), 404)
        self.err(self.client.post(f"/api/projects/{pid}/duplicate", content=b"[1]"), 400)

    def summary(self, pid, takes="chosen"):
        r = self.client.get(f"/api/projects/{pid}/archive/summary?takes={takes}")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers["cache-control"], "no-store")
        return r.json()

    def exported(self, pid, takes, expected):
        """The same numbers, counted from the entries of the file itself and not from what the exporter says of them."""
        r = self.client.get(f"/api/projects/{pid}/archive?takes={takes}&expected={expected}")
        self.assertEqual(r.status_code, 200, r.text)
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            doc = json.loads(z.read("project.json"))
            media = [i for i in z.infolist() if i.filename.startswith("artifacts/") and not i.filename.endswith(".json")]
        return {"tracks": len(doc["tracks"]), "clips": len(doc["clips"]),
                "takes": sum(len(c["takes"]) for c in doc["clips"].values()), "files": len(media),
                "bytes": sum(i.file_size for i in media), "video": any(i.filename.endswith(".mp4") for i in media)}

    def test_summary_counts_what_the_file_holds(self):
        pid = self.build()
        seen = {}
        for takes in ("all", "chosen"):
            with self.subTest(takes):
                seen[takes] = got = self.summary(pid, takes)
                expected = got.pop("revision")
                self.assertEqual(got, self.exported(pid, takes, expected))
                self.assertIs(got["video"], True)
        self.assertEqual((seen["all"]["takes"], seen["all"]["files"]), (6, 7))
        # choosing take 2 leaves out take 1, take 3 and the recording take 3 was made from
        self.assertEqual((seen["chosen"]["takes"], seen["chosen"]["files"]), (4, 4))
        self.assertLess(seen["chosen"]["bytes"], seen["all"]["bytes"])
        self.assertEqual(self.client.get(f"/api/projects/{pid}/archive/summary").json()["files"], 7)  # all, as the file

    def test_summary_counts_the_full_recording_behind_a_chosen_take(self):
        pid = self.build()
        before = self.summary(pid)
        self.store.change_clip(pid, self.c3, chosen=2)
        after = self.summary(pid)
        self.assertEqual((after["takes"], after["files"]), (4, before["files"] + 1))
        self.assertEqual({k: v for k, v in after.items() if k != "revision"}, self.exported(pid, "chosen", after["revision"]))

    def test_summary_says_a_removed_video_still_goes_along(self):
        pid = self.store.create("Film").id
        self.assertEqual(self.summary(pid) | {"revision": ""},
                         {"tracks": 0, "clips": 0, "takes": 0, "files": 0, "bytes": 0, "video": False, "revision": ""})
        track = self.store.add_track(pid, "Sound")[1].id
        self.store.add_clip(pid, track, [self.art.put_bytes(wav_bytes(), "wav")], start_s=0.0)
        self.assertIs(self.summary(pid)["video"], False)
        film = self.art.put_bytes(b"a film", "mp4")
        sound = self.art.put_bytes(wav_bytes(0.5, 900), "wav", inputs=[film])  # as an imported video leaves them
        self.store.add_clip(pid, track, [sound], start_s=1.0)
        self.assertIsNone(self.store.load(pid).reference)
        got = self.summary(pid)
        self.assertIs(got["video"], True)
        self.assertEqual({k: v for k, v in got.items() if k != "revision"}, self.exported(pid, "chosen", got["revision"]))

    def test_summary_keeps_to_numbers_and_writes_nothing(self):
        pid = self.build()
        self.store.change(pid, name="Private name")

        def files():
            return {(f, os.path.getsize(f)) for d, _, names in os.walk(self.ws) for f in (os.path.join(d, n) for n in names)}
        before = files()
        with unittest.mock.patch.object(archive.zipfile, "ZipFile", side_effect=AssertionError("no archive")):
            r = self.client.get(f"/api/projects/{pid}/archive/summary?takes=chosen")
        self.assertEqual(files(), before)
        got = r.json()
        self.assertEqual({k: type(v) for k, v in got.items()},
                         {"tracks": int, "clips": int, "takes": int, "files": int, "bytes": int, "video": bool, "revision": str})
        self.assertRegex(got["revision"], "^[0-9a-f]{64}$")
        for private in ("Private", "speech", "clip.mp4", "hello", self.k1):
            self.assertNotIn(private, r.text)

    def test_summary_revision_guards_the_download(self):
        pid = self.build()
        old = self.summary(pid)["revision"]
        self.assertEqual(old, self.summary(pid, "all")["revision"])  # of the project, whichever takes are kept
        self.store.change_clip(pid, self.c3, gain_db=2.0)
        self.err(self.client.get(f"/api/projects/{pid}/archive?takes=chosen&expected={old}"), 409)
        new = self.summary(pid)["revision"]
        self.assertNotEqual(new, old)
        self.exported(pid, "chosen", new)

    def test_summary_of_edited_transcripts_does_not_change_the_revision(self):
        pid = self.build()
        p = self.store.load(pid)
        p.clips[self.c3].checks = {"transcript_history": {self.takes[0]: {"text": "an unused take"}}, "transcript": {"text": "x"}}
        self.store.save(p)
        got = self.summary(pid)
        self.assertEqual(self.summary(pid, "all")["revision"], got["revision"])
        r = self.client.get(f"/api/projects/{pid}/archive?takes=chosen&expected={got['revision']}")
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            self.assertEqual(json.loads(z.read("project.json"))["clips"][self.c3]["checks"], {"transcript": {"text": "x"}})

    def refuses(self, pid, takes, says):
        """The summary and the file are refused for the same reason, which names nothing of the project's."""
        for route in ("archive/summary", "archive"):
            with self.subTest(route=route, takes=takes):
                r = self.client.get(f"/api/projects/{pid}/{route}?takes={takes}")
                self.err(r, 400)
                self.assertIn(says, r.json()["detail"])
                for private in ("speech", "clip.mp4", "Interview", self.ws, self.k1, self.video, *self.takes):
                    self.assertNotIn(private, r.text)
        self.assertEqual(os.listdir(os.path.join(self.ws, "studio", "tmp")), [])

    def test_summary_refuses_what_the_download_refuses(self):
        pid = self.build()
        self.err(self.client.get(f"/api/projects/{pid}/archive/summary?takes=some"), 400)
        self.err(self.client.get("/api/projects/p-nope/archive/summary"), 404)

    def check_missing_take(self, gone):
        pid = self.build()
        os.unlink(gone(self.k2))
        for takes in ("all", "chosen"):
            self.refuses(pid, takes, "The audio of 1 clip is missing or cannot be read. Restore its file from a backup or remove")
        os.unlink(gone(self.k1))  # two clips play this one
        self.refuses(pid, "chosen", "The audio of 3 clips is missing or cannot be read. Restore their files")

    def test_a_take_in_use_without_its_file_is_refused(self):
        self.check_missing_take(self.art.path)

    def test_a_take_in_use_without_its_record_is_refused(self):
        self.check_missing_take(self.art.record_path)

    def test_a_missing_alternate_take_is_refused_only_with_every_take(self):
        pid = self.build()
        os.unlink(self.art.path(self.takes[0]))
        self.refuses(pid, "all", "1 alternate take is missing or cannot be read. Keep only the takes in use")
        got = self.summary(pid)
        self.assertEqual({k: v for k, v in got.items() if k != "revision"}, self.exported(pid, "chosen", got["revision"]))

    def test_a_missing_video_is_refused(self):
        pid = self.build()
        os.unlink(self.art.path(self.video))
        for takes in ("all", "chosen"):
            self.refuses(pid, takes, "The video of this project is missing or cannot be read.")
        self.store.set_reference(pid, None)
        self.assertIs(self.summary(pid)["video"], False)

    def check_missing_input(self, gone):
        pid = self.build()
        files = self.summary(pid, "all")["files"]
        os.unlink(gone(self.source))
        got = self.summary(pid, "all")
        self.assertEqual(got["files"], files - 1)
        self.assertEqual({k: v for k, v in got.items() if k != "revision"}, self.exported(pid, "all", got["revision"]))
        facts = self.write(pid)
        self.assertEqual(set(facts["artifacts"]["named"]), {MISSING, self.source})
        other = ProjectStore(os.path.join(self.ws, "other"))
        self.assertEqual(len(other.load(archive.read(facts["path"], other, other.artifacts)).clips), 4)

    def test_an_input_without_its_file_is_only_named(self):
        self.check_missing_input(self.art.path)

    def test_an_input_without_its_record_is_only_named(self):
        self.check_missing_input(self.art.record_path)


if __name__ == "__main__":
    unittest.main()
