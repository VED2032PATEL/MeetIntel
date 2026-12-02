import asyncio
import json
import httpx
import math
from collections import deque
import struct
from contextlib import AsyncExitStack, suppress
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.orm import Session
from app.models import Capture
from app.workers.queue import now
from app.services.ai.policy import PolicyDenied, BudgetExceeded
from app.services.live.local import LocalWindows

router = APIRouter(prefix="/api/live")


class Options(BaseModel):
    provider: Literal["local", "cloud", "automatic"] = "local"
    model: Literal["tiny", "base"] | None = None
    language: Literal["en", "hi"] | None = None
    live_consent: bool = False
    participant_permission: bool = False


def authorize(state, options):
    if not (options.live_consent and options.participant_permission):
        raise PolicyDenied("Confirm live Google streaming and participant permission.")
    s = state.settings
    if None in (
        s.gemini_max_live_minutes_per_day,
        s.gemini_max_requests_per_minute,
        s.gemini_max_requests_per_day,
    ):
        raise PolicyDenied("Configure daily live minutes and both request limits.")
    with Session(state.engine) as db:
        state.policy.check(db, "live", {"live_audio"})


@router.post("", status_code=201)
def create(body: Options, request: Request):
    state = request.app.state
    if body.provider == "cloud":
        try:
            authorize(state, body)
        except PolicyDenied as exc:
            raise HTTPException(403, str(exc)) from None
    sid = uuid4().hex
    with Session(state.engine) as db, db.begin():
        db.add(Capture(id=sid, status="ready", options=body.model_dump()))
    return {"session_id": sid, "frame_ms": state.settings.live_frame_ms}


def unpack(data, seq, sample):
    if not 18 <= len(data) <= 16 + 4096 or len(data) % 2:
        raise ValueError("Invalid PCM frame size.")
    number, start, captured = struct.unpack_from("<IId", data)
    if not math.isfinite(captured) or captured < 0:
        raise ValueError("Invalid capture clock.")
    if number < seq:
        return None
    if number != seq or start != sample:
        raise ValueError(
            "Audio sequence gap. Use the saved recording for a full transcript."
        )
    return data[16:], captured


def eligible(exc):
    code = getattr(exc, "code", None)
    return isinstance(
        exc,
        (
            OSError,
            TimeoutError,
            httpx.NetworkError,
            httpx.TimeoutException,
            BudgetExceeded,
        ),
    ) or code in {
        429,
        500,
        502,
        503,
        504,
        1001,
        1006,
        1011,
        1012,
        1013,
    }


