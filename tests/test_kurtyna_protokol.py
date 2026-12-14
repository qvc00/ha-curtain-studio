"""Test protokołu i transportu kurtyny (faza 3C): bajty D0/D7/DC/DA ze slotem, upload_frame z atrapą łącza – bez HA.

`transport.py` importuje `ble.py` (bleak, homeassistant), więc podstawiamy atrapę modułu `ble`; łącze to obiekt,
który zapisuje wysłane wiadomości. Pauzy profilu = 0, poza sprawdzeniem tempa z acków.

    python3 tests/test_kurtyna_protokol.py
"""

from __future__ import annotations

import asyncio
import sys
import time
import types
from contextlib import asynccontextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kurtyna_cs import modul  # noqa: E402

proto = modul("protocol")
atrapa_ble = types.ModuleType("cs_kopia.ble")
atrapa_ble.CurtainLink = object
sys.modules["cs_kopia.ble"] = atrapa_ble
T = modul("transport")
K = modul("calibration")
BLEDY: list[str] = []


def sprawdz(warunek: bool, opis: str) -> None:
    print(("OK    " if warunek else "BŁĄD  ") + opis)
    if not warunek:
        BLEDY.append(opis)


# --- bajty z hello_fairy_ble animation_protocol.py ---
oczek = {
    "D0(05,64,64,07)": (proto.d0_anim(0x07), "aad0040564640752"),
    "D0(05,64,64,00)": (proto.d0_anim(0x00), "aad004056464004b"),
    "D0(05,64,64,02)": (proto.d0_anim(0x02), "aad004056464024d"),
    "D7(1,0)": (proto.d7(1, 0), "aad702010084"),
    "D7(1,2)": (proto.d7(1, 2), "aad702010286"),
    "D7(2,0)": (proto.d7(2, 0), "aad702020085"),
    "D7(2,2)": (proto.d7(2, 2), "aad702020287"),
    "DC(00)": (proto.dc(0), "aadc010087"),
}
for nazwa, (bajty, hexy) in oczek.items():
    sprawdz(bajty.hex() == hexy, f"{nazwa} = {hexy} ({bajty.hex()})")
pelny = proto.whole_frame([30] * 400)
da1 = list(proto.pixel_messages(pelny))
da2 = list(proto.pixel_messages(pelny, slot=2))
sprawdz([len(m) for m in da1] == [242] * 5 + [20], "pełny obraz = 5 × 242 + 20 bajtów (jak HFB)")
sprawdz(all(m[3] == 1 for m in da1) and all(m[3] == 2 for m in da2), "bajt slotu w DA: domyślnie 1, slot=2 → 2")
sprawdz(all(proto.valid(m) for m in da2), "DA ze slotem 2 mają poprawną sumę kontrolną")
sprawdz(proto.is_ack(bytes.fromhex("aada0084")) == 0xDA, "ack DA rozpoznany")


# --- upload_frame z atrapą łącza ---
class Lacze:
    def __init__(self, ack_po: set[int] | None = None) -> None:
        self.wyslane: list[bytes] = []
        self.state: dict = {}
        self.ack_po = ack_po or set()
        self.tap = None

    @asynccontextmanager
    async def session(self, pictures: bool = False):
        yield self

    async def ensure_on(self) -> None:
        pass

    async def send(self, m: bytes) -> None:
        self.wyslane.append(m)
        if m[1] in self.ack_po and self.tap is not None:
            asyncio.get_running_loop().call_soon(self.tap, proto.frame(m[1]))


ZERO = {"init": 0, "draw": 0, "packet": 0, "process": 0, "commit": 0, "show": 0}


def kolory_da(wyslane: list[bytes]) -> list[int]:
    out = []
    for m in wyslane:
        if m[1] == proto.CMD_PIXELS:
            p = m[4:-1]
            out += [p[i + 2] for i in range(0, len(p), 3)]
    return out


