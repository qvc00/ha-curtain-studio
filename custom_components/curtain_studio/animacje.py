"""Własne animacje (qvc00 fork, 2.3.0+dk.2): Labirynt, Strzelec, Ptak – rysowane z liter, odtwarzane jako efekty.

Klatki w odcieniach zamierzonych (kalibrację W dokłada `transport.py` przy wysyłce). Pod Bluetooth: między kolejnymi
klatkami (i z ostatniej do pierwszej) zmienia się najwyżej 79 pikseli; domyślnie bez pauzy (0 ms = tak szybko, jak kurtyna przyjmie). Czysty moduł (bez
Home Assistanta): używa go `effects.py` i narzędzie podglądu/biblioteki w repo właściciela.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Callable

from .color import NAMED

W = H = 20
OFF, WHITE = 254, 255
LIMIT_ZMIAN = 79
MS = 0

Klatka = list[int]
KOLIZJE: dict[str, list[int]] = {}  # nazwa → numery klatek z kolizją (sprawdza test)


def barwa(nazwa: str) -> int:
    return NAMED[nazwa]


class Plotno:
    """Jedna klatka 20×20; rysowanie z przycinaniem do kadru."""

    def __init__(self, tlo: int = OFF) -> None:
        self.p = [tlo] * (W * H)

    def punkt(self, x: int, y: int, wartosc: int) -> None:
        if 0 <= x < W and 0 <= y < H:
            self.p[y * W + x] = wartosc

    def prostokat(self, x: int, y: int, szer: int, wys: int, wartosc: int) -> None:
        for j in range(wys):
            for i in range(szer):
                self.punkt(x + i, y + j, wartosc)

    def rysunek(self, wiersze: list[str], x: int, y: int, kolory: dict[str, str]) -> int:
        """Wiersze liter od góry; '.' = przezroczysty (zostaje to, co pod spodem).

        Zwraca liczbę pikseli rysunku, które przykryły coś zapalonego (kolizje: ludzik w płotku, ptak w lodzie)."""
        kolizje = 0
        for j, wiersz in enumerate(wiersze):
            for i, znak in enumerate(wiersz):
                if znak != ".":
                    if 0 <= x + i < W and 0 <= y + j < H and self.p[(y + j) * W + x + i] != OFF:
                        kolizje += 1
                    self.punkt(x + i, y + j, barwa(kolory[znak]))
        return kolizje


# ----------------------------------------------------------------- Labirynt
# Zielony glut z okiem zjada białe kropki w niebieskim labiryncie; goni go fioletoworóżowy kleks. Korytarze 2 px, ściany 1–2 px.
KAFLE = [1, 4, 7, 11, 14, 17]  # początek korytarza w kolumnie / wierszu
SCIANA = "blue"


def _trasa_kafli() -> list[tuple[int, int]]:
    """Cykl przez wszystkie 36 kafli (wąż), który wyznacza też ściany labiryntu."""
    t = [(i, 0) for i in range(6)]
    for j in range(1, 6):
        rzad = range(5, 0, -1) if j % 2 else range(1, 6)
        t += [(i, j) for i in rzad]
    t += [(0, j) for j in range(5, 0, -1)]
    return t


def _trasa_pikseli(kafle: list[tuple[int, int]]) -> list[tuple[int, int, str]]:
    """Kolejne pozycje (lewy górny róg 2×2) co 1 px po cyklu i kierunek ruchu."""
    droga = []
    for n, (i, j) in enumerate(kafle):
        x0, y0 = KAFLE[i], KAFLE[j]
        i2, j2 = kafle[(n + 1) % len(kafle)]
        x1, y1 = KAFLE[i2], KAFLE[j2]
        dx, dy = (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0)
        kier = {(1, 0): "p", (-1, 0): "l", (0, 1): "d", (0, -1): "g"}[(dx, dy)]
        for k in range(abs(x1 - x0) + abs(y1 - y0)):
            droga.append((x0 + dx * k, y0 + dy * k, kier))
    return droga


def _postac(c: Plotno, x: int, y: int, kier: str, cialo: str) -> bool:
    """Postać 2×2 z okiem z przodu; True, gdy wjechała w ścianę."""
    w_scianie = any(c.p[(y + j) * W + x + i] == barwa(SCIANA) for i in (0, 1) for j in (0, 1))
    c.prostokat(x, y, 2, 2, barwa(cialo))
    oko = {"p": (1, 0), "l": (0, 0), "g": (1, 0), "d": (1, 1)}[kier]
    c.punkt(x + oko[0], y + oko[1], WHITE)
    return w_scianie


def labirynt(opoznienie: int = 9) -> list[Klatka]:
    kafle = _trasa_kafli()
    droga = _trasa_pikseli(kafle)
    polaczone = {frozenset((kafle[n], kafle[(n + 1) % len(kafle)])) for n in range(len(kafle))}
    sciany = Plotno(barwa(SCIANA))
    for i in range(6):
        for j in range(6):
            sciany.prostokat(KAFLE[i], KAFLE[j], 2, 2, OFF)
            if i < 5 and frozenset(((i, j), (i + 1, j))) in polaczone:
                sciany.prostokat(KAFLE[i] + 2, KAFLE[j], KAFLE[i + 1] - KAFLE[i] - 2, 2, OFF)
            if j < 5 and frozenset(((i, j), (i, j + 1))) in polaczone:
                sciany.prostokat(KAFLE[i], KAFLE[j] + 2, 2, KAFLE[j + 1] - KAFLE[j] - 2, OFF)
    kropki = {(KAFLE[i], KAFLE[j]): n for n, (i, j) in enumerate(kafle)}  # kropka w lewym górnym rogu kafla
    poczatek_kafla = {}
    k = 0
    for n, (i, j) in enumerate(kafle):
        poczatek_kafla[n] = k
        a, b = kafle[(n + 1) % len(kafle)]
        k += abs(KAFLE[a] - KAFLE[i]) + abs(KAFLE[b] - KAFLE[j])
    KOLIZJE["Labirynt"] = []
    klatki = []
    for t in range(len(droga)):
        c = Plotno()
        c.p = list(sciany.p)
        for (x, y), n in kropki.items():
            if poczatek_kafla[n] > t:  # jeszcze nie zjedzona (kafel 0 glut zjada w klatce 0)
                c.punkt(x + 1, y + 1, WHITE)
        gx, gy, gk = droga[(t - opoznienie) % len(droga)]
        x, y, kier = droga[t]
        if _postac(c, gx, gy, gk, "magenta") | _postac(c, x, y, kier, "green"):
            KOLIZJE["Labirynt"].append(t)
        klatki.append(c.p)
    return klatki


# ----------------------------------------------------------------- Strzelec
# Statek na dole jedzie pod spadający kamień i strzela; trafiony kamień wybucha (2 małe klatki).
STATEK = (["..C..", ".CCC.", "CC.CC"], {"C": "cyan"})
KAMIENIE = [3, 14, 8, 16, 5, 11, 1, 9]  # kolumna (lewa) każdego kamienia 2×2
CO_ILE = 9  # nowy kamień co 9 klatek → okres 72 klatki (50 s)
WYBUCH = [
    ([".Y.", "YWY", ".Y."], {"Y": "orange", "W": "yellow"}),
    (["R.R", "...", "R.R"], {"R": "red"}),
]


def _symulacja_strzelca(okresy: int) -> tuple[list[Klatka], list[str]]:
    okres = CO_ILE * len(KAMIENIE)
    statek_x = 8  # lewa kolumna statku (szer. 5, działo na +2)
    kamienie: list[list[int]] = []  # [x, y, numer]
    pocisk: list[int] | None = None
    wybuchy: list[list[int]] = []  # [x, y, faza]
    klatki, zdarzenia = [], []
    for t in range(okres * okresy):
        if t % CO_ILE == 0:
            kamienie.append([KAMIENIE[(t // CO_ILE) % len(KAMIENIE)], -1, t // CO_ILE])
        if t % 2 == 0:
            for k in kamienie:
                k[1] += 1  # kamień spada 1 px co 2 klatki
        cel = min(kamienie, key=lambda k: k[2]) if kamienie else None
        if cel:
            docel = max(0, min(W - 5, cel[0] - 1))  # działo (x+2) pod lewą lub prawą kolumną kamienia
            statek_x += max(-2, min(2, docel - statek_x))
        if pocisk:
            pocisk[1] -= 2
        if pocisk is None and cel and statek_x + 2 in (cel[0], cel[0] + 1) and cel[1] >= 1:
            pocisk = [statek_x + 2, 15]
        if pocisk:
            for k in kamienie:
                if pocisk[0] in (k[0], k[0] + 1) and pocisk[1] <= k[1] + 1:
                    kamienie.remove(k)
                    wybuchy.append([k[0] - 1 + (pocisk[0] - k[0]), k[1], 0])
                    zdarzenia.append(f"t{t}: trafiony kamień {k[2]} w wierszu {k[1]}")
                    pocisk = None
                    break
            if pocisk and pocisk[1] < 0:
                pocisk = None
        for k in kamienie:
            if k[1] >= 15:
                zdarzenia.append(f"t{t}: KAMIEŃ {k[2]} DOLECIAŁ")
        c = Plotno()
        for x, y in ((2, 3), (17, 6), (10, 9), (5, 12), (15, 1)):
            c.punkt(x, (y + t // 4) % 18, barwa("indigo"))  # gwiazdy płyną w dół co 4 klatki (18 × 4 = okres)
        for k in kamienie:
            c.prostokat(k[0], k[1], 2, 2, barwa("amber"))
        if pocisk:
            c.prostokat(pocisk[0], pocisk[1], 1, 2, barwa("yellow"))
        for w in list(wybuchy):
            rys, kolory = WYBUCH[w[2]]
            c.rysunek(rys, w[0], w[1], kolory)
            w[2] += 1
            if w[2] >= len(WYBUCH):
                wybuchy.remove(w)
        c.rysunek(STATEK[0], statek_x, 17, STATEK[1])
        klatki.append(c.p)
    return klatki, zdarzenia


def strzelec() -> list[Klatka]:
    """Stan ustalony: ostatni okres z kilku (pierwszy zaczyna się od pustego nieba)."""
    okres = CO_ILE * len(KAMIENIE)
    klatki, _ = _symulacja_strzelca(4)
    return klatki[-okres:]


# ----------------------------------------------------------------- Ptak
# Czerwony ptaszek macha skrzydłem i lawiruje w górę i w dół między kolumnami lodu, które jadą w lewo.
PTAK = {
    "g": ["PP..", "RRWY", "...."],
    "d": ["....", "RRWY", "PP.."],
}
PTAK_KOLORY = {"P": "rose", "R": "red", "W": "white", "Y": "orange"}
LUKI = [7, 12, 5, 10, 14, 8]  # wiersz górnej krawędzi luki (luka 7 px)
LUKA = 7
ODSTEP_LODU = 12  # okres = 6 × 12 = 72 klatki
PTAK_X = 4


def _lod_w_kolumnie(t: int) -> list[tuple[int, int]]:
    """(x, góra luki) kolumn lodu widocznych w klatce t; kolumna 2 px, wjeżdża z prawej."""
    okres = ODSTEP_LODU * len(LUKI)
    wynik = []
    for n, luka in enumerate(LUKI):
        x = (W + n * ODSTEP_LODU - t) % okres - 2  # od 19 w lewo do -2, potem czeka na kolejkę
        if -2 < x < W:
            wynik.append((x, luka))
    return wynik


def _symulacja_ptaka(okresy: int) -> list[Klatka]:
    okres = ODSTEP_LODU * len(LUKI)
    KOLIZJE["Ptak"] = []
    klatki = []
    y = LUKI[0] + 2
    for t in range(okres * okresy):
        lod = _lod_w_kolumnie(t)
        przed = [(x, luka) for x, luka in lod if x + 1 >= PTAK_X]
        if przed:
            cel = min(przed)[1] + 2  # środek ptaka w połowie luki
            y += max(-1, min(1, cel - y))
        c = Plotno()
        for x, luka in lod:
            for wiersz in range(H):
                if not luka <= wiersz < luka + LUKA:
                    kolor = barwa("white") if wiersz in (luka - 1, luka + LUKA) else barwa("sky")
                    c.prostokat(x, wiersz, 2, 1, kolor)
        if c.rysunek(PTAK["g" if t % 2 == 0 else "d"], PTAK_X, y - 1, PTAK_KOLORY) and t >= okres * (okresy - 1):
            KOLIZJE["Ptak"].append(t - okres * (okresy - 1))
        klatki.append(c.p)
    return klatki


def ptak() -> list[Klatka]:
    """Stan ustalony: ostatni okres z trzech."""
    return _symulacja_ptaka(3)[-ODSTEP_LODU * len(LUKI):]


ANIMACJE: dict[str, Callable[[], list[Klatka]]] = {
    "Labirynt": labirynt,
    "Strzelec": strzelec,
    "Ptak": ptak,
}


def zmiany(a: Klatka, b: Klatka) -> int:
    return sum(1 for x, y in zip(a, b) if x != y)


@lru_cache(maxsize=None)
def _klatki(nazwa: str) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple(k) for k in ANIMACJE[nazwa]())


def klatki(nazwa: str) -> list[Klatka]:
    """Klatki animacji (liczone raz, potem z pamięci)."""
    return [list(k) for k in _klatki(nazwa)]
