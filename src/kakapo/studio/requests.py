"""Common HTTP conventions for Studio routes accepting open-ended project data."""
import asyncio
import json
from threading import Event

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from kakapo import cancellation
from kakapo.project.model import ProjectError, ProjectNotFound


async def body_of(request: Request) -> dict:
    """An omitted options object selects defaults. Reject malformed input with a readable 400."""
    try:
        raw = await request.body()
    except ClientDisconnect:
        # Empty options are meaningful only after the client finishes sending.
        raise HTTPException(400, "The request ended before all data arrived.") from None
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "The request body is not valid JSON.") from None
    if not isinstance(data, dict):
        raise HTTPException(400, "The request body must be a JSON object.")
    return data


def project_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ProjectError as ex:
        raise HTTPException(404 if isinstance(ex, ProjectNotFound) else 400, str(ex)) from None


async def while_connected(request, work, *args):
    """work(*args) in a worker thread, stopped (kakapo.cancellation) when the client goes away."""
    stop = Event()

    async def watch():
        # Not request.is_disconnected(): behind an http middleware it never sees the client go.
        while (await request.receive())["type"] != "http.disconnect":
            pass
        stop.set()

    def run():
        with cancellation.using(stop):
            return work(*args)

    watcher = asyncio.create_task(watch())
    try:
        return await run_in_threadpool(run)
    except cancellation.Stopped:
        raise HTTPException(499, "The request was stopped.") from None  # nobody is left to read it
    finally:
        stop.set()  # the studio may be stopping with the work still going
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)
