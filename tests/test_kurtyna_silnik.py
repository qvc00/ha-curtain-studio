"""Test silnika kurtyny (`player.py`, poprawki z impl-review fazy 3) – bez HA, z atrapami.

Sprawdza: Stop przerywa eksperyment i `speed_test` przed następną klatką (F1), zadanie, które przejęło kurtynę,
zachowuje swój stan (F1), po `two_slot` zmiana jasności i kalibracji nie przerysowuje (F3), nowa tabela W wymusza
pełny obraz także wtedy, gdy klatka była w drodze (F5), kolor jednolity w odcieniu zamierzonym (F6); dk.5: pełny obraz
co FULL_EVERY klatek, liczby klatek do encji najwyżej raz na sekundę (panel co klatkę), fps z ostatniej sekundy.
dk.6 (gry): blokada startu (podwójny start), gra w silniku (wejście, gracz, bezczynność, koniec), przywracanie tego,
co było przed grą, harmonogram czeka na koniec gry. Atrapa HA tworzy zadania od razu (`eager_start`, jak HA).

`player.py` importuje homeassistant i `sources.py` (szablony HA), więc podstawiamy atrapy tych modułów, a wysyłkę
(`upload_frame`, `upload_two_slot`) zastępujemy funkcją, która zapisuje wywołania.

    python3 tests/test_kurtyna_silnik.py
"""

from __future__ import annotations

import asyncio
import logging
import sys
import types
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kurtyna_cs import modul  # noqa: E402


def _atrapa(nazwa: str, **atrybuty) -> types.ModuleType:
    m = types.ModuleType(nazwa)
    m.__dict__.update(atrybuty)
    sys.modules[nazwa] = m
    return m


class CurtainLinkError(Exception):
    pass


class Show(NamedTuple):
    frame: list
    hold: float | None
    movement: str = "still"
    speed: int = 40
    wake: Any = None


class Store:
    def __init__(self, hass, version, key) -> None:
        pass


_TERAZ = dict(utcnow=lambda: datetime.now(timezone.utc), now=lambda: datetime.now(timezone.utc),
              get_default_time_zone=lambda: timezone.utc, as_local=lambda d: d)
_atrapa("homeassistant")
_atrapa("homeassistant.core", HomeAssistant=object, callback=lambda f: f, CALLBACK_TYPE=object)
_atrapa("homeassistant.helpers")
_atrapa("homeassistant.helpers.dispatcher", async_dispatcher_send=lambda *a, **k: None)
_atrapa("homeassistant.helpers.event", async_track_time_interval=lambda *a, **k: (lambda: None))
_atrapa("homeassistant.helpers.storage", Store=Store)
_atrapa("homeassistant.helpers.sun", get_astral_event_date=lambda *a: None)
_atrapa("homeassistant.util", dt=types.SimpleNamespace(**_TERAZ))
_atrapa("homeassistant.util.dt", **_TERAZ)
_atrapa("cs_kopia.ble", CurtainLink=object, CurtainLinkError=CurtainLinkError)
_atrapa("cs_kopia.sources", Show=Show, action_source=None, library=None, validate_action=lambda hass, a: a)

C = modul("const")
K = modul("calibration")
T = modul("transport")
P = modul("player")
G = modul("gry")
S = modul("scheduler")
BLEDY: list[str] = []


def sprawdz(warunek: bool, opis: str) -> None:
    print(("OK    " if warunek else "BŁĄD  ") + opis)
    if not warunek:
        BLEDY.append(opis)


class Hass:
    """Jak HA: `async_create_background_task` i `async_create_task` zaczynają zadanie od razu (eager_start=True,
    `homeassistant/core.py`) – zadanie biegnie do pierwszego `await`, zanim wywołanie wróci."""

    def __init__(self) -> None:
        self.data: dict = {}

    def async_create_background_task(self, coro, name=None, eager_start=True):
        return asyncio.Task(coro, loop=asyncio.get_running_loop(), eager_start=eager_start)

    def async_create_task(self, coro, name=None, eager_start=True):
        return asyncio.Task(coro, loop=asyncio.get_running_loop(), eager_start=eager_start)


class Lacze:
    address = "AA:BB:CC:DD:EE:FF"
    available = True
    connected = True
    last_error = None

    def __init__(self) -> None:
        self.state: dict = {}
        self.kolory: list[tuple[float, float]] = []
        self.moc: list[bool] = []

    def add_listener(self, cb) -> None:
        pass

    async def set_color(self, hue: float, saturation: float, brightness: float) -> None:
        self.kolory.append((hue, saturation))
        self.state.update(mode=1, hue=round(hue), saturation=saturation)

    async def set_power(self, on: bool) -> None:
        self.moc.append(on)
        self.state["power"] = on


WYSLANE: list[dict] = []
W_DRODZE: list = []  # funkcje wołane w trakcie najbliższej wysyłki (np. zmiana tabeli)
BLAD_WYSYLKI: list[Exception] = []  # wyjątek rzucony przez najbliższą wysyłkę


