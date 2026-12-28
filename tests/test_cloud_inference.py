"""Cloud requests go to one fixed address once, carry only what was given and fail without repeating anything secret.

The transport runs against a loopback server. No test reaches a provider or uses a real key.
"""
import copy
import http.client
import json
import pickle
import ssl
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from kakapo import cancellation, cloud_inference, llm, llm_builtin
from kakapo.cloud_inference import CloudError
from kakapo.llm_functions import assistant_message
from kakapo.studio.conversation import function_calls

KEY = "test-key-0123456789"
SECRET = "The manuscript says hello."
ZERO = dict(prompt_tokens=0, completion_tokens=0)
SPENT = dict(prompt_tokens=11, completion_tokens=7)
TOOLS = [dict(type="function", function=dict(name="studio_clip", description="Edit a clip.", parameters=dict(
    type="object", properties=dict(gain=dict(type="number")), required=[], additionalProperties=False)))]
MESSAGES = [
    dict(role="system", content="Rules"),
    dict(role="user", content=SECRET),
    dict(role="assistant", content="", tool_calls=[
        dict(id="read_0", type="function", function=dict(name="assistant_lookup", arguments='{"source":"a"}')),
        dict(id="read_1", type="function", function=dict(name="assistant_lookup", arguments='{"source":"b"}'))]),
    dict(role="tool", tool_call_id="read_0", content="A"),
    dict(role="tool", tool_call_id="read_1", content="B"),
]


