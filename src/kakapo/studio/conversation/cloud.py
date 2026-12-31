"""In-memory, single-chat grants. The global model configuration never changes."""
import contextlib
import secrets
import threading
import time

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from kakapo import cancellation, cloud_inference
from kakapo.project.model import ProjectError, ProjectNotFound

from . import sessions
from .modes import INTERACTIVE

PROVIDERS = cloud_inference.PROVIDERS
HEADER = "X-Kakapo-Chat"
REQUESTS = 20
TOKENS = 100_000
EXPIRED = "Cloud access ended. Start a new cloud chat or choose Local."
LIMIT = "This chat reached its cloud usage limit. Start a new chat to continue."
FAILED = "Cloud request failed. Check your key, model and provider limits. No automatic retry."


class Paused(Exception):
    """A safe message. Escape the ordinary model retry and fallback handlers."""


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=256)
    accepted: StrictBool
    context: dict
    requests: int = Field(default=REQUESTS, ge=1, le=REQUESTS, strict=True)
    tokens: int = Field(default=TOKENS, ge=1, le=TOKENS, strict=True)


def _local(request):
    from kakapo.studio.plugins_api import require_local
    from kakapo.studio.server import LOCAL_NAMES, foreign_request, host_name

    require_local(request)
    if host_name(request.headers.get("host")) not in LOCAL_NAMES or foreign_request(request):
        raise HTTPException(403, "Use this feature in Studio on this computer.")


def _policy(service, ctx):
    if ctx.get("voice") or ctx.get("direct") or ctx.get("dirty") or ctx.get("reviewSession"):
        raise Paused("Open a saved project or script to start a cloud chat.")
    if ctx.get("project"):
        try:
            project = service.workflow.plans.store.load(ctx["project"])
        except (ProjectNotFound, ProjectError, OSError, KeyError):
            raise Paused("Open this project again.") from None
        if project.policy != "personal":
            raise Paused("Cloud chat is available only for personal projects.")
    elif ctx.get("book") and ctx.get("chapter"):
        from kakapo.studio import scene_copy

        shelf = service.workflow.shelf
        with shelf.lock, shelf.chapters.store.lock:
            _, project, _ = scene_copy._saved(shelf, ctx["book"], ctx["chapter"])
        if project and project.policy != "personal":
            raise Paused("Cloud chat is available only for personal projects.")


class Grant:
    """Only server-owned chat state. Neither the API key nor the grant handle enters a model frame."""

    def __init__(self, provider, key, models):
        self.provider = provider
        self.key = key
        self.models = models
        self.until = time.monotonic() + 300
        self.lock = threading.Lock()
        self.stop = None
        self.model = self.document = self.session = None
        self.turn = None
        self.pending_direction = None
        self.history = []
        self.calls = self.tokens = 0
        self.estimated = False

    def check(self):
        if not self.key or time.monotonic() >= self.until:
            self.revoke()
            raise Paused(EXPIRED)

    def revoke(self):
        self.key = None
        if stop := self.stop:
            stop.set()
        self.pending_direction = None
        self.history.clear()

    def approve(self, service, consent, ctx):
        self.check()
        if self.model or not consent.accepted or consent.model not in self.models:
            raise Paused("Select an available model and confirm text sharing.")
        _policy(service, ctx)
        if ctx.get("enhance") == "book":
            raise Paused("Choose a single chapter for cloud chat.")
        self.document = sessions.document(ctx)
        self.model = consent.model
        self.max_calls, self.max_tokens = consent.requests, consent.tokens
        self.until = time.monotonic() + 4 * 3600

    def usage(self):
        return dict(requests=self.calls, tokens=self.tokens, estimated=self.estimated,
                    maxRequests=self.max_calls, maxTokens=self.max_tokens)

    def run(self, service, body):
        from .cloud_turn import CloudDirector

        self.check()
        ctx = body.context.editor()
        if not self.model or self.document != sessions.document(ctx) or body.session != (self.session or "new"):
            raise Paused("This cloud chat belongs to another document or conversation.")
        if (ctx.get("enhance") == "book" or body.attachments or body.goalRound or body.planDecision or body.intent not in ("auto", "preview")
                or body.mode not in (INTERACTIVE, None) or
                any(key and key != self.turn for key in (body.previous, body.historyFrom))):
            raise Paused("Use interactive chat without attachments or start a fresh conversation.")
        _policy(service, ctx)
        director = CloudDirector(self, service, ctx)
        self.pending_direction = None
        with self.running():
            card = service.ask(body, cloud=director)
        self.session, self.turn = card.get("session"), card.get("turn")
        self.check()
        self.history = (self.history + director.exchange)[-12:]
        return dict(card, cloudUsage=self.usage())

    @contextlib.contextmanager
    def running(self):
        self.stop = cancellation.current() or threading.Event()
        try:
            with cancellation.using(self.stop):
                self.check()
                yield
        finally:
            self.stop = None

    def estimate(self, messages, tools):
        self.check()
        try:
            client = cloud_inference.completion(self.provider, self.model, self.key)
            needed = client.estimate(messages=messages, tools=tools)
        except cloud_inference.CloudError as exc:
            raise Paused(str(exc)) from None
        if needed > client.context_tokens:
            raise Paused("This selection is too large for the cloud model. Choose a shorter passage.")
        if self.calls >= self.max_calls or self.tokens + needed > self.max_tokens:
            raise Paused(LIMIT)
        return client, needed

    def generate(self, service, ctx, messages, tools):
        client, needed = self.estimate(messages, tools)
        return self.send(service, ctx, needed, lambda: client.tool_chat(messages=messages, tools=tools))

    def send(self, service, ctx, needed, invoke):
        """Charge the same request and token budget for chat and separately approved picture calls."""
        _policy(service, ctx)
        cancellation.checkpoint()
        self.check()
        if self.calls >= self.max_calls or self.tokens + needed > self.max_tokens:
            raise Paused(LIMIT)
        self.calls += 1
        self.tokens += needed
        try:
            result = invoke()
            counts = result["usage"]
            total = counts["prompt_tokens"] + counts["completion_tokens"]
            if type(total) is not int or total <= 0:
                raise ValueError
            self.tokens += total - needed
            answer = result["message"]
        except cloud_inference.CloudError as exc:
            if exc.usage is not None:
                self.tokens += exc.usage["prompt_tokens"] + exc.usage["completion_tokens"] - needed
            else:
                self.estimated = True
            raise Paused(str(exc)) from None
        except cancellation.Stopped:
            self.estimated = True
            raise
        except Exception:
            self.estimated = True
            raise Paused(FAILED) from None
        cancellation.checkpoint()
        self.check()
        return answer


