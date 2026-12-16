"""Gry na kurtynie (qvc00 fork, 2.3.0+dk.10): grywalne gry 20×20 sterowane padem, panelem „Gry” albo klawiaturą.

Gra to efekt z wejściem od gracza: silnik (`player.py`) odpytuje ją co tick (`next()`), a naciśnięcia przekazuje
przez `wcisnij()`. Gry mają osobny rejestr `GRY` (nie `EFFECTS`), więc nie trafiają na listę efektów światła, do
harmonogramu ani do playlist – bez gracza nie mają sensu.

Zasady wspólne:
- tick = `interval` (100 albo 150 ms, nigdy mniej niż 0,1 s: klatka bez zmian przy 0 s to pętla bez `await`);
- w fazie „gra” zmienia się najwyżej LIMIT_ZMIAN pikseli na tick (jedna wiadomość Bluetooth), poza tickami
  oznaczonymi `przejscie` (nowy etap, nowa fala, miganie przy śmierci);
- mechanika gatunku jest wolna, ale kształty, plansze, fale i nazwy są własne (żadnej kopii konkretnej gry);
- naciśnięcie ma stronę (1 albo 2): strona 2 liczy się osobno tylko w grze dwustronnej (`strony = 2`, np. Paletki
  we dwoje – każdy gra ze swojego telefonu albo pada; dwa pady na jednym urządzeniu: pierwszy = lewa); gra
  jednostronna każde naciśnięcie liczy jako stronę 1;
- gra `ukryta` (dk.10: `Menu`) nie ma kafla w panelu ani na liście usługi play_game, a menu jej nie pokazuje.

Czysty moduł (bez Home Assistanta): ładują go testy i narzędzie podglądu GIF.
"""

from __future__ import annotations

import logging
import math
from collections import deque
from collections.abc import Callable
from typing import Any

from .animacje import LIMIT_ZMIAN  # ta sama reguła co własne animacje: ≤ 79 zmian = jedna wiadomość Bluetooth
from .const import HEIGHT, WHITE, WIDTH
from .effects import Effect, Frame, Param, blank, put
from .font import FONTS, text_mask

_LOGGER = logging.getLogger(__name__)

__all__ = ["GRY", "LIMIT_ZMIAN", "PRZYCISKI", "Gra", "Menu", "kafle_menu", "lista_gier", "utworz_gre", "zarejestruj",
           "zmiany"]

PRZYCISKI = ("gora", "dol", "lewo", "prawo", "a", "b", "start")
KIERUNKI: dict[str, tuple[int, int]] = {"gora": (0, -1), "dol": (0, 1), "lewo": (-1, 0), "prawo": (1, 0)}
KONIEC_S = 10.0  # tyle trwa ekran z wynikiem
KONIEC_START_S = 1.0  # Start na ekranie wyniku działa dopiero po tylu sekundach (żeby nie przeskoczyć wyniku)
MIGANIE = 5  # znak „gotowe” i gwiazdka rekordu zmieniają się co tyle ticków
CZERWONY, ZOLTY, ZIELONY = 0, 30, 60

ZNAK_START = ["#..", "##.", "###", "##.", "#.."]  # trójkąt „graj” na środku ekranu startowego
GWIAZDKA = ["..#..", ".###.", "#####", ".###.", ".#.#."]


def zmiany(a: Frame, b: Frame) -> int:
    """Liczba pikseli, którymi różnią się dwie klatki."""
    return sum(1 for x, y in zip(a, b) if x != y)


def rysunek(frame: Frame, wiersze: list[str], x0: int, y0: int, kolor: int) -> None:
    """Mały obrazek z wierszy: '#' = piksel w kolorze, '.' = przezroczysty."""
    for dy, wiersz in enumerate(wiersze):
        for dx, znak in enumerate(wiersz):
            if znak == "#":
                put(frame, x0 + dx, y0 + dy, kolor)


def liczba(frame: Frame, wartosc: int, y0: int, kolor: int = WHITE, x0: int | None = None) -> None:
    """Liczba małą czcionką (5 wierszy): `x0=None` = wyśrodkowana w poziomie, inaczej od kolumny `x0`."""
    maska = text_mask(str(wartosc), FONTS["small"])
    szer = len(maska[0]) if maska else 0
    if x0 is None:
        x0 = (WIDTH - szer) // 2
    for dy, wiersz in enumerate(maska):
        for dx, jest in enumerate(wiersz):
            if jest:
                put(frame, x0 + dx, y0 + dy, kolor)