def kroki(wyslane: list[bytes]) -> list[str]:
    return [("DA" if m[1] == proto.CMD_PIXELS else f"D0:{m[-2]:02x}") for m in wyslane]


async def scenariusze() -> None:
    poprzedni = [254] * 400
    nowy = list(poprzedni)
    nowy[5], nowy[6] = 30, 15

    K.AKTYWNA.ustaw(K.PUNKTY_HIPOTEZA)
    try:
        l = Lacze()
        await T.upload_frame(l, nowy, profile=ZERO, previous=poprzedni, delta=True)
        sprawdz(sorted(kolory_da(l.wyslane)) == [9, 18], f"delta liczona na zamierzonych, W na wyjściu ({kolory_da(l.wyslane)})")
        sprawdz(kroki(l.wyslane) == ["D0:00", "DA", "D0:04", "D0:01"], f"delta: DRAW, DA, COMMIT, SHOW ({kroki(l.wyslane)})")
        l = Lacze()
        await T.upload_frame(l, nowy, profile=ZERO, previous=poprzedni, delta=True, raw=True)
        sprawdz(sorted(kolory_da(l.wyslane)) == [15, 30], "raw=True: bajty bez W")
        l = Lacze()
        await T.upload_frame(l, [30] * 400, profile=ZERO, clear=True)
        sprawdz(kroki(l.wyslane)[0] == "D0:03" and set(kolory_da(l.wyslane)) == {18}, "pełny obraz: CLEAR i W na wszystkich")
    finally:
        K.AKTYWNA.ustaw(K.PUNKTY_NEUTRALNE)
    l = Lacze()
    await T.upload_frame(l, nowy, profile=ZERO, previous=poprzedni, delta=True)
    sprawdz(sorted(kolory_da(l.wyslane)) == [15, 30], "tabela neutralna: bez zmian")

    l = Lacze()
    await T.upload_frame(l, nowy, profile=ZERO, previous=poprzedni, delta=True, commit=False)
    sprawdz(kroki(l.wyslane) == ["D0:00", "DA"], f"commit=False: bez COMMIT i SHOW ({kroki(l.wyslane)})")
    for jasnosc, opis in ((30, "pełny obraz"), (7, "delta")):
        l = Lacze()
        if opis == "delta":
            await T.upload_frame(l, nowy, profile=ZERO, previous=poprzedni, delta=True, brightness=jasnosc)
        else:
            await T.upload_frame(l, nowy, profile=ZERO, clear=True, brightness=jasnosc)
        d0 = [m for m in l.wyslane if m[1] == proto.CMD_PICTURE]
        sprawdz(len(d0) >= 3 and all(m[4] == jasnosc for m in d0),
                f"{opis}: jasność {jasnosc} w każdym D0, też CLEAR/DRAW/COMMIT ({[m[4] for m in d0]})")
    sprawdz(proto.picture_step(proto.DRAW).hex() == "aad00400646400" + proto.picture_step(proto.DRAW).hex()[-2:],
            "picture_step bez jasności = dawne D0 00 64 64 00")
    l = Lacze()
    r = await T.upload_frame(l, list(poprzedni), profile=ZERO, previous=poprzedni, delta=True)
    sprawdz(l.wyslane == [] and r.packets == 0, "delta bez zmian: nic nie idzie")

    # process_delta: pauza przetwarzania tylko dla delty
    wolny = {**ZERO, "process": 0.3, "process_delta": 0.0}
    t0 = time.monotonic()
    await T.upload_frame(Lacze(), nowy, profile=wolny, previous=poprzedni, delta=True)
    t_delta = time.monotonic() - t0
    t0 = time.monotonic()
    await T.upload_frame(Lacze(), nowy, profile=wolny, clear=False)
    t_pelny = time.monotonic() - t0
    sprawdz(t_delta < 0.1 <= 0.25 < t_pelny, f"process_delta 0 dla delty ({t_delta:.2f} s), pełny dalej 0,3 ({t_pelny:.2f} s)")

    # ack_pacing: zamiast 0,4 s po DA czeka na ack (przychodzi od razu)
    powolny = {**ZERO, "draw": 0.4, "packet": 0.4, "process": 0.4}
    l = Lacze(ack_po={proto.CMD_PIXELS, proto.CMD_PICTURE})
    tap = T.AckTap(pacing=True, log=True)
    l.tap = tap.received
    t0 = time.monotonic()
    await T.upload_frame(l, [30] * 400, profile=powolny, clear=False, tap=tap)
    t_ack = time.monotonic() - t0
    sprawdz(t_ack < 0.3, f"ack_pacing: acki skracają pauzy ({t_ack:.2f} s zamiast ≥ 2,8 s)")
    sprawdz(tap.acks.get("da") == 6 and tap.acks.get("d0") == 3, f"acki policzone: {tap.acks}")
    sprawdz(len(tap.events) == 9 and {e["po"] for e in tap.events} == {"d0", "da"}, f"ack_log: 9 zdarzeń z poleceniem ({len(tap.events)})")
    tap.close()
    # bez acka: pauza do limitu (jak dziś)
    l = Lacze()
    tap = T.AckTap(pacing=True)
    l.tap = tap.received
    t0 = time.monotonic()
    await T.upload_frame(l, nowy, profile={**ZERO, "process": 0.2}, previous=poprzedni, delta=True, tap=tap)
    sprawdz(0.18 <= time.monotonic() - t0 < 0.4, "ack_pacing bez acka: czeka stałą pauzę (limit)")
    sprawdz(all(not f.done() for fs in tap._waiting.values() for f in fs), "przed close() oczekiwania otwarte")
    tap.close()
    sprawdz(tap._waiting == {}, "close() sprząta oczekiwania")
    # spóźniony ack: zwalnia swój zapis (najstarszy), nie następny – inaczej pacing biegnie o wiadomość przed kurtyną
    tap = T.AckTap(pacing=True)
    ack_da = bytes.fromhex("aada0084")
    f1 = tap.sent(da1[0])
    await tap.wait(f1, 0.01)  # limit minął, ack jeszcze nie przyszedł
    f2 = tap.sent(da1[1])
    tap.received(ack_da)  # spóźniony ack wiadomości 1
    sprawdz(f1.done() and not f2.done(), "spóźniony ack zwalnia najstarszy zapis, następny dalej czeka (FIFO)")
    tap.received(ack_da)
    sprawdz(f2.done() and tap._waiting == {}, "drugi ack zwalnia drugi zapis, kolejka pusta")
    tap.close()

    # two_slot: kolejność z HFB
    l = Lacze()
    K.AKTYWNA.ustaw(K.PUNKTY_HIPOTEZA)
    try:
        await T.upload_two_slot(l, [30] * 400, [254] * 400, kind=1)
    finally:
        K.AKTYWNA.ustaw(K.PUNKTY_NEUTRALNE)
    hexy = [m.hex() for m in l.wyslane]
    sprawdz(hexy[:3] == ["aad0040564640752", "aad702010084", "aad004056464004b"], "two_slot: D0(07), D7(1,0), D0(00)")
    sprawdz(hexy[9:11] == ["aad702010286", "aad702020085"] and hexy[17] == "aad702020287", "two_slot: D7(1,2), D7(2,0) … D7(2,2)")
    sprawdz(hexy[18:] == ["aad004056464024d", proto.dc(1).hex()], "two_slot: D0(02), DC(kind)")
    sprawdz(len(hexy) == 20 and all(m[3] == 1 for m in l.wyslane[3:9]) and all(m[3] == 2 for m in l.wyslane[11:17]),
            "two_slot: 6 DA slot 1 i 6 DA slot 2")
    sprawdz(set(kolory_da(l.wyslane[3:9])) == {18}, "two_slot: W na obrazku A")


asyncio.run(scenariusze())
print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
