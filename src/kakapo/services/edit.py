"""The host's side of editing a line's recording (as services/speak.py is of speech): the chapter's line editor through
an edit_speech/1 plugin's worker.

    editor = EditService(root, pool=pool, registry=registry)   # the studio gives it the pool of its speech and plan jobs
    editor.available                                           # a plugin for the line editor is installed here
    editor.edit(path, text, ops, enhance, options, job=..., instructions=..., speaker_audio=...)

Select an installed local provider by contract. Sampler, instructions and cleanup are
optional capabilities. The studio shares the plan worker pool and GPU lane.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading

import soundfile as sf

from kakapo import speech_edit
from kakapo.runtime import protocol

OP = "edit_speech/1"
PREFIX = "ed_"
SETTINGS = ("num_steps", "guidance_scale", "speaker_scale", "use_xvector", "ode_method")
# the sentences the page has always shown when the editing model is not installed, or did not start
NOT_INSTALLED = "Set up a local speech editing model in Models."
START_FAILED = "the editing model did not start, see {log}"
# the environment variables a variant's own precision is read from (part of the cache key: another precision, another take)
PRECISION = {"mlx": ("KAKAPO_DOTS_MLX_DTYPE", "float32"), "cuda": ("KAKAPO_DOTS_PRECISION", "bfloat16")}


class Cancelled(Exception):
    """The edit was stopped."""


class NotInstalled(RuntimeError):
    """No plugin for the line editor is installed here (NOT_INSTALLED)."""


class EditService:
    @property
    def model_name(self):
        p = self.plugin()
        return p.name if p else None

    def _sampler(self, p):
        """Offer the legacy sampler panel only when its complete range is safe on this provider."""
        if not p or not all(self.takes(k, p) for k in SETTINGS):
            return False
        specs = p.manifest.op(OP).options
        for key, (low, high, _) in speech_edit.OPTIONS.items():
            if specs[key].get("minimum", low) > low or specs[key].get("maximum", high) < high:
                return False
        return all(m in specs["ode_method"].get("enum", ()) for m in speech_edit.ODE_METHODS)

    def capabilities(self):
        p = self.plugin()
        op = p.manifest.op(OP) if p else None
        return {"provider": p.id if p else None, "max_s": op.max_s if op else None, "sampler": self._sampler(p),
                "controls": [k for k in op.options if self.takes(k, p)] if op else []}

    def __init__(self, root, pool=None, registry=None, gpu_lock=None, installed=None, idle_unload_s=None):
        """root: the workspace. pool: the worker pool (default one of its own, whose GPU lane is gpu_lock). registry: the
        plugin registry, or a function returning the current one (default the workspace's). installed(plugin) -> whether
        its environment and weights are here (default runtime/setup.state). idle_unload_s: unload the worker after this
        many seconds without an edit (default KAKAPO_EDIT_IDLE_UNLOAD_S, 600)."""
        self.root = str(root)
        self.cache = os.path.join(self.root, "studio/cache/edits")
        self._pool, self._gpu_lock = pool, gpu_lock
        self._registry = registry
        self._installed = installed
        self.idle_unload_s = float(os.environ.get("KAKAPO_EDIT_IDLE_UNLOAD_S") or 600) if idle_unload_s is None else idle_unload_s
        self.counts = {"edits": 0, "cancelled": 0}
        self._secs_per_unit = None  # seconds per (second of source x step): the estimate behind the progress bar
        self._busy = False
        self._lock = threading.Lock()  # one edit at a time, as the page makes them
        self._stop = threading.Event()

    # ---------------- which plugin
    @property
    def registry(self):
        if callable(self._registry):
            return self._registry()
        if self._registry is None:
            from kakapo.runtime import registry

            self._registry = registry.load(workspace=self.root)
        return self._registry

    @property
    def pool(self):
        if self._pool is None:
            from kakapo.runtime.pool import Pool

            self._pool = Pool(workspace=self.root, gpu_lock=self._gpu_lock)
        return self._pool

    def plugin(self):
        """The plugin that makes the line editor's edits here, or None."""
        fallback = None
        for p in self.registry.plugins():
            if not p.manifest.serves(OP) or p.manifest.protocol != 1 or not p.variant or p.remote or p.variant.network in ("loopback", "run"):
                continue
            if self.installed(p):
                return p
            fallback = fallback or p
        return fallback

    def installed(self, p) -> bool:
        if self._installed is not None:
            return bool(self._installed(p))
        from kakapo.runtime import setup

        try:
            return bool(setup.state(p, self.root).get("installed"))
        except Exception:
            return False

    @property
    def available(self):
        p = self.plugin()
        return p is not None and self.installed(p)

    def takes(self, name, p=None):
        """Whether the plugin's variant here takes the run option `name` (an option may name the variants that take it)."""
        p = p or self.plugin()
        if p is None:
            return False
        spec = p.manifest.op(OP).options.get(name)
        return spec is not None and p.variant.name in spec.get("variants", [p.variant.name])

    # ---------------- the worker, as the old engine's was shown and controlled
    def _client(self, p=None):
        from kakapo.runtime.pool import slot_of

        p = p or self.plugin()
        return self.pool.clients.get(slot_of(p)) if p is not None and self._pool is not None else None

    def sync(self, p):
        c = self.pool.client(p)
        c.idle_unload_s = self.idle_unload_s
        return c

    @property
    def loaded(self):
        c = self._client()
        return bool(c is not None and c.loaded)

    @property
    def progress(self):
        """The edit being made: {job, frac, stage, started, expected_s}, or None."""
        c = self._client() if self._busy else None
        return c.progress if c is not None else None

    def status(self):
        from kakapo.runtime.worker import default_stats

        c = self._client()
        st = c.status() if c is not None else {**default_stats(), "loaded": False, "busy": False, "idle_s": 0}
        return {**st, **self.counts, "available": self.available, "busy": self._busy or bool(st.get("busy"))}

    def cancel(self):
        """Stop the edit being made. False when nothing is being edited."""
        if not self._busy:
            return False
        self._stop.set()
        p = self.plugin()
        if p is not None:
            self.pool.cancel(p)
        return True

    def unload(self):
        """Free the editing model's memory now (waits for the edit being made); it loads again on the next edit."""
        c = self._client()
        if c is not None:
            c.unload()

    def close(self):
        p = self.plugin() if self._pool is not None else None
        if p is not None:
            self.pool.stop(p)

    # ---------------- editing
    def _tag(self, p):
        """What, besides the request, makes another take of the same edit: the variant and its precision."""
        name, default = PRECISION.get(p.variant.backend, ("", ""))
        return [p.variant.backend, (os.environ.get(name) or default).lower()] if name else [p.variant.backend]

    def edit(self, source, text, ops, enhance=False, opts=None, job=None, use_cache=True, instructions=None, speaker_audio=None):
        """Edit the recording `source` (a wav of the words `text`) as the operations say, or as `instructions` written by
        hand say (one per pass). Returns {"path", "dur", "secs", "cached", "instruction" (one line per pass), "passes",
        "target_text", "use_xvector", "ops", "options"}. speech_edit.EditError when the edits are not possible, Cancelled
        when stopped, NotInstalled when no plugin is installed, RuntimeError when the model failed or did not start.
        speaker_audio: recordings of the voice whose mean voice print speaker guidance steers toward (only a variant
        that takes them; default: the source's own)."""
        c = speech_edit.compile_code(text, instructions) if instructions else speech_edit.compile_edit(text, ops, enhance)
        source = os.path.realpath(os.path.join(self.root, source))
        if not os.path.isfile(source):
            raise speech_edit.EditError("the line's recording is gone; generate it again")
        dur = sf.info(source).duration
        p = self.plugin()
        if p is None or not self.installed(p):
            raise NotInstalled(NOT_INSTALLED)
        limit = p.manifest.op(OP).max_s
        if limit and dur > limit:
            raise speech_edit.EditError(f"the recording is {dur:.0f} s; the editing model takes at most {limit:g} s")
        if instructions and not self.takes("instructions", p):
            raise speech_edit.EditError(f"{p.name} does not support written instructions. Use visual edits.")
        if enhance and not self.takes("enhance", p):
            raise speech_edit.EditError(f"{p.name} does not support cleanup.")
        from kakapo.runtime import model_options

        defaults = model_options.resolve(self.root, p, OP)
        sampler = self._sampler(p)
        o = speech_edit.options({**(defaults if sampler else {}), **(opts or {})})
        if not instructions and defaults.get("enhance") and not enhance:
            c = speech_edit.compile_edit(text, ops, True)
        st = os.stat(source)
        spk = sorted(os.path.realpath(os.path.join(self.root, x)) for x in (speaker_audio or [])) if self.takes("speaker_audio", p) else []
        run = {k: v for k, v in defaults.items() if k not in ("instructions", "speaker_audio")}
        if sampler:
            run.update({k: o[k] for k in SETTINGS})
        else:
            o = {**run, "seed": o["seed"]}
        key = hashlib.sha1(json.dumps([source, st.st_size, st.st_mtime_ns, text, c["instruction"],
                                      p.id, p.manifest.version, p.variant.name, run, o["seed"], *self._tag(p), *([spk] if spk else [])],
                                      ensure_ascii=False).encode()).hexdigest()[:16]
        os.makedirs(self.cache, exist_ok=True)
        out = os.path.join(self.cache, f"{PREFIX}{key}.wav")
        meta = out[:-4] + ".json"
        base = {"plugin": p.id, "instruction": c["instruction"], "ops": c["ops"], "options": o, "passes": len(c["passes"])}
        if use_cache and os.path.exists(out) and os.path.exists(meta):
            with open(meta) as f:
                m = json.load(f)
            return {**base, "path": out, "dur": sf.info(out).duration, "secs": 0.0, "cached": True,
                    "target_text": m.get("target_text", c["target_text"]), "use_xvector": m.get("use_xvector")}
        item = {"key": key, "audio": source, "text": text, "edits": c["ops"], "seed": o["seed"], "out": out}
        if instructions:
            run["instructions"] = [x["instruction"] for x in c["passes"]]  # as written: the worker runs them, not the edits
        elif enhance:
            run["enhance"] = True
        if spk:
            run["speaker_audio"] = spk
        units = dur * (o["num_steps"] if sampler else 1)
        got, secs = self._run(p, item, run, units, job)
        self.counts["edits"] += 1
        per = secs / max(units, 1e-6)
        self._secs_per_unit = per if self._secs_per_unit is None else 0.7 * self._secs_per_unit + 0.3 * per
        native = (got.get("lowering") or {}).get("native") or {}
        target, used = got.get("said") or c["target_text"], native.get("use_xvector")
        with open(meta, "w") as f:
            json.dump({"target_text": target, "use_xvector": used, **base}, f, ensure_ascii=False)
        return {**base, "path": out, "dur": round(float(got["audio"]["dur"]), 2), "secs": round(secs, 2), "cached": False,
                "target_text": target, "use_xvector": used}

    def _run(self, p, item, run, units, job):
        """One run of one item on the plugin's worker, in the GPU lane: (the item's result, the run's seconds)."""
        try:
            c = self.sync(p)
        except RuntimeError:  # its environment is not set up
            raise NotInstalled(NOT_INSTALLED) from None
        was_loaded, loads = c.loaded, c.stats.get("loads", 0)
        expected = units * self._secs_per_unit if self._secs_per_unit else None
        try:
            with self._lock:
                self._stop.clear()
                self._busy = True
                try:
                    r = self.pool.run(p, OP, [item], options=run, job=job, should_stop=self._stop.is_set, expected=expected)
                finally:
                    self._busy = False
        except protocol.Cancelled:
            self.counts["cancelled"] += 1
            raise Cancelled("edit stopped") from None
        except (RuntimeError, protocol.WorkerError) as ex:
            c = self._client(p)
            if not was_loaded and not isinstance(ex, protocol.OutOfMemory) and (c is None or c.stats.get("loads", 0) == loads):
                raise RuntimeError(START_FAILED.format(log=self.pool.log_path)) from None  # it never started or loaded
            raise RuntimeError(str(ex) or "the edit failed") from None
        got = (r.get("items") or [{}])[0]
        if not got.get("ok"):
            err = got.get("error") or {}
            if err.get("code") == "invalid":
                raise speech_edit.EditError(err.get("message") or "the edit is not possible")
            raise RuntimeError(err.get("message") or "the edit failed")
        return got, float(r.get("secs") or 0.0)
