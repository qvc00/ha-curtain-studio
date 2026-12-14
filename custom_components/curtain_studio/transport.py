"""Picture uploads and native modes over a CurtainLink, with tunable pacing."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

from . import calibration
from . import protocol as proto
from .ble import CurtainLink
from .const import MOVEMENTS, PIXELS, PROFILES

NATIVE_SCENES = proto.SCENES


PAUSE_KEYS = ("init", "draw", "packet", "process", "process_delta", "commit", "show")


class AckTap:
    """Passive listener for every notification during an experiment (kurtyna-studio-poprawki 3C).

    It never touches CurtainLink._ack_waiters, so a waiting _write_acked (power, colour, scene) keeps its ack.
    ``sent()`` is called right before each write: it notes the time and command and returns a future that an ack for
    that command resolves (registered before the write, so a fast ack is not missed). Acks carry no sequence number,
    so they are matched in order: one ack resolves the oldest open write of its command. A write whose wait ran out
    stays in the queue, so its late ack does not release the next write early.
    """

    def __init__(self, *, pacing: bool = False, log: bool = False, limit: int = 300) -> None:
        self.pacing = pacing
        self.log = log
        self.limit = limit
        self.events: list[dict[str, object]] = []
        self.acks: dict[str, int] = {}
        self._loop = asyncio.get_running_loop()
        self._last_write = self._loop.time()
        self._last_cmd = 0
        self._waiting: dict[int, list[asyncio.Future[None]]] = {}

    def sent(self, message: bytes) -> asyncio.Future[None]:
        self._last_write = self._loop.time()
        self._last_cmd = message[1]
        fut: asyncio.Future[None] = self._loop.create_future()
        self._waiting.setdefault(message[1], []).append(fut)
        return fut

    def received(self, message: bytes) -> None:
        if self.log and len(self.events) < self.limit:
            self.events.append({
                "t_ms": round((self._loop.time() - self._last_write) * 1000, 1),
                "po": f"{self._last_cmd:02x}",
                "bajty": message.hex(),
            })
        acked = proto.is_ack(message)
        if acked is None:
            return
        key = f"{acked:02x}"
        self.acks[key] = self.acks.get(key, 0) + 1
        queue = self._waiting.get(acked)
        while queue:
            fut = queue.pop(0)
            if not fut.done():
                fut.set_result(None)
                break
        if queue is not None and not queue:
            del self._waiting[acked]

    async def wait(self, fut: asyncio.Future[None], limit: float) -> None:
        """Ack pacing: wait for the ack, at most the profile's fixed pause."""
        try:
            await asyncio.wait_for(asyncio.shield(fut), timeout=max(0.0, limit))
        except TimeoutError:
            pass

    def close(self) -> None:
        for futs in self._waiting.values():
            for fut in futs:
                if not fut.done():
                    fut.cancel()
        self._waiting.clear()


@dataclass
class UploadResult:
    seconds: float
    packets: int
    delta: bool = False
    timings: dict[str, float] = field(default_factory=dict)


