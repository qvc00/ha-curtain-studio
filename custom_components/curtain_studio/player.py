"""Per-curtain playback engine: one job at a time, frames pushed over Bluetooth."""

from __future__ import annotations

import asyncio
import logging
import random
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from . import calibration
from .ble import CurtainLink, CurtainLinkError
from .color import parse_color
from .const import DEFAULT_PROFILE, PROFILES, SIGNAL_STATUS
from .render import Frame, blank, render_static, validate_frame
from .sources import Show, action_source, library
from .transport import AckTap, UploadResult, monotonic, native_music, native_scene, upload_frame, upload_two_slot

_LOGGER = logging.getLogger(__name__)

# A full picture (all 400 pixels, 6 messages) takes twice as long as a delta and shows as a stutter in a fast
# animation, so only every 200 frames (~20 s at 10 fps); every job, error and new table still starts full (qvc00 fork).
FULL_EVERY = 200
# Entities (and so the recorder) hear about per-frame numbers at most this often; the panel hears every frame.
STATUS_EVERY_S = 1.0
# Frames per second = frames in the last second (one slow frame no longer swings the number on its own).
FPS_WINDOW_S = 1.0
UPLOAD_ATTEMPTS = 3
EXPERIMENTS = ("pauses", "ack_log", "ack_pacing", "no_commit", "two_slot")
_TEST_COLORS = [0, 30, 60, 90, 120, 150, 255, 15]


def _test_frame(n: int) -> Frame:
    """Number n on a white border that never changes (speed test, experiments)."""
    page = render_static(str(n), font="normal", color=_TEST_COLORS[(n - 1) % len(_TEST_COLORS)], scale=2)[0]
    # In delta mode the border only stays lit if the curtain keeps the lights that were not re-sent.
    for i in range(20):
        page[i] = page[380 + i] = page[i * 20] = page[i * 20 + 19] = 255
    return page


def _timing(durations: list[float]) -> dict[str, Any]:
    """Frame times of a test; a test stopped before its first frame has none."""
    if not durations:
        return {"frames": 0, "avg_s": None, "min_s": None, "max_s": None, "fps": None}
    avg = sum(durations) / len(durations)
    return {
        "frames": len(durations),
        "avg_s": round(avg, 3),
        "min_s": round(min(durations), 3),
        "max_s": round(max(durations), 3),
        "fps": round(1 / avg, 2) if avg else None,
    }