async def falszywy_upload(link, frame, *, profile=None, movement="still", speed=50, brightness=100, previous=None,
                          delta=False, clear=True, raw=False, commit=True, tap=None):
    if movement not in C.MOVEMENTS:
        raise ValueError(f"unknown movement {movement!r}")
    if BLAD_WYSYLKI:
        raise BLAD_WYSYLKI.pop()
    WYSLANE.append({"delta": delta, "raw": raw, "movement": movement, "frame": list(frame)})
    await asyncio.sleep(0.02)
    while W_DRODZE:
        W_DRODZE.pop(0)()
    return T.UploadResult(0.02, 6, delta)


async def falszywy_two_slot(link, a, b, *, kind=0, raw=False):
    WYSLANE.append({"two_slot": True})
    return T.UploadResult(0.02, 20, False)


SCENY: list[int] = []


async def falszywa_scena(link, scene, *, brightness=100, speed=None):
    SCENY.append(scene)


async def falszywe_zrodlo(hass, action, repeat=False):
    """Atrapa `sources.action_source`: obraz = jedna klatka; efekt „krotki” = 3 klatki i koniec; inny efekt bez końca."""
    if action.get("type") == "picture":
        yield Show(list(action["frame"]), None)
        return
    n = 0
    while True:
        n += 1
        yield Show([30] * (400 - n % 50) + [60] * (n % 50), 0.05)
        if action.get("effect") == "krotki" and n >= 3:
            return


P.upload_frame = falszywy_upload
P.upload_two_slot = falszywy_two_slot
P.native_scene = falszywa_scena
P.action_source = falszywe_zrodlo


@G.zarejestruj
class Kropka(G.Gra):
    """Gra testowa: punkt chodzi kierunkami, A = +1 do wyniku, B = koniec partii."""

    id = "kropka"
    name = "Kropka"
    przyciski = G.PRZYCISKI

    def nowa_gra(self) -> None:
        self.x = 10
        self.zycia = 1

    def krok(self, zbocza) -> None:
        if "prawo" in zbocza or "prawo" in self.trzymane:
            self.x = (self.x + 1) % 20
        if "a" in zbocza:
            self.wynik += 1
        if "b" in zbocza:
            self.przegrana()

    def rysuj(self, frame) -> None:
        G.put(frame, self.x, 10, 90)


@G.zarejestruj
class KropkaTryb(Kropka):
    """Gra testowa z parametrem `tryb` (dk.8); zapisuje naciśnięcia ze stroną."""

    id = "kropka_tryb"
    name = "Kropka z trybem"
    params = G.Gra.params + [G.Param("tryb", "Tryb", "choice", "komputer", options=["komputer", "dwoje"])]

    def setup(self) -> None:
        self.wejscia: list = []
        super().setup()

    def wcisnij(self, przycisk, wcisniety, strona=1) -> None:
        self.wejscia.append((przycisk, wcisniety, strona))
        super().wcisnij(przycisk, wcisniety, strona)


class Harmonogram:
    def __init__(self) -> None:
        self.config = {"enabled": True}
        self.wznowienia = 0
        self.adresy: list = []

    async def resume(self, address=None) -> None:
        self.wznowienia += 1
        self.adresy.append(address)


async def czekaj_az(warunek, limit: float = 3.0) -> bool:
    koniec = asyncio.get_running_loop().time() + limit
    while not warunek():
        if asyncio.get_running_loop().time() > koniec:
            return False
        await asyncio.sleep(0.005)
    return True


async def wcisnij(E, przycisk: str) -> None:
    """Stuknięcie przez silnik i czekanie na dwie klatki (gra zobaczy je w następnym ticku)."""
    E.gra_wejscie(przycisk, True)
    E.gra_wejscie(przycisk, False)
    n = len(WYSLANE)
    await po_wysylkach(n + 2)


async def gra_skonczona(E) -> bool:
    """Gra zakończona i przywracanie po niej wykonane (zadanie przywracania wołane po końcu zadania gry)."""
    ok = await czekaj_az(lambda: E.gra is None)
    await asyncio.sleep(0.15)
    return ok


