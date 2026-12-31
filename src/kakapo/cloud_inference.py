"""One request at a time to a cloud language model, with a key the user supplied for this session.

Two providers, each at one fixed official address: OpenAI (Responses) and Anthropic (Messages). This module only
translates and transports. Who may use it, for which chat and document, what may be sent and how much, is decided by
the caller before every call. Nothing here is offered to llm_providers, so no local or background work can reach it.

    models(provider, key) -> [model id, …]
    c = completion(provider, model, key)
    c.tool_chat(messages=…, tools=…) -> {"message": Chat Completions assistant message, "usage": {…}}

Messages and tools use the Chat Completions shapes of studio/conversation/function_calls.py. Each call makes one
request: no retry, redirect, proxy or other model. Every failure is a CloudError with a fixed sentence. Provider text,
the key and the content never reach an error, and nothing is printed or logged.
"""
from __future__ import annotations

import http.client
import json
import re
import socket
import ssl
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from urllib.parse import quote

from kakapo import cancellation, llm_builtin, portable

ANTHROPIC_VERSION = "2026-10-21"

# The providers do not state these for every model, so they are assumptions. A smaller model refuses the request.
CONTEXT_TOKENS = 128_000
RESPONSE_TOKENS = 16_384  # hidden reasoning counts toward it

CONNECT_TIMEOUT = 15
LIST_TIMEOUT = 30
CHAT_TIMEOUT = 300
MAX_REQUEST = 2 * 2 ** 20
MAX_ANSWER = 8 * 2 ** 20
MAX_ERROR = 64 * 2 ** 10
MAX_PAGES = 10

_KEY = re.compile(r"[!-~]{8,512}")  # visible ASCII: nothing that could end or fold a header
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}")

_SENTENCES = {
    "request": "Studio could not prepare this request. Nothing was sent.",
    "key": "The provider did not accept this API key.",
    "billing": "The provider account has no credit left or reached a spending limit.",
    "access": "This provider account is not allowed to make this request.",
    "model": "This model is not available to the provider account.",
    "rate": "The provider is limiting requests for this account. Wait before trying again.",
    "too_long": "This request is too large for the cloud model.",
    "rejected": "The provider rejected this request. The model may not support this kind of chat.",
    "refused": "The model declined to answer.",
    "cut_off": "The model reached its response limit before finishing. Nothing from it was used.",
    "unreadable": "The provider sent an answer Studio cannot read.",
    "timeout": "The provider took too long to answer.",
    "network": "Studio could not reach the provider.",
    "service": "The provider had a problem and did not answer.",
}
_STATUS = {401: "key", 402: "billing", 403: "access", 404: "model", 408: "timeout", 413: "too_long", 429: "rate",
           504: "timeout"}
_REASONS = {  # documented error codes that say more than the status
    "context_length_exceeded": "too_long", "model_not_found": "model", "invalid_api_key": "key",
    "insufficient_quota": "billing", "credit_balance_exhausted": "billing", "billing_error": "billing",
    "organization_spend_limit_exceeded": "billing", "project_spend_limit_exceeded": "billing",
    "api_key_spend_limit_exceeded": "billing", "organization_usage_limit_exceeded": "billing",
    "rate_limit_exceeded": "rate",
}


def _usage(prompt=0, completion=0):
    return dict(prompt_tokens=prompt, completion_tokens=completion)


class CloudError(llm_builtin.Unavailable):
    """Why a cloud request gave nothing usable. `usage` is what it used, or None when that is unknown."""

    def __init__(self, code, *, status=None, usage=None):
        super().__init__(_SENTENCES[code])
        self.code, self.status, self.usage = code, status, usage


def _unsent(code):
    return CloudError(code, usage=_usage())


# ---------------- transport
def _connect(provider):
    """An unopened connection to the provider's one address."""
    context = None
    if portable.WINDOWS:  # Windows fetches a missing root certificate itself, as portable.windows_certificates says
        try:
            import truststore

            context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except ImportError:
            pass
    return http.client.HTTPSConnection(_ADAPTERS[provider].host, 443, timeout=CONNECT_TIMEOUT,
                                       context=context or ssl.create_default_context())