class Connections:
    def __init__(self):
        self.items = {}
        self.cleanup = None
        self.lock = threading.Lock()

    def _purge(self):
        for token, grant in list(self.items.items()):
            if time.monotonic() >= grant.until or not grant.key:
                self.items.pop(token).revoke()

    def _expire(self):
        with self.lock:
            self.cleanup = None
            self._purge()
            self._schedule()

    def _schedule(self):
        if not self.items or self.cleanup:
            return
        # No active traffic is required to forget an abandoned key.
        self.cleanup = threading.Timer(60, self._expire)
        self.cleanup.daemon = True
        self.cleanup.start()

    def issue(self, grant):
        token = secrets.token_urlsafe(32)
        with self.lock:
            self._purge()
            if len(self.items) >= 16:
                raise HTTPException(429, "Too many cloud sessions. Disconnect an unused one.")
            self.items[token] = grant
            self._schedule()
        return token

    @contextlib.contextmanager
    def access(self, request):
        _local(request)
        with self.lock:
            self._purge()
            grant = self.items.get(request.headers.get(HEADER))
            if not grant:
                raise HTTPException(409, EXPIRED)
            if not grant.lock.acquire(blocking=False):
                raise HTTPException(409, "This cloud chat is already busy.")
        try:
            yield grant
        except Paused as exc:
            raise HTTPException(409, str(exc)) from None
        finally:
            grant.lock.release()


def mount(router, service):
    from . import cloud_direction

    connections = Connections()
    cloud_direction.mount(router, service, connections)

    @router.post("/cloud/models")
    def models(provider: str, request: Request, response: Response):
        _local(request)
        key = request.headers.get("X-Kakapo-Provider-Key", "")
        if provider not in PROVIDERS or not key.isascii() or not key.isprintable() or not 1 <= len(key.strip()) <= 512:
            raise HTTPException(422, "Select a provider and enter an API key.")
        try:
            choices = cloud_inference.models(provider, key.strip())
        except cloud_inference.CloudError as exc:
            raise HTTPException(502, str(exc)) from None
        except Exception:
            raise HTTPException(502, "Cannot list models. Check your API key and provider access.") from None
        if not choices:
            raise HTTPException(409, "No models available with this key.")
        response.headers["Cache-Control"] = "no-store"
        return dict(ticket=connections.issue(Grant(provider, key.strip(), choices)), models=choices,
                    requests=REQUESTS, tokens=TOKENS)

    @router.post("/cloud/start")
    def start(body: Consent, request: Request, response: Response):
        from . import Context

        try:
            ctx = Context.model_validate(body.context).editor()
        except ValueError:
            raise HTTPException(422, "Choose a valid document.") from None
        with connections.access(request) as grant:
            grant.approve(service, body, ctx)
            response.headers["Cache-Control"] = "no-store"
            return grant.usage()

    @router.post("/cloud/stop")
    def stop(request: Request):
        _local(request)
        with connections.lock:
            grant = connections.items.pop(request.headers.get(HEADER), None)
            if grant:
                grant.revoke()
        return {"disconnected": True}

    @router.post("/cloud/usage")
    def usage(request: Request):
        with connections.access(request) as grant:
            if not grant.model:
                raise HTTPException(409, EXPIRED)
            return grant.usage()

    return connections
