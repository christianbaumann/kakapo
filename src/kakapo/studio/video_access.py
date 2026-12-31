"""Temporary local video permissions. A pending request never authorizes a media read."""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from threading import Lock

from fastapi import HTTPException

from kakapo.project.model import ProjectError

from .conversation import video_sound

LIFETIME = 15 * 60
REQUEST_LIFETIME = 60


@dataclass
class Pending:
    picture: str
    scope: str
    client: str = field(repr=False)
    id: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    expires: float = field(default_factory=lambda: time.monotonic() + REQUEST_LIFETIME)
    denied: bool = False
    replacing: bool = False


@dataclass
class Grant:
    picture: str
    expires: float
    include_cues: bool = False
    include_audio: bool = False
    client: str | None = field(default=None, repr=False)
    reviews: dict = field(default_factory=dict, repr=False)
    secret: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    frames: dict[str, float] = field(default_factory=dict)


class Access:
    """One revocable bearer grant per project. Never saved to disk or sent to the model."""

    def __init__(self):
        self.lock = Lock()
        self.active: dict[str, Grant] = {}
        self.pending: dict[str, Pending] = {}

    def _prune(self):
        now = time.monotonic()
        for pid in [pid for pid, grant in self.active.items() if grant.expires <= now]:
            del self.active[pid]
            self.pending.pop(pid, None)  # an upgrade cannot start another 15-minute session
        for pid in [pid for pid, item in self.pending.items() if item.expires <= now]:
            del self.pending[pid]

    def tracking(self, pid):
        with self.lock:
            self._prune()
            return pid in self.active or pid in self.pending

    def _get(self, project):
        self._prune()
        picture = (project.reference or {}).get("artifact")
        for items in (self.active, self.pending):
            if project.id in items and items[project.id].picture != picture:
                del items[project.id]
        return self.active.get(project.id)

    @staticmethod
    def status(grant, pending=None):
        # No grant or client secret ever goes to the review dialog.
        info = dict(allow=bool(grant), include_cues=bool(grant and grant.include_cues),
                    include_audio=bool(grant and grant.include_audio),
                    expires_in=max(0, int(grant.expires - time.monotonic())) if grant else 0)
        if pending and not pending.denied:
            info["pending"] = dict(request_id=pending.id, picture=pending.picture, scope=pending.scope,
                                   replacing=pending.replacing)
        return info

    def ask(self, project, body):
        """One client at a time. Only the requesting bridge can collect the result."""
        with self.lock:
            grant = self._get(project)
            picture = video_sound.reference(project)["artifact"]
            owner = grant and grant.client and secrets.compare_digest(grant.client, body.client)
            if owner and (body.scope == "frames" or (body.scope == "cues" and grant.include_cues)
                          or (body.scope == "audio" and grant.include_audio)):
                return dict(status="approved", grant=grant.secret)
            # Rendered effects belong to a proposal under an existing grant. A new session
            # could never review it, even with consent, so don't interrupt the user.
            if body.scope == "audio" and not owner:
                return dict(status="expired")
            pending = self.pending.get(project.id)
            if pending:
                if not secrets.compare_digest(pending.client, body.client) or pending.scope != body.scope:
                    return dict(status="busy")
                if pending.denied:
                    return dict(status="denied")
            if body.request_id and (not pending or pending.id != body.request_id):
                return dict(status="expired")
            if not pending:
                pending = Pending(picture, body.scope, body.client, replacing=bool(grant and not owner))
                self.pending[project.id] = pending
            return dict(status="pending", request_id=pending.id)

    def share(self, project, choice=None):
        with self.lock:
            grant = self._get(project)
            pending = self.pending.get(project.id)
            if not choice:
                return self.status(grant, pending)
            if choice.picture != video_sound.reference(project)["artifact"]:
                raise ProjectError("The selected video changed.")
            if choice.request_id:
                if not pending or pending.denied or pending.id != choice.request_id:
                    raise HTTPException(409, "This media request has expired.")
                if not choice.allow:
                    pending.denied = True
                    return self.status(grant)
                if ((pending.scope == "audio" and not choice.include_audio)
                        or (pending.scope == "cues" and not choice.include_cues)):
                    raise HTTPException(400, "Confirm the requested media or decline the request.")
                # Adding a permission keeps the original deadline, frame IDs and proposal ownership.
                # A client switch starts fresh. It never inherits the previous session’s permissions.
                if not grant or pending.replacing:
                    grant = Grant(choice.picture, time.monotonic() + LIFETIME, client=pending.client)
                    self.active[project.id] = grant
                grant.include_audio |= choice.include_audio
                grant.include_cues |= choice.include_cues
                del self.pending[project.id]
                return self.status(grant)

            # Direct consent is retained for older local API clients. It cannot approve a bridge request.
            self.pending.pop(project.id, None)
            if choice.allow:
                grant = Grant(choice.picture, time.monotonic() + LIFETIME, include_cues=choice.include_cues,
                              include_audio=choice.include_audio)
                self.active[project.id] = grant
                return dict(self.status(grant), grant=grant.secret, expires_in=LIFETIME)
            self.active.pop(project.id, None)
            return self.status(None)

    def authorize(self, project, secret, frames=(), *, cues=False):
        with self.lock:
            grant = self._get(project)
            if not grant or not secrets.compare_digest(secret, grant.secret):
                raise HTTPException(403, "Authorize this client for the selected video in Studio.")
            if cues and not grant.include_cues:
                raise HTTPException(403, "Cue sharing requires separate permission in Studio.")
            if len(grant.frames) + len(frames) > 4096:
                raise HTTPException(429, "Review the frame sharing budget in Studio and renew access.")
            for item in frames:
                grant.frames[item["id"]] = item["at_s"]
            return grant

    def verify_frame(self, project, frame, *, cue=None):
        with self.lock:
            grant = self._get(project)
            if not grant or frame not in grant.frames:
                raise ProjectError("Review the cited frame with the current video grant.")
            if cue and cue["basis"] == "visible":
                t = grant.frames[frame]
                tolerance = cue.get("within_s", 0.)
                if not cue["at_s"] - tolerance <= t <= cue.get("end_s", cue["at_s"]) + tolerance:
                    raise ProjectError("The cited frame is outside the cue's timing window.")