@pytest.fixture
def server(monkeypatch):
    """A loopback provider. `reply` is (status, headers, body) or a function that takes the handler."""
    state = SimpleNamespace(seen=[], reply=None, release=threading.Event(), connected=[])

    class Handler(BaseHTTPRequestHandler):
        def handle_one(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            state.seen.append(SimpleNamespace(method=self.command, path=self.path, headers=dict(self.headers),
                                              body=json.loads(body) if body else None))
            reply = state.reply.pop(0) if isinstance(state.reply, list) else state.reply
            if callable(reply):
                return reply(self)
            status, headers, data = reply
            data = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(status)
            for name, value in {"Content-Length": str(len(data)), **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = handle_one

        def log_message(self, *args):
            pass

    web = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    web.daemon_threads = True
    threading.Thread(target=web.serve_forever, args=(0.01,), daemon=True).start()

    def connect(provider):
        state.connected.append(provider)
        return http.client.HTTPConnection("127.0.0.1", web.server_port, timeout=5)

    monkeypatch.setattr(cloud_inference, "_connect", connect)
    yield state
    state.release.set()
    web.shutdown()
    web.server_close()


def openai(*output, status="completed", **extra):
    return dict(status=status, output=list(output), usage=dict(input_tokens=11, output_tokens=7), **extra)


def said(text, **extra):
    return dict(type="message", role="assistant", content=[dict(type="output_text", text=text)], **extra)


def anthropic(*content, stop="end_turn"):
    return dict(stop_reason=stop, content=list(content), usage=dict(
        input_tokens=1, cache_creation_input_tokens=None, cache_read_input_tokens=10, output_tokens=7))


ANSWERS = {"openai": openai(said("Hi")), "anthropic": anthropic(dict(type="text", text="Hi"))}
both = pytest.mark.parametrize("provider", ["openai", "anthropic"])


def chat(provider, messages=MESSAGES, tools=TOOLS):
    return cloud_inference.completion(provider, "some-model", KEY).tool_chat(messages=messages, tools=tools)


def refused(call, *args):
    with pytest.raises(CloudError) as caught:
        call(*args)
    error = caught.value
    shown = "".join(traceback.format_exception(error)) + repr(error) + repr(vars(error))
    assert KEY not in shown and SECRET not in shown and "PROVIDER TEXT" not in shown
    assert error.__context__ is None and error.__cause__ is None
    return error


# ---------------- the address
def test_only_the_official_hosts_are_used_with_verified_certificates(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    for provider, host in (("openai", "api.openai.com"), ("anthropic", "api.anthropic.com")):
        connection = cloud_inference._connect(provider)  # not opened
        assert isinstance(connection, http.client.HTTPSConnection) and connection.sock is None
        assert (connection.host, connection.port, connection._tunnel_host) == (host, 443, None)
        assert connection._context.verify_mode == ssl.CERT_REQUIRED and connection._context.check_hostname


@pytest.mark.parametrize("args, code", [
    (("other", "some-model", KEY), "request"), (("openai", "some-model", ""), "key"),
    (("openai", "some-model", None), "key"), (("openai", "some-model", KEY + "\r\nX-Other: 1"), "key"),
    (("anthropic", "some-model", KEY + "é"), "key"), (("openai", "", KEY), "model"), (("openai", "a b", KEY), "model"),
])
def test_unusable_choices_send_nothing(server, args, code):
    error = refused(cloud_inference.completion, *args)
    assert (error.code, error.usage) == (code, ZERO) and not server.connected


# ---------------- requests
def test_openai_request(server):
    server.reply = 200, {}, ANSWERS["openai"]
    assert chat("openai") == dict(message=dict(role="assistant", content="Hi", tool_calls=[]), usage=SPENT)
    sent, = server.seen
    assert (sent.method, sent.path, sent.headers["Authorization"]) == ("POST", "/v1/responses", "Bearer " + KEY)
    assert sent.body == dict(
        model="some-model", instructions="Rules", store=False, stream=False,
        max_output_tokens=cloud_inference.RESPONSE_TOKENS,
        input=[dict(role="user", content=SECRET),
               dict(type="function_call", call_id="read_0", name="assistant_lookup", arguments='{"source":"a"}'),
               dict(type="function_call", call_id="read_1", name="assistant_lookup", arguments='{"source":"b"}'),
               dict(type="function_call_output", call_id="read_0", output="A"),
               dict(type="function_call_output", call_id="read_1", output="B")],
        tools=[dict(type="function", strict=False, **TOOLS[0]["function"])])


def test_anthropic_request(server):
    server.reply = 200, {}, ANSWERS["anthropic"]
    assert chat("anthropic") == dict(message=dict(role="assistant", content="Hi", tool_calls=[]), usage=SPENT)
    sent, = server.seen
    assert (sent.method, sent.path, sent.headers["x-api-key"]) == ("POST", "/v1/messages", KEY)
    assert sent.headers["anthropic-version"] == cloud_inference.ANTHROPIC_VERSION and "Authorization" not in sent.headers
    fn = TOOLS[0]["function"]
    assert sent.body == dict(
        model="some-model", system="Rules", stream=False, max_tokens=cloud_inference.RESPONSE_TOKENS,
        messages=[dict(role="user", content=[dict(type="text", text=SECRET)]),
                  dict(role="assistant", content=[
                      dict(type="tool_use", id="read_0", name="assistant_lookup", input=dict(source="a")),
                      dict(type="tool_use", id="read_1", name="assistant_lookup", input=dict(source="b"))]),
                  dict(role="user", content=[dict(type="tool_result", tool_use_id="read_0", content="A"),
                                             dict(type="tool_result", tool_use_id="read_1", content="B")])],
        tools=[dict(name=fn["name"], description=fn["description"], input_schema=fn["parameters"])])


@both
def test_a_written_reply_needs_no_tools_and_odd_characters_are_safe(server, provider):
    server.reply = 200, {}, ANSWERS[provider]
    chat(provider, [dict(role="user", content="绿色 \ud800")], [])
    assert "tools" not in server.seen[0].body and "绿色 ?" in json.dumps(server.seen[0].body, ensure_ascii=False)


@both
def test_studio_messages_and_replays_are_accepted(server, provider):
    """The real assembly: history, an earlier read and a refused call."""
    server.reply = 200, {}, ANSWERS[provider]
    frame = dict(user="Now?", history=[dict(user="Hello", stage="written reply only", assistant="Hi")],
                 observations=[dict(query=dict(source="script"), helper="lookup", lines=["a"])],
                 rejected=[dict(calls=[dict(function="studio_clip", arguments=dict(gain=1))], code="bad", after_reads=1)])
    chat(provider, function_calls._messages(frame))
    body = json.dumps(server.seen[0].body)
    assert all(ref in body for ref in ("read_0", "call_0_0", "studio_clip"))
    if provider == "anthropic":
        roles = [message["role"] for message in server.seen[0].body["messages"]]
        assert roles[0] == "user" and all(a != b for a, b in zip(roles, roles[1:]))


@both
@pytest.mark.parametrize("messages", [
    [], [dict(role="system", content="Rules")], [dict(role="developer", content="x")], [dict(role="user", content=[1])],
    [dict(role="tool", content="x")], [dict(role="user", content=SECRET), dict(role="assistant", tool_calls=[{}])]])
def test_messages_it_cannot_translate_are_not_sent(server, provider, messages):
    error = refused(chat, provider, messages)
    assert (error.code, error.usage) == ("request", ZERO) and not server.connected


@both
def test_an_oversized_request_is_not_sent(server, provider):
    error = refused(chat, provider, [dict(role="user", content="word " * 80_000)])
    assert (error.code, error.usage) == ("too_long", ZERO) and not server.connected


def test_the_estimate_covers_the_whole_request_and_the_longest_answer(server):
    c = cloud_inference.completion("openai", "some-model", KEY)
    small = c.estimate(messages=MESSAGES, tools=[])
    assert c.response_tokens < small < c.estimate(messages=MESSAGES, tools=TOOLS) < c.context_tokens
    assert c.estimate(messages=[dict(role="user", content="字" * 1000)], tools=[]) > c.response_tokens + 1000
    assert not server.connected


# ---------------- answers
def test_openai_calls_and_commentary(server):
    call = dict(type="function_call", id="fc_1", call_id="c1", name="studio_clip", arguments='{"gain":2}')
    server.reply = 200, {}, openai(dict(type="reasoning", summary=[]), said("Looking", phase="commentary"), call)
    message = chat("openai")["message"]
    assert message == dict(role="assistant", content="Looking", tool_calls=[
        dict(type="function", function=dict(name="studio_clip", arguments='{"gain":2}'))])
    assert assistant_message(message) is message
    server.reply = 200, {}, openai(said("Working", phase="commentary"), said("Done", phase="final_answer"))
    assert chat("openai")["message"]["content"] == "Done"


def test_anthropic_calls(server):
    server.reply = 200, {}, anthropic(
        dict(type="thinking", thinking="private"), dict(type="text", text="One moment"),
        dict(type="tool_use", id="t1", name="studio_clip", input=dict(gain=2)), stop="tool_use")
    message = chat("anthropic")["message"]
    assert message["content"] == "One moment" and "private" not in json.dumps(message)
    call, = message["tool_calls"]
    assert call["function"]["name"] == "studio_clip" and json.loads(call["function"]["arguments"]) == dict(gain=2)


@pytest.mark.parametrize("provider, answer, code", [
    ("openai", openai(said("Ha"), status="incomplete", incomplete_details=dict(reason="max_output_tokens")), "cut_off"),
    ("openai", openai(status="incomplete", incomplete_details=dict(reason="content_filter")), "refused"),
    ("openai", openai(status="incomplete", incomplete_details=None), "unreadable"),
    ("openai", openai(status="failed", error=dict(code="rate_limit_exceeded", message="PROVIDER TEXT")), "rate"),
    ("openai", openai(status="failed", error=dict(code="server_error", message="PROVIDER TEXT")), "service"),
    ("openai", openai(status="in_progress"), "unreadable"),
    ("openai", openai(dict(type="message", content=[dict(type="refusal", refusal="PROVIDER TEXT")])), "refused"),
    ("openai", openai(dict(type="web_search_call")), "unreadable"),
    ("openai", openai(dict(type="function_call", name="x", arguments={})), "unreadable"),
    ("anthropic", anthropic(dict(type="text", text="Ha"), stop="max_tokens"), "cut_off"),
    ("anthropic", anthropic(stop="refusal"), "refused"),
    ("anthropic", anthropic(stop="model_context_window_exceeded"), "too_long"),
    ("anthropic", anthropic(stop="schema_enforcement_failed"), "unreadable"),
    ("anthropic", anthropic(stop="something_new"), "unreadable"),
    ("anthropic", anthropic(stop="tool_use"), "unreadable"),
    ("anthropic", anthropic(dict(type="tool_use", id="t", name="x", input={})), "unreadable"),
    ("anthropic", anthropic(dict(type="tool_use", id="t", name="x", input="{}"), stop="tool_use"), "unreadable"),
    ("anthropic", anthropic(dict(type="server_tool_use")), "unreadable"),
])
def test_an_unusable_answer_gives_nothing_but_still_counts(server, provider, answer, code):
    server.reply = 200, {}, answer
    error = refused(chat, provider)
    assert (error.code, error.usage) == (code, SPENT) and len(server.seen) == 1


@both
@pytest.mark.parametrize("usage", [None, {}, dict(input_tokens=1), dict(input_tokens=-1, output_tokens=1),
                                   dict(input_tokens=True, output_tokens=1), dict(input_tokens="1", output_tokens=1)])
def test_an_answer_without_a_count_is_refused_as_unknown_usage(server, provider, usage):
    server.reply = 200, {}, dict(ANSWERS[provider], usage=usage)
    error = refused(chat, provider)
    assert (error.code, error.usage) == ("unreadable", None)


# ---------------- failures
@both
@pytest.mark.parametrize("status, detail, code, usage", [
    (400, {}, "rejected", ZERO), (400, dict(code="context_length_exceeded"), "too_long", ZERO), (401, {}, "key", ZERO),
    (402, {}, "billing", ZERO), (403, {}, "access", ZERO), (404, {}, "model", ZERO), (413, {}, "too_long", ZERO),
    (429, {}, "rate", ZERO), (429, dict(code="project_spend_limit_exceeded"), "billing", ZERO),
    (429, dict(code="new_code", type="insufficient_quota"), "billing", ZERO), (429, dict(code=["x"]), "rate", ZERO),
    (500, {}, "service", None), (504, {}, "timeout", None), (529, {}, "service", None),
])
def test_a_refused_request_is_named_and_never_repeated(server, provider, status, detail, code, usage):
    server.reply = status, {"Retry-After": "0"}, dict(error=dict(detail, message="PROVIDER TEXT " + KEY))
    error = refused(chat, provider)
    assert (error.code, error.status, error.usage) == (code, status, usage) and len(server.seen) == 1


@both
def test_a_redirect_is_not_followed(server, provider):
    server.reply = 307, {"Location": "/elsewhere"}, {}
    assert refused(chat, provider).code == "service" and len(server.seen) == 1


def _cut_short(handler):
    handler.send_response(200)
    handler.send_header("Content-Length", "1000")
    handler.end_headers()
    handler.wfile.write(b'{"status"')


@pytest.mark.parametrize("reply, code", [
    ((200, {}, b"<html>PROVIDER TEXT"), "unreadable"), ((200, {}, [1]), "unreadable"),
    ((200, {}, b"[" * 100_000), "unreadable"), (_cut_short, "network"), (lambda handler: None, "network"),
])
def test_a_broken_answer_has_unknown_usage(server, reply, code):
    server.reply = reply
    error = refused(chat, "openai")
    assert (error.code, error.usage) == (code, None) and len(server.seen) == 1


def test_an_oversized_answer_is_refused(server, monkeypatch):
    monkeypatch.setattr(cloud_inference, "MAX_ANSWER", 100)
    server.reply = 200, {}, openai(said("x" * 500))
    assert refused(chat, "openai").code == "unreadable"


def test_no_connection_uses_nothing(monkeypatch):
    def connect(provider):
        raise OSError("no route " + SECRET)

    monkeypatch.setattr(cloud_inference, "_connect", connect)
    error = refused(chat, "openai")
    assert (error.code, error.usage) == ("network", ZERO)


def _trickle(state):
    """Keep every single read short so that only a limit on the whole request can end it."""
    def reply(handler):
        try:
            handler.wfile.write(b"HTTP/1.1 200 OK\r\n")
            while not state.release.wait(0.05):
                handler.wfile.write(b"X-Wait: 1\r\n")
        except OSError:
            pass
    return reply


def test_time_is_limited_for_the_whole_request(server, monkeypatch):
    monkeypatch.setattr(cloud_inference, "CHAT_TIMEOUT", 0.4)
    server.reply = _trickle(server)
    began = time.monotonic()
    error = refused(chat, "openai")
    assert (error.code, error.usage) == ("timeout", None) and time.monotonic() - began < 3


def test_stop_ends_a_request_the_provider_has_not_answered(server):
    server.reply = lambda handler: server.release.wait(10)
    event = threading.Event()
    threading.Timer(0.3, event.set).start()
    began = time.monotonic()
    with pytest.raises(cancellation.Stopped), cancellation.using(event):
        chat("anthropic")
    assert time.monotonic() - began < 3


def test_a_stopped_request_is_never_sent(server):
    event = threading.Event()
    with pytest.raises(cancellation.Stopped), cancellation.using(event):
        event.set()
        chat("openai")
    assert not server.connected


def test_shared_json_retries_do_not_repeat_a_cloud_failure(server):
    server.reply = 429, {}, {}

    def complete(prompt, schema, *, max_tokens):
        return chat("openai"), {}

    with pytest.raises(llm_builtin.Unavailable):
        llm.ask("x", dict(type="object", properties={}), completion=complete)
    assert len(server.seen) == 1


# ---------------- models
def test_openai_models(server):
    server.reply = 200, {}, dict(data=[dict(id="b"), dict(id="ft:a:org::1"), dict(id="bad id\n"), dict(id="b")], has_more=False)
    assert cloud_inference.models("openai", KEY) == ["b", "ft:a:org::1"]
    assert (server.seen[0].method, server.seen[0].path, server.seen[0].body) == ("GET", "/v1/models", None)


def test_model_pages_are_followed_at_the_same_address(server):
    server.reply = [(200, {}, dict(data=[dict(id="a")], has_more=True, last_id="a&b=/x")),
                    (200, {}, dict(data=[dict(id="b")], has_more=False, last_id="b"))]
    assert cloud_inference.models("anthropic", KEY) == ["a", "b"]
    assert [r.path for r in server.seen] == ["/v1/models?limit=1000", "/v1/models?limit=1000&after_id=a%26b%3D%2Fx"]


@both
@pytest.mark.parametrize("page", [{}, dict(data=[1]), dict(data=[dict(id=1)]), dict(data=[], has_more=True)])
def test_an_unreadable_model_list(server, provider, page):
    server.reply = 200, {}, page
    assert refused(cloud_inference.models, provider, KEY).code == "unreadable" and len(server.seen) == 1


def test_model_pages_are_bounded(server):
    server.reply = 200, {}, dict(data=[dict(id="a")], has_more=True, last_id="a")
    assert refused(cloud_inference.models, "openai", KEY).code == "unreadable"
    assert len(server.seen) == cloud_inference.MAX_PAGES


# ---------------- the key
def test_the_key_is_not_shown_copied_or_saved(server, capfd, caplog):
    c = cloud_inference.completion("openai", "some-model", KEY)
    assert KEY not in repr(c) + str(c)
    for save in (copy.copy, copy.deepcopy, pickle.dumps):
        with pytest.raises(TypeError):
            save(c)
    server.reply = 500, {}, dict(error=dict(message="PROVIDER TEXT"))
    refused(chat, "openai")
    assert not any(capfd.readouterr()) and not caplog.records


def test_cloud_models_are_not_offered_to_local_work():
    from kakapo import llm_providers

    assert not set(cloud_inference.PROVIDERS) & set(llm_providers.KINDS)


def test_new_adapter_has_its_own_catalog_authentication_and_inference_contract(monkeypatch, server):
    """Exercise a different transport on loopback without a provider branch in chat or direction."""
    adapter = cloud_inference._Adapter(
        label="Test provider", host="example.invalid", catalog="/models", cursor="page",
        authorization=lambda key: {"X-Test-Auth": key}, endpoint="/infer",
        encode=lambda model, messages, tools: dict(engine=model, prompt=messages, actions=tools),
        decode=lambda value: (None, value["answer"], []), input_counts=("used",))
    monkeypatch.setitem(cloud_inference._ADAPTERS, "fixture", adapter)
    server.reply = [
        (200, {}, dict(data=[], has_more=True, last_id="page 2")),
        (200, {}, dict(data=[dict(id="some-model")])),
        (200, {}, dict(answer="Ready", usage=dict(used=11, output_tokens=7))),
    ]
    assert cloud_inference.models("fixture", KEY) == ["some-model"]
    assert chat("fixture") == dict(message=dict(role="assistant", content="Ready", tool_calls=[]), usage=SPENT)
    assert [req.path for req in server.seen] == ["/models", "/models?page=page%202", "/infer"]
    for req in server.seen:
        assert req.headers["X-Test-Auth"] == KEY
        assert not {"Authorization", "x-api-key"} & req.headers.keys()
    assert server.seen[-1].body == dict(engine="some-model", prompt=MESSAGES, actions=TOOLS)
