"""Turn text, clocks and images into 20x20 row-major frames of LED colour bytes."""

from __future__ import annotations

import colorsys
import io
import logging
import math
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from .color import RAINBOW, hue_to_byte, resolve, rgb_to_oklab
from .const import HEIGHT, MAX_HUE_BYTE as MAX_HUE, OFF, PIXELS, WHITE, WIDTH
from .font import FONTS, Font, text_mask, text_width, used_rows

Frame = list[int]
_LOGGER = logging.getLogger(__name__)


def blank(bg: int = OFF) -> Frame:
    return [bg] * PIXELS


def get_font(name: str) -> Font:
    try:
        return FONTS[name]
    except KeyError as err:
        raise ValueError(f"unknown font {name!r}; use one of {', '.join(FONTS)}") from err


def draw_mask(
    frame: Frame,
    mask: Sequence[Sequence[bool]],
    x0: int,
    y0: int,
    color: int | str,
    *,
    phase: int = 0,
    src_x: int = 0,
) -> None:
    """Paint lit mask cells onto frame; colour may be 'rainbow'."""
    for my, row in enumerate(mask):
        y = y0 + my
        if not 0 <= y < HEIGHT:
            continue
        for x in range(WIDTH):
            mx = src_x + x - x0
            if 0 <= mx < len(row) and row[mx]:
                frame[y * WIDTH + x] = resolve(color, x + src_x, y, phase)


def wrap_lines(text: str, font: Font, scale: int = 1, width: int = WIDTH) -> list[str]:
    lines: list[str] = []
    for paragraph in text.replace("\r", "").split("\n"):
        current = ""
        for word in paragraph.split(" "):
            if not word:
                continue
            candidate = f"{current} {word}" if current else word
            if text_width(candidate, font, scale) <= width:
                current = candidate
                continue
            if current:
                lines.append(current)
                current = ""
            # Break words longer than the canvas.
            while text_width(word, font, scale) > width:
                cut = len(word)
                while cut > 1 and text_width(word[:cut], font, scale) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            current = word
        if current or not lines:
            lines.append(current)
    return lines