async def testy_gier(hass) -> None:
    sygnaly: list = []
    stary_disp = P.async_dispatcher_send
    P.async_dispatcher_send = lambda h, sygnal, *a: sygnaly.append((sygnal, a))

    # Pierwsza gra po starcie HA (_gra_wejscie_at = 0): zadanie rusza od razu, stan gry ustawiony przed 1. klatką
    E = P.CurtainEngine(hass, Lacze(), "gra 1")
    E.link.state["power"] = False
    widziane: list = []
    W_DRODZE.append(lambda: widziane.append(E.gra is not None))
    WYSLANE.clear()
    s1 = await E.graj("kropka")
    sprawdz(E._gra_wejscie_at > 0 and E.gra is not None and E._gra_serial == s1,
            "pierwsza gra: stan gry ustawiony, zanim graj() wróciło (zadanie eager)")
    await po_wysylkach(3)
    sprawdz(widziane == [True] and E.running and E.status["job"] == "gra Kropka",
            f"pierwsza gra przy _gra_wejscie_at = 0 wysyła klatki ({widziane}, {E.status['job']})")
    sprawdz(E.link.moc == [True], f"zgaszona kurtyna włączona na grę ({E.link.moc})")
    sprawdz(any(a and a[0] and a[0]["gra"] == "kropka" for s, a in sygnaly if s == C.SIGNAL_GRA.format(E.address)),
            "stan gry idzie sygnałem SIGNAL_GRA")
    g1 = E.gra
    s2 = await E.graj("kropka")
    await po_wysylkach(len(WYSLANE) + 2)
    sprawdz(s2 != s1 and E.gra is not None and E.gra is not g1 and E._gra_serial == s2,
            f"gra po grze: druga ma własny serial ({s1} → {s2})")
    sprawdz(E.link.moc == [True], f"pierwsza gra (przerwana) nie przywraca ({E.link.moc})")
    sprawdz(E._przed_gra == {"typ": "off"}, f"gra po grze zachowuje pierwotne _przed_gra ({E._przed_gra})")
    sprawdz(E.zakoncz_gre(), "zakoncz_gre() przy trwającej grze → True")
    sprawdz(await gra_skonczona(E), "zakoncz_gre(): gra kończy się w następnym ticku")
    sprawdz(E.gra is None and not E.running and E.link.moc == [True, False] and E.showing == "off",
            f"naturalny koniec: zgaszona przed grą → gaśnie ({E.link.moc}, {E.showing})")
    sprawdz(any(s == C.SIGNAL_GRA.format(E.address) and a == (None,) for s, a in sygnaly), "koniec gry: sygnał None")
    sprawdz(not E.zakoncz_gre() and not E.gra_wejscie("a", True), "bez gry: zakoncz_gre i gra_wejscie → False")

    # Błąd wysyłki w trakcie gry: koniec zadania z ostrzeżeniem, bez UnboundLocalError i bez przywracania
    E = P.CurtainEngine(hass, Lacze(), "gra 2")
    await E.set_color(120, 100)
    kolory = len(E.link.kolory)
    await E.graj("kropka")
    await po_wysylkach(len(WYSLANE) + 2)
    BLAD_WYSYLKI.append(RuntimeError("radio padło"))
    logging.disable(logging.CRITICAL)  # oczekiwane „job failed”
    await czekaj_az(lambda: not E.running)
    await asyncio.sleep(0.15)
    logging.disable(logging.NOTSET)
    sprawdz(not E.running and E.gra is None and "radio" in str(E.status["error"]),
            f"błąd send(): zadanie kończy się błędem z wysyłki ({E.status['error']})")
    sprawdz(len(E.link.kolory) == kolory and E._przed_gra is not None, "błąd send(): bez przywracania")

    # Gracz zmieniony w trakcie: rekord idzie do gracza w chwili końca
    E = P.CurtainEngine(hass, Lacze(), "gra 3")
    sprawdz(not E.gra_ustaw_gracza("Gracz 2"), "gra_ustaw_gracza bez gry → False")
    koniec: list = []
    await E.graj("kropka", gracz="Gracz 1", przy_koncu=lambda w, g: (koniec.append((w, g)), True)[1])
    sprawdz(E.status["item"] == "Kropka", f"status: item = nazwa gry, imię nie trafia do encji ({E.status['item']})")
    await wcisnij(E, "start")
    await wcisnij(E, "a")
    sygnaly.clear()
    sprawdz(E.gra_ustaw_gracza("Gracz 2") and E.gra_gracz == "Gracz 2", "gra_ustaw_gracza w trakcie gry → True")
    sprawdz(any(a and a[0] and a[0].get("gracz") == "Gracz 2" for _, a in sygnaly), "nowy gracz od razu w sygnale")
    await wcisnij(E, "b")
    sprawdz(koniec == [(1, "Gracz 2")], f"przy_koncu dostaje wynik i gracza z chwili końca ({koniec})")
    sprawdz(E.stan_gry()["nowy_rekord"] and E.stan_gry()["faza"] == "koniec", "nowy rekord w stanie gry")

    # Wejście w trakcie wysyłki klatki trafia do następnej klatki
    E.gra.faza = "gra"  # z ekranu wyniku prosto do gry (bez czekania 10 s)
    E.gra._zbocza.clear()
    chwila: dict = {}

    def w_trakcie() -> None:  # wołane w środku wysyłki klatki
        chwila.update(wynik=E.gra.wynik, n=len(WYSLANE))
        E.gra_wejscie("a", True)

    W_DRODZE.append(w_trakcie)
    await czekaj_az(lambda: "n" in chwila)
    sprawdz(E.gra.wynik == chwila["wynik"], "wejście w trakcie wysyłki: gra bez zmian do końca tej klatki")
    await po_wysylkach(chwila["n"] + 1)
    sprawdz(E.gra.wynik == chwila["wynik"] + 1, f"…następna klatka je ma ({chwila['wynik']} → {E.gra.wynik})")
    E.gra_wejscie("a", False)

    # Wejście ze starego serialu i po Stop → False
    E.job_serial += 1
    sprawdz(not E.gra_wejscie("a", True), "gra_wejscie ze starego serialu → False")
    E.job_serial -= 1
    sprawdz(E.gra_wejscie("a", False), "gra_wejscie bieżącej gry → True")
    await E.stop()
    sprawdz(not E.gra_wejscie("a", True) and E.gra is None, "gra_wejscie po Stop → False")
    await asyncio.sleep(0.15)
    sprawdz(E._przed_gra is not None and E.link.moc == [], "Stop: gra przerwana, bez przywracania")

    # Bezczynność kończy grę i uruchamia przywracanie
    stara, P.GRA_BEZCZYNNOSC_S = P.GRA_BEZCZYNNOSC_S, 0.3
    E = P.CurtainEngine(hass, Lacze(), "gra 4")
    await E.set_color(90, 100)
    await E.graj("kropka")
    sprawdz(await czekaj_az(lambda: E.gra is None, 2.0), "bezczynność: gra kończy się sama")
    await asyncio.sleep(0.15)
    sprawdz(E.showing == "color" and abs(E.link.kolory[-1][0] - 90) <= 1,
            f"bezczynność → kolor sprzed gry wraca ({E.showing}, {E.link.kolory[-1]})")
    # naciśnięcie odsuwa koniec
    await E.graj("kropka")
    for _ in range(4):
        await asyncio.sleep(0.15)
        E.gra_wejscie("prawo", True)
        E.gra_wejscie("prawo", False)
    sprawdz(E.gra is not None, "naciśnięcia odsuwają koniec po bezczynności")
    await gra_skonczona(E)
    P.GRA_BEZCZYNNOSC_S = stara

    # Przywracanie: trwający efekt (ten sam play, ten sam duration)
    E = P.CurtainEngine(hass, Lacze(), "gra 5")
    await E.play({"type": "effect", "effect": "ogien"}, duration=30, name="Ogień")
    await E.graj("kropka")
    sprawdz(E._przed_gra and E._przed_gra["typ"] == "play", f"zapis: trwający efekt ({E._przed_gra and E._przed_gra['typ']})")
    E.zakoncz_gre()
    await gra_skonczona(E)
    sprawdz(E.running and E.status["job"] == "effect ogien" and E._ostatnia_akcja["duration"] == 30
            and E.status["item"] == "Ogień", f"po grze wraca ten sam efekt z tym samym duration ({E.status['job']})")
    await E.stop()

    # Przywracanie: scena
    E = P.CurtainEngine(hass, Lacze(), "gra 6")
    SCENY.clear()
    await E.native({"type": "scene", "scene": 5})
    await E.graj("kropka")
    E.zakoncz_gre()
    await gra_skonczona(E)
    sprawdz(SCENY == [5, 5] and E.showing == "scene", f"po grze wraca scena ({SCENY}, {E.showing})")

    # Przywracanie: harmonogram
    E = P.CurtainEngine(hass, Lacze(), "gra 7")
    hass.data[C.DOMAIN] = {"scheduler": Harmonogram()}
    await E.play({"type": "effect", "effect": "ogien"}, duration=60, origin="schedule", name="reguła")
    await E.graj("kropka")
    E.zakoncz_gre()
    await gra_skonczona(E)
    sprawdz(hass.data[C.DOMAIN]["scheduler"].adresy == [E.address], "po grze z harmonogramu: resume() tej kurtyny")
    await E.stop()

    # Przywracanie: harmonogram wyłączony w trakcie gry → kurtyna gaśnie (nie zostaje ekran gry)
    E = P.CurtainEngine(hass, Lacze(), "gra 7b")
    hass.data[C.DOMAIN] = {"scheduler": Harmonogram()}
    await E.play({"type": "effect", "effect": "ogien"}, duration=60, origin="schedule", name="reguła")
    await E.graj("kropka")
    hass.data[C.DOMAIN]["scheduler"].config["enabled"] = False
    E.zakoncz_gre()
    await gra_skonczona(E)
    sprawdz(hass.data[C.DOMAIN]["scheduler"].wznowienia == 0 and E.showing == "off",
            f"harmonogram wyłączony w trakcie gry → po grze kurtyna zgaszona ({E.showing})")
    hass.data.clear()
    await E.stop()

    # Przywracanie: efekt skończony przed grą → wraca jego ostatni obraz, nie efekt
    E = P.CurtainEngine(hass, Lacze(), "gra 8")
    await E.play({"type": "effect", "effect": "krotki"})
    await czekaj_az(lambda: not E.running)
    obraz = list(E.last_frame)
    await E.graj("kropka")
    sprawdz(E._przed_gra["typ"] == "picture", f"zapis: nic nie gra → obraz ({E._przed_gra['typ']})")
    E.zakoncz_gre()
    await gra_skonczona(E)
    sprawdz(E._ostatnia_akcja["action"]["type"] == "picture" and E.last_frame == obraz,
            "po grze: ostatni obraz skończonego efektu, nie efekt")

    # show_raw po play → po grze bez starego efektu (surowa klatka kalibracji = zgaś)
    E = P.CurtainEngine(hass, Lacze(), "gra 9")
    await E.play({"type": "effect", "effect": "ogien"})
    await E.show_raw([0] * 400)
    sprawdz(E._ostatnia_akcja is None, "show_raw czyści ostatnie play()")
    await E.graj("kropka")
    E.zakoncz_gre()
    await gra_skonczona(E)
    sprawdz(not E.running and E.showing == "off" and E.link.moc == [False], f"po grze bez starego efektu ({E.showing})")

    # turn_off w trakcie gry → gra stopnięta, bez przywracania
    E = P.CurtainEngine(hass, Lacze(), "gra 10")
    await E.set_color(30, 100)
    kolory = len(E.link.kolory)
    await E.graj("kropka")
    await po_wysylkach(len(WYSLANE) + 2)
    await E.turn_off()
    await asyncio.sleep(0.2)
    sprawdz(E.gra is None and E.showing == "off" and len(E.link.kolory) == kolory and E._przed_gra is None,
            "turn_off() w trakcie gry: gaśnie, kolor sprzed gry nie wraca")

    # Gra po grze zachowuje pierwotny stan (kolor)
    E = P.CurtainEngine(hass, Lacze(), "gra 11")
    await E.set_color(150, 100)
    await E.graj("kropka")
    await E.graj("kropka")
    E.zakoncz_gre()
    await gra_skonczona(E)
    sprawdz(E.showing == "color" and abs(E.link.kolory[-1][0] - 150) <= 1, "gra po grze: wraca kolor sprzed pierwszej")

    # dk.8: tryb przy starcie, strona przy wejściu
    E = P.CurtainEngine(hass, Lacze(), "gra 12")
    await E.graj("kropka_tryb", tryb="dwoje")
    sprawdz(E.gra.p["tryb"] == "dwoje", f"graj(tryb=dwoje) → parametr gry ({E.gra.p['tryb']})")
    sprawdz(E.gra_wejscie("a", True, 2) and E.gra.wejscia[-1] == ("a", True, 2), "gra_wejscie ze stroną 2 dociera do gry")
    sprawdz(E.gra_wejscie("a", False) and E.gra.wejscia[-1] == ("a", False, 1), "gra_wejscie bez strony = strona 1")
    await E.graj("kropka_tryb")
    sprawdz(E.gra.p["tryb"] == "komputer", f"graj() bez trybu → domyślny tryb gry ({E.gra.p['tryb']})")
    await E.graj("kropka", tryb="dwoje")
    sprawdz(E.gra is not None and "tryb" not in E.gra.p, "tryb dla gry bez trybu jest pomijany")
    await E.stop()

    P.async_dispatcher_send = stary_disp


