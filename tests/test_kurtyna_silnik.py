"""Test silnika kurtyny (`player.py`, poprawki z impl-review fazy 3) – bez HA, z atrapami.

Sprawdza: Stop przerywa eksperyment i `speed_test` przed następną klatką (F1), zadanie, które przejęło kurtynę,
zachowuje swój stan (F1), po `two_slot` zmiana jasności i kalibracji nie przerysowuje (F3), nowa tabela W wymusza
pełny obraz także wtedy, gdy klatka była w drodze (F5), kolor jednolity w odcieniu zamierzonym (F6); dk.5: pełny obraz
co FULL_EVERY klatek, liczby klatek do encji najwyżej raz na sekundę (panel co klatkę), fps z ostatniej sekundy.

`player.py` importuje homeassistant i `sources.py` (szablony HA), więc podstawiamy atrapy tych modułów, a wysyłkę
(`upload_frame`, `upload_two_slot`) zastępujemy funkcją, która zapisuje wywołania.

    python3 tests/test_kurtyna_silnik.py
"""

from __future__ import annotations

import asyncio
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kurtyna_cs import modul  # noqa: E402


def _atrapa(nazwa: str, **atrybuty) -> types.ModuleType:
    m = types.ModuleType(nazwa)
    m.__dict__.update(atrybuty)
    sys.modules[nazwa] = m
    return m


class CurtainLinkError(Exception):
    pass


_atrapa("homeassistant")
_atrapa("homeassistant.core", HomeAssistant=object, callback=lambda f: f)
_atrapa("homeassistant.helpers")
_atrapa("homeassistant.helpers.dispatcher", async_dispatcher_send=lambda *a, **k: None)
_atrapa("homeassistant.util", dt=types.SimpleNamespace(utcnow=lambda: datetime.now(timezone.utc)))
_atrapa("homeassistant.util.dt", utcnow=lambda: datetime.now(timezone.utc))
_atrapa("cs_kopia.ble", CurtainLink=object, CurtainLinkError=CurtainLinkError)
_atrapa("cs_kopia.sources", Show=object, action_source=None, library=None)

C = modul("const")
K = modul("calibration")
T = modul("transport")
P = modul("player")
BLEDY: list[str] = []


def sprawdz(warunek: bool, opis: str) -> None:
    print(("OK    " if warunek else "BŁĄD  ") + opis)
    if not warunek:
        BLEDY.append(opis)


class Hass:
    def async_create_background_task(self, coro, name=None):
        return asyncio.get_running_loop().create_task(coro)


class Lacze:
    address = "AA:BB:CC:DD:EE:FF"
    available = True

    def __init__(self) -> None:
        self.state: dict = {}
        self.kolory: list[tuple[float, float]] = []

    def add_listener(self, cb) -> None:
        pass

    async def set_color(self, hue: float, saturation: float, brightness: float) -> None:
        self.kolory.append((hue, saturation))
        self.state.update(mode=1, hue=round(hue), saturation=saturation)


WYSLANE: list[dict] = []
W_DRODZE: list = []  # funkcje wołane w trakcie najbliższej wysyłki (np. zmiana tabeli)


async def falszywy_upload(link, frame, *, profile=None, movement="still", speed=50, brightness=100, previous=None,
                          delta=False, clear=True, raw=False, commit=True, tap=None):
    if movement not in C.MOVEMENTS:
        raise ValueError(f"unknown movement {movement!r}")
    WYSLANE.append({"delta": delta, "raw": raw, "movement": movement})
    await asyncio.sleep(0.02)
    while W_DRODZE:
        W_DRODZE.pop(0)()
    return T.UploadResult(0.02, 6, delta)


async def falszywy_two_slot(link, a, b, *, kind=0, raw=False):
    WYSLANE.append({"two_slot": True})
    return T.UploadResult(0.02, 20, False)


P.upload_frame = falszywy_upload
P.upload_two_slot = falszywy_two_slot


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


asyncio.run(main())
K.AKTYWNA.ustaw(K.PUNKTY_NEUTRALNE, False)
print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