class _Guard:
    """Shut the socket when the user stops the request or its time is up, even while the provider sends nothing."""

    def __init__(self, sock, deadline):
        self.sock, self.deadline, self.stop = sock, deadline, cancellation.current()
        self.expired, self.done = False, threading.Event()

    def __enter__(self):
        threading.Thread(target=self._watch, name="cloud-request-stop", daemon=True).start()
        return self

    def _watch(self):
        while not self.done.wait(0.05):
            self.expired = time.monotonic() >= self.deadline
            if self.expired or self.stop is not None and self.stop.is_set():
                try:
                    # Not SSLSocket.shutdown: it drops the TLS state another thread is reading with.
                    socket.socket.shutdown(self.sock, socket.SHUT_RDWR)
                except OSError:
                    pass
                return

    def __exit__(self, *exc):
        self.done.set()


def _exchange(provider, key, method, path, body, deadline):
    """One HTTP exchange -> (status, bytes). Raises CloudError or cancellation.Stopped, never a transport error."""
    headers = {"Accept": "application/json", "Accept-Encoding": "identity", "User-Agent": "Kakapo-Studio"}
    headers.update(_ADAPTERS[provider].authorization(key))
    if body is not None:
        headers["Content-Type"] = "application/json"
    cancellation.checkpoint()
    connection = response = guard = result = None
    failed, sent = "network", False
    # Failures are raised after the except clauses, so an error never carries the exception (and its data) behind it.
    try:
        connection = _connect(provider)
        connection.auto_open = False  # one connection: request() never opens another
        connection.connect()
        cancellation.checkpoint()
        # Kept here: a response that closes the connection takes the socket over and the connection forgets it.
        sock = connection.sock
        sock.settimeout(max(0.1, deadline - time.monotonic()))
        with _Guard(sock, deadline) as guard:
            sent = True
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            limit = MAX_ANSWER if response.status == 200 else MAX_ERROR
            data = response.read(limit + 1)
            if response.status == 200 and len(data) > limit:
                failed = "unreadable"
            elif response.status != 200 or not response.length:  # a length left over means the answer was cut short
                result = response.status, data
    except TimeoutError:
        failed = "timeout"
    except (OSError, http.client.HTTPException, ValueError):
        pass
    finally:
        for item in (response, connection):
            if item is not None:
                item.close()
    cancellation.checkpoint()  # a stopped request closed its own connection: whatever that broke, it was stopped
    if guard is not None and guard.expired:
        result, failed = None, "timeout"
    if result is None:
        raise CloudError(failed, usage=None if sent else _usage())
    return result


def _json(data):
    try:
        value = json.loads(data)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _reason(error):
    """The code for a provider's error object. Only its documented code and type are read, never its message."""
    if isinstance(error, dict):
        for name in ("code", "type"):
            if isinstance(error.get(name), str) and error[name] in _REASONS:
                return _REASONS[error[name]]
    return None


def _call(provider, key, method, path, body, deadline):
    """The provider's JSON answer to one request."""
    status, data = _exchange(provider, key, method, path, body, deadline)
    answer = _json(data)
    if status != 200:
        client = 400 <= status < 500
        code = client and _reason((answer or {}).get("error")) or _STATUS.get(status) or ("rejected" if client else "service")
        # The provider turned the request down before the model ran, unless the fault was its own.
        raise CloudError(code, status=status, usage=_usage() if client else None)
    if answer is None:
        raise CloudError("unreadable", status=status)
    return answer


def _checked(provider, key):
    if provider not in _ADAPTERS:
        raise _unsent("request")
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise _unsent("key")


