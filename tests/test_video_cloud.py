"""A picture grant is independent of a cloud provider's text-chat grant."""
import json

import pytest

from tests.test_assistant_books import studio as studio
from tests.test_cloud_chat import API, ask, start
from tests.test_cloud_chat import cloud as cloud
from tests.test_conversation import desk as desk
from tests.test_function_calls import response
from tests.test_transcript_ops import interview as interview


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_cloud_chat_never_receives_picture_or_local_history(cloud, provider):
    c = cloud
    project = c.desk.store.load(c.ctx["project"])
    project.reference = dict(kind="video", name="private.mov", artifact="private-picture", duration_s=5.)
    project.tracks[0].name = "private-filename"
    c.desk.store.save(project)
    local = c.client.post(API, json=dict(context=c.ctx, message="local-only-description", session="new")).json()
    start(c, provider)
    ask(c, 409, session=local["session"])
    c.answers.extend([response(text="First cloud response"), response(text="Second cloud response")])
    first = ask(c, message="Can you see the picture?")
    project.reference = None
    project.tracks[-1].extra["video_sheet"] = dict(cues=[dict(sound="private-effect", evidence={"seen": "private-fact"})])
    c.desk.store.save(project)
    ask(c, session=first["session"], previous=first["turn"], message="What about now?")
    assert len(c.sent) == 2
    for request in c.sent:
        assert not request["tools"]
        raw = json.dumps(request)
        assert "private" not in raw and "local-only-description" not in raw and "Um." not in raw
        assert "timeline_withheld" in raw
    assert "First cloud response" in str(c.sent[1])