class Gra(Effect):
    """Baza gry: fazy czeka → gra ⇄ pauza → koniec → czeka, wejście, wspólne ekrany i rekord.

    Podklasy dają `nowa_gra()` (plansza od nowa, życia), `krok(zbocza)` (logika jednego ticku w fazie „gra”,
    korzysta też z `self.trzymane`) i `rysuj(frame)` (plansza). `render()` jest wspólny – podklasy go nie
    nadpisują. Koniec partii: `self.przegrana()`.

    `krok(zbocza)` i `self.trzymane` to strona 1. Gra dwustronna ustawia `self.strony = 2` w `setup()` przed
    `super().setup()` i czyta stronę 2 z `self.zbocza_strony[2]` i `self.trzymane_strony[2]`.
    """

    przyciski: tuple[str, ...] = ()
    strony: int = 1  # 2 = gra dwustronna (każda strona z innego urządzenia)
    ukryta: bool = False  # True = nie gra z listy (menu): bez kafla w panelu i w menu
    params = [
        Param("poziom", "Poziom", "choice", "normalny", options=["latwy", "normalny"]),
        Param("tempo", "Tempo (ms)", "choice", "100", options=["100", "150"]),
    ]

    def setup(self) -> None:
        # Nigdy poniżej 0,1 s: ekran pauzy to klatka bez zmian, a ta przy 0 s nie oddaje pętli zdarzeń HA.
        self.interval = max(0.1, int(self.p["tempo"]) / 1000)
        self.latwy = self.p["poziom"] == "latwy"
        self.trzymane_strony: dict[int, set[str]] = {1: set(), 2: set()}
        self.trzymane: set[str] = self.trzymane_strony[1]  # ten sam obiekt: strona 1
        self._zbocza: deque[tuple[int, str]] = deque(maxlen=16)  # pary (strona, przycisk)
        self.zbocza_strony: dict[int, list[str]] = {1: [], 2: []}  # zbocza bieżącego ticku po stronach
        self.etap_startowy = 1  # tylko testy i podgląd GIF: partia zaczyna od tego etapu (fali)
        # Ustawia silnik: woła raz na koniec partii z wynikiem, zwraca True przy nowym rekordzie.
        self.przy_koncu: Callable[[int], bool] | None = None
        self.zakonczona = False  # ustawia silnik: gra kończy się w następnym ticku
        self.przejscie = False
        self.faza = "czeka"
        self._tick_fazy = 0
        self._nowa()

    # ----------------------------------------------------------------- wejście
    def wcisnij(self, przycisk: str, wcisniety: bool, strona: int = 1) -> None:
        """Naciśnięcie (zbocze w kolejce + trzymany) albo puszczenie. Nieznany przycisk – nic; strona spoza
        `1..strony` = strona 1 (gra jednostronna: każde urządzenie steruje tym samym)."""
        if przycisk not in PRZYCISKI:
            return
        if strona not in range(1, self.strony + 1):
            strona = 1
        trzymane = self.trzymane_strony[strona]
        if wcisniety:
            if przycisk not in trzymane:
                # Zbocze zostaje do następnego ticku także wtedy, gdy przycisk puszczono przed nim (krótkie stuknięcie).
                self._zbocza.append((strona, przycisk))
                trzymane.add(przycisk)
        else:
            trzymane.discard(przycisk)

    # -------------------------------------------------------------------- fazy
    def _ticki(self, sekundy: float) -> int:
        return max(1, round(sekundy / self.interval))

    def _zmien_faze(self, faza: str) -> None:
        self.faza = faza
        self._tick_fazy = 0

    def _nowa(self) -> None:
        self.wynik = 0
        self.zycia = 0
        self.etap = self.etap_startowy
        self.nowy_rekord = False
        self.nowa_gra()

    @property
    def liczy_rekord(self) -> bool:
        """False = koniec partii nie zgłasza wyniku (np. Paletki we dwoje)."""
        return True

    def przegrana(self) -> None:
        """Koniec partii (śmierć, wygrana, koniec żyć): zgłoszenie wyniku raz, potem ekran wyniku."""
        if self.faza != "gra":
            return
        self.nowy_rekord = False
        if self.przy_koncu is not None and self.liczy_rekord:
            try:
                self.nowy_rekord = bool(self.przy_koncu(self.wynik))
            except Exception:  # noqa: BLE001 - błąd zapisu rekordu nie może zatrzymać gry
                _LOGGER.exception("Game %s: could not report the score", self.id)
        self._zmien_faze("koniec")

    def render(self) -> Frame:
        self.przejscie = False
        pary = list(self._zbocza)
        self._zbocza.clear()
        zbocza = [p for _, p in pary]  # wszystkie strony: start, pauza, koniec reagują na każde urządzenie
        self.zbocza_strony = {s: [p for st, p in pary if st == s] for s in (1, 2)}
        faza = self.faza
        self._tick_fazy += 1
        self.obsluz_fazy(zbocza)
        if self.faza != faza:
            self.przejscie = True  # zmiana ekranu (start, pauza, wynik) może zmienić dużo pikseli
        frame = blank()
        if self.faza == "koniec":
            self.rysuj_koniec(frame)
        else:
            self.rysuj(frame)
            if self.faza == "czeka":
                self.rysuj_start(frame)
            elif self.faza == "pauza":
                self.rysuj_pauze(frame)
        return frame

    def obsluz_fazy(self, zbocza: list[str]) -> None:
        """Fazy czeka → gra ⇄ pauza → koniec → czeka i krok gry; `zbocza` = wszystkie strony tego ticku. Menu
        (dk.10) ma własne – bez ekranu startowego, pauzy i wyniku."""
        faza = self.faza
        if faza == "czeka":
            if "start" in zbocza or "a" in zbocza:
                self._nowa()
                self._zmien_faze("gra")
        elif faza == "gra":
            if "start" in zbocza:
                self._zmien_faze("pauza")
            else:
                self.krok(self.zbocza_strony[1])
        elif faza == "pauza":
            if "start" in zbocza:
                self._zmien_faze("gra")
        elif faza == "koniec":
            if self._tick_fazy >= self._ticki(KONIEC_S) or (
                "start" in zbocza and self._tick_fazy >= self._ticki(KONIEC_START_S)
            ):
                self._nowa()
                self._zmien_faze("czeka")

    # ------------------------------------------------------- metody podklas
    def nowa_gra(self) -> None:
        """Plansza od nowa; `wynik`, `etap` i `nowy_rekord` zeruje baza, życia ustawia podklasa."""

    def krok(self, zbocza: list[str]) -> None:
        """Logika jednego ticku w fazie „gra” (zbocza = przyciski wciśnięte od poprzedniego ticku)."""

    def rysuj(self, frame: Frame) -> None:
        """Plansza gry."""

    # -------------------------------------------------------- wspólne ekrany
    def _miga(self) -> bool:
        return (self._tick_fazy // MIGANIE) % 2 == 0

    def rysuj_start(self, frame: Frame) -> None:
        """Ekran startowy: plansza + migający trójkąt „graj” na środku."""
        if self._miga():
            rysunek(frame, ZNAK_START, 9, 8, WHITE)

    def rysuj_pauze(self, frame: Frame) -> None:
        """Pauza: plansza + dwa pionowe paski bieli."""
        for y in range(7, 13):
            for x in (7, 8, 11, 12):
                put(frame, x, y, WHITE)

    def rysuj_koniec(self, frame: Frame) -> None:
        """Wynik cyframi na środku; przy nowym rekordzie nad nim migająca gwiazdka."""
        if self.nowy_rekord:
            if self._miga():
                rysunek(frame, GWIAZDKA, 8, 3, ZOLTY)
            liczba(frame, self.wynik, 11)
        else:
            liczba(frame, self.wynik, 8)

    # ------------------------------------------------------------------ stan
    def dodatki(self) -> dict[str, Any]:
        """Własne liczby gry do stanu (panel). Nie mogą zmieniać się co tick – każda zmiana to paczka do panelu."""
        return {}

    def stan(self) -> dict[str, Any]:
        return {
            "gra": self.id,
            "nazwa": self.name,
            "poziom": self.p["poziom"],
            "tempo": int(self.p["tempo"]),
            "faza": self.faza,
            "wynik": self.wynik,
            "zycia": self.zycia,
            "etap": self.etap,
            "nowy_rekord": self.nowy_rekord,
            "tryb": self.p.get("tryb"),
            "strony": self.strony,
            "rekordy": self.liczy_rekord,
            **self.dodatki(),
        }


GRY: dict[str, type[Gra]] = {}


def zarejestruj(cls: type[Gra]) -> type[Gra]:
    GRY[cls.id] = cls
    return cls


def utworz_gre(gra_id: str, params: dict[str, Any] | None = None, seed: int | None = None) -> Gra:
    try:
        cls = GRY[gra_id]
    except KeyError as err:
        raise ValueError(f"unknown game {gra_id!r}; use one of {', '.join(GRY)}") from err
    return cls(seed=seed, **(params or {}))


def _tryby(cls: type[Gra]) -> list[str]:
    """Opcje parametru `tryb` gry (pusta lista, gdy gra go nie ma)."""
    for p in cls.params:
        if p.key == "tryb":
            return list(p.options or [])
    return []


def lista_gier() -> list[dict[str, Any]]:
    return [
        {**cls.describe(), "przyciski": list(cls.przyciski), "tryby": _tryby(cls), "ukryta": cls.ukryta}
        for cls in GRY.values()
    ]


# =================================================================== Wąż
Pole = tuple[int, int]
PRZECIWNY = {"gora": "dol", "dol": "gora", "lewo": "prawo", "prawo": "lewo"}


@zarejestruj
class Waz(Gra):
    """Wąż je jabłka i rośnie. Normalny: ściana zabija, krok co 3 ticki (od długości 10 co 2). Łatwy: przejście na
    drugą stronę, krok co 4 ticki. Skręt robi krok od razu, w najbliższym ticku (nie czeka 0,3–0,4 s na krok
    węża – właściciel 15.12: „opóźnienie mogłoby być mniejsze”), potem rytm liczy się od nowa. Skręty z kolejki
    (do 2, każdy w swoim ticku), zawrót o 180° odrzucony."""

    id = "waz"
    name = "Wąż"
    icon = "mdi:snake"
    description = "Wąż zjada jabłka i rośnie. Kierunki skręcają; ogon (i ściana na normalnym) kończy grę."
    przyciski = ("gora", "dol", "lewo", "prawo", "start")
    GLOWA, CIALO, JABLKO = WHITE, ZIELONY, CZERWONY

    def nowa_gra(self) -> None:
        cy = HEIGHT // 2
        self.body: list[Pole] = [(10, cy), (9, cy), (8, cy)]
        self.kierunek = "prawo"
        self._skrety: deque[str] = deque()
        self._licznik = 0
        self._smierc = 0
        self.zycia = 0
        self._jablko()

    def _jablko(self) -> None:
        zajete = set(self.body)
        wolne = [(x, y) for y in range(HEIGHT) for x in range(WIDTH) if (x, y) not in zajete]
        self.apple: Pole | None = self.rng.choice(wolne) if wolne else None

    def okres(self) -> int:
        if self.latwy:
            return 4
        return 2 if len(self.body) >= 10 else 3

    def krok(self, zbocza: list[str]) -> None:
        if self._smierc:
            # Miganie węża (cały wąż zmienia kolor) – tick przejścia; po 4 klatkach ekran wyniku.
            self._smierc += 1
            self.przejscie = True
            if self._smierc > 4:
                self.przegrana()
            return
        for z in zbocza:
            if z not in KIERUNKI or len(self._skrety) >= 2:
                continue
            ostatni = self._skrety[-1] if self._skrety else self.kierunek
            if z != ostatni and z != PRZECIWNY[ostatni]:  # zawrót i ten sam kierunek nic nie dają
                self._skrety.append(z)
        self._licznik += 1
        if self._licznik < self.okres() and not self._skrety:
            return
        self._licznik = 0
        if self._skrety:
            self.kierunek = self._skrety.popleft()
        dx, dy = KIERUNKI[self.kierunek]
        x, y = self.body[0][0] + dx, self.body[0][1] + dy
        if self.latwy:
            x, y = x % WIDTH, y % HEIGHT
        elif not (0 <= x < WIDTH and 0 <= y < HEIGHT):
            self._zgin()
            return
        je = (x, y) == self.apple
        if (x, y) in (self.body if je else self.body[:-1]):  # ogon ucieka z pola, chyba że wąż rośnie
            self._zgin()
            return
        self.body.insert(0, (x, y))
        if je:
            self.wynik += 1
            self._jablko()
            if self.apple is None:  # wąż na całej planszy = wygrana
                self.przegrana()
        else:
            self.body.pop()

    def _zgin(self) -> None:
        self._smierc = 1
        self.przejscie = True

    def rysuj(self, frame: Frame) -> None:
        if self.apple is not None:
            put(frame, *self.apple, self.JABLKO)
        for i, (x, y) in enumerate(self.body):
            if self._smierc:
                kolor = CZERWONY if self._smierc % 2 else WHITE
            else:
                kolor = self.GLOWA if i == 0 else self.CIALO
            put(frame, x, y, kolor)



# =================================================================== Cegły
# Własne układy etapów: jeden znak = jedna cegła 2×1 px, 10 cegieł w wierszu, wiersze 2–6 kurtyny.
UKLADY_CEGIEL = (
    ("##########", "##########", "##########", "##########", "##########"),  # pełne rzędy
    ("....##....", "..######..", "##########", "..######..", "....##...."),  # romb
    ("####..####", "####..####", "####..####", "####..####", "####..####"),  # dwa bloki z przerwą
)
KOLORY_CEGIEL = (150, 0, 15, 30, 45)  # na wiersz: magenta, czerwony, pomarańczowy, żółty, limonka


@zarejestruj
class Cegly(Gra):
    """Paletka, piłka i cegły. A wypuszcza piłkę z paletki; trafienie w lewą połowę paletki odbija w lewo, w prawą –
    w prawo. Trzy własne układy cegieł, potem od nowa; od 3. etapu piłka szybsza."""

    id = "cegly"
    name = "Cegły"
    icon = "mdi:wall"
    description = "Odbijaj piłkę paletką i rozbijaj cegły. A wypuszcza piłkę, kierunki przesuwają paletkę."
    przyciski = ("lewo", "prawo", "a", "start")
    PALETKA, PILKA, ZYCIE, ETAP = 90, WHITE, CZERWONY, 100

    def nowa_gra(self) -> None:
        self.dl = 6 if self.latwy else 4
        self.px = (WIDTH - self.dl) // 2
        self.zycia = 5 if self.latwy else 3
        self._uklad()

    def _uklad(self) -> None:
        wzor = UKLADY_CEGIEL[(self.etap - 1) % len(UKLADY_CEGIEL)]
        self.cegly: set[Pole] = {(k, w) for w, wiersz in enumerate(wzor) for k, z in enumerate(wiersz) if z == "#"}
        self._na_paletke()

    def _na_paletke(self) -> None:
        self.na_paletce = True
        self.dx, self.dy = 1, -1
        self._licznik = 0
        self.bx, self.by = self.px + (self.dl - 1) // 2, HEIGHT - 2

    def okres(self) -> int:
        szybko = self.etap >= 3
        if self.latwy:
            return 2 if szybko else 3
        return 1 if szybko else 2

    @staticmethod
    def cegla(x: int, y: int) -> Pole | None:
        """Cegła pod pikselem (x, y) albo None."""
        if 2 <= y <= 6 and 0 <= x < WIDTH:
            return (x // 2, y - 2)
        return None

    def krok(self, zbocza: list[str]) -> None:
        ruch = 0
        if "lewo" in zbocza or "lewo" in self.trzymane:
            ruch -= 1
        if "prawo" in zbocza or "prawo" in self.trzymane:
            ruch += 1
        self.px = max(0, min(WIDTH - self.dl, self.px + ruch))
        if self.na_paletce:
            self.bx = self.px + (self.dl - 1) // 2
            if "a" in zbocza:
                self.na_paletce = False
                self.dx, self.dy = self.rng.choice((-1, 1)), -1
            return
        self._licznik += 1
        if self._licznik < self.okres():
            return
        self._licznik = 0
        self._ruch_pilki()

    def _ruch_pilki(self) -> None:
        # Najwyżej jedno odbicie i ruch w jednym kroku; drugie odbicie z rzędu = piłka stoi ten krok.
        for _ in range(2):
            nx, ny = self.bx + self.dx, self.by + self.dy
            if not 0 <= nx < WIDTH:
                self.dx = -self.dx
                nx = self.bx + self.dx
            if ny < 1:  # wiersz 0 to licznik żyć i etapów
                self.dy = 1
                ny = self.by + 1
            dol = HEIGHT - 1
            if ny == dol and self.dy > 0:
                trafiona = nx if self.px <= nx < self.px + self.dl else self.bx
                if self.px <= trafiona < self.px + self.dl:
                    self.dx = -1 if trafiona < self.px + self.dl / 2 else 1
                    self.dy = -1
                    continue
            if ny > dol:
                self._strata()
                return
            c = self.cegla(nx, ny)
            if c in self.cegly:
                self.cegly.discard(c)
                self.wynik += self.etap
                self.dy = -self.dy
                if not self.cegly:
                    self.etap += 1
                    self.przejscie = True  # nowy układ cegieł: do 100 zmian naraz
                    self._uklad()
                    return
                continue
            self.bx, self.by = nx, ny
            return

    def _strata(self) -> None:
        self.zycia -= 1
        if self.zycia <= 0:
            self.przegrana()
        else:
            self._na_paletke()

    def rysuj(self, frame: Frame) -> None:
        for i in range(self.zycia):
            put(frame, i * 2, 0, self.ZYCIE)
        for i in range(min(self.etap, 5)):
            put(frame, WIDTH - 1 - i * 2, 0, self.ETAP)
        for k, w in self.cegly:
            put(frame, 2 * k, 2 + w, KOLORY_CEGIEL[w])
            put(frame, 2 * k + 1, 2 + w, KOLORY_CEGIEL[w])
        for x in range(self.px, self.px + self.dl):
            put(frame, x, HEIGHT - 1, self.PALETKA)
        put(frame, self.bx, self.by, self.PILKA)


# =================================================================== Kosmiczne strzelanie (id obrona)
# Własne kształty kosmitów (3×2, bez animacji „nóżek”), rodzaj na rząd formacji, i własne kolory.
KSZTALTY_KOSMITOW = (("###", "#.#"), (".#.", "###"), ("#.#", ".#."))
KOLORY_KOSMITOW = (165, 90, 30)  # różowy, turkusowy, żółty
# Fale: x lewego piksela kosmity w rzędzie (0–2) formacji; rzędy co 3 wiersze. Własne układy.
FALE = (
    ((0, 4, 8, 12), (0, 4, 8, 12), (0, 4, 8, 12)),  # siatka 4 × 3
    ((0, 4, 8, 12), (2, 6, 10), (4, 8)),  # klin
    ((0, 4, 10, 14), (0, 4, 10, 14), (0, 4, 10, 14)),  # dwa bloki z przerwą
)
OSLONY_X = (2, 8, 14)  # trzy płaskie osłony 4×2 w wierszach 15–16
KONIEC_KOSMITOW = 14  # kosmita formacji dotyka tego wiersza = koniec gry
# Ulepszenia broni: kolor kropli i działa, czas działania w sekundach.
ULEPSZENIA: dict[str, tuple[int, float]] = {
    "podwojny": (90, 15.0),  # turkus: dwa pociski naraz (x = cx i cx + 2)
    "szybki": (30, 15.0),  # żółty: do 3 pocisków w locie
    "laser": (150, 6.0),  # magenta: A = promień przez całą kolumnę nad działem
    "tarcza": (120, 15.0),  # niebieski: jedno trafienie działa bez utraty życia
}
BOMBY_START, BOMBY_MAX = 3, 5
# Silniejsi przeciwnicy (od fali): rząd formacji → rodzaj. Kształty i kolory własne; KSZTALTY_KOSMITOW zostaje
# dla zwykłych (trzy kształty 3×2).
RODZAJ_RZEDU = {0: ("pancerny", 3), 1: ("strzelec", 6), 2: ("nurek", 9)}  # rząd: (rodzaj, od fali)
KSZTALT_PANCERNEGO = ("###", "###")
KSZTALT_STRZELCA = (".#.", "###")
KOLORY_RODZAJU = {"pancerny": 140, "strzelec": 45, "nurek": 30}
KOLOR_PANCERNEGO_TRAFIONEGO = 165
PUNKTY_RODZAJU = {"zwykly": 1, "pancerny": 2, "strzelec": 2, "nurek": 3}  # × numer fali
KSZTALT_STATKU = ("###",)
KSZTALT_BOSSA = (".#####.", "##.#.##", "#######", "#.#.#.#")
CO_ILE_BOSS = 5  # fale 5, 10, 15… = boss zamiast formacji


def wzor_x(wzor: tuple[tuple[int, ...], ...]) -> list[tuple[int, int]]:
    """Pary (x, rząd) układu fali – szerokość formacji także w fali bossa (formacja pusta)."""
    return [(x, w) for w, xs in enumerate(wzor) for x in xs]


@zarejestruj
class Obrona(Gra):
    """Kosmiczne strzelanie (id `obrona` – pod nim są rekordy sprzed zmiany nazwy, 2.3.0+dk.8). Działo na dole,
    formacja własnych kosmitów schodzi i strzela, osłony kruszą się po pikselu. Formacja przesuwa się rząd po rzędzie
    (jeden rząd na tick), na krawędzi schodzi o wiersz i zawraca. B rzuca bombę (wybuch 3×3), ze zestrzelonego
    kosmity czasem spada migające ulepszenie, które łapie się działem.

    Od fali 3 górny rząd to pancerni (dwa trafienia), od 6 środkowy to strzelcy (szybki pocisk, gdy stoją nad działem),
    od 9 dolny to nurkowie (co kilka sekund jeden wychodzi z formacji i leci na działo). Raz na falę przelatuje
    statek bonusowy w wierszu 1, a fale 5, 10, 15… to boss z paskiem życia w wierszu 1.

    Formacja bywa pusta także w trakcie fali (fala bossa, ostatni kosmita od bomby albo lasera, ostatni kosmita
    zostaje nurkiem): ruch i strzały formacji tylko przy `self.kosmici`, a koniec fali sprawdza jedno
    `_koniec_fali()` na końcu `krok()` (formacja, nurkowie i boss – wszyscy pokonani)."""

    id = "obrona"
    name = "Kosmiczne strzelanie"
    icon = "mdi:rocket"
    description = ("Strzelaj do fal kosmitów. Kierunki przesuwają działo, A strzela, B rzuca bombę; łap migające "
                   "ulepszenia.")
    przyciski = ("lewo", "prawo", "a", "b", "start")
    DZIALO, POCISK, POCISK_KOSMITY, OSLONA, BOMBA = ZIELONY, WHITE, CZERWONY, 15, 15
    PREDKOSC_POCISKU = 2  # piksele na tick
    GORA_FORMACJI = 1  # wiersz górnego rzędu pierwszej fali (wiersz 0 = życia i bomby)
    # Ticki między krokami formacji: normalny, łatwy. Plan miał 6 i 9 przy pocisku 1 px – formacja (5 px ruchu w bok)
    # schodziła do wiersza 14 w ok. 13 s i autopilot nie zestrzeliwał fali ani razu na 20 prób (kurtyna-gry, faza 4).
    OKRES_FORMACJI = (8, 12)
    SZANSA_ULEPSZENIA = 0.10  # na zestrzelonego kosmitę, gdy żadna kropla nie spada
    LASER_TICKI = 2  # tyle świeci promień
    LASER_PRZERWA = 4  # następny promień najwcześniej po tylu tickach
    WYBUCH_TICKI = 2  # tyle świeci błysk bomby
    STATEK, BOSS, PASEK = 100, 150, CZERWONY
    PRZERWA_STRZELCA = (20, 30)  # ticki między szybkimi pociskami jednego strzelca: normalny, łatwy
    NUREK_CO_S = (6.0, 9.0)
    BOSS_ZYCIE = (20, 12)  # pierwszy boss; każdy następny +5
    BOSS_RUCH = (3, 4)  # ticki na 1 px w bok
    BOSS_SALWA = (12, 20)  # ticki między salwami

    def nowa_gra(self) -> None:
        self.zycia = 5 if self.latwy else 3
        self.cx = (WIDTH - 3) // 2
        self.bomby = BOMBY_START
        self.ulepszenie: str | None = None
        self._ulepszenie_ticki = 0
        self.kropla: tuple[int, int, str] | None = None  # (x, y, rodzaj ulepszenia); spada dalej w nowej fali
        self._kropla_licznik = 0
        self.bomba: Pole | None = None
        self._fala()

    def _fala(self) -> None:
        wzor = FALE[(self.etap - 1) % len(FALE)]
        boss = self.etap % CO_ILE_BOSS == 0
        self.kosmici: list[tuple[int, int]] = [] if boss else [(x, w) for w, xs in enumerate(wzor) for x in xs]
        # Rodzaj i pozostałe trafienia po identyfikatorze kosmity (x, rząd).
        self.rodzaj: dict[tuple[int, int], str] = {}
        for k in self.kosmici:
            r, od = RODZAJ_RZEDU[k[1]]
            self.rodzaj[k] = r if self.etap >= od else "zwykly"
        self.pancerz = {k: 2 for k, r in self.rodzaj.items() if r == "pancerny"}
        self._przerwa_strzelca = {k: 0 for k, r in self.rodzaj.items() if r == "strzelec"}
        szer = max(x for x, _ in wzor_x(wzor)) + 3
        self.fx = (WIDTH - szer) // 2
        self.fy = self.GORA_FORMACJI + min(self.etap - 1, 3)  # każda fala o wiersz niżej, najwyżej o 3
        self.rx = [0, 0, 0]
        self.ry = [0, 0, 0]
        self.kier = 1
        self._zabici = 0
        self._krok_wiersz = 3  # 3 = krok skończony, czeka na okres
        self._krok_dol = False
        self._licznik = 0
        self._strzal = 0
        self.pociski: list[Pole] = []
        self.pociski_kosmitow: list[Pole] = []
        self.oslony: set[Pole] = {(x0 + i, y) for x0 in OSLONY_X for i in range(4) for y in (15, 16)}
        # Rzeczy w locie nie przechodzą do następnej fali (nowa fala rysuje się naraz, z przejściem); kropla
        # ulepszenia spada dalej (boss zostawia ją na pewno). Bomba w locie wraca do zapasu (licznik zmniejszył
        # się przy rzucie, a wybuchu już nie będzie).
        if self.bomba is not None:
            self.bomby = min(BOMBY_MAX, self.bomby + 1)
        self.bomba = None
        self.wybuch: tuple[int, int, int] | None = None  # (x, y, ticki błysku)
        self.laser: tuple[int, int] | None = None  # (kolumna, ticki świecenia)
        self._laser_przerwa = 0
        self.szybkie_pociski: list[Pole] = []  # strzelców i bossa: 1 px na tick
        self.nurkowie: list[list[int]] = []  # [x, y] lewego górnego piksela
        self._nurek_licznik = 0
        self.statek: list[int] | None = None  # [x, kierunek]
        # Statek raz na falę (bez fali bossa), w losowym ticku 5–20 s od początku fali.
        self._statek_za: int | None = None if boss else self.rng.randint(self._ticki(5.0), self._ticki(20.0))
        self.boss_zycie: int | None = None
        if boss:
            p = 1 if self.latwy else 0
            self.boss_max = self.BOSS_ZYCIE[p] + 5 * (self.etap // CO_ILE_BOSS - 1)
            self.boss_zycie = self.boss_max
            self.boss_x = (WIDTH - 7) // 2
            self._boss_kier, self._boss_licznik, self._boss_salwa, self._boss_salwy = 1, 0, 0, 0

    # ----------------------------------------------------------- położenie
    def pozycja(self, kosmita: tuple[int, int]) -> Pole:
        x, w = kosmita
        return self.fx + self.rx[w] + x, self.fy + self.ry[w] + 3 * w

    def ksztalt(self, kosmita: tuple[int, int]) -> tuple[str, ...]:
        r = self.rodzaj.get(kosmita, "zwykly")
        if r == "pancerny":
            return KSZTALT_PANCERNEGO
        if r == "strzelec":
            return KSZTALT_STRZELCA
        return KSZTALTY_KOSMITOW[kosmita[1]]  # zwykły i nurek (jak rząd 2)

    def kolor(self, kosmita: tuple[int, int]) -> int:
        r = self.rodzaj.get(kosmita, "zwykly")
        if r == "pancerny" and self.pancerz.get(kosmita, 2) < 2:
            return KOLOR_PANCERNEGO_TRAFIONEGO
        return KOLORY_RODZAJU.get(r, KOLORY_KOSMITOW[kosmita[1]])

    @staticmethod
    def _rysunek(wiersze: tuple[str, ...], x0: int, y0: int):
        for dy, wiersz in enumerate(wiersze):
            for dx, z in enumerate(wiersz):
                if z == "#":
                    yield x0 + dx, y0 + dy

    def piksele_nurka(self, n: list[int]):
        return self._rysunek(KSZTALTY_KOSMITOW[2], n[0], n[1])

    def piksele_statku(self):
        if self.statek is None:
            return iter(())
        return self._rysunek(KSZTALT_STATKU, self.statek[0], 1)

    def piksele_bossa(self):
        if self.boss_zycie is None:
            return iter(())
        return self._rysunek(KSZTALT_BOSSA, self.boss_x, 3)

    def piksele(self, kosmita: tuple[int, int]):
        x0, y0 = self.pozycja(kosmita)
        return self._rysunek(self.ksztalt(kosmita), x0, y0)

    def kosmita_na(self, x: int, y: int) -> tuple[int, int] | None:
        for k in self.kosmici:
            if (x, y) in set(self.piksele(k)):
                return k
        return None

    def okres(self) -> int:
        baza = self.OKRES_FORMACJI[1 if self.latwy else 0] - (self.etap - 1) // len(FALE)  # co 3 fale szybciej
        rzedy = len({w for _, w in self.kosmici})
        return max(2, rzedy, baza - self._zabici // 3)

    def limit_pociskow(self) -> int:
        return {"podwojny": 2, "szybki": 3}.get(self.ulepszenie or "", 1)

    def _zostali(self) -> bool:
        """Fala trwa (ktoś jeszcze jest do zestrzelenia: formacja, nurkowie, boss)."""
        return bool(self.kosmici or self.nurkowie or self.boss_zycie is not None)

    # ------------------------------------------------------------------ tick
    def krok(self, zbocza: list[str]) -> None:
        if "lewo" in zbocza or "lewo" in self.trzymane:
            self.cx = max(0, self.cx - 1)
        if "prawo" in zbocza or "prawo" in self.trzymane:
            self.cx = min(WIDTH - 3, self.cx + 1)
        self._czas()
        if self.kosmici:
            self._ruch_formacji()
        if self.faza != "gra":
            return
        if self.boss_zycie is not None:
            self._ruch_bossa()
        self._ruch_statku()
        self._ruch_bomby()
        if "a" in zbocza:
            self._strzal_gracza()
        if "b" in zbocza and self.bomby > 0 and self.bomba is None:
            self.bomba = (self.cx + 1, HEIGHT - 2)
            self.bomby -= 1
        for _ in range(self.PREDKOSC_POCISKU):  # po pikselu, żeby pocisk nie przeskoczył kosmity ani osłony
            self._ruch_pociskow()
        self._ruch_kropli()
        self._strzaly_kosmitow()
        if self.faza == "gra":
            self._strzaly_strzelcow()
        if self.faza == "gra":
            self._ruch_nurkow()
        if self.faza == "gra":
            self._koniec_fali()

    def _koniec_fali(self) -> None:
        """Jedyne miejsce końca fali: po wszystkich trafieniach ticku (pocisk, bomba, laser, nurek za planszą,
        pokonany boss)."""
        if not self._zostali():
            self.etap += 1
            self.przejscie = True  # nowa fala rysuje się naraz
            self._fala()

    def _czas(self) -> None:
        """Odliczanie: ulepszenie, błysk lasera i bomby, przerwa lasera."""
        if self.ulepszenie is not None:
            self._ulepszenie_ticki -= 1
            if self._ulepszenie_ticki <= 0:
                self.ulepszenie = None
        if self.laser is not None:
            x, n = self.laser
            self.laser = (x, n - 1) if n > 1 else None
        if self._laser_przerwa:
            self._laser_przerwa -= 1
        if self.wybuch is not None:
            x, y, n = self.wybuch
            self.wybuch = (x, y, n - 1) if n > 1 else None
        for k, n in self._przerwa_strzelca.items():
            if n:
                self._przerwa_strzelca[k] = n - 1

    def _ruch_formacji(self) -> None:
        self._licznik += 1
        if self._krok_wiersz >= 3:
            if self._licznik < self.okres():
                return
            self._licznik = 1
            self._krok_wiersz = 0
            xs = [x for k in self.kosmici for x, _ in self.piksele(k)]
            self._krok_dol = (self.kier > 0 and max(xs) >= WIDTH - 1) or (self.kier < 0 and min(xs) <= 0)
        rzedy = sorted({w for _, w in self.kosmici}, reverse=True)  # od dołu, jeden rząd na tick
        while self._krok_wiersz < 3 and (2 - self._krok_wiersz) not in rzedy:
            self._krok_wiersz += 1
        if self._krok_wiersz >= 3:
            return
        w = 2 - self._krok_wiersz
        if self._krok_dol:
            self.ry[w] += 1
        else:
            self.rx[w] += self.kier
        self._krok_wiersz += 1
        if self._krok_wiersz >= 3:
            for r in range(3):  # puste rzędy idą z resztą (żeby kolejne fale się nie rozjechały)
                if r not in rzedy:
                    self.ry[r] += 1 if self._krok_dol else 0
                    self.rx[r] += 0 if self._krok_dol else self.kier
            if self._krok_dol:
                self.kier = -self.kier
        if any(y >= KONIEC_KOSMITOW for k in self.kosmici for _, y in self.piksele(k)):
            self.przegrana()

    # -------------------------------------------------------------- strzały
    def _strzal_gracza(self) -> None:
        if self.ulepszenie == "laser":
            if self.laser is None and not self._laser_przerwa:
                self._strzal_lasera()
            return
        if self.ulepszenie == "podwojny":
            if not self.pociski:
                self.pociski = [(self.cx, HEIGHT - 1), (self.cx + 2, HEIGHT - 1)]
        elif len(self.pociski) < self.limit_pociskow():
            self.pociski.append((self.cx + 1, HEIGHT - 1))

    def _ruch_pociskow(self) -> None:
        nowe = []
        for x, y in self.pociski:
            y -= 1
            if not self._trafia_pocisk(x, y):
                nowe.append((x, y))
        self.pociski = nowe

    def _trafia_pocisk(self, x: int, y: int) -> bool:
        """Pocisk gracza w (x, y): True = zniknął (koniec planszy, osłona, trafienie)."""
        if y < 1:
            return True
        if (x, y) in self.oslony:
            self.oslony.discard((x, y))  # osłona kruszy się od dołu
            return True
        return self._traf_w(x, y, 1)

    def _traf_w(self, x: int, y: int, sila: int) -> bool:
        """Trafienie tego, co jest w pikselu (x, y): kosmita, nurek, statek, boss. True = coś trafione."""
        k = self.kosmita_na(x, y)
        if k is not None:
            self._traf(k, sila)
            return True
        for n in self.nurkowie:
            if (x, y) in set(self.piksele_nurka(n)):
                self._zabij_nurka(n)
                return True
        if (x, y) in set(self.piksele_statku()):
            self._zestrzel_statek()
            return True
        if (x, y) in set(self.piksele_bossa()):
            self._traf_bossa(sila)
            return True
        return False

    def _traf(self, k: tuple[int, int], sila: int = 1) -> None:
        """Trafienie kosmity formacji: pancerny traci jedno trafienie, reszta ginie (bomba zabija od razu – `_zabij`)."""
        if k in self.pancerz and self.pancerz[k] > 1:
            self.pancerz[k] -= 1
            return
        self._zabij(k)

    def _zabij(self, k: tuple[int, int]) -> None:
        x0, y0 = self.pozycja(k)
        self.kosmici.remove(k)
        r = self.rodzaj.pop(k, "zwykly")
        self.pancerz.pop(k, None)
        self._przerwa_strzelca.pop(k, None)
        self._zabici += 1
        self.wynik += PUNKTY_RODZAJU[r] * self.etap
        self._kropla_z(x0 + 1, y0 + 1)

    def _zabij_nurka(self, n: list[int]) -> None:
        self.nurkowie.remove(n)
        self.wynik += PUNKTY_RODZAJU["nurek"] * self.etap
        self._kropla_z(n[0] + 1, n[1] + 1)

    def _zestrzel_statek(self) -> None:
        self.statek = None
        self.wynik += 5 * self.etap

    def _traf_bossa(self, sila: int) -> None:
        if self.boss_zycie is None:
            return
        self.boss_zycie -= sila
        if self.boss_zycie > 0:
            return
        x, y = self.boss_x + 3, 4
        self.boss_zycie = None  # następna fala w _koniec_fali()
        self.wynik += 20 * self.etap
        self.bomby = min(BOMBY_MAX, self.bomby + 1)
        self.kropla = None
        self._kropla_z(x, y, na_pewno=True)

    def _kropla_z(self, x: int, y: int, na_pewno: bool = False) -> None:
        """Czasem spada ulepszenie (najwyżej jedna kropla naraz, nie przy końcu fali)."""
        if not na_pewno and (self.kropla is not None or not self._zostali()):
            return
        if na_pewno or self.rng.random() < self.SZANSA_ULEPSZENIA:
            self.kropla = (x, y, self.rng.choice(list(ULEPSZENIA)))
            self._kropla_licznik = 0

    def _strzal_lasera(self) -> None:
        """Promień przez całą kolumnę nad działem: każdy kosmita z pikselem w kolumnie dostaje jedno trafienie."""
        x = self.cx + 1
        self.laser = (x, self.LASER_TICKI)
        self._laser_przerwa = self.LASER_PRZERWA
        for k in [k for k in self.kosmici if any(px == x for px, _ in self.piksele(k))]:
            if k in self.kosmici:
                self._traf(k)
        for n in [n for n in self.nurkowie if any(px == x for px, _ in self.piksele_nurka(n))]:
            self._zabij_nurka(n)
        if any(px == x for px, _ in self.piksele_statku()):
            self._zestrzel_statek()
        if any(px == x for px, _ in self.piksele_bossa()):
            self._traf_bossa(2)

    def _ruch_bomby(self) -> None:
        if self.bomba is None:
            return
        x, y = self.bomba
        y -= 1
        self.bomba = (x, y)
        if y <= 1 or self._bomba_trafia(x, y):
            self._wybuch(x, y)

    def _bomba_trafia(self, x: int, y: int) -> bool:
        return (self.kosmita_na(x, y) is not None or any((x, y) in set(self.piksele_nurka(n)) for n in self.nurkowie)
                or (x, y) in set(self.piksele_statku()) or (x, y) in set(self.piksele_bossa()))

    def _wybuch(self, x: int, y: int) -> None:
        """Kwadrat 3×3: giną kosmici z pikselem w środku, znikają pociski kosmitów; osłony zostają."""
        self.bomba = None
        self.wybuch = (x, y, self.WYBUCH_TICKI)
        kwadrat = {(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
        for k in [k for k in self.kosmici if kwadrat & set(self.piksele(k))]:
            if k in self.kosmici:
                self._zabij(k)  # pancerny też od razu
        for n in [n for n in self.nurkowie if kwadrat & set(self.piksele_nurka(n))]:
            self._zabij_nurka(n)
        if kwadrat & set(self.piksele_statku()):
            self._zestrzel_statek()
        if kwadrat & set(self.piksele_bossa()):
            self._traf_bossa(5)
        self.pociski_kosmitow = [p for p in self.pociski_kosmitow if p not in kwadrat]
        self.szybkie_pociski = [p for p in self.szybkie_pociski if p not in kwadrat]

    # ------------------------------------------------------------ ulepszenia
    def _ruch_kropli(self) -> None:
        if self.kropla is None:
            return
        x, y, rodzaj = self.kropla
        self._kropla_licznik += 1
        if self._kropla_licznik >= 2:  # 1 px co 2 ticki
            self._kropla_licznik = 0
            y += 1
            if y > HEIGHT - 1:
                self.kropla = None  # minięta
                return
            self.kropla = (x, y, rodzaj)
        if y == HEIGHT - 1 and self.cx <= x < self.cx + 3:
            self.kropla = None
            self.ulepszenie = rodzaj
            self._ulepszenie_ticki = self._ticki(ULEPSZENIA[rodzaj][1])

    def _strzaly_kosmitow(self) -> None:
        self._strzal += 1
        if self._strzal >= (30 if self.latwy else 15) and self.kosmici:
            self._strzal = 0
            najnizsi = [k for k in self.kosmici if not any(o[0] == k[0] and o[1] > k[1] for o in self.kosmici)]
            x0, y0 = self.pozycja(self.rng.choice(najnizsi))
            self.pociski_kosmitow.append((x0 + 1, y0 + 2))
        self.szybkie_pociski = self._w_dol(self.szybkie_pociski)  # 1 px na tick
        if self.faza == "gra" and self.t % 2 == 0:
            self.pociski_kosmitow = self._w_dol(self.pociski_kosmitow)  # 1 px co 2 ticki

    def _w_dol(self, pociski: list[Pole]) -> list[Pole]:
        """Pociski kosmitów o piksel w dół: kruszą osłony od góry, trafiają działo (tarcza chroni raz)."""
        nowe = []
        for x, y in pociski:
            y += 1
            if (x, y) in self.oslony:
                self.oslony.discard((x, y))  # i od góry
                continue
            if y == HEIGHT - 1 and self.cx <= x < self.cx + 3:
                if self._tarcza():
                    continue
                self._trafione_dzialo()
                return []
            if y < HEIGHT:
                nowe.append((x, y))
        return nowe

    def _strzaly_strzelcow(self) -> None:
        """Strzelec, którego środek stoi ±1 nad środkiem działa, wypuszcza szybki pocisk (przerwa na strzelca)."""
        srodek = self.cx + 1
        for k in self.kosmici:
            if k not in self._przerwa_strzelca or self._przerwa_strzelca[k]:
                continue
            x0, y0 = self.pozycja(k)
            if abs(x0 + 1 - srodek) <= 1:
                self.szybkie_pociski.append((x0 + 1, y0 + 2))
                self._przerwa_strzelca[k] = self.PRZERWA_STRZELCA[1 if self.latwy else 0]

    # ---------------------------------------------------- nurkowie, statek, boss
    def _ruch_nurkow(self) -> None:
        if self.etap >= RODZAJ_RZEDU[2][1]:
            self._nurek_licznik += 1
            if self._nurek_licznik >= self._ticki(self.NUREK_CO_S[1 if self.latwy else 0]):
                kandydaci = [k for k in self.kosmici if self.rodzaj.get(k) == "nurek"]
                if kandydaci:
                    self._nurek_licznik = 0
                    k = self.rng.choice(kandydaci)
                    x0, y0 = self.pozycja(k)
                    self.kosmici.remove(k)  # wychodzi z formacji (bez liczenia do _zabici)
                    self.rodzaj.pop(k, None)
                    self.nurkowie.append([x0, y0])
        if not self.t % 2:
            for n in self.nurkowie:  # 1 px w dół i 1 px w bok do działa co 2 ticki
                n[1] += 1
                n[0] += (self.cx > n[0]) - (self.cx < n[0])
                self.oslony -= set(self.piksele_nurka(n))  # niszczy osłony, w które wejdzie
        # Zderzenie co tick: działo może wjechać pod nurka w ticku, w którym nurek stoi.
        for n in list(self.nurkowie):
            piksele = self.piksele_nurka(n)
            if any(y == HEIGHT - 1 and self.cx <= x < self.cx + 3 for x, y in piksele):
                self.nurkowie.remove(n)
                if not self._tarcza():
                    self._trafione_dzialo()
                    if self.faza != "gra":
                        return
            elif n[1] > HEIGHT - 1:
                self.nurkowie.remove(n)  # za planszą: bez punktów

    def _ruch_statku(self) -> None:
        if self._statek_za is not None:
            self._statek_za -= 1
            wolne = not any(y <= 2 for k in self.kosmici for _, y in self.piksele(k))
            if self._statek_za <= 0 and wolne:
                self._statek_za = None
                kier = self.rng.choice((-1, 1))
                self.statek = [0 if kier > 0 else WIDTH - 3, kier]
            return
        if self.statek is None or self.t % 2:
            return
        self.statek[0] += self.statek[1]
        if self.statek[0] > WIDTH - 1 or self.statek[0] < -2:
            self.statek = None

    def _ruch_bossa(self) -> None:
        p = 1 if self.latwy else 0
        self._boss_licznik += 1
        if self._boss_licznik >= self.BOSS_RUCH[p]:
            self._boss_licznik = 0
            if not 0 <= self.boss_x + self._boss_kier <= WIDTH - 7:
                self._boss_kier = -self._boss_kier
            self.boss_x += self._boss_kier
        self._boss_salwa += 1
        if self._boss_salwa >= self.BOSS_SALWA[p]:
            self._boss_salwa = 0
            self._boss_salwy += 1
            self.pociski_kosmitow += [(self.boss_x + 1, 7), (self.boss_x + 5, 7)]
            if self._boss_salwy % 3 == 0:
                x = min(max(self.cx + 1, self.boss_x), self.boss_x + 6)
                self.szybkie_pociski.append((x, 7))

    def _tarcza(self) -> bool:
        """Trafienie działa z tarczą: tarcza znika, życie zostaje."""
        if self.ulepszenie != "tarcza":
            return False
        self.ulepszenie = None
        return True

    def _trafione_dzialo(self) -> None:
        self.zycia -= 1
        self.pociski_kosmitow = []
        self.szybkie_pociski = []
        self.pociski = []
        self.ulepszenie = None
        self.kropla = None
        if self.zycia <= 0:
            self.przegrana()

    # --------------------------------------------------------------- rysunek
    def rysuj(self, frame: Frame) -> None:
        for i in range(self.zycia):
            put(frame, i * 2, 0, self.DZIALO)
        for i in range(min(self.bomby, BOMBY_MAX)):
            put(frame, WIDTH - 1 - i * 2, 0, self.BOMBA)
        if self.boss_zycie is not None:  # wiersz 1: pasek życia bossa
            for x in range(math.ceil(WIDTH * self.boss_zycie / self.boss_max)):
                put(frame, x, 1, self.PASEK)
            for x, y in self.piksele_bossa():
                put(frame, x, y, self.BOSS)
        for x, y in self.oslony:
            put(frame, x, y, self.OSLONA)
        for k in self.kosmici:
            for x, y in self.piksele(k):
                put(frame, x, y, self.kolor(k))
        for n in self.nurkowie:
            for x, y in self.piksele_nurka(n):
                put(frame, x, y, KOLORY_RODZAJU["nurek"])
        for x, y in self.piksele_statku():
            put(frame, x, y, self.STATEK)
        for x, y in self.pociski_kosmitow + self.szybkie_pociski:
            put(frame, x, y, self.POCISK_KOSMITY)
        for x, y in self.pociski:
            put(frame, x, y, self.POCISK)
        if self.bomba is not None:
            put(frame, *self.bomba, self.BOMBA)
        if self.kropla is not None and (self.t // 2) % 2 == 0:  # miga co 2 ticki
            x, y, rodzaj = self.kropla
            put(frame, x, y, ULEPSZENIA[rodzaj][0])
        if self.laser is not None:
            for y in range(1, HEIGHT - 1):
                put(frame, self.laser[0], y, WHITE)
        if self.wybuch is not None:
            x, y, _ = self.wybuch
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dy + y >= 1:
                        put(frame, x + dx, y + dy, WHITE)
        kolor = ULEPSZENIA[self.ulepszenie][0] if self.ulepszenie else self.DZIALO
        for x in range(self.cx, self.cx + 3):
            put(frame, x, HEIGHT - 1, kolor)

    def dodatki(self) -> dict[str, Any]:
        sekundy = None
        if self.ulepszenie is not None:
            sekundy = max(1, math.ceil(self._ulepszenie_ticki * self.interval - 1e-9))
        boss = None
        if self.boss_zycie is not None:
            boss = math.ceil(100 * self.boss_zycie / self.boss_max)
        return {"bomby": self.bomby, "ulepszenie": self.ulepszenie, "ulepszenie_s": sekundy, "boss": boss}


# =================================================================== Pamięć kolorów
# Strzałki przy brzegach: (x, y lewego górnego rogu, rysunek, kolor). Kolory pomarańczowy, fioletowy, turkusowy,
# różowy – nie cztery ćwiartki czerwona / zielona / niebieska / żółta.
STRZALKI: dict[str, tuple[int, int, tuple[str, ...], int]] = {
    "gora": (8, 1, ("..#..", ".###.", "#####"), 15),
    "dol": (8, 16, ("#####", ".###.", "..#.."), 140),
    "lewo": (1, 8, ("..#", ".##", "###", ".##", "..#"), 90),
    "prawo": (16, 8, ("#..", "##.", "###", "##.", "#.."), 165),
}


# Strzałka bez podświetlenia: grot i dwa rogi podstawy (3 piksele).
KONTURY: dict[str, list[str]] = {
    "gora": ["..#..", ".....", "#...#"],
    "dol": ["#...#", ".....", "..#.."],
    "lewo": ["..#", "...", "#..", "...", "..#"],
    "prawo": ["#..", "...", "..#", "...", "#.."],
}


@zarejestruj
class Pamiec(Gra):
    """Kurtyna pokazuje coraz dłuższą sekwencję strzałek, gracz powtarza ją kierunkami. Łatwy: wolniej i raz na
    rundę pokaz jeszcze raz po błędzie."""

    id = "pamiec"
    name = "Pamięć kolorów"
    icon = "mdi:palette"
    description = "Zapamiętaj, które strzałki zaświeciły, i powtórz je kierunkami. Co rundę jedna strzałka więcej."
    przyciski = ("gora", "dol", "lewo", "prawo", "start")
    ODPOWIEDZ_TICKI = 3  # tyle świeci naciśnięta strzałka
    CISZA_S = 10.0  # tyle bez naciśnięcia w kolejce gracza = błąd

    def nowa_gra(self) -> None:
        self.zycia = 0
        self.seq: list[str] = [self.rng.choice(list(STRZALKI))]
        self._powtorka = False
        self._pokaz()

    def _tempo(self) -> tuple[int, int]:
        if self.latwy:
            return 9, 4
        return (4, 2) if self.etap >= 8 else (6, 3)

    def _pokaz(self) -> None:
        self.tryb = "pokaz"
        self.idx = 0
        swieci, przerwa = self._tempo()
        self._licznik = -2 * przerwa  # chwila ciszy przed pokazem
        self.swieci: str | None = None
        self._swieci_do = 0

    def krok(self, zbocza: list[str]) -> None:
        if self.tryb == "pokaz":
            self._krok_pokazu()  # naciśnięcia w trakcie pokazu się nie liczą (zbocza przepadają)
            return
        if self.tryb == "nastepna":  # odpowiedź jeszcze świeci, potem pokaz dłuższej sekwencji
            self._licznik += 1
            if self._licznik >= self.ODPOWIEDZ_TICKI:
                self._pokaz()
            elif self._licznik > self._swieci_do:
                self.swieci = None
            return
        self._licznik += 1
        if self.swieci is not None and self._licznik >= self._swieci_do:
            self.swieci = None
        kierunki = [z for z in zbocza if z in STRZALKI]
        if not kierunki:
            if self._licznik - self._od_nacisku >= self._ticki(self.CISZA_S):
                self._blad()
            return
        k = kierunki[0]
        self.swieci, self._swieci_do, self._od_nacisku = k, self._licznik + self.ODPOWIEDZ_TICKI, self._licznik
        if k != self.seq[self.idx]:
            self._blad()
            return
        self.idx += 1
        if self.idx == len(self.seq):
            self.wynik += 1
            self.etap += 1
            self._powtorka = False
            self.seq.append(self.rng.choice(list(STRZALKI)))
            self.tryb = "nastepna"
            self._licznik, self._swieci_do = 0, self.ODPOWIEDZ_TICKI

    def _krok_pokazu(self) -> None:
        swieci, przerwa = self._tempo()
        self._licznik += 1
        if self._licznik < 0:
            self.swieci = None
            return
        n, w_kroku = divmod(self._licznik, swieci + przerwa)
        if n >= len(self.seq):
            self.tryb = "gracz"
            self.idx = 0
            self.swieci = None
            self._licznik = self._od_nacisku = 0
            return
        self.swieci = self.seq[n] if w_kroku < swieci else None

    def _blad(self) -> None:
        if self.latwy and not self._powtorka:
            self._powtorka = True  # raz na rundę: pokaz tej samej sekwencji jeszcze raz
            self._pokaz()
            return
        self.przegrana()

    def rysuj(self, frame: Frame) -> None:
        for k, (x, y, wiersze, kolor) in STRZALKI.items():
            if k == self.swieci:
                rysunek(frame, list(wiersze), x, y, kolor)
                for dy in range(6):
                    for dx in range(6):
                        put(frame, 7 + dx, 7 + dy, kolor)
            else:
                rysunek(frame, KONTURY[k], x, y, kolor)


# =================================================================== Paletki
# Odbijanie piłki paletkami przy bokach (nazwa własna). Piłka idzie najwyżej o 1 kolumnę na tick, więc przed paletką
# zawsze stoi w kolumnie 1 albo 18 – odbicie wystarczy sprawdzić tam.
DO_PUNKTOW = 5  # tyle punktów kończy set (z komputerem) albo mecz (we dwoje)
# Nachylenie po odbiciu według piksela paletki (od górnego): brzeg stromo, środek płasko. ±2 = 45°, ±1 = co drugi krok
# wiersz, 0 = poziomo.
KAT_PALETKI: dict[int, tuple[int, ...]] = {4: (-2, -1, 1, 2), 5: (-2, -1, 0, 1, 2)}
NIEBIESKI = 120


@zarejestruj
class Paletki(Gra):
    """Dwie paletki przy bokach i piłka. Z komputerem: gracz lewą paletką, komputer prawą (wolniejszy od piłki przy
    stromym odbiciu), set do 5 punktów, wygrany set = następny etap (piłka szybsza, komputer reaguje wcześniej),
    przegrany = koniec; wynik to suma punktów gracza (rekordy). We dwoje: strona 1 = lewa, strona 2 = prawa (każdy
    ze swojego urządzenia), mecz do 5, bez rekordów; paletka bez naciśnięć stoi."""

    id = "paletki"
    name = "Paletki"
    icon = "mdi:table-tennis"
    description = ("Odbijaj piłkę paletką. Z komputerem: wygrany set to następny etap. We dwoje: każdy steruje ze "
                   "swojego telefonu albo pada (dwa pady na jednym urządzeniu: pierwszy = lewa).")
    przyciski = ("gora", "dol", "start")
    params = Gra.params + [Param("tryb", "Tryb", "choice", "komputer", options=["komputer", "dwoje"])]
    LEWA, PRAWA, PILKA = NIEBIESKI, CZERWONY, WHITE
    # Prędkość piłki w krokach w poziomie na tick: (normalny, łatwy). 0,6 = ok. 2,8 s przez planszę przy 100 ms.
    V_START = (0.60, 0.50)  # pierwszy set
    V_SET = (0.08, 0.06)  # każdy następny set (z komputerem)
    PRZYSPIESZENIE = (0.03, 0.02)  # każde odbicie paletką
    VMAX = (1.00, 0.80)
    SERW_S = 1.0  # tyle piłka stoi na środku przed serwem

    def setup(self) -> None:
        # `we_dwoje`, nie `tryb`: `tryb` to pole Pamięci kolorów i autopilota podglądu.
        self.we_dwoje = self.p["tryb"] == "dwoje"
        self.strony = 2 if self.we_dwoje else 1
        super().setup()

    @property
    def liczy_rekord(self) -> bool:
        return not self.we_dwoje

    def _poz(self) -> int:
        return 1 if self.latwy else 0

    def nowa_gra(self) -> None:
        self.dl = 5 if self.latwy else 4
        srodek = 1 + (HEIGHT - 1 - self.dl) // 2
        self.py = {1: srodek, 2: srodek}  # górny piksel paletki: 1 = lewa, 2 = prawa
        self.punkty = [0, 0]  # lewy, prawy
        self.zycia = 0
        self._blad = 0  # komputer: o tyle wierszy chybia celu (losowane przy odbiciu gracza)
        self._licznik_komp = 0
        self.kx, self.nach, self.v = -1, 1, self._v_startowa()
        self._ax = self._ay = 0.0
        self._serwuj(self.rng.choice((-1, 1)) if self.we_dwoje else -1)

    def _v_startowa(self) -> float:
        p = self._poz()
        return min(self.VMAX[p], self.V_START[p] + self.V_SET[p] * (self.etap - 1))

    def _serwuj(self, kx: int) -> None:
        """Piłka na środek; po `SERW_S` rusza w stronę `kx`."""
        self.bx, self.by = (WIDTH - 1) // 2, HEIGHT // 2
        self._serw = self._ticki(self.SERW_S)
        self._kx_serwu = kx

    def _pokrywa(self, strona: int, y: int) -> bool:
        return self.py[strona] <= y < self.py[strona] + self.dl

    # ------------------------------------------------------------------ tick
    def krok(self, zbocza: list[str]) -> None:
        self._ruch_paletki(1, zbocza, self.trzymane)
        if self.we_dwoje:
            self._ruch_paletki(2, self.zbocza_strony[2], self.trzymane_strony[2])
        else:
            self._komputer()
        if self._serw:
            self._serw -= 1
            if not self._serw:
                self.kx, self.nach = self._kx_serwu, self.rng.choice((-1, 1))
                self.v = self._v_startowa()
                self._ax = self._ay = 0.0
            return
        self._ax += self.v
        if self._ax >= 1:
            self._ax -= 1
            self._krok_pilki()

    def _ruch_paletki(self, strona: int, zbocza: list[str], trzymane: set[str], ruch: int | None = None) -> None:
        if ruch is None:
            ruch = 0
            if "gora" in zbocza or "gora" in trzymane:
                ruch -= 1
            if "dol" in zbocza or "dol" in trzymane:
                ruch += 1
        self.py[strona] = max(1, min(HEIGHT - self.dl, self.py[strona] + ruch))

    def _komputer(self) -> None:
        """Prawa paletka z komputerem: rusza za piłką dopiero od progu kolumny, z ograniczoną prędkością i błędem."""
        self._licznik_komp += 1
        etap = self.etap - 1
        prog = max(6, 13 - 2 * etap) if self.latwy else max(4, 10 - 2 * etap)
        if not self._serw and self.kx > 0 and self.bx >= prog:
            cel, okres = self.by + self._blad, (3 if self.latwy else 2)
        else:
            cel, okres = 1 + (HEIGHT - 1 - self.dl) // 2 + (self.dl - 1) / 2, 4  # wraca do środka
        if self._licznik_komp < okres:
            return
        self._licznik_komp = 0
        srodek = self.py[2] + (self.dl - 1) / 2
        if srodek < cel - 0.5:
            self._ruch_paletki(2, [], set(), 1)
        elif srodek > cel + 0.5:
            self._ruch_paletki(2, [], set(), -1)

    def _krok_pilki(self) -> None:
        # (1) pion: pół-kroki w akumulatorze, odbicie od brzegu (wiersze 1 i 19; wiersz 0 to punkty)
        self._ay += self.nach
        dy = 0
        if self._ay >= 2:
            dy, self._ay = 1, self._ay - 2
        elif self._ay <= -2:
            dy, self._ay = -1, self._ay + 2
        ny = self.by + dy
        if ny < 1 or ny > HEIGHT - 1:
            self.nach, self._ay = -self.nach, -self._ay
            ny = self.by - dy
        # (2) poziom: odbicie tylko z kolumny tuż przed paletką; minięta piłka wchodzi w kolumnę paletki
        nx = self.bx + self.kx
        for strona, przed, kx, odbita in ((1, 1, -1, 2), (2, WIDTH - 2, 1, WIDTH - 3)):
            if self.bx == przed and self.kx == kx and (self._pokrywa(strona, ny) or self._pokrywa(strona, self.by)):
                p = self._poz()
                trafiony = min(max(ny - self.py[strona], 0), self.dl - 1)
                self.kx, self.nach, self._ay = -kx, KAT_PALETKI[self.dl][trafiony], 0.0
                self.v = min(self.VMAX[p], self.v + self.PRZYSPIESZENIE[p])
                nx = odbita
                if strona == 1:
                    self._blad = self.rng.choice((-2, -1, 0, 1, 2) if self.latwy else (-1, 0, 1))
                break
        if nx < 0:
            self._punkt(2)
            return
        if nx > WIDTH - 1:
            self._punkt(1)
            return
        self.bx, self.by = nx, ny

    def _punkt(self, strona: int) -> None:
        self.punkty[strona - 1] += 1
        do_tracacego = 1 if strona == 1 else -1  # serw w stronę tego, kto stracił punkt
        if self.we_dwoje:
            self.wynik = self.punkty[0]
            if self.punkty[strona - 1] >= DO_PUNKTOW:
                self.przegrana()  # koniec meczu (bez rekordu: liczy_rekord = False)
                return
        else:
            if strona == 1:
                self.wynik += 1
            if self.punkty[0] >= DO_PUNKTOW:
                self.etap += 1  # wygrany set: następny etap, szybciej
                self.punkty = [0, 0]
                self.przejscie = True
                self._serwuj(-1)
                return
            if self.punkty[1] >= DO_PUNKTOW:
                self.przegrana()
                return
        self._serwuj(do_tracacego)

    # --------------------------------------------------------------- rysunek
    def rysuj(self, frame: Frame) -> None:
        for i in range(min(self.punkty[0], DO_PUNKTOW)):
            put(frame, 2 * i, 0, self.LEWA)
        for i in range(min(self.punkty[1], DO_PUNKTOW)):
            put(frame, WIDTH - 1 - 2 * i, 0, self.PRAWA)
        for strona, x, kolor in ((1, 0, self.LEWA), (2, WIDTH - 1, self.PRAWA)):
            for y in range(self.py[strona], self.py[strona] + self.dl):
                put(frame, x, y, kolor)
        put(frame, self.bx, self.by, self.PILKA)

    def rysuj_koniec(self, frame: Frame) -> None:
        if not self.we_dwoje:
            super().rysuj_koniec(frame)
            return
        # „5 – 3” w kolorach paletek: cyfra lewego, biała kreska, cyfra prawego (cyfry 3 px szerokości)
        liczba(frame, self.punkty[0], 8, kolor=self.LEWA, x0=5)
        put(frame, 9, 10, WHITE)
        put(frame, 10, 10, WHITE)
        liczba(frame, self.punkty[1], 8, kolor=self.PRAWA, x0=12)

    def dodatki(self) -> dict[str, Any]:
        return {"punkty": list(self.punkty)}


# =================================================================== Menu (dk.10)
# Piktogram kafla: (x0, y0, wiersze, kolor), '#' = piksel. Każdy kafel ≤ 36 pikseli – zmiana kafla (stary znika,
# nowy się pojawia, przesuwa się kropka pozycji) mieści się w LIMIT_ZMIAN.
PIKTOGRAMY: dict[str, list[tuple[int, int, list[str], int]]] = {
    "waz": [  # wąż w zakosach, biała głowa, czerwone jabłko
        (4, 6, ["#########", "........#", "........#", "#########", "#........", "#........", "#####...."], ZIELONY),
        (9, 12, ["#"], WHITE),
        (13, 12, ["#"], CZERWONY),
    ],
    "cegly": [  # dwa rzędy cegieł, piłka, paletka
        (3, 4, ["####.####.####"], CZERWONY),
        (3, 6, ["####.####.####"], ZOLTY),
        (11, 10, ["#"], WHITE),
        (8, 15, ["#####"], WHITE),
    ],
    "obrona": [  # kosmita
        (4, 5, ["...#####...", "..#######..", ".##.###.##.", ".#########.", "..#.#.#.#..", ".#.......#."], ZIELONY),
    ],
    "pamiec": [  # cztery kolorowe ćwiartki
        (6, 5, ["###", "###", "###"], CZERWONY),
        (11, 5, ["###", "###", "###"], ZOLTY),
        (6, 10, ["###", "###", "###"], ZIELONY),
        (11, 10, ["###", "###", "###"], NIEBIESKI),
    ],
    "paletki": [  # dwie paletki i piłka
        (3, 7, ["#", "#", "#", "#", "#"], NIEBIESKI),
        (16, 9, ["#", "#", "#", "#", "#"], CZERWONY),
        (10, 10, ["#"], WHITE),
    ],
}
TRYBY_MENU = {"komputer": "1 gracz", "dwoje": "2 graczy"}  # podpis kafla w panelu
Y_TRYBU, Y_KROPEK = 16, HEIGHT - 1  # kropki trybu (Paletki: 1 albo 2) i kropki pozycji kafla


def kafle_menu() -> list[tuple[str, str | None]]:
    """Kafle menu: (gra, tryb) widocznych gier w kolejności rejestracji; gra z trybami = kafel na każdy tryb."""
    kafle: list[tuple[str, str | None]] = []
    for cls in GRY.values():
        if cls.ukryta:
            continue
        tryby = _tryby(cls)
        if tryby:
            kafle.extend((cls.id, t) for t in tryby)
        else:
            kafle.append((cls.id, None))
    return kafle


def klucz_kafla(gra: str, tryb: str | None = None) -> str:
    """„paletki:dwoje”, „waz” – parametr `ostatnia` menu."""
    return f"{gra}:{tryb}" if tryb else gra


def _kropki(frame: Frame, n: int, y: int, wybrana: int | None, kolor: int) -> None:
    """n kropek wyśrodkowanych w wierszu y (co 2 piksele, przy więcej niż 10 – co 1); wybrana na biało."""
    krok = 2 if n <= 10 else 1
    x0 = (WIDTH - (krok * (n - 1) + 1)) // 2
    for i in range(n):
        put(frame, x0 + krok * i, y, WHITE if i == wybrana else kolor)


@zarejestruj
class Menu(Gra):
    """Menu gier na kurtynie (dk.10; otwiera je `gra/menu`, np. Start na padzie, gdy nic nie gra). Kafel = gra,
    Paletki dwa razy (1 gracz z komputerem, 2 graczy). Kierunki zmieniają kafel w kółko, A albo Start wybiera
    (`wybor`, silnik od razu włącza grę), B kończy bez wyboru (silnik przywraca to, co było przed menu). Bez ekranu
    startowego, pauzy, wyniku i rekordu; 2 min bez naciśnięcia kończy menu jak grę. `ostatnia` = zaznaczony kafel na
    start (nieznany = pierwszy)."""

    id = "menu"
    name = "Menu"
    icon = "mdi:view-grid"
    description = "Wybór gry na kurtynie padem: kierunki zmieniają grę, A albo Start ją włącza, B wraca."
    przyciski = PRZYCISKI
    ukryta = True
    params = Gra.params + [Param("ostatnia", "Ostatnia gra", "text", "")]

    def setup(self) -> None:
        self.kafle = kafle_menu()
        klucze = [klucz_kafla(*k) for k in self.kafle]
        ostatnia = str(self.p.get("ostatnia") or "")
        self.kafel = klucze.index(ostatnia) if ostatnia in klucze else 0
        self.wybor: dict[str, Any] | None = None
        super().setup()

    @property
    def liczy_rekord(self) -> bool:
        return False

    def nowa_gra(self) -> None:
        self.faza = "menu"  # bez czeka/pauza/koniec: render() rysuje tylko planszę

    def obsluz_fazy(self, zbocza: list[str]) -> None:
        if self.t == 0:
            self.przejscie = True  # pierwszy obraz menu zastępuje to, co było na kurtynie
        if self.zakonczona:
            return
        for p in zbocza:
            if p == "b" or not self.kafle:
                self.zakonczona = True
                return
            if p in ("lewo", "gora"):
                self.kafel = (self.kafel - 1) % len(self.kafle)
            elif p in ("prawo", "dol"):
                self.kafel = (self.kafel + 1) % len(self.kafle)
            elif p in ("a", "start"):
                gra, tryb = self.kafle[self.kafel]
                self.wybor = {"gra": gra, "tryb": tryb}
                self.zakonczona = True
                return

    def _litera(self, gra: str) -> list[tuple[int, int, list[str], int]]:
        """Gra bez piktogramu: pierwsza litera nazwy."""
        cls = GRY.get(gra)
        maska = text_mask((cls.name if cls else gra)[:1].upper(), FONTS["small"])
        wiersze = ["".join("#" if jest else "." for jest in w) for w in maska]
        szer = len(wiersze[0]) if wiersze else 0
        return [((WIDTH - szer) // 2, 7, wiersze, WHITE)]

    def rysuj(self, frame: Frame) -> None:
        if not self.kafle:
            return
        gra, tryb = self.kafle[self.kafel]
        for x0, y0, wiersze, kolor in PIKTOGRAMY.get(gra) or self._litera(gra):
            rysunek(frame, wiersze, x0, y0, kolor)
        if tryb is not None:
            cls = GRY.get(gra)
            tryby = _tryby(cls) if cls else []
            _kropki(frame, tryby.index(tryb) + 1 if tryb in tryby else 1, Y_TRYBU, None, ZOLTY)
        _kropki(frame, len(self.kafle), Y_KROPEK, self.kafel, NIEBIESKI)

    def nazwa_kafla(self) -> str:
        if not self.kafle:
            return ""
        gra, tryb = self.kafle[self.kafel]
        cls = GRY.get(gra)
        nazwa = cls.name if cls else gra
        return f"{nazwa} – {TRYBY_MENU.get(tryb, tryb)}" if tryb else nazwa

    def dodatki(self) -> dict[str, Any]:
        if not self.kafle:
            return {}
        return {"kafel": klucz_kafla(*self.kafle[self.kafel]), "kafel_nazwa": self.nazwa_kafla()}