@router.websocket("/{sid}")
async def stream(ws: WebSocket, sid: str):
    state = ws.app.state
    origin = urlsplit(ws.headers.get("origin", ""))
    if origin.scheme not in {"http", "https"} or origin.hostname not in {
        "127.0.0.1",
        "localhost",
    }:
        await ws.close(code=1008)
        return
    with Session(state.engine) as db, db.begin():
        row = db.get(Capture, sid)
        if (
            row is None
            or not db.execute(
                update(Capture)
                .where(Capture.id == sid, Capture.status == "ready")
                .values(status="connected")
            ).rowcount
        ):
            await ws.close(code=1008)
            return
        options = Options.model_validate(row.options)
    await ws.accept()
    number = sample = event_id = 0
    status = "interrupted"
    sender = asyncio.Lock()
    captured = None
    cloud = receiver = local = None
    anchors = deque(maxlen=1200)
    clock_started = monotonic()

    def capture_clock(audio_ms):
        for end_ms, duration_ms, clock in reversed(anchors):
            if end_ms - duration_ms <= audio_ms <= end_ms:
                return clock - (end_ms - audio_ms)
        return None

    ending = asyncio.Event()
    cloud_done = asyncio.Event()

    async def emit(kind, **fields):
        nonlocal event_id
        async with sender:
            event_id += 1
            await ws.send_json(
                dict(type=kind, session_id=sid, event_id=event_id, **fields)
            )

    async def receive_cloud():
        async for kind, value, offset in cloud.events():
            if kind == "turn_end":
                if ending.is_set():
                    cloud_done.set()
                continue
            # Server does not synthesize word timestamps. Offsets are provider-relative.
            clock = None
            if isinstance(offset, str) and offset.endswith("s"):
                with suppress(ValueError):
                    clock = capture_clock(float(offset[:-1]) * 1000)
            await emit(kind, text=value, captured_ms=clock)

    async def start_local():
        nonlocal local
        if options.provider == "automatic":
            with Session(state.engine) as db, db.begin():
                capture=db.get(Capture,sid)
                capture.options=dict(capture.options, fallback="Local live captions selected")
        selection = options.model or state.settings.whisper_live_model
        local = LocalWindows(state.providers.local_batch, selection, options.language)
        await emit("status", message="Loading local captions")
        await local.call(local.load)
        await emit(
            "connected",
            provider="Faster Whisper",
            model=selection,
            message="Local windowed captions",
        )

    async def decode(data, offset, flush=False):
        result = await local.feed(data, offset, flush)
        if result:
            final, interim, end = result
            if final:
                await emit("final", text=final, captured_ms=capture_clock(end))
            await emit("interim", text=interim)

    try:
        async with AsyncExitStack() as stack:
            if options.provider != "local":
                try:
                    authorize(state, options)
                    hint = {"en": "en-IN", "hi": "hi-IN"}.get(options.language)
                    for attempt in range(1 + min(2, state.settings.gemini_max_retries)):
                        try:
                            cloud = await stack.enter_async_context(
                                state.providers.cloud_live.open(hint)
                            )
                            break
                        except Exception as exc:
                            if (
                                not eligible(exc)
                                or isinstance(exc, BudgetExceeded)
                                or attempt >= min(2, state.settings.gemini_max_retries)
                            ):
                                raise
                            await asyncio.sleep(0.3 * (attempt + 1))
                    with state.engine.begin() as conn:
                        conn.execute(
                            update(Capture)
                            .where(Capture.id == sid)
                            .values(cloud_started=True)
                        )
                    clock_started = monotonic()
                    receiver = asyncio.create_task(receive_cloud())
                    await emit(
                        "connected",
                        provider="Google",
                        model=state.settings.gemini_live_model,
                        message="Streaming to Google",
                    )
                except Exception as exc:
                    if options.provider != "automatic" or not (
                        isinstance(exc, (PolicyDenied, ImportError)) or eligible(exc)
                    ):
                        raise
                    await emit(
                        "warning",
                        message="Google Live unavailable under current settings. Starting local captions.",
                    )
            if cloud is None:
                await start_local()
            paused = False
            while True:
                if cloud:
                    pending = asyncio.create_task(ws.receive())
                    try:
                        left = max(
                            0,
                            clock_started
                            + state.settings.gemini_live_session_minutes * 60
                            - monotonic(),
                        )
                        done, _ = await asyncio.wait(
                            [pending, receiver],
                            timeout=left,
                            return_when=asyncio.FIRST_COMPLETED,
                        )
                        if receiver in done or not done:
                            cause = (
                                receiver.exception()
                                if receiver in done
                                else BudgetExceeded("Live session limit reached.")
                            )
                            if options.provider != "automatic" or not eligible(
                                cause or ConnectionError()
                            ):
                                raise cause or ConnectionError()
                            receiver.cancel()
                            await asyncio.gather(receiver, return_exceptions=True)
                            await stack.aclose()
                            cloud = None
                            await emit(
                                "warning",
                                message="Google Live ended. Continuing with local captions.",
                            )
                            await start_local()
                        msg = await pending
                    finally:
                        if not pending.done():
                            pending.cancel()
                            await asyncio.gather(pending, return_exceptions=True)
                else:
                    msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                raw = msg.get("bytes")
                if raw is None:
                    command = json.loads(msg["text"])["type"]
                    if command in {"pause", "resume"}:
                        paused = command == "pause"
                        if paused and local:
                            await decode(b"", sample, True)
                        await emit(
                            "status", message="Paused" if paused else "Capturing"
                        )
                        continue
                    if command != "end":
                        raise ValueError("Unexpected stream control.")
                    if local:
                        await decode(b"", sample, True)
                    if cloud:
                        ending.set()
                        await cloud.end_input()
                        try:
                            await asyncio.wait_for(cloud_done.wait(), 3)
                        except TimeoutError:
                            await emit(
                                "warning",
                                message="Google did not confirm a final turn before close.",
                            )
                    await emit("end", samples=sample)
                    status = "ended"
                    break
                if paused:
                    raise ValueError("Audio received during pause.")
                frame = unpack(raw, number, sample)
                if frame is None:
                    await emit("ack", next_seq=number)
                    continue
                data, captured = frame
                offset = sample
                sample += len(data) // 2
                anchors.append((sample / 16, len(data) / 32, captured))
                number += 1
                if cloud:
                    try:
                        if receiver.done():
                            receiver.result()
                            raise ConnectionError()
                        if (
                            max(monotonic() - clock_started, sample / 16000)
                            >= state.settings.gemini_live_session_minutes * 60
                        ):
                            raise BudgetExceeded("Live session limit reached.")
                        await cloud.send(data)
                    except Exception as exc:
                        if options.provider != "automatic" or not eligible(exc):
                            raise
                        receiver.cancel()
                        await asyncio.gather(receiver, return_exceptions=True)
                        await stack.aclose()
                        cloud = None
                        await emit(
                            "warning",
                            message="Google disconnected. Local captions resume with new audio; save for a complete transcript.",
                        )
                        await start_local()
                else:
                    await decode(data, offset)
                await emit("ack", next_seq=number)
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        reason = (
            str(exc)
            if isinstance(exc, PolicyDenied)
            else {
                "FileNotFoundError": "Download the selected live model first.",
                "LocalEntryNotFoundError": "Download the selected live model first.",
                "Timeout": "The local inference worker is busy.",
            }.get(
                type(exc).__name__,
                "Live captions stopped. Save the local audio and run final transcription.",
            )
        )
        with suppress(Exception):
            await emit("error", message=reason)
    finally:
        if receiver:
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)
        if local:
            await local.close()
        with state.engine.begin() as conn:
            conn.execute(
                update(Capture)
                .where(Capture.id == sid)
                .values(status=status, ended_at=now(), samples=sample)
            )
        with suppress(Exception):
            await ws.close()
