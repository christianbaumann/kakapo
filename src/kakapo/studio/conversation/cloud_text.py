"""Text boundaries shared by chat, scene planning and casting."""
import re

# Withhold the entire field if it contains a local path, including spaces.
# A pronunciation delimited by slashes (e.g. /hɛloʊ/) is ordinary text.
_PATH = re.compile(r"""(?ix)
    file:/{2} | (?<![a-z])[a-z]:[\\/] | \\\\ | ~/
    | (?<![\w:/]) / (?![^/\s]+/(?:[\s.,!?)"']|$)) [^/\s"']
""")
_CLOSING = re.compile(r"</[A-Za-z][\w:-]*\s*>")  # left over from a web page or an e-book: its slash starts no path
# Markup in a written field is a piece of a chat template or of a broken function call, never a direction or a sound.
_TAG = re.compile(r"<(?:[/|!?]?[A-Za-z|_]|!--)")


def has_local_path(text):
    # Keep word boundaries so a path immediately after a closing tag is still caught.
    return bool(_PATH.search(_CLOSING.sub(" ", text)))


def plain_output(text, name):
    if _TAG.search(text):
        raise ValueError(f"{name} contains markup.")
    return text