# ---------------- models
def models(provider, key):
    """The ids the account may use, in the provider's order. The list does not say which can hold a chat."""
    _checked(provider, key)
    deadline = time.monotonic() + LIST_TIMEOUT
    adapter = _ADAPTERS[provider]
    url, found = adapter.catalog, []
    for _ in range(MAX_PAGES):
        page = _call(provider, key, "GET", url, None, deadline)
        rows, last = page.get("data"), page.get("last_id")
        if not isinstance(rows, list) or not all(isinstance(row, dict) and isinstance(row.get("id"), str) for row in rows):
            break
        found += [row["id"] for row in rows if _MODEL.fullmatch(row["id"])]
        if page.get("has_more") is not True:
            return list(dict.fromkeys(found))
        if not isinstance(last, str) or not last:
            break
        separator = "&" if "?" in adapter.catalog else "?"
        url = f"{adapter.catalog}{separator}{adapter.cursor}={quote(last, safe='')}"
    raise CloudError("unreadable", status=200)


# ---------------- wire formats
def _text(value):
    if not isinstance(value, str):
        raise ValueError
    return value


def _turns(messages):
    """The instructions, and every other message as (role, text, calls, call id)."""
    system, turns = [], []
    for message in messages:
        role, text = message["role"], _text(message.get("content") or "")
        if role == "system":
            system.append(text)
            continue
        if role not in ("user", "assistant", "tool"):
            raise ValueError
        calls = [(_text(call["id"]), _text(call["function"]["name"]), _text(call["function"]["arguments"]))
                 for call in message.get("tool_calls") or ()]
        if calls and role != "assistant":
            raise ValueError
        turns.append((role, text, calls, _text(message["tool_call_id"]) if role == "tool" else None))
    if not turns:
        raise ValueError
    return "\n\n".join(system), turns


def _openai_body(model, messages, tools):
    system, turns = _turns(messages)
    items = []
    for role, text, calls, ref in turns:
        if role == "tool":
            items.append(dict(type="function_call_output", call_id=ref, output=text))
            continue
        if text or not calls:
            items.append(dict(role=role, content=text))
        items += [dict(type="function_call", call_id=i, name=name, arguments=args) for i, name, args in calls]
    body = dict(model=model, input=items, max_output_tokens=RESPONSE_TOKENS, store=False, stream=False)
    if system:
        body["instructions"] = system
    if tools:
        # Not strict: strict schemas would make every optional field required. Studio checks the arguments itself.
        body["tools"] = [dict(type="function", name=f["name"], description=f.get("description", ""),
                              parameters=f["parameters"], strict=False) for f in (tool["function"] for tool in tools)]
    return body


def _anthropic_body(model, messages, tools):
    system, turns = _turns(messages)
    out = []
    for role, text, calls, ref in turns:
        if role == "tool":
            role, blocks = "user", [dict(type="tool_result", tool_use_id=ref, content=text)]
        else:
            blocks = [dict(type="text", text=text)] if text.strip() else []  # blank text blocks are refused
            for i, name, args in calls:
                args = json.loads(args)
                if not isinstance(args, dict):
                    raise ValueError
                blocks.append(dict(type="tool_use", id=i, name=name, input=args))
        if not blocks:
            continue
        if out and out[-1]["role"] == role:  # the results of one turn's calls belong in one message
            out[-1]["content"] += blocks
        else:
            out.append(dict(role=role, content=blocks))
    if not out:
        raise ValueError
    body = dict(model=model, messages=out, max_tokens=RESPONSE_TOKENS, stream=False)
    if system:
        body["system"] = system
    if tools:
        body["tools"] = [dict(name=f["name"], description=f.get("description", ""), input_schema=f["parameters"])
                         for f in (tool["function"] for tool in tools)]
    return body


# One constrained report, with no executable tool or editor authority.
REPORT = "report_observations"
# Reserve for a 384px picture including provider-specific overhead. The
# provider's actual token counts replace the estimate after every request.
IMAGE_TOKENS = 256


def _openai_picture(model, images, question, schema, limit):
    parts = [dict(type="input_image", image_url="data:image/jpeg;base64," + data, detail="low") for data in images]
    parts.append(dict(type="input_text", text=question))
    return dict(model=model, input=[dict(role="user", content=parts)], store=False, stream=False,
                max_output_tokens=limit, tools=[dict(type="function", name=REPORT, parameters=schema, strict=True)],
                tool_choice=dict(type="function", name=REPORT), parallel_tool_calls=False)


