"""Colour calibration W: intended hue byte -> LED hue byte (kurtyna-studio-poprawki, phase 3A). No Home Assistant.

Everything in Curtain Studio (names, gallery, effects, pictures, the panel) works in *intended* hues: plain HSV, hue
byte = degrees / 2 (yellow 60° = 30). The LEDs do not match HSV: the green die is brighter, so byte 30 looks
yellow-green, and the remote's real yellow is byte 18 (measured 14.12.2026). W is a monotonic, piecewise linear table
over the hue circle, applied only on the way out (``transport.upload_frame`` after the delta), so deltas, previews and
saved items keep intended hues. 254 (off) and 255 (white) pass unchanged.

Points ``(intended, led)``: intended 0-180, led -20..200 (red "below zero" from the ladder: 176 -> -4). The point for
0 defaults to (0, 0); the point for 180 is always (180, led(0) + 180), so W(0) == W(180) (the same red). Results
outside 0-180 wrap by 180. Bad points raise ValueError naming the crossing point.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence

from .const import MAX_HUE_BYTE, OFF, WHITE

PUNKTY_NEUTRALNE: list[tuple[int, int]] = [(0, 0), (180, 180)]
# Only the starting point of phase 7 (the owner's ladder readings replace it): 0-60° -> 0-36°, 60-120° unchanged.
PUNKTY_HIPOTEZA: list[tuple[int, int]] = [(0, 0), (30, 18), (60, 60), (180, 180)]
MIN_WYJSCIE, MAX_WYJSCIE = -20, 200
_KOLO = MAX_HUE_BYTE  # 180 bytes = 360°


def normalizuj(punkty: Iterable[Sequence[float]]) -> list[tuple[int, int]]:
    """Validated, sorted points with (0, d0) and (180, d0 + 180) added."""
    pary: list[tuple[int, int]] = []
    for p in punkty:
        if not isinstance(p, (list, tuple)) or len(p) != 2:
            raise ValueError(f"a point is a pair [intended, led], got {p!r}")
        z, d = p
        if isinstance(z, bool) or isinstance(d, bool) or not all(isinstance(v, (int, float)) for v in (z, d)):
            raise ValueError(f"point values must be numbers, got {p!r}")
        if z != int(z) or d != int(d):
            raise ValueError(f"point values must be whole bytes, got {p!r}")
        z, d = int(z), int(d)
        if not 0 <= z <= _KOLO:
            raise ValueError(f"intended byte {z} out of 0-180")
        if not MIN_WYJSCIE <= d <= MAX_WYJSCIE:
            raise ValueError(f"LED byte {d} for {z} out of {MIN_WYJSCIE}..{MAX_WYJSCIE}")
        pary.append((z, d))
    wejscia = [z for z, _ in pary]
    if len(set(wejscia)) != len(wejscia):
        raise ValueError(f"intended bytes must be unique, got {sorted(wejscia)}")
    pary.sort()
    if not pary or pary[0][0] != 0:
        pary.insert(0, (0, 0))
    d0 = pary[0][1]
    if pary[-1][0] == _KOLO:
        if pary[-1][1] != d0 + _KOLO:
            raise ValueError(
                f"point (180, {pary[-1][1]}) must equal the point for 0 plus 180 ({d0 + _KOLO}): 0 and 180 are the same red"
            )
    else:
        pary.append((_KOLO, d0 + _KOLO))
    for (z1, d1), (z2, d2) in zip(pary, pary[1:]):
        if d2 < d1:
            raise ValueError(
                f"points cross: ({z1}, {d1}) then ({z2}, {d2}) – the LED byte must not go down; repeat colour {z2}"
            )
    return pary


def _w(pary: Sequence[tuple[int, int]], x: float) -> float:
    """Continuous W on normalised points, x in 0..180."""
    for (z1, d1), (z2, d2) in zip(pary, pary[1:]):
        if z1 <= x <= z2:
            return d1 + (d2 - d1) * (x - z1) / (z2 - z1)
    raise ValueError(f"hue {x} out of 0-180")


def _zawin(v: int, okres: int) -> int:
    """Wrap a result outside 0..okres by okres; 0..okres (both ends) stays."""
    while v < 0:
        v += okres
    while v > okres:
        v -= okres
    return v


def tabela(punkty: Iterable[Sequence[float]]) -> list[int]:
    """181 LED bytes, one for every intended byte 0-180."""
    pary = normalizuj(punkty)
    return [_zawin(math.floor(_w(pary, z) + 0.5), _KOLO) for z in range(_KOLO + 1)]


def _odleglosc(a: float, b: float, okres: float) -> float:
    r = abs(a - b) % okres
    return min(r, okres - r)


class Kalibracja:
    """Current table; one per Home Assistant (one curtain colour model)."""

    def __init__(self, punkty: Iterable[Sequence[float]] | None = None, solid: bool = False) -> None:
        self.punkty: list[tuple[int, int]] = []
        self._tab: list[int] = []
        self.solid = False
        # Bumped on every new table: the engine sends a full picture when it differs from its last upload.
        self.wersja = 0
        self.ustaw(PUNKTY_NEUTRALNE if punkty is None else punkty, solid)

    def ustaw(self, punkty: Iterable[Sequence[float]], solid: bool | None = None) -> None:
        pary = normalizuj(punkty)  # raises before anything changes
        self.punkty, self._tab = pary, tabela(pary)
        self.wersja += 1
        if solid is not None:
            self.solid = bool(solid)

    @property
    def neutralna(self) -> bool:
        return self._tab == list(range(_KOLO + 1))

    def jako_dane(self) -> dict:
        return {"points": [list(p) for p in self.punkty], "solid": self.solid}

    def na_diode(self, bajt: int) -> int:
        if bajt in (OFF, WHITE) or not 0 <= bajt <= _KOLO:
            return bajt
        return self._tab[bajt]

    def z_diody(self, bajt: int) -> int:
        """Inverse: the intended byte whose LED byte is nearest on the circle."""
        if bajt in (OFF, WHITE) or not 0 <= bajt <= _KOLO:
            return bajt
        return min(range(_KOLO + 1), key=lambda z: (_odleglosc(self._tab[z], bajt, _KOLO), z))

    def na_diode_stopnie(self, stopnie: float) -> float:
        """Solid colour and music: 2·W(degrees / 2), continuous, 0..359."""
        v = 2 * _w(self.punkty, (stopnie % 360) / 2)
        return round(v % 360, 1)

    def z_diody_stopnie(self, stopnie: float) -> float:
        cel = stopnie % 360
        return float(min(range(360), key=lambda s: (_odleglosc(self.na_diode_stopnie(s), cel, 360), s)))

    def do_wysylki(self, pixels: Mapping[int, int], raw: bool = False) -> dict[int, int]:
        if raw or self.neutralna:
            return dict(pixels)
        return {i: self.na_diode(b) for i, b in pixels.items()}


AKTYWNA = Kalibracja()


def na_diode(bajt: int) -> int:
    return AKTYWNA.na_diode(bajt)


def z_diody(bajt: int) -> int:
    return AKTYWNA.z_diody(bajt)


def na_diode_stopnie(stopnie: float) -> float:
    return AKTYWNA.na_diode_stopnie(stopnie)


def z_diody_stopnie(stopnie: float) -> float:
    return AKTYWNA.z_diody_stopnie(stopnie)


def do_wysylki(pixels: Mapping[int, int], raw: bool = False, kal: Kalibracja | None = None) -> dict[int, int]:
    """Pixels {position: intended byte} -> LED bytes (raw=True: unchanged, e.g. the calibration ladder)."""
    return (kal or AKTYWNA).do_wysylki(pixels, raw)