async def test_menu(hass) -> None:
    """dk.10: menu na kurtynie – wybór włącza grę od razu (origin menu), `_przed_gra` sprzed menu zostaje i po końcu
    gry wraca stan sprzed menu; B i bezczynność przywracają od razu; ostatnia gra do `przy_starcie` (bez menu);
    poziom i tempo ostatniej tej gry albo normalny / 100; `przy_koncu` z fabryki silnika."""
    E = P.CurtainEngine(hass, Lacze(), "menu 1")
    starty: list = []
    fabryka: list = []
    E.przy_starcie = starty.append
    E.przy_koncu_dla = lambda gra, poziom: (fabryka.append((gra, poziom)), (lambda w, g: False))[1]
    await E.set_color(60, 100)
    await E.menu({"gra": "kropka_tryb", "tryb": "dwoje", "poziom": "latwy", "tempo": 150})
    sprawdz(E.gra is not None and E.gra.id == "menu" and E.status["origin"] == "menu" and starty == [],
            f"menu: gra „menu”, origin menu, bez przy_starcie ({E.status['origin']}, {starty})")
    sprawdz(E.gra.kafle[E.gra.kafel] == ("kropka_tryb", "dwoje"), "menu: zaznaczona ostatnia gra z trybem")
    przed = dict(E._przed_gra or {})
    sprawdz(przed.get("typ") == "color", f"menu: zapamiętany kolor sprzed menu ({przed})")
    await wcisnij(E, "a")
    sprawdz(await czekaj_az(lambda: E.gra is not None and E.gra.id == "kropka_tryb"), "menu: A włącza grę od razu")
    g = E.gra
    sprawdz(E.status["origin"] == "menu" and g.p["tryb"] == "dwoje" and g.p["poziom"] == "latwy" and g.p["tempo"] == "150",
            f"gra z menu: origin menu, tryb kafla, poziom i tempo ostatniej ({E.status['origin']}, {g.p})")
    sprawdz(E._przed_gra == przed, f"gra z menu: _przed_gra sprzed menu zostaje ({E._przed_gra})")
    sprawdz(starty == [{"gra": "kropka_tryb", "poziom": "latwy", "tempo": 150, "tryb": "dwoje"}],
            f"przy_starcie: gra z menu, bez samego menu ({starty})")
    sprawdz(fabryka == [("kropka_tryb", "latwy")] and g.przy_koncu is not None, f"przy_koncu z fabryki ({fabryka})")
    sprawdz(E.link.kolory and len(E.link.kolory) == 1, "menu → gra: nic nie przywrócone po drodze")
    E.zakoncz_gre()
    await gra_skonczona(E)
    sprawdz(E.gra is None and E.showing == "color" and len(E.link.kolory) == 2 and abs(E.link.kolory[-1][0] - 60) <= 1,
            f"koniec gry z menu: wraca kolor sprzed menu ({E.showing}, {E.link.kolory})")

    # B: bez wyboru, kolor sprzed menu od razu
    E = P.CurtainEngine(hass, Lacze(), "menu 2")
    await E.set_color(90, 100)
    await E.menu()
    sprawdz(E.gra.kafel == 0, "menu bez ostatniej: pierwszy kafel")
    E.gra_wejscie("b", True)  # nie wcisnij(): po B menu się kończy i nie ma już klatek do czekania
    E.gra_wejscie("b", False)
    await gra_skonczona(E)
    sprawdz(E.gra is None and E.showing == "color" and abs(E.link.kolory[-1][0] - 90) <= 1,
            f"B w menu: wraca kolor sprzed menu ({E.showing})")

    # Inna gra niż ostatnia: normalny, 100; bez fabryki – bez rekordów
    E = P.CurtainEngine(hass, Lacze(), "menu 3")
    await E.menu({"gra": "waz", "poziom": "latwy", "tempo": 150})
    sprawdz(E.gra.kafel == 0, "ostatnia Wąż → pierwszy kafel")
    E.gra.kafel = E.gra.kafle.index(("kropka", None))
    await wcisnij(E, "start")
    sprawdz(await czekaj_az(lambda: E.gra is not None and E.gra.id == "kropka"), "Start w menu włącza grę")
    sprawdz(E.gra.p["poziom"] == "normalny" and E.gra.p["tempo"] == "100" and E.gra.przy_koncu is None,
            f"inna gra niż ostatnia: normalny, 100, bez rekordów ({E.gra.p})")
    await E.stop()

    # Wybór ze starego serialu (coś zaczęło się w międzyczasie) – nic
    E = P.CurtainEngine(hass, Lacze(), "menu 4")
    await E.menu()
    await E._z_menu(E.job_serial - 1, {"gra": "kropka", "tryb": None})
    sprawdz(E.gra is not None and E.gra.id == "menu", "wybór ze starego serialu nie włącza gry")
    await E.stop()

    # Bezczynność kończy menu i przywraca
    stara, P.GRA_BEZCZYNNOSC_S = P.GRA_BEZCZYNNOSC_S, 0.3
    E = P.CurtainEngine(hass, Lacze(), "menu 5")
    await E.set_color(30, 100)
    await E.menu()
    sprawdz(await czekaj_az(lambda: E.gra is None, 2.0), "menu: 2 min (tu 0,3 s) bez naciśnięcia kończy menu")
    await asyncio.sleep(0.15)
    sprawdz(E.showing == "color" and abs(E.link.kolory[-1][0] - 30) <= 1, "bezczynność menu → kolor sprzed menu")
    P.GRA_BEZCZYNNOSC_S = stara

    # Zwykła gra też do przy_starcie; błąd w przy_starcie nie zatrzymuje gry
    E = P.CurtainEngine(hass, Lacze(), "menu 6")
    starty.clear()
    E.przy_starcie = starty.append
    await E.graj("kropka", poziom="latwy", tempo=150)
    sprawdz(starty == [{"gra": "kropka", "poziom": "latwy", "tempo": 150, "tryb": None}], f"przy_starcie: graj() ({starty})")
    E.przy_starcie = lambda o: 1 / 0
    logging.disable(logging.CRITICAL)
    await E.graj("kropka")
    logging.disable(logging.NOTSET)
    sprawdz(E.gra is not None and E.gra.id == "kropka", "błąd w przy_starcie – gra rusza")
    await E.stop()