def _anthropic_picture(model, images, question, schema, limit):
    parts = [dict(type="image", source=dict(type="base64", media_type="image/jpeg", data=data)) for data in images]
    parts.append(dict(type="text", text=question))
    return dict(model=model, messages=[dict(role="user", content=parts)], stream=False,
                max_tokens=limit, tools=[dict(name=REPORT, input_schema=schema)],
                tool_choice=dict(type="tool", name=REPORT, disable_parallel_tool_use=True))


def _count(usage, *names):
    """The sum of the named counts, or None unless the first is a count and the others are counts or absent."""
    if not isinstance(usage, dict):
        return None
    values = [usage.get(names[0]), *(usage.get(name) or 0 for name in names[1:])]
    return sum(values) if all(type(value) is int and value >= 0 for value in values) else None


def _spent(usage, *prompt):
    prompt, completion = _count(usage, *prompt), _count(usage, "output_tokens")
    return None if prompt is None or completion is None else _usage(prompt, completion)


def _openai_answer(answer):
    """-> (what stopped it or None, text, [(name, arguments)])"""
    status = answer.get("status")
    if status == "incomplete":
        details = answer.get("incomplete_details")
        why = details.get("reason") if isinstance(details, dict) else None
        return {"max_output_tokens": "cut_off", "content_filter": "refused"}.get(why, "unreadable"), "", []
    if status == "failed":
        return _reason(answer.get("error")) or "service", "", []
    if status != "completed":
        return "unreadable", "", []
    texts, calls = [], []
    for item in answer["output"]:
        kind = item["type"]
        if kind == "message":
            for part in item["content"]:
                if part["type"] == "refusal":
                    return "refused", "", []
                if part["type"] != "output_text":
                    raise ValueError
                texts.append((item.get("phase"), _text(part["text"])))
        elif kind == "function_call":
            calls.append((_text(item["name"]), _text(item["arguments"])))
        elif kind != "reasoning":  # nothing else was asked for
            raise ValueError
    # A model may comment on its work before the answer. Only the answer is the reply.
    final = [text for phase, text in texts if phase != "commentary"]
    return None, "".join(final or [text for _, text in texts]), calls


def _anthropic_answer(answer):
    """-> (what stopped it or None, text, [(name, arguments)])"""
    stop = answer.get("stop_reason")
    if stop not in ("end_turn", "tool_use"):
        return {"max_tokens": "cut_off", "refusal": "refused",
                "model_context_window_exceeded": "too_long"}.get(stop, "unreadable"), "", []
    texts, calls = [], []
    for block in answer["content"]:
        kind = block["type"]
        if kind == "text":
            texts.append(_text(block["text"]))
        elif kind == "tool_use":
            if not isinstance(block["input"], dict):
                raise ValueError
            calls.append((_text(block["name"]), json.dumps(block["input"], ensure_ascii=False, allow_nan=False)))
        elif kind not in ("thinking", "redacted_thinking"):
            raise ValueError
    if bool(calls) != (stop == "tool_use"):
        raise ValueError
    return None, "".join(texts), calls


@dataclass(frozen=True)
class _Adapter:
    """Only first-party code can associate a key with a destination and authentication scheme."""

    label: str
    host: str
    catalog: str
    cursor: str
    authorization: Callable[[str], dict]
    endpoint: str
    encode: Callable
    decode: Callable
    input_counts: tuple[str, ...]
    picture: Callable | None = None