def render_static(
    text: str,
    *,
    font: str = "normal",
    color: int | str = 255,
    bg: int = OFF,
    scale: int = 1,
    line_gap: int = 1,
) -> list[Frame]:
    """Centred, word-wrapped text; returns one or more pages."""
    f = get_font(font)
    lines = [ln for ln in wrap_lines(text, f, scale)] or [""]
    line_h = f.height * scale
    per_page = max(1, (HEIGHT + line_gap) // (line_h + line_gap))
    pages: list[Frame] = []
    for start in range(0, len(lines), per_page):
        chunk = lines[start : start + per_page]
        # Tight vertical size: trim unused descender rows on the last line.
        tops, bottoms = zip(*(used_rows(ln or " ", f) for ln in chunk))
        top = min(tops) * scale
        last_bottom = (bottoms[-1] + 1) * scale
        total = (len(chunk) - 1) * (line_h + line_gap) + last_bottom - top
        y = (HEIGHT - total) // 2 - top
        frame = blank(bg)
        for ln in chunk:
            mask = text_mask(ln, f, scale)
            w = len(mask[0]) if mask and mask[0] else 0
            draw_mask(frame, mask, (WIDTH - w) // 2, y, color)
            y += line_h + line_gap
        pages.append(frame)
    return pages


def render_marquee(
    text: str,
    *,
    font: str = "normal",
    color: int | str = 255,
    bg: int = OFF,
    scale: int = 1,
    step: int = 1,
    y: int | None = None,
) -> list[Frame]:
    """Frames that scroll one line of text from right to left across the curtain."""
    f = get_font(font)
    line = " ".join(text.split())
    mask = text_mask(line, f, scale)
    w = len(mask[0]) if mask and mask[0] else 0
    if y is None:
        top, bottom = used_rows(line or " ", f)
        h = (bottom - top + 1) * scale
        y = (HEIGHT - h) // 2 - top * scale
    frames: list[Frame] = []
    step = max(1, int(step))
    for offset in range(0, w + WIDTH + 1, step):
        frame = blank(bg)
        # Text starts just off the right edge and leaves past the left edge.
        draw_mask(frame, mask, WIDTH - offset, y, color, phase=offset)
        frames.append(frame)
    return frames


def render_clock(
    hours: int,
    minutes: int,
    *,
    hours_color: int | str = 255,
    minutes_color: int | str = 30,
    bg: int = OFF,
    style: str = "big",
) -> Frame:
    frame = blank(bg)
    if style == "small":
        f = FONTS["small"]
        text = f"{hours:02d}:{minutes:02d}"
        mask = text_mask(text, f)
        w = len(mask[0])
        x0 = (WIDTH - w) // 2
        # Hours in one colour, minutes in the other.
        split = text_width(f"{hours:02d}:", f)
        draw_mask(frame, [row[:split] for row in mask], x0, 7, hours_color)
        draw_mask(frame, [[False] * split + row[split:] for row in mask], x0, 7, minutes_color)
        return frame
    f = FONTS["normal"]
    for text, y, color in ((f"{hours:02d}", 1, hours_color), (f"{minutes:02d}", 12, minutes_color)):
        mask = text_mask(text, f)
        w = len(mask[0])
        draw_mask(frame, mask, (WIDTH - w) // 2, y, color)
    return frame



# ===================================================================== clock faces
CLOCK_STYLES = ["big", "small", "analog", "binary", "date", "time_date", "countdown", "weather"]
# Styles that leave the outer ring free for a seconds border.
BORDER_STYLES = ("big", "small", "time_date", "weather")
SECONDS_MODES = ["off", "dot", "fill"]

WEEKDAYS = {
    "en": ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"],
    "pl": ["PON", "WTO", "ŚRO", "CZW", "PIĄ", "SOB", "NIE"],
}
MONTHS = {
    "en": ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"],
    "pl": ["STY", "LUT", "MAR", "KWI", "MAJ", "CZE", "LIP", "SIE", "WRZ", "PAŹ", "LIS", "GRU"],
}
DAY_WORDS = {"en": ("DAY", "DAYS"), "pl": ("DZIEŃ", "DNI")}

# Temperature → colour steps (°C): purple below -5 … red from 28.
TEMP_STEPS: list[tuple[float, int]] = [(-1000, 140), (-5, 120), (5, 90), (12, 60), (18, 30), (23, 15), (28, 0)]


def temperature_color(value: float) -> int:
    color = TEMP_STEPS[0][1]
    for limit, c in TEMP_STEPS:
        if value >= limit:
            color = c
    return color


def _put_text(frame: Frame, text: str, font_name: str, y: int, color: int | str, *, x: int | None = None, right: int | None = None) -> int:
    """Draw one line; centred unless x (left) or right (last column) is given. Returns its width."""
    f = FONTS[font_name]
    mask = text_mask(text, f)
    w = len(mask[0]) if mask and mask[0] else 0
    if x is None:
        x = right - w + 1 if right is not None else (WIDTH - w) // 2
    draw_mask(frame, mask, x, y, color)
    return w


def _split_time(frame: Frame, a: str, b: str, y: int, ca: int | str, cb: int | str, sep: str = ":") -> None:
    """'HH:MM' in the small font, first part and separator in one colour, the rest in another."""
    f = FONTS["small"]
    mask = text_mask(f"{a}{sep}{b}", f)
    w = len(mask[0])
    x0 = (WIDTH - w) // 2
    split = text_width(f"{a}{sep}", f)
    draw_mask(frame, [row[:split] for row in mask], x0, y, ca)
    draw_mask(frame, [[False] * split + row[split:] for row in mask], x0, y, cb)


def border_pixels() -> list[int]:
    """The 76 edge pixels, clockwise from the top centre."""
    pts = [(x, 0) for x in range(10, WIDTH)]
    pts += [(WIDTH - 1, y) for y in range(1, HEIGHT)]
    pts += [(x, HEIGHT - 1) for x in range(WIDTH - 2, -1, -1)]
    pts += [(0, y) for y in range(HEIGHT - 2, -1, -1)]
    pts += [(x, 0) for x in range(1, 10)]
    return [y * WIDTH + x for x, y in pts]


_BORDER = border_pixels()


def draw_seconds_border(frame: Frame, second: int, color: int, mode: str) -> None:
    n = len(_BORDER)
    idx = min(n - 1, second * n // 60)
    if mode == "fill":
        for i in range(idx + 1):
            frame[_BORDER[i]] = color
    elif mode == "dot":
        frame[_BORDER[idx]] = color


def _ring(radius: float) -> list[tuple[int, int, float]]:
    """Pixels on a circle round the centre with their angle (0 = 12 o'clock, clockwise)."""
    seen: dict[tuple[int, int], float] = {}
    for k in range(720):
        a = k / 720 * 2 * math.pi
        p = (int(round(9.5 + math.sin(a) * radius)), int(round(9.5 - math.cos(a) * radius)))
        seen.setdefault(p, a)
    return sorted(((x, y, a) for (x, y), a in seen.items()), key=lambda t: t[2])


_RIM = _ring(9.2)


def _hand(frame: Frame, angle: float, length: float, color: int) -> None:
    dx, dy = math.sin(angle), -math.cos(angle)
    n = int(length * 2) + 1
    for k in range(1, n + 1):
        d = length * k / n
        x, y = int(round(9.5 + dx * d)), int(round(9.5 + dy * d))
        if 0 <= x < WIDTH and 0 <= y < HEIGHT:
            frame[y * WIDTH + x] = color


def _analog(frame: Frame, now: datetime, hc: int, mc: int, ac: int, seconds: bool) -> None:
    for hour in range(12):
        a = hour * math.pi / 6
        x, y = int(round(9.5 + math.sin(a) * 9.2)), int(round(9.5 - math.cos(a) * 9.2))
        frame[y * WIDTH + x] = ac
        if hour % 3 == 0:
            x2, y2 = int(round(9.5 + math.sin(a) * 8.2)), int(round(9.5 - math.cos(a) * 8.2))
            frame[y2 * WIDTH + x2] = ac
    minute = now.minute
    _hand(frame, (now.hour % 12 + minute / 60) * math.pi / 6, 4.6, hc)
    _hand(frame, minute * math.pi / 30, 7.6, mc)
    for x, y in ((9, 9), (10, 9), (9, 10), (10, 10)):
        frame[y * WIDTH + x] = hc
    if seconds:
        a = now.second * math.pi / 30
        x, y, _ = min(_RIM, key=lambda p: min(abs(p[2] - a), 2 * math.pi - abs(p[2] - a)))
        frame[y * WIDTH + x] = WHITE if WHITE not in (hc, mc, ac) else 0


def _binary(frame: Frame, now: datetime, hc: int, mc: int, ac: int, seconds: bool) -> None:
    digits = [(now.hour // 10, 2, hc), (now.hour % 10, 4, hc), (now.minute // 10, 3, mc), (now.minute % 10, 4, mc)]
    if seconds:
        digits += [(now.second // 10, 3, ac), (now.second % 10, 4, ac)]
    pairs = len(digits) // 2
    cell = 2 if seconds else 3
    gap_pair = 2 if seconds else 3
    width = pairs * (2 * cell + 1) + (pairs - 1) * gap_pair
    x = (WIDTH - width) // 2
    height = 4 * cell + 3
    y0 = (HEIGHT - height) // 2
    zero = 135 if 135 not in (hc, mc, ac) else 120
    for i, (value, bits, color) in enumerate(digits):
        for b in range(bits):
            on = value >> b & 1
            yy = y0 + (3 - b) * (cell + 1)
            for dy in range(cell):
                for dx in range(cell):
                    if on:
                        frame[(yy + dy) * WIDTH + x + dx] = color
                    elif dx == cell // 2 and dy == cell // 2:
                        frame[(yy + dy) * WIDTH + x + dx] = zero
        x += cell + (1 if i % 2 == 0 else 1 + gap_pair)


def parse_target(text: str, now: datetime) -> datetime | None:
    """'2026-12-24', '2026-12-24 18:00', '12-24' (every year), '24.12', '18:30' (every day)."""
    s = str(text or "").strip()
    if not s:
        return None
    tz = now.tzinfo
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d", "%d.%m.%Y %H:%M", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=tz)
        except ValueError:
            pass
    for fmt in ("%m-%d", "%d.%m"):
        try:
            d = datetime.strptime(s, fmt)
        except ValueError:
            continue
        t = now.replace(month=d.month, day=d.day, hour=0, minute=0, second=0, microsecond=0)
        return t if t > now else t.replace(year=now.year + 1)
    try:
        h, m = (int(v) for v in s.split(":")[:2])
        t = now.replace(hour=h, minute=m, second=0, microsecond=0)
        return t if t > now else t + timedelta(days=1)
    except ValueError:
        return None


def countdown_parts(now: datetime, target: datetime | None) -> tuple[str, int]:
    """('days'|'hours'|'minutes'|'done', remaining seconds)."""
    if target is None:
        return ("done", 0)
    left = int((target - now).total_seconds())
    if left <= 0:
        return ("done", 0)
    if left >= 86400:
        return ("days", left)
    if left >= 3600:
        return ("hours", left)
    return ("minutes", left)


def _countdown(frame: Frame, now: datetime, target: datetime | None, label: str, lang: str, hc: int, mc: int, ac: int) -> None:
    kind, left = countdown_parts(now, target)
    label = (label or "").strip().upper()
    if label and text_width(label, FONTS["small"]) > WIDTH:
        label = label[:5]
    if kind == "done":
        _put_text(frame, label or "NOW", "small", 7, ac)
        return
    if kind == "days":
        days = (target.date() - now.date()).days
        word = DAY_WORDS.get(lang, DAY_WORDS["en"])[0 if days == 1 else 1]
        num = str(days)
        font = "normal" if text_width(num, FONTS["normal"]) <= WIDTH else "small"
        if label:
            _put_text(frame, label, "small", 1, ac)
            _put_text(frame, num, font, 7, hc)
            _put_text(frame, word, "small", 15, mc)
        else:
            _put_text(frame, num, font, 3, hc)
            _put_text(frame, word, "small", 13, mc)
        return
    if kind == "hours":
        a, b = f"{left // 3600}", f"{left % 3600 // 60:02d}"
    else:
        a, b = f"{left // 60}", f"{left % 60:02d}"
    if label:
        _put_text(frame, label, "small", 2, ac)
        _split_time(frame, a, b, 9, hc, mc)
        _put_text(frame, "H:M" if kind == "hours" else "M:S", "small", 15, ac)
    else:
        _split_time(frame, a, b, 7, hc, mc)
        _put_text(frame, "H:M" if kind == "hours" else "M:S", "small", 14, ac)


def _weather(frame: Frame, now: datetime, weather: dict[str, Any] | None, hc: int, mc: int, ac: int) -> None:
    from .icons import WEATHER_ICONS, draw_icon  # noqa: PLC0415

    _split_time(frame, f"{now.hour:02d}", f"{now.minute:02d}", 2, hc, mc)
    weather = weather or {}
    icon = WEATHER_ICONS.get(str(weather.get("condition") or ""), None)
    temp = weather.get("temperature")
    if icon:
        draw_icon(frame, icon, 1 if temp is not None else 6, 9)
    if temp is not None:
        try:
            value = float(temp)
        except (TypeError, ValueError):
            return
        text = f"{round(value)}°"
        if text_width(text, FONTS["small"]) > 11:
            text = text[:-1]
        color = temperature_color(value) if weather.get("auto_color", True) else ac
        _put_text(frame, text, "small", 10, color, right=18 if icon else None)


def clock_frame(
    now: datetime,
    *,
    style: str = "big",
    hours_color: int | str = 255,
    minutes_color: int | str = 30,
    accent_color: int = 90,
    bg: int = OFF,
    seconds: str = "off",
    lang: str = "en",
    target: datetime | None = None,
    label: str = "",
    weather: dict[str, Any] | None = None,
) -> Frame:
    """Any clock face for the moment `now`. Only what the time changes differs between frames."""
    lang = lang if lang in WEEKDAYS else "en"
    if style in ("big", "small"):
        frame = render_clock(now.hour, now.minute, hours_color=hours_color, minutes_color=minutes_color, bg=bg, style=style)
    else:
        frame = blank(bg)
    hc = hours_color if isinstance(hours_color, int) else 255
    mc = minutes_color if isinstance(minutes_color, int) else 30
    with_seconds = seconds in ("dot", "fill")
    if style == "analog":
        _analog(frame, now, hc, mc, accent_color, with_seconds)
    elif style == "binary":
        _binary(frame, now, hc, mc, accent_color, with_seconds)
    elif style == "date":
        _put_text(frame, WEEKDAYS[lang][now.weekday()], "small", 1, accent_color)
        _put_text(frame, str(now.day), "normal", 7, hours_color)
        _put_text(frame, MONTHS[lang][now.month - 1], "small", 15, minutes_color)
    elif style == "time_date":
        _split_time(frame, f"{now.hour:02d}", f"{now.minute:02d}", 2, hours_color, minutes_color)
        _put_text(frame, WEEKDAYS[lang][now.weekday()], "small", 8, accent_color)
        _put_text(frame, f"{now.day:02d}.{now.month:02d}", "small", 14, minutes_color)
    elif style == "countdown":
        _countdown(frame, now, target, label, lang, hc, mc, accent_color)
    elif style == "weather":
        _weather(frame, now, weather, hours_color, minutes_color, accent_color)
    if with_seconds and style in BORDER_STYLES:
        draw_seconds_border(frame, now.second, accent_color, seconds)
    return frame


def clock_ticks_every_second(style: str, seconds: str, now: datetime | None = None, target: datetime | None = None) -> bool:
    if seconds in ("dot", "fill") and style in (*BORDER_STYLES, "analog", "binary"):
        return True
    if style == "countdown" and now is not None:
        return countdown_parts(now, target)[0] == "minutes"
    return False

# ---------------------------------------------------------------- pictures
# Picture -> 20x20 (kurtyna-studio-poprawki 3B). Lightness and chroma come from Oklab (perceptual), the hue from HSV
# (the intended palette is HSV: byte = hue / 2; calibration W maps it to the LEDs on the way out).
CHROMA_SCALE = 0.2  # white_sat 0.25 x 0.2 = Oklab chroma 0.05 (x saturation) between "white" and "colour"
LIGHT_L = 0.6  # an achromatic pixel at least this light is white, darker is off (old rule: HSV V 0.5)
PAPER_L = 0.8  # drawing mode: light achromatic paper is off
BG_TOLERANCE = 0.08  # Oklab distance that still counts as the background colour
BG_SHARE = 0.6  # share of the opaque edge that must look alike before the background is removed
OFF_WEIGHT = {"photo": 0.75, "drawing": 0.3}  # weight of off subpixels in a cell: thin lines must survive
HYSTERESIS = 1.3  # animations: a pixel changes only when the new value scores 1.3x the old one
WORK_SIZE = 160  # long side of the working copy (background, cropping)
SUPERSAMPLE = 4  # 80x80 subpixels -> 20x20 cells
_HUE_NEAR = 5  # bytes (10 degrees) that count as the same colour in a cell


def _hue_byte(r: int, g: int, b: int) -> int:
    return hue_to_byte(colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)[0] * 360.0)


def _classify(
    rgba: tuple[int, int, int, int], *, black: float, white_sat: float, saturation: float, mode: str, glow: bool
) -> int:
    """One (sub)pixel -> 254 off / 255 white / hue byte."""
    r, g, b, a = rgba
    if a < 128:
        return OFF
    lum, ca, cb = rgb_to_oklab(r, g, b)
    colourful = math.hypot(ca, cb) * saturation >= white_sat * CHROMA_SCALE
    if mode == "drawing":
        # Dark lines on light paper become glowing lines: colour ink keeps its hue, black ink is white.
        if colourful and lum >= 0.15:
            return _hue_byte(r, g, b)
        return OFF if lum >= PAPER_L else WHITE
    if colourful and (lum >= black or glow):
        return _hue_byte(r, g, b)
    if glow:
        return WHITE  # a cut-out (transparent) picture: its dark parts must not vanish
    if lum < black:
        return OFF
    return WHITE if lum >= LIGHT_L else OFF


def _hue_mean(hues: list[int]) -> int:
    x = sum(math.cos(math.radians(h * 2)) for h in hues)
    y = sum(math.sin(math.radians(h * 2)) for h in hues)
    return hue_to_byte(math.degrees(math.atan2(y, x)))


def _hue_dist(a: int, b: int) -> int:
    d = abs(a - b) % 180
    return min(d, 180 - d)


def _cell(values: list[int], mode: str, previous: int | None) -> int:
    """Winning value of one 4x4 cell: weighted majority of off / white / colour, hue from the dominant hue bin."""
    scores: dict[int, float] = {OFF: values.count(OFF) * OFF_WEIGHT.get(mode, 0.75), WHITE: float(values.count(WHITE))}
    hues = [v for v in values if v <= MAX_HUE]
    hue = None
    if hues:
        # The most common hue (+-5 bytes) and the circular mean of those: a red/green border never averages to olive.
        best = max(hues, key=lambda h: sum(1 for k in hues if _hue_dist(h, k) <= _HUE_NEAR))
        hue = _hue_mean([k for k in hues if _hue_dist(best, k) <= _HUE_NEAR])
        scores[hue] = float(len(hues))
    priority = {OFF: 0, WHITE: 1}
    winner = max(scores, key=lambda v: (scores[v], priority.get(v, 2)))
    if previous is None or previous == winner:
        return winner
    if previous <= MAX_HUE:
        if hue is not None and winner == hue and _hue_dist(previous, hue) <= 3:
            return previous  # the same colour, only jitter
        old = float(sum(1 for h in hues if _hue_dist(h, previous) <= 7))
    else:
        old = scores.get(previous, 0.0)
    return previous if old > 0 and scores[winner] < HYSTERESIS * old else winner


def _remove_background(img: Any) -> Any:
    """Flood from the edges over pixels like the dominant edge colour (Oklab); they become transparent.

    Only when at least BG_SHARE of the opaque edge looks alike (a photo with a busy edge keeps everything)."""
    w, h = img.size
    px = img.load()
    edge = {(x, y) for x in range(w) for y in (0, h - 1)} | {(x, y) for y in range(h) for x in (0, w - 1)}
    opaque = [p for p in edge if px[p][3] >= 128]
    if len(opaque) < len(edge) * BG_SHARE:
        return img  # the edge is already mostly transparent
    cache: dict[tuple[int, int, int], tuple[float, float, float]] = {}

    def lab(p: tuple[int, int]) -> tuple[float, float, float]:
        rgb = px[p][:3]
        if rgb not in cache:
            cache[rgb] = rgb_to_oklab(*rgb)
        return cache[rgb]

    def near(a: tuple[float, float, float], b: tuple[float, float, float]) -> bool:
        return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2 <= BG_TOLERANCE**2

    labs = [lab(p) for p in opaque]
    step = max(1, len(labs) // 120)
    best = max(labs[::step], key=lambda c: sum(1 for d in labs if near(c, d)))
    alike = [d for d in labs if near(best, d)]
    if len(alike) < len(opaque) * BG_SHARE:
        return img
    bg = tuple(sum(c[i] for c in alike) / len(alike) for i in range(3))
    seen = set()
    stack = [p for p in opaque if near(lab(p), bg)]
    while stack:
        p = stack.pop()
        if p in seen:
            continue
        seen.add(p)
        x, y = p
        for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= q[0] < w and 0 <= q[1] < h and q not in seen and px[q][3] >= 128 and near(lab(q), bg):
                stack.append(q)
    out = img.copy()
    opx = out.load()
    for x, y in seen:
        r, g, b, _ = opx[x, y]
        opx[x, y] = (r, g, b, 0)
    return out


def _crop_to_object(img: Any) -> Any:
    """Crop to the opaque object with about one curtain pixel of margin."""
    box = img.getchannel("A").point(lambda v: 255 if v >= 128 else 0).getbbox()
    if not box:
        return img
    x0, y0, x1, y1 = box
    margin = max(1, round(max(x1 - x0, y1 - y0) / (WIDTH - 2)))
    return img.crop((max(0, x0 - margin), max(0, y0 - margin), min(img.width, x1 + margin), min(img.height, y1 + margin)))


def image_to_frames(
    data: bytes,
    *,
    fit: str = "contain",
    black: float = 0.20,
    white_sat: float = 0.25,
    saturation: float = 1.6,
    max_frames: int = 300,
    rotate: int = 0,
    zoom: float = 1.0,
    pan_x: float = 0.0,
    pan_y: float = 0.0,
    hue_shift: int = 0,
    frame_step: int = 1,
    mirror: bool = False,
    background: str = "auto",
    crop: bool = True,
    mode: str = "photo",
) -> list[tuple[Frame, int]]:
    """Decode a still or animated image into frames with durations (ms).

    rotate: 0/90/180/270 degrees clockwise. zoom >= 1 crops into the picture;
    pan_x/pan_y (-1..1) move that crop window. hue_shift turns every colour
    (degrees). frame_step keeps every Nth GIF frame (durations are summed).
    black: Oklab lightness below which a pixel is off; white_sat: chroma
    (x saturation) below which a light pixel is white. background "auto"
    removes a plain background (flood from the edges), "keep" keeps it;
    crop cuts a still picture down to the object; mode "drawing" turns dark
    lines on light paper into glowing lines. Sources up to 40 px are taken
    pixel by pixel (a 20x20 GIF goes 1:1); larger ones are classified on
    80x80 subpixels and each cell takes the weighted majority.
    """
    from PIL import Image, ImageFilter, ImageOps, ImageSequence

    img = Image.open(io.BytesIO(data))
    # A phone JPEG with an MPF block (a second, preview or depth picture) opens as "MPO" with 2 frames: it is a
    # still photo, so only its first picture counts.
    photo = img.format in ("JPEG", "MPO")
    still = photo or getattr(img, "n_frames", 1) == 1
    if photo:
        img.draft("RGB", (8 * WORK_SIZE, 8 * WORK_SIZE))  # decode a phone photo at a fraction of its size
    if still:
        # Phone photos keep their orientation in EXIF; the result is a single-frame copy (an MPO's first picture).
        img = ImageOps.exif_transpose(img)
    frames: list[tuple[Frame, int]] = []
    step = max(1, int(frame_step))
    pending_ms = 0
    shift = int(round((hue_shift % 360) / 2))
    previous: Frame | None = None
    for index, src in enumerate(ImageSequence.Iterator(img)):
        duration = int(src.info.get("duration", img.info.get("duration", 100)) or 100)
        pending_ms += duration
        if index % step:
            if frames:
                frames[-1] = (frames[-1][0], frames[-1][1] + duration)
                pending_ms = 0
            continue
        if len(frames) >= max_frames:
            _LOGGER.warning("Picture has more than %s frames; the rest is dropped", max_frames)
            break
        rgba = src.convert("RGBA")
        glow = rgba.getchannel("A").getextrema()[0] < 128  # real transparency: dark parts must not vanish
        if rotate % 360:
            rgba = rgba.rotate(-(rotate % 360), expand=True)
        if mirror:
            rgba = ImageOps.mirror(rgba)
        if zoom and zoom > 1.0:
            cw, ch = max(1, round(rgba.width / zoom)), max(1, round(rgba.height / zoom))
            cx = (rgba.width - cw) / 2 * (1 + max(-1.0, min(1.0, pan_x)))
            cy = (rgba.height - ch) / 2 * (1 + max(-1.0, min(1.0, pan_y)))
            rgba = rgba.crop((round(cx), round(cy), round(cx) + cw, round(cy) + ch))
        small_source = rgba.width <= 2 * WIDTH and rgba.height <= 2 * HEIGHT
        opts = {"black": black, "white_sat": white_sat, "saturation": saturation, "mode": mode, "glow": glow}
        if small_source:
            # Pixel art: nearest neighbour, one pixel each, no background removal (1:1).
            size, resample = (WIDTH, HEIGHT), Image.Resampling.NEAREST
        else:
            rgba.thumbnail((WORK_SIZE, WORK_SIZE), Image.Resampling.LANCZOS)
            if background == "auto":
                rgba = _remove_background(rgba)
            if crop and still:
                rgba = _crop_to_object(rgba)
            size, resample = (WIDTH * SUPERSAMPLE, HEIGHT * SUPERSAMPLE), Image.Resampling.LANCZOS
        if fit == "cover":
            pic = ImageOps.fit(rgba, size, method=resample)
        elif fit == "stretch":
            pic = rgba.resize(size, resample)
        else:
            inner = ImageOps.contain(rgba, size, method=resample)
            pic = Image.new("RGBA", size, (0, 0, 0, 0))
            pic.paste(inner, ((size[0] - inner.width) // 2, (size[1] - inner.height) // 2))
        if not small_source and mode == "photo":
            alpha = pic.getchannel("A")
            mask = alpha.point(lambda v: 255 if v >= 128 else 0)
            rgb = pic.convert("RGB")
            if mask.getbbox():
                rgb = ImageOps.autocontrast(rgb, cutoff=1, mask=mask, preserve_tone=True)
            rgb = rgb.filter(ImageFilter.UnsharpMask(radius=1.5, percent=60, threshold=2))
            rgb.putalpha(alpha)
            pic = rgb
        px = pic.load()
        if small_source:
            frame = [_classify(px[x, y], **opts) for y in range(HEIGHT) for x in range(WIDTH)]
        else:
            sub = [[_classify(px[x, y], **opts) for x in range(size[0])] for y in range(size[1])]
            frame = []
            for cy in range(HEIGHT):
                for cx in range(WIDTH):
                    values = [
                        sub[cy * SUPERSAMPLE + j][cx * SUPERSAMPLE + i]
                        for j in range(SUPERSAMPLE)
                        for i in range(SUPERSAMPLE)
                    ]
                    prev = previous[cy * WIDTH + cx] if previous is not None else None
                    frame.append(_cell(values, mode, prev))
            previous = frame
        if shift:
            frame = [(p + shift) % 180 if p <= 180 else p for p in frame]
        if frames and frames[-1][0] == frame:
            frames[-1] = (frame, frames[-1][1] + pending_ms)
        else:
            frames.append((frame, pending_ms))
        pending_ms = 0
    if not frames:
        raise ValueError("image has no frames")
    return frames


def validate_frame(pixels: Sequence[int]) -> Frame:
    if len(pixels) != PIXELS:
        raise ValueError(f"a frame needs exactly {PIXELS} pixels, got {len(pixels)}")
    out: Frame = []
    for p in pixels:
        if isinstance(p, bool) or not isinstance(p, int) or not (0 <= p <= 180 or p in (254, 255)):
            raise ValueError(f"invalid pixel value {p!r}")
        out.append(p)
    return out


__all__ = [
    "RAINBOW",
    "Frame",
    "CLOCK_STYLES",
    "blank",
    "clock_frame",
    "image_to_frames",
    "render_clock",
    "render_marquee",
    "render_static",
    "validate_frame",
    "wrap_lines",
]