async def test_blokady(hass) -> None:
    """Dwa start() naraz przy trwającym zadaniu: na końcu działa dokładnie jedno zadanie (błąd podwójnego startu)."""
    E = P.CurtainEngine(hass, Lacze(), "blokada")
    zadania: dict[str, asyncio.Task] = {}

    def praca(nazwa: str):
        async def work() -> None:
            zadania[nazwa] = asyncio.current_task()
            await E.wait(None)
        return work

    await E.start("0", praca("0"))
    await asyncio.gather(E.start("a", praca("a")), E.start("b", praca("b")))
    await asyncio.sleep(0.05)
    zywe = [n for n, z in zadania.items() if not z.done()]
    sprawdz(zywe == ["b"] and E._task is zadania["b"], f"dwa start() naraz: działa jedno zadanie ({zywe})")
    await E.stop()

    # Gra startuje, gdy kolor (pod blokadą) jeszcze się wysyła: po grze wraca ten kolor, nie stary efekt
    E = P.CurtainEngine(hass, Lacze(), "blokada kolor")
    await E.play({"type": "effect", "effect": "dlugi"})
    wolno = asyncio.Event()
    stary_kolor = E.link.set_color

    async def wolny_kolor(h, sat, b):
        await wolno.wait()
        await stary_kolor(h, sat, b)

    E.link.set_color = wolny_kolor
    t_kolor = asyncio.ensure_future(E.set_color(120, 100))
    await asyncio.sleep(0.05)
    t_gra = asyncio.ensure_future(E.graj("kropka"))
    await asyncio.sleep(0.01)
    wolno.set()
    await t_kolor
    await t_gra
    E.link.set_color = stary_kolor
    sprawdz(E.gra is not None and (E._przed_gra or {}).get("typ") == "color",
            f"gra po kolorze w trakcie wysyłki: zapamiętany kolor ({(E._przed_gra or {}).get('typ')})")
    E.zakoncz_gre()
    await gra_skonczona(E)
    sprawdz(E.showing == "color" and len(E.link.kolory) == 2, f"po grze wraca kolor ({E.showing}, {E.link.kolory})")
    await E.stop()

    # play() czeka w stop(), w tym czasie graj(): po grze wraca efekt z play(), nie pustka
    E = P.CurtainEngine(hass, Lacze(), "blokada play")
    await E.play({"type": "effect", "effect": "dlugi"})
    await asyncio.sleep(0.03)
    t_play = asyncio.ensure_future(E.play({"type": "effect", "effect": "inny"}))
    await asyncio.sleep(0)
    t_gra = asyncio.ensure_future(E.graj("kropka"))
    await asyncio.sleep(0)  # graj() doszedł do start() i czeka na blokadę (play() w stop())
    sprawdz(E.gra_zajmuje and E.gra is None, "graj() czeka na blokadę: harmonogram już widzi grę (gra_zajmuje)")
    await t_play
    await t_gra
    sprawdz(E.gra is not None and (E._przed_gra or {}).get("action", {}).get("effect") == "inny",
            f"gra po play() w stop(): zapamiętany efekt z play() ({E._przed_gra})")
    E.zakoncz_gre()
    await gra_skonczona(E)
    sprawdz(E.running and E.status["job"] == "effect inny" and not E.gra_zajmuje,
            f"po grze wraca efekt „inny” ({E.status['job']})")
    await E.stop()