_ADAPTERS = {
    "openai": _Adapter(
        label="OpenAI", host="api.openai.com", catalog="/v1/models", cursor="after",
        authorization=lambda key: {"Authorization": "Bearer " + key},
        endpoint="/v1/responses", encode=_openai_body, decode=_openai_answer, picture=_openai_picture, input_counts=("input_tokens",)),
    "anthropic": _Adapter(
        label="Anthropic", host="api.anthropic.com", catalog="/v1/models?limit=1000", cursor="after_id",
        authorization=lambda key: {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION},
        endpoint="/v1/messages", encode=_anthropic_body, decode=_anthropic_answer, picture=_anthropic_picture,
        input_counts=("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
}
PROVIDERS = {key: adapter.label for key, adapter in _ADAPTERS.items()}
_MALFORMED = (KeyError, TypeError, ValueError, AttributeError, RecursionError)


class Completion:
    """One provider's model and the key to use it, for as long as the caller keeps this object."""

    __slots__ = ("provider", "model", "_key")
    context_tokens = CONTEXT_TOKENS
    response_tokens = RESPONSE_TOKENS

    def __init__(self, provider, model, key):
        self.provider, self.model, self._key = provider, model, key

    def __repr__(self):
        return f"<cloud model {self.provider}:{self.model}>"

    def __reduce_ex__(self, protocol):
        raise TypeError("A cloud model's key is never copied or saved.")

    def _body(self, messages, tools):
        body = None
        try:
            body = json.dumps(_ADAPTERS[self.provider].encode(self.model, messages, tools), ensure_ascii=False,
                              allow_nan=False, separators=(",", ":"))
        except _MALFORMED:
            pass
        if body is None:
            raise _unsent("request")
        return body

    def _estimate(self, body, output=None):
        ascii_chars = len(body) if body.isascii() else sum(ch.isascii() for ch in body)
        return ascii_chars // 3 + len(body) - ascii_chars + 1 + (output or self.response_tokens)

    def estimate(self, *, messages, tools):
        """About the most tokens this request can use, to reserve before sending it. The provider's count can differ."""
        return self._estimate(self._body(messages, tools))

    def tool_chat(self, *, messages, tools):
        body = self._body(messages, tools)
        data = body.encode("utf-8", "replace")
        if self._estimate(body) > self.context_tokens or len(data) > MAX_REQUEST:
            raise _unsent("too_long")
        return self._request(data)

    def picture(self, images, question, schema, limit):
        """Return an estimate and a deferred call for one approved set of thumbnails.

        Count image tokens separately from the serialized base64 transport.
        Generic text chat remains unable to send images.
        """
        encode = _ADAPTERS[self.provider].picture
        if not encode or not images or not 1 <= limit <= self.response_tokens:
            raise _unsent("request")
        limit = max(512, limit)
        data = None
        try:
            body = encode(self.model, images, question, schema, limit)
            raw = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            header = json.dumps(encode(self.model, [], question, schema, limit), ensure_ascii=False)
            data = raw.encode("utf-8")
        except _MALFORMED:
            pass
        if data is None:
            raise _unsent("request")
        needed = self._estimate(header, limit) + IMAGE_TOKENS * len(images)
        if needed > self.context_tokens or len(data) > MAX_REQUEST:
            raise _unsent("too_long")
        return needed, partial(self._request, data)

    def _request(self, data):
        adapter = _ADAPTERS[self.provider]
        answer = _call(self.provider, self._key, "POST", adapter.endpoint, data, time.monotonic() + CHAT_TIMEOUT)
        usage = _spent(answer.get("usage"), *adapter.input_counts)
        problem, text, calls = "unreadable", "", []
        try:
            problem, text, calls = adapter.decode(answer)
        except _MALFORMED:
            pass
        if problem or usage is None:  # an answer that does not say what it used cannot be counted
            raise CloudError(problem or "unreadable", status=200, usage=usage)
        return dict(message=dict(role="assistant", content=text.strip(), tool_calls=[
            dict(type="function", function=dict(name=name, arguments=args)) for name, args in calls]), usage=usage)


def completion(provider, model, key):
    """The chosen model, ready to call. Nothing is sent until it is called."""
    _checked(provider, key)
    if not isinstance(model, str) or not _MODEL.fullmatch(model):
        raise _unsent("model")
    return Completion(provider, model, key)