class CurtainEngine:
    """Drives one curtain. Jobs are cooperative: stop waits for the frame in flight."""

    def __init__(self, hass: HomeAssistant, link: CurtainLink, name: str) -> None:
        self.hass = hass
        self.link = link
        self.address = link.address
        self.name = name
        self.profile = DEFAULT_PROFILE
        self.brightness = 100
        self.last_frame: Frame = blank()
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._listeners: set[Callable[[], None]] = set()
        self.status: dict[str, Any] = {
            "state": "idle",
            "job": None,
            "origin": None,
            "item": None,
            "frames_sent": 0,
            "last_upload_s": None,
            "avg_upload_s": None,
            "fps": None,
            "error": None,
            "updated": None,
        }
        self._last_frame_at: float | None = None
        self._frame_times: deque[float] = deque()
        self._status_sent_at: float | None = None
        # Delta uploads only send changed pixels. A full picture goes out at the
        # start of every job and every FULL_EVERY frames, so the curtain can't
        # drift away from last_frame (power cut, Hello Fairy studio upload...).
        self._full_next = True
        # A full upload normally repaints over the old picture. It clears the
        # matrix first (a short blink) only when the curtain's state is unknown:
        # at startup, after an error, after its own scenes/music or switching off.
        self._clear_next = True
        self._deltas_in_row = 0
        self._last_movement = "still"
        self._last_brightness = None
        # The last picture went out raw (LED bytes, calibration W skipped): a repaint must stay raw.
        self._last_raw = False
        # One speed test or experiment at a time (they talk to the curtain outside the job task).
        self._test_lock = asyncio.Lock()
        # Set by stop() while a test runs: the test ends before its next frame (Stop button, a new job, colour, off).
        self._test_abort = asyncio.Event()
        # Calibration table version of the last upload: a new table forces a full picture (send()).
        self._kal_wersja = -1
        # Bumped on every job start, so the scheduler can tell its job from a manual one.
        self.job_serial = 0
        # What the curtain shows when no job runs: "picture", "scene", "music", "color" or "off".
        self.showing: str | None = None
        self._native_action: dict[str, Any] | None = None
        link.add_listener(self._link_changed)

    @callback
    def _link_changed(self) -> None:
        if self.link.state.get("power") is False:
            self.showing = "off"
            self._full_next = self._clear_next = True
        elif self.link.state.get("mode") == 1:
            self.showing = "color"
        for cb in list(self._listeners):
            cb()
        async_dispatcher_send(self.hass, SIGNAL_STATUS.format(self.address))

    # ------------------------------------------------------------------ status
    @callback
    def add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(cb)
        return lambda: self._listeners.discard(cb)

    @callback
    def _changed(self, *, per_frame: bool = False, **values: Any) -> None:
        self.status.update(values)
        self.status["updated"] = dt_util.utcnow().isoformat()
        # Per-frame numbers reach the entities at most once a second: at 10 fps every frame was a state write
        # (~36,000 recorder rows an hour). Any other change goes out at once.
        now = monotonic()
        if not per_frame or self._status_sent_at is None or now - self._status_sent_at >= STATUS_EVERY_S:
            self._status_sent_at = now
            async_dispatcher_send(self.hass, SIGNAL_STATUS.format(self.address))
        for cb in list(self._listeners):
            cb()

    def snapshot(self) -> dict[str, Any]:
        return {
            "address": self.address,
            "name": self.name,
            "profile": self.profile,
            "brightness": self.brightness,
            "status": dict(self.status),
            "frame": list(self.last_frame),
            "link": {
                "available": self.link.available,
                "connected": self.link.connected,
                "power": self.link.state.get("power"),
                "error": self.link.last_error,
            },
        }

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    # --------------------------------------------------------------- transport
    async def send(
        self,
        frame: Frame,
        *,
        movement: str = "still",
        speed: int = 50,
        delta: bool = True,
        profile: str | None = None,
        raw: bool = False,
    ) -> UploadResult:
        # A moving picture is no longer where last_frame says.
        moving = self._last_movement != "still" or movement != "still"
        if (
            self._full_next
            or self._deltas_in_row >= FULL_EVERY
            or moving
            # A new brightness only reaches the curtain with an upload.
            or self._last_brightness != self.brightness
        ):
            delta = False
        clear = moving or self._clear_next
        for attempt in range(1, UPLOAD_ATTEMPTS + 1):
            # W is applied inside upload_frame before its first await, so this is the table the frame goes out with.
            wersja = calibration.AKTYWNA.wersja
            try:
                result = await upload_frame(
                    self.link,
                    frame,
                    profile=profile or self.profile,
                    movement=movement,
                    speed=speed,
                    brightness=self.brightness,
                    previous=self.last_frame,
                    # Unchanged pixels keep the LED bytes of the table they were sent with: a new table = full picture.
                    delta=delta and raw == self._last_raw and (raw or wersja == self._kal_wersja),
                    clear=clear,
                    raw=raw,
                )
                break
            except CurtainLinkError as err:
                # Half an upload may have reached the curtain: start clean next time.
                self._full_next = True
                self._clear_next = True
                if attempt == UPLOAD_ATTEMPTS or self._stop.is_set():
                    raise
                # Bluetooth drops now and then: reconnect and send the whole picture again.
                _LOGGER.debug("Upload to %s failed (%s), retrying", self.address, err)
                delta, clear = False, True
                await asyncio.sleep(1.0 * attempt)
            except BaseException:
                self._full_next = True
                self._clear_next = True
                raise
        now = monotonic()
        fps = None
        if self._last_frame_at is not None and self.running:
            times = self._frame_times
            if not times:
                times.append(self._last_frame_at)
            times.append(now)
            while len(times) > 2 and now - times[1] >= FPS_WINDOW_S:
                times.popleft()
            span = times[-1] - times[0]
            fps = round((len(times) - 1) / span, 2) if span > 0 else None
        self._last_frame_at = now
        avg = self.status["avg_upload_s"]
        if result.packets:
            avg = result.seconds if avg is None else avg * 0.7 + result.seconds * 0.3
        self.last_frame = list(frame)
        self._last_raw = raw
        self._kal_wersja = wersja
        self._full_next = False
        self._clear_next = False
        self._deltas_in_row = self._deltas_in_row + 1 if result.delta else 0
        self._last_movement = movement
        self._last_brightness = self.brightness
        self.showing = "picture"
        self._changed(
            frames_sent=self.status["frames_sent"] + (1 if result.packets else 0),
            last_upload_s=round(result.seconds, 3) if result.packets else self.status["last_upload_s"],
            avg_upload_s=round(avg, 3) if avg is not None else None,
            fps=fps,
            error=None,
            per_frame=True,
        )
        return result

    # -------------------------------------------------------------------- jobs
    async def stop(self) -> None:
        if self._test_lock.locked():
            self._test_abort.set()  # a speed test / experiment ends before its next frame
        task = self._task
        if task is None or task.done():
            return
        self._stop.set()
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=10)
        except (TimeoutError, asyncio.CancelledError):
            task.cancel()
        except Exception:  # noqa: BLE001 - job errors are reported in status
            pass

    async def start(
        self, job: str, work: Callable[[], Awaitable[None]], *, origin: str = "manual", item: str | None = None
    ) -> int:
        await self.stop()
        self._stop = asyncio.Event()
        self._last_frame_at = None
        self._frame_times.clear()
        self._full_next = True
        self.job_serial += 1
        self._changed(state="playing", job=job, origin=origin, item=item, error=None, fps=None)
        self._task = self.hass.async_create_background_task(
            self._run(work), name=f"curtain_studio {self.address} {job}"
        )
        return self.job_serial

    async def _run(self, work: Callable[[], Awaitable[None]]) -> None:
        try:
            await work()
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Curtain Studio job failed on %s: %s", self.address, err)
            self._changed(error=str(err))
        finally:
            self._changed(state="idle", job=None, fps=None)

    async def wait(self, seconds: float | None, wake: asyncio.Event | None = None) -> bool:
        """Sleep unless stopped (None = until stopped); `wake` ends the sleep early.
        Returns False when the job should end."""
        if self._stop.is_set():
            return False
        if seconds is not None and seconds <= 0:
            return True
        if wake is not None:
            if wake.is_set():
                return True
            waiters = [asyncio.ensure_future(self._stop.wait()), asyncio.ensure_future(wake.wait())]
            try:
                await asyncio.wait(waiters, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for w in waiters:
                    w.cancel()
            return not self._stop.is_set()
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)
        except TimeoutError:
            return True
        return False

    async def run_source(self, source: AsyncIterator[Show], deadline: float | None = None) -> bool:
        """Play a source until it ends, the deadline passes or the job is stopped.

        Returns False when stopped (the caller should end the job)."""
        try:
            async for step in source:
                if self._stop.is_set():
                    return False
                if deadline is not None and monotonic() >= deadline:
                    return True
                t0 = monotonic()
                await self.send(step.frame, movement=step.movement, speed=step.speed)
                if step.hold is None:
                    # Finished: keep the picture. In a timed slot, keep it until the slot ends.
                    if deadline is None:
                        return True
                    return await self.wait(deadline - monotonic())
                wait = step.hold - (monotonic() - t0)
                if deadline is not None:
                    wait = min(wait, deadline - monotonic())
                if not await self.wait(wait, step.wake):
                    return False
            if deadline is not None:
                # Content ran out before its slot ended: keep the last frame.
                return await self.wait(deadline - monotonic())
            return True
        finally:
            await source.aclose()

    # ------------------------------------------------------------ job builders
    async def play(
        self,
        action: dict[str, Any],
        *,
        duration: float | None = None,
        job: str | None = None,
        origin: str = "manual",
        name: str | None = None,
    ) -> int:
        """Start any action (see sources.py). duration=None plays it to its natural end."""
        t = action.get("type")
        if t == "off":
            return await self.turn_off(origin=origin)
        if t == "playlist":
            playlist = library(self.hass).playlist(action["id"])
            return await self.play_playlist(playlist, origin=origin)
        if t in ("scene", "music"):
            return await self.native(action, origin=origin, name=name)
        if t == "item":
            item = library(self.hass).item(action["id"])
            name = name or item["name"]
            if item["action"].get("type") in ("playlist", "scene", "music"):
                return await self.play(item["action"], duration=duration, origin=origin, name=name)
        repeat = duration is not None

        async def work() -> None:
            deadline = None if duration is None else monotonic() + duration
            await self.run_source(action_source(self.hass, action, repeat=repeat), deadline)

        return await self.start(job or _job_name(action), work, origin=origin, item=name)

    async def play_playlist(self, playlist: dict[str, Any], *, origin: str = "manual") -> int:
        steps = list(playlist.get("steps") or [])
        if not steps:
            raise ValueError("the playlist is empty")
        loop = bool(playlist.get("loop", True))
        shuffle = bool(playlist.get("shuffle", False))
        lib = library(self.hass)

        async def work() -> None:
            while True:
                order = steps[:]
                if shuffle:
                    random.shuffle(order)
                for step in order:
                    try:
                        item = lib.item(step["item"])
                    except ValueError:
                        continue  # deleted from the library meanwhile
                    self._changed(item=f"{playlist['name']} · {item['name']}")
                    action = item["action"]
                    if action.get("type") in ("playlist", "off"):
                        continue
                    seconds = max(3.0, float(step.get("seconds", 30)))
                    if action.get("type") in ("scene", "music"):
                        await self._send_native(action)
                        if not await self.wait(seconds):
                            return
                        continue
                    if not await self.run_source(
                        action_source(self.hass, action, repeat=True), monotonic() + seconds
                    ):
                        return
                if not loop:
                    return

        return await self.start(f"playlist {playlist['name']}", work, origin=origin, item=playlist["name"])

    async def native(self, action: dict[str, Any], *, origin: str = "manual", name: str | None = None) -> int:
        """Built-in scene or music mode: the curtain animates by itself, no uploads."""
        await self.stop()
        self.job_serial += 1
        try:
            label = await self._send_native(action)
        except Exception as err:
            self._changed(state="idle", job=None, error=str(err))
            raise
        self._changed(state="idle", job=None, origin=origin, item=name or label, error=None)
        return self.job_serial

    async def _send_native(self, action: dict[str, Any]) -> str:
        if action["type"] == "scene":
            await native_scene(self.link, int(action["scene"]), brightness=self.brightness, speed=action.get("speed"))
            label = f"scene {action['scene']}"
        else:
            color = action.get("color", "auto")
            hue = 0
            if color not in (None, "", "auto"):
                c = parse_color(color, 0)
                hue = 0 if not isinstance(c, int) or c > 180 else c * 2
                if calibration.AKTYWNA.solid:
                    hue = round(calibration.na_diode_stopnie(hue))
            await native_music(
                self.link,
                mode=int(action.get("mode", 1)),
                sensitivity=int(action.get("sensitivity", 60)),
                brightness=self.brightness,
                hue=hue,
                saturation=0 if color == "white" else 100,
                auto=color in (None, "", "auto"),
            )
            label = f"music {action.get('mode', 1)}"
        # The curtain now shows its own animation; the next picture must be a full one.
        self._full_next = True
        self._clear_next = True
        self._last_movement = "native"
        self.showing = action["type"]
        self._native_action = dict(action)
        return label

    async def turn_off(self, *, origin: str = "manual") -> int:
        """Stop and switch the curtain off."""
        await self.stop()
        self.job_serial += 1
        await self.link.set_power(False)
        self._full_next = True
        self._clear_next = True
        self.showing = "off"
        self._changed(state="idle", job=None, origin=origin, item="off", error=None)
        return self.job_serial

    async def turn_on(self) -> None:
        """Switch on; the curtain resumes what it showed before."""
        await self.link.set_power(True)
        if self.showing == "off":
            self.showing = None
        self._changed()

    async def set_color(self, hue: float, saturation: float, *, origin: str = "manual") -> int:
        """Fill the whole curtain with one colour (the curtain's own colour mode)."""
        await self.stop()
        self.job_serial += 1
        if calibration.AKTYWNA.solid:  # intended hue -> LED hue (link.state keeps the LED hue)
            hue = calibration.na_diode_stopnie(hue)
        await self.link.set_color(hue, saturation, self.brightness)
        self._full_next = True
        self._clear_next = True
        self._last_movement = "native"
        self.showing = "color"
        self._changed(state="idle", job=None, origin=origin, item="colour", error=None)
        return self.job_serial

    async def set_brightness(self, brightness: int) -> None:
        """New brightness for everything, applied to what is showing now."""
        self.brightness = max(1, min(100, int(brightness)))
        self._changed()
        if self.running or self._test_lock.locked():
            return  # the next frame carries it
        if self.showing == "color":
            state = self.link.state
            await self.link.set_color(state.get("hue", 0), state.get("saturation", 0), self.brightness)
        elif self.showing in ("scene", "music") and self._native_action:
            await self._send_native(self._native_action)
        elif self.showing == "picture":
            await self.send(self.last_frame, movement=self._last_movement, delta=False, raw=self._last_raw)

    def intended_colour(self) -> tuple[float, float] | None:
        """The solid colour on show as an intended hue (before W) and saturation, or None."""
        state = self.link.state
        if self.showing != "color" or "hue" not in state:
            return None
        hue = float(state["hue"])  # the LED hue
        if calibration.AKTYWNA.solid:
            hue = calibration.z_diody_stopnie(hue)
        return hue, float(state.get("saturation", 100))

    async def refresh_calibration(self, colour: tuple[float, float] | None = None) -> None:
        """After a new W table: a still picture is sent again in the new colours.

        A playing job needs nothing: send() compares the table version, so its next frame is a full one (unchanged
        pixels would otherwise keep the old LED bytes up to 20 deltas). ``colour``: the intended solid colour that
        was on show before a ``solid`` change, sent again through the new setting."""
        if self._test_lock.locked():
            return  # a test owns the curtain; its finally forces a full picture
        if colour is not None:
            await self.set_color(*colour)
        elif not self.running and self.showing == "picture" and not self._last_raw:
            await self.send(self.last_frame, movement=self._last_movement, delta=False)

    async def show_raw(self, frame: Frame) -> None:
        """Show LED bytes as they are, skipping W (calibration ladder, phase 7)."""
        frame = validate_frame(frame)
        await self.stop()
        self.job_serial += 1
        await self.send(frame, delta=False, raw=True)
        self._full_next = True
        self._changed(state="idle", job=None, origin="manual", item="calibration raw", error=None)

    async def play_frames(
        self,
        frames: list[tuple[Frame, float]],
        *,
        loops: int = 1,
        movement: str = "still",
        speed: int = 50,
        delta: bool = True,
        job: str = "frames",
    ) -> None:
        """Play (frame, hold seconds) pairs; loops=0 repeats until stopped."""
        if not frames:
            raise ValueError("nothing to play")
        if len(frames) == 1:
            action = {"type": "picture", "frame": frames[0][0], "movement": movement, "speed": speed}
        else:
            action = {
                "type": "animation",
                "frames": [f for f, _ in frames],
                "durations": [h * 1000 for _, h in frames],
                "loops": loops,
            }
        await self.play(action, job=job)

    async def show_text(self, text: str, **options: Any) -> dict[str, Any]:
        action = {"type": "text", "text": text, **options}
        pages = render_static(
            text, font=options.get("font", "normal"), color=options.get("color", 255),
            bg=options.get("bg", options.get("background", 254)), scale=options.get("scale", 1),
        )
        action["background"] = options.get("bg", options.get("background", 254))
        mode = options.get("mode", "auto")
        if mode == "auto":
            mode = "static" if len(pages) == 1 else "scroll"
        await self.play(action, job="scroll text" if mode == "scroll" else "text")
        return {"mode": mode, "pages": len(pages)}

    async def show_clock(
        self, *, hours_color: int | str = 255, minutes_color: int | str = 30, bg: int = 254, style: str = "big"
    ) -> None:
        await self.play(
            {"type": "clock", "hours_color": hours_color, "minutes_color": minutes_color, "background": bg, "style": style}
        )

    async def show_live(self, template: str, **options: Any) -> None:
        action = {"type": "live", "template": template, **options}
        action["background"] = options.get("bg", options.get("background", 254))
        await self.play(action)

    async def speed_test(self, *, profile: str, frames: int = 8, delta: bool = False) -> dict[str, Any]:
        """Upload numbered frames back to back and report the timing."""
        if profile not in PROFILES:
            raise ValueError(f"unknown profile {profile}")
        if self._test_lock.locked():
            raise ValueError("another speed test or experiment is running on the curtain")
        async with self._test_lock:
            await self.stop()
            self._test_abort.clear()  # stop() above set it for this very test
            self.job_serial += 1
            serial = self.job_serial
            durations: list[float] = []
            self._full_next = True
            self._changed(state="testing", job=f"speed test {profile}", origin="manual", item=None)
            try:
                for n in range(1, frames + 1):
                    if self._test_abort.is_set():
                        break  # Stop button, a new job, colour or off: end before the next frame
                    result = await self.send(_test_frame(n), profile=profile, delta=delta and n > 1)
                    durations.append(result.seconds)
            except Exception as err:
                self._changed(error=f"speed test {profile}: {err}")
                raise
            finally:
                if self.job_serial == serial:  # a job that took over keeps its own status
                    self._changed(state="idle", job=None)
        return {
            "profile": profile,
            "delta": delta,
            "stopped": len(durations) < frames,
            **_timing(durations),
            "check": f"The curtain should have shown 1 to {frames}, each number clearly.",
        }

    async def experiment(
        self,
        test: str,
        *,
        base: str = "fast",
        pauses: dict[str, float] | None = None,
        frames: int = 8,
        delta: bool = True,
        frame_a: list[int] | None = None,
        frame_b: list[int] | None = None,
        kind: str = "blink",
    ) -> dict[str, Any]:
        """Bluetooth tries for phase 6 without restarts (kurtyna-studio-poprawki 3C). Nothing changes unless called.

        pauses / ack_log / ack_pacing / no_commit: numbered frames like speed_test with the base profile plus
        overrides (``process_delta`` = processing pause for deltas only). two_slot: two pictures the curtain animates
        itself. The job in flight is stopped first; stop() (Stop button, a new job, colour, off) ends the test before
        its next frame (``stopped`` in the reply); listeners are removed in ``finally``; the next normal picture
        is a full one with a clear."""
        if test not in EXPERIMENTS:
            raise ValueError(f"unknown experiment {test!r}")
        if base not in PROFILES:
            raise ValueError(f"unknown profile {base}")
        if self._test_lock.locked():
            raise ValueError("another speed test or experiment is running on the curtain")
        async with self._test_lock:
            await self.stop()
            self._test_abort.clear()  # stop() above set it for this very test
            self.job_serial += 1
            serial = self.job_serial
            self._changed(state="testing", job=f"experiment {test}", origin="manual", item=None, error=None)
            tap: AckTap | None = None
            remove = None
            try:
                if test == "two_slot":
                    a = validate_frame(frame_a or [])
                    b = validate_frame(frame_b or [])
                    result = await upload_two_slot(self.link, a, b, kind=1 if kind == "breathe" else 0)
                    self.last_frame = list(a)
                    # The curtain animates by itself: a brightness change or a new W table must not repaint frame_a
                    # (set_brightness and refresh_calibration skip "animation"); "native" forces a full next picture.
                    self.showing = "animation"
                    self._last_movement = "native"
                    return {
                        "test": test,
                        "kind": kind,
                        "seconds": round(result.seconds, 3),
                        "check": "The curtain should alternate the two pictures by itself (blink or breathe).",
                    }
                pace = {**PROFILES[base], **(pauses or {})}
                if test in ("ack_log", "ack_pacing"):
                    tap = AckTap(pacing=test == "ack_pacing", log=test == "ack_log")
                    remove = self.link.add_tap(tap.received)
                durations: list[float] = []
                previous: Frame | None = None
                for n in range(1, frames + 1):
                    if self._test_abort.is_set():
                        break  # Stop button, a new job, colour or off: end before the next frame
                    page = _test_frame(n)
                    is_delta = delta and previous is not None
                    result = await upload_frame(
                        self.link,
                        page,
                        profile=pace,
                        brightness=self.brightness,
                        previous=previous,
                        delta=is_delta,
                        clear=previous is None,
                        commit=not (test == "no_commit" and is_delta),
                        tap=tap,
                    )
                    durations.append(result.seconds)
                    previous = page
                if previous is not None and self.job_serial == serial:
                    self.last_frame = list(previous)
                    self.showing = "picture"
                    self._last_movement = "still"
            except Exception as err:
                self._changed(error=f"experiment {test}: {err}")
                raise
            finally:
                if remove is not None:
                    remove()
                if tap is not None:
                    tap.close()
                self._full_next = True
                self._clear_next = True
                if self.job_serial == serial:  # a job that took over keeps its own state
                    self._last_raw = False
                    self._changed(state="idle", job=None)
        out: dict[str, Any] = {
            "test": test,
            "base": base,
            "pauses": pace,
            "delta": delta,
            "stopped": len(durations) < frames,
            **_timing(durations),
            "check": f"The curtain should have shown 1 to {frames}, each number clearly, border always lit.",
        }
        if tap is not None:
            out["acks"] = dict(tap.acks)
            if tap.log:
                out["events"] = tap.events
        return out


def _job_name(action: dict[str, Any]) -> str:
    t = action.get("type")
    if t == "effect":
        return f"effect {action.get('effect')}"
    if t == "gallery":
        return f"picture {action.get('id')}"
    if t == "text":
        return "text"
    return str(t)