async def test_harmonogramu(hass) -> None:
    """Harmonogram nie przerywa gry: tick przy trwającej grze nie woła play, po grze – woła."""
    graja: list = []

    async def play(action, **kw):
        graja.append(action)
        return 1

    silnik = types.SimpleNamespace(address="AA", gra_zajmuje=True, job_serial=0, running=False, status={}, name="k",
                                   play=play)
    sys.modules["cs_kopia"].engines = lambda h: {"AA": silnik}
    sch = S.Scheduler(hass)
    sch.config = {"enabled": True, "rules": [], "fallback": {"type": "effect", "effect": "ogien"}}
    await sch.tick()
    sprawdz(graja == [], "harmonogram: tick przy trwającej grze nie woła play")
    silnik.gra_zajmuje = False
    await sch.tick()
    sprawdz(len(graja) == 1, "harmonogram: pierwszy tick po grze stosuje regułę")
    sch._applied = {"AA": {"key": "x"}, "BB": {"key": "y"}}
    sys.modules["cs_kopia"].engines = lambda h: {}
    await sch.resume("AA")
    sprawdz(set(sch._applied) == {"BB"}, f"resume(adres): tylko ta kurtyna od nowa ({set(sch._applied)})")


async def po_wysylkach(n: int) -> None:
    while len(WYSLANE) < n:
        await asyncio.sleep(0.005)