async def upload_frame(
    link: CurtainLink,
    frame: list[int],
    *,
    profile: str | dict[str, float] = "safe",
    movement: str = "still",
    speed: int = 50,
    brightness: int = 100,
    previous: list[int] | None = None,
    delta: bool = False,
    clear: bool = True,
    raw: bool = False,
    commit: bool = True,
    tap: AckTap | None = None,
) -> UploadResult:
    """Upload one 20x20 frame with the given pacing; optional native movement.

    delta=True sends only pixels that differ from `previous`.
    A full upload sends all 400 pixels; clear=False skips the "clear matrix"
    step first, so the old picture is painted over without going dark.
    Colours are intended hues; calibration W turns them into LED bytes right
    before sending (after the delta), unless raw=True (bytes are LED bytes).
    Experiments only: commit=False skips COMMIT/SHOW; `tap` sees every write
    (ack log, ack pacing); a profile dict may carry "process_delta".
    """
    if len(frame) != PIXELS:
        raise ValueError("frame must have 400 pixels")
    pace = PROFILES[profile] if isinstance(profile, str) else profile
    if movement not in MOVEMENTS:
        raise ValueError(f"unknown movement {movement!r}")

    if delta and previous is not None and len(previous) == PIXELS:
        pixels = {i: frame[i] for i in range(PIXELS) if frame[i] != previous[i]}
        if not pixels:
            return UploadResult(0.0, 0, True)
    else:
        delta = False
        pixels = proto.whole_frame(frame)
    pixels = calibration.do_wysylki(pixels, raw)
    messages = list(proto.pixel_messages(pixels))
    process = pace.get("process_delta", pace["process"]) if delta else pace["process"]
    show = proto.picture_show(movement, brightness, speed)

    loop = asyncio.get_running_loop()
    marks: dict[str, float] = {}
    async def step(message: bytes, pause: float, mark: str | None = None) -> None:
        fut = tap.sent(message) if tap is not None else None
        await link.send(message)
        if mark:
            marks[mark] = loop.time() - started
        if fut is not None and tap.pacing:
            await tap.wait(fut, pause)
        else:
            await asyncio.sleep(pause)

    async with link.session(pictures=True):
        await link.ensure_on()
        started = loop.time()
        if not delta and clear:
            # Clearing blanks the whole matrix (a visible blink); deltas and
            # repaints must keep the old lights.
            await step(proto.picture_step(proto.CLEAR, brightness), pace["init"])
        await step(proto.picture_step(proto.DRAW, brightness), pace["draw"], "begin")
        for number, message in enumerate(messages, 1):
            last = number == len(messages)
            await step(message, process if last else pace["packet"], "pixels" if last else None)
        if not messages:
            marks["pixels"] = loop.time() - started
            await asyncio.sleep(process)
        if commit:
            await step(proto.picture_step(proto.COMMIT, brightness), pace["commit"])
            await step(show, pace["show"])
        seconds = loop.time() - started
    link.state.update(power=True, mode=proto.MODE_SCENE, picture=True)
    link.state.pop("scene", None)
    marks["total"] = seconds
    return UploadResult(seconds, len(messages), delta, marks)


async def upload_two_slot(
    link: CurtainLink, frame_a: list[int], frame_b: list[int], *, kind: int = 0, raw: bool = False
) -> UploadResult:
    """Experiment: a two-picture animation the curtain plays itself (blink 0 / breathe 1).

    Order and pauses exactly as hello_fairy_ble animation_protocol.py (btsnoop 550..580): only 2 slots are proven.
    """
    for f in (frame_a, frame_b):
        if len(f) != PIXELS:
            raise ValueError("each picture needs 400 pixels")
    sequence: list[tuple[bytes, float]] = [(proto.d0_anim(0x07), 0.025)]
    for slot, f in enumerate((frame_a, frame_b), 1):
        sequence.append((proto.d7(slot, 0), 0.025))
        if slot == 1:
            sequence.append((proto.d0_anim(0x00), 0.25))
        pixels = calibration.do_wysylki(proto.whole_frame(f), raw)
        sequence.extend((m, 0.30) for m in proto.pixel_messages(pixels, slot=slot))
        sequence.append((proto.d7(slot, 2), 0.025))
    sequence += [(proto.d0_anim(0x02), 0.025), (proto.dc(kind), 0.20)]
    loop = asyncio.get_running_loop()
    async with link.session(pictures=True):
        await link.ensure_on()
        started = loop.time()
        for message, pause in sequence:
            await link.send(message)
            await asyncio.sleep(pause)
        seconds = loop.time() - started
    link.state.update(power=True, mode=proto.MODE_SCENE, picture=True)
    link.state.pop("scene", None)
    return UploadResult(seconds, len(sequence), False, {"total": seconds})


def monotonic() -> float:
    return time.monotonic()


async def native_scene(link: CurtainLink, number: int, *, brightness: int = 100, speed: int | None = None) -> None:
    """Run one of the curtain's built-in scenes (it animates them itself)."""
    if not 1 <= int(number) <= NATIVE_SCENES:
        raise ValueError(f"scene must be 1-{NATIVE_SCENES}")
    await link.set_scene(int(number), max(1, min(100, int(brightness))), speed)


async def native_music(
    link: CurtainLink,
    *,
    mode: int = 1,
    sensitivity: int = 60,
    brightness: int = 100,
    hue: int = 0,
    saturation: int = 100,
    auto: bool = True,
) -> None:
    """Music mode with the curtain's own microphone (modes 1-4)."""
    await link.set_music(
        mode=mode, sensitivity=sensitivity, brightness=brightness, hue=hue, saturation=saturation, auto_color=auto
    )