async def main() -> None:
    hass = Hass()

    # F1: Stop przerywa eksperyment przed następną klatką
    E = P.CurtainEngine(hass, Lacze(), "kurtyna")
    WYSLANE.clear()
    zad = asyncio.create_task(E.experiment("pauses", frames=10))
    await po_wysylkach(2)
    await E.stop()  # = button.curtain_studio_stop
    w = await asyncio.wait_for(zad, 2)
    sprawdz(w["stopped"] and 2 <= w["frames"] < 10, f"Stop przerywa eksperyment ({w['frames']} z 10 klatek)")
    sprawdz(E.status["state"] == "idle" and not E._test_lock.locked(), "po przerwaniu: stan idle, blokada wolna")

    # F1: speed_test tak samo
    WYSLANE.clear()
    zad = asyncio.create_task(E.speed_test(profile="fast", frames=10))
    await po_wysylkach(2)
    await E.stop()
    w = await asyncio.wait_for(zad, 2)
    sprawdz(w["stopped"] and w["frames"] < 10, f"Stop przerywa speed_test ({w['frames']} z 10)")

    # F1: nowe zadanie przejmuje kurtynę – eksperyment kończy się, stan zadania zostaje
    WYSLANE.clear()
    zad = asyncio.create_task(E.experiment("pauses", frames=10))
    await po_wysylkach(2)

    async def praca() -> None:
        await E.wait(None)  # trzyma obraz do zatrzymania

    await E.start("choinka", praca)
    w = await asyncio.wait_for(zad, 2)
    sprawdz(w["stopped"], "nowe zadanie przerywa eksperyment")
    sprawdz(E.status["state"] == "playing" and E.status["job"] == "choinka",
            f"stan nowego zadania nie nadpisany ({E.status['state']}, {E.status['job']})")
    await E.stop()

    # F1: eksperyment bez przerwania dochodzi do końca
    WYSLANE.clear()
    w = await E.experiment("pauses", frames=3)
    sprawdz(not w["stopped"] and w["frames"] == 3 and w["avg_s"] is not None, "bez Stop: wszystkie klatki i czasy")

    # F3: po two_slot jasność i kalibracja nie przerysowują (dawniej ValueError 'native')
    await E.experiment("two_slot", frame_a=[30] * 400, frame_b=[254] * 400)
    n = len(WYSLANE)
    try:
        await E.set_brightness(40)
        await E.refresh_calibration()
        ok = True
    except ValueError as err:
        ok = False
        print("      ", err)
    sprawdz(ok and len(WYSLANE) == n, "two_slot: jasność i nowa tabela bez błędu i bez nadpisania animacji")
    sprawdz(E.showing == "animation", f"two_slot: showing = animation ({E.showing})")

    # F5: nowa tabela W = pełny obraz, także gdy zmieniła się w trakcie wysyłki
    E2 = P.CurtainEngine(hass, Lacze(), "kurtyna 2")
    WYSLANE.clear()
    await E2.send([30] * 400)
    await E2.send([30] * 399 + [60])
    sprawdz([x["delta"] for x in WYSLANE] == [False, True], "start: pełny, potem delta")
    K.AKTYWNA.ustaw(K.PUNKTY_HIPOTEZA)
    await E2.send([30] * 398 + [60, 60])
    sprawdz(WYSLANE[-1]["delta"] is False, "nowa tabela przed wysyłką → pełny obraz")
    await E2.send([30] * 397 + [60] * 3)
    sprawdz(WYSLANE[-1]["delta"] is True, "ta sama tabela → znowu delta")
    W_DRODZE.append(lambda: K.AKTYWNA.ustaw(K.PUNKTY_NEUTRALNE))  # tabela zmienia się, gdy klatka jest w drodze
    await E2.send([30] * 396 + [60] * 4)
    await E2.send([30] * 395 + [60] * 5)
    sprawdz(WYSLANE[-1]["delta"] is False, "tabela zmieniona w trakcie wysyłki → następny obraz pełny")
    E2._full_next = True
    await E2.send([0] * 400, raw=True)
    await E2.send([0] * 399 + [2], raw=True)
    sprawdz(WYSLANE[-1]["delta"] is True and WYSLANE[-1]["raw"], "surowe bajty: delta jak dawniej")

    # F6: kolor jednolity – odcień zamierzony i ponowne wysłanie przez nowe ustawienie
    E3 = P.CurtainEngine(hass, Lacze(), "kurtyna 3")
    K.AKTYWNA.ustaw(K.PUNKTY_HIPOTEZA, True)
    await E3.set_color(60, 100)  # żółty zamierzony → 36° na diodzie
    sprawdz(E3.link.kolory[-1][0] == 36, f"solid: 60° → {E3.link.kolory[-1][0]}° na diodzie")
    kolor = E3.intended_colour()
    sprawdz(kolor is not None and abs(kolor[0] - 60) <= 1, f"intended_colour: {kolor}")
    K.AKTYWNA.ustaw(K.PUNKTY_NEUTRALNE, False)
    await E3.refresh_calibration(kolor)
    sprawdz(abs(E3.link.kolory[-1][0] - 60) <= 1, f"po wyłączeniu solid kolor wysłany ponownie ({E3.link.kolory[-1][0]}°)")

    # dk.5: pełny obraz co FULL_EVERY klatek (200 – rzadziej szarpie animację), nie częściej
    sprawdz(P.FULL_EVERY == 200, f"FULL_EVERY = {P.FULL_EVERY}")
    stary_full, P.FULL_EVERY = P.FULL_EVERY, 5
    E4 = P.CurtainEngine(hass, Lacze(), "kurtyna 4")
    WYSLANE.clear()
    for n in range(8):
        await E4.send([30] * (400 - n) + [60] * n)
    P.FULL_EVERY = stary_full
    sprawdz([x["delta"] for x in WYSLANE] == [False, True, True, True, True, True, False, True],
            f"pełny na starcie, potem po {5} deltach znowu pełny ({[x['delta'] for x in WYSLANE]})")

    # dk.5: encje (recorder) dostają liczby klatek najwyżej raz na sekundę, panel przy każdej klatce;
    # fps = klatki z ostatniej sekundy
    zegar = [1000.0]
    sygnaly: list = []
    stary_mono, stary_disp = P.monotonic, P.async_dispatcher_send
    P.monotonic = lambda: zegar[0]
    P.async_dispatcher_send = lambda *a, **k: sygnaly.append(a)
    E5 = P.CurtainEngine(hass, Lacze(), "kurtyna 5")
    panel: list = []
    E5.add_listener(lambda: panel.append(1))
    E5._task = asyncio.get_running_loop().create_future()  # udaje trwające zadanie (running)
    for n in range(21):  # 21 klatek co 0,1 s = 2 s
        await E5.send([30] * (400 - n) + [60] * n)
        zegar[0] += 0.1
    sprawdz(len(panel) == 21, f"panel: każda klatka ({len(panel)})")
    sprawdz(2 <= len(sygnaly) <= 3, f"encje: najwyżej raz na sekundę ({len(sygnaly)} sygnały na 2 s)")
    sprawdz(abs(E5.status["fps"] - 10) < 0.6, f"fps z ostatniej sekundy ≈ 10 ({E5.status['fps']})")
    zegar[0] += 0.75  # jedna klatka utknęła (0,85 s zamiast 0,1)
    await E5.send([60] * 400)
    sprawdz(E5.status["fps"] < 4, f"utknięta klatka widać w fps ({E5.status['fps']})")
    n = len(sygnaly)
    E5._changed(state="idle")
    sprawdz(len(sygnaly) == n + 1, "zmiana stanu idzie do encji od razu")
    E5._task.cancel()
    P.monotonic, P.async_dispatcher_send = stary_mono, stary_disp

    await test_blokady(hass)
    await testy_gier(hass)
    await test_menu(hass)
    await test_harmonogramu(hass)


asyncio.run(main())
K.AKTYWNA.ustaw(K.PUNKTY_NEUTRALNE, False)
print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
