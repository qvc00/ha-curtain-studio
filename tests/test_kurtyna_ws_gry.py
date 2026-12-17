"""Test komend WebSocket panelu „Gry” (`ws_gry.py`, 2.3.0+dk.10) – offline, z atrapami HA.

Sprawdza: lista z grami, graczami i rekordami; start przekazuje poziom, tempo, gracza i `przy_koncu`; wejście,
zakończenie i gracz są synchroniczne i przy nieznanej kurtynie odpowiadają błędem; subskrypcja wysyła paczkę od razu,
przy sygnale gry i rekordów, a po zamknięciu odpina oba nasłuchy; dodanie gracza zapisuje, błąd = „invalid”; tylko
usunięcie gracza wymaga admina; dk.10: `gra/menu` bez gry otwiera menu z ostatnią grą,
przy grze odpowiada `trwa`. Walidacji schematów nie sprawdza (atrapa voluptuous) – to robi HA w fazie 8.

    python3 tests/test_kurtyna_ws_gry.py
"""

from __future__ import annotations

import asyncio
import importlib
import sys
import types
from functools import wraps
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kurtyna_cs import KATALOG  # noqa: E402

BLEDY: list[str] = []


def sprawdz(warunek: bool, opis: str) -> None:
    print(("OK    " if warunek else "BŁĄD  ") + opis)
    if not warunek:
        BLEDY.append(opis)


# ------------------------------------------------------------------ atrapy HA
def _mod(nazwa: str, **pola) -> types.ModuleType:
    m = types.ModuleType(nazwa)
    m.__dict__.update(pola)
    sys.modules[nazwa] = m
    return m


def _nic(*_a, **_k):
    return lambda *a, **k: None


_mod("voluptuous", Required=lambda *a, **k: a[0], Optional=lambda *a, **k: a[0], In=_nic, Any=_nic, All=_nic,
     Length=_nic, Coerce=_nic)


class ServiceValidationError(Exception):
    pass


def websocket_command(schema):
    def dekorator(f):
        f.typ = schema["type"]
        return f

    return dekorator


def require_admin(f):
    f.admin = True
    return f


SLUCHACZE: dict[str, list] = {}


def async_dispatcher_connect(_hass, sygnal, cel):
    SLUCHACZE.setdefault(sygnal, []).append(cel)
    return lambda: SLUCHACZE[sygnal].remove(cel)


def wyslij(sygnal, *args):
    for cel in list(SLUCHACZE.get(sygnal, [])):
        cel(*args)


_mod("homeassistant")
_mod("homeassistant.components")
_mod("homeassistant.components.websocket_api", websocket_command=websocket_command, async_response=lambda f: f,
     require_admin=require_admin, event_message=lambda i, p: {"id": i, "type": "event", "event": p})
sys.modules["homeassistant.components"].websocket_api = sys.modules["homeassistant.components.websocket_api"]
_mod("homeassistant.core", HomeAssistant=object, callback=lambda f: f)
_mod("homeassistant.exceptions", ServiceValidationError=ServiceValidationError)
_mod("homeassistant.helpers")
_mod("homeassistant.helpers.dispatcher", async_dispatcher_connect=async_dispatcher_connect)


def _guard(func):  # jak w ws.py
    @wraps(func)
    async def wrapper(hass, connection, msg) -> None:
        try:
            result = await func(hass, connection, msg)
        except (ValueError, ServiceValidationError, KeyError) as err:
            connection.send_error(msg["id"], "invalid", str(err).strip("'\""))
            return
        connection.send_result(msg["id"], result)

    return wrapper


def _engine(hass, curtain):
    pula = hass.data["curtain_studio"]["engines"]
    if not curtain:
        return next(iter(pula.values()))
    if curtain not in pula:
        raise ServiceValidationError(f"Unknown curtain {curtain!r}")
    return pula[curtain]


PAKIET = "cs_ws"
pakiet = types.ModuleType(PAKIET)
pakiet.__path__ = [str(KATALOG)]
sys.modules[PAKIET] = pakiet
_mod(f"{PAKIET}.ws", _engine=_engine, _guard=_guard)
ZAPISY: list[int] = []
pakiet.zapisz_rekordy = lambda hass: (ZAPISY.append(1), wyslij("curtain_studio_rekordy"))
pakiet.przy_koncu_dla = lambda hass, gra, poziom: ("przy_koncu", gra, poziom)
W = importlib.import_module(f"{PAKIET}.ws_gry")
R = importlib.import_module(f"{PAKIET}.rekordy")
C = importlib.import_module(f"{PAKIET}.const")


class Silnik:
    address = "AA:BB"

    def __init__(self) -> None:
        self.stan = None
        self.wejscia: list = []
        self.graj_args = None
        self.gracz = "-"
        self.strony: list = []
        self.menu_args: list = []

    def stan_gry(self):
        return self.stan

    @property
    def gra_zajmuje(self):
        return self.stan is not None

    async def menu(self, ostatnia=None):
        self.menu_args.append(ostatnia)
        return 8

    async def graj(self, gra, **kw):
        self.graj_args = (gra, kw)
        return 7

    def gra_wejscie(self, p, w, s=1):
        self.wejscia.append((p, w))
        self.strony.append(s)
        return self.stan is not None

    def zakoncz_gre(self):
        return self.stan is not None

    def gra_ustaw_gracza(self, g):
        self.gracz = g
        return True


class Polaczenie:
    def __init__(self) -> None:
        self.wyniki: dict = {}
        self.bledy: dict = {}
        self.zdarzenia: list = []
        self.subscriptions: dict = {}

    def send_result(self, i, wynik=None):
        self.wyniki[i] = wynik

    def send_error(self, i, kod, tekst):
        self.bledy[i] = (kod, tekst)

    def send_message(self, m):
        self.zdarzenia.append(m)


silnik = Silnik()
rek = R.Rekordy()
rek.dodaj_gracza("Gracz 1")
rek.zglos("waz", "normalny", "Gracz 1", 9, "2026-12-15")
hass = types.SimpleNamespace(data={"curtain_studio": {"engines": {"AA:BB": silnik}, "rekordy": rek}})
con = Polaczenie()


async def main() -> None:
    await W.ws_gra_lista(hass, con, {"id": 1})
    w = con.wyniki.get(1) or {}
    sprawdz([g["id"] for g in w.get("gry", []) if not g["ukryta"]] == ["waz", "cegly", "obrona", "pamiec", "paletki"]
            and [g["id"] for g in w["gry"] if g["ukryta"]] == ["menu"]
            and w["gracze"] == ["Gracz 1"] and w["rekordy"]["waz"]["normalny"][0]["wynik"] == 9 and w["stan"] is None,
            "lista: gry (menu ukryte), gracze, rekordy, stan None bez gry")
    rek.ustaw_ostatnia({"gra": "paletki", "poziom": "latwy", "tempo": 150, "tryb": "dwoje"})
    await W.ws_gra_menu(hass, con, {"id": 30})
    sprawdz(con.wyniki.get(30) == {"serial": 8} and silnik.menu_args == [
        {"gra": "paletki", "poziom": "latwy", "tempo": 150, "tryb": "dwoje"}], f"gra/menu bez gry: serial, ostatnia z rekordów "
                                                                               f"({con.wyniki.get(30)}, {silnik.menu_args})")
    await W.ws_gra_menu(hass, con, {"id": 31, "curtain": "XX"})
    sprawdz(con.bledy.get(31, ("",))[0] == "invalid", "gra/menu: nieznana kurtyna → invalid")
    await W.ws_gra_start(hass, con, {"id": 2, "gra": "obrona", "poziom": "latwy", "tempo": 150, "gracz": "Gracz 1"})
    sprawdz(con.wyniki.get(2) == {"serial": 7} and silnik.graj_args == ("obrona", {
        "poziom": "latwy", "tempo": 150, "przy_koncu": ("przy_koncu", "obrona", "latwy"), "origin": "page",
        "gracz": "Gracz 1", "tryb": None}), f"start: serial i parametry ({silnik.graj_args})")
    await W.ws_gra_start(hass, con, {"id": 21, "gra": "obrona", "poziom": "normalny", "tempo": 100, "tryb": "dwoje"})
    sprawdz(silnik.graj_args[1]["tryb"] == "dwoje", f"start: tryb przekazany ({silnik.graj_args[1]['tryb']})")
    await W.ws_gra_start(hass, con, {"id": 3, "gra": "waz", "poziom": "normalny", "tempo": 100, "gracz": ""})
    sprawdz(silnik.graj_args[1]["gracz"] is None, "start: pusty gracz = gość (None)")
    await W.ws_gra_start(hass, con, {"id": 4, "gra": "waz", "poziom": "normalny", "tempo": 100, "curtain": "XX"})
    sprawdz(con.bledy.get(4, ("",))[0] == "invalid", "start: nieznana kurtyna → invalid")
    przed = silnik.graj_args
    await W.ws_gra_start(hass, con, {"id": 23, "gra": "menu", "poziom": "normalny", "tempo": 100})
    sprawdz(con.bledy.get(23, ("",))[0] == "invalid" and silnik.graj_args is przed,
            f"start: ukryta gra (menu) → invalid, silnik nie startuje ({con.bledy.get(23)})")

    W.ws_gra_wejscie(hass, con, {"id": 5, "przycisk": "lewo", "wcisniety": True})
    sprawdz(con.wyniki.get(5) == {"ok": False} and silnik.wejscia == [("lewo", True)], "wejście bez gry → ok False")
    silnik.stan = {"gra": "waz", "faza": "gra", "wynik": 1}
    W.ws_gra_wejscie(hass, con, {"id": 6, "przycisk": "lewo", "wcisniety": False})
    W.ws_gra_wejscie(hass, con, {"id": 7, "przycisk": "lewo", "wcisniety": True, "curtain": "XX"})
    sprawdz(con.wyniki.get(6) == {"ok": True} and con.bledy.get(7, ("",))[0] == "invalid",
            "wejście w grze → ok True; nieznana kurtyna → invalid")
    sprawdz(silnik.strony == [1, 1], f"wejście bez strony → strona 1 ({silnik.strony})")
    W.ws_gra_wejscie(hass, con, {"id": 22, "przycisk": "gora", "wcisniety": True, "strona": 2})
    sprawdz(con.wyniki.get(22) == {"ok": True} and silnik.strony[-1] == 2, f"wejście ze stroną 2 ({silnik.strony})")
    await W.ws_gra_menu(hass, con, {"id": 32})
    sprawdz(con.wyniki.get(32) == {"trwa": True} and len(silnik.menu_args) == 1, "gra/menu przy trwającej grze → trwa")
    W.ws_gra_zakoncz(hass, con, {"id": 8})
    W.ws_gra_gracz(hass, con, {"id": 9, "gracz": None})
    sprawdz(con.wyniki.get(8) == {"ok": True} and con.wyniki.get(9) == {"ok": True} and silnik.gracz is None,
            "zakończ i gracz (None = gość)")
    sprawdz(not asyncio.iscoroutinefunction(W.ws_gra_wejscie) and not asyncio.iscoroutinefunction(W.ws_gra_gracz)
            and not asyncio.iscoroutinefunction(W.ws_gra_zakoncz), "wejście, gracz, zakończ – synchroniczne")

    W.ws_gra_subscribe(hass, con, {"id": 10})
    sprawdz(con.wyniki.get(10, "brak") is None and len(con.zdarzenia) == 1
            and con.zdarzenia[0]["event"]["stan"] == silnik.stan, "subskrypcja: wynik i paczka od razu")
    wyslij(C.SIGNAL_GRA.format("AA:BB"), {"wynik": 2})
    wyslij(C.SIGNAL_GRA.format("CC:DD"), {"wynik": 3})
    wyslij(C.SIGNAL_REKORDY)
    sprawdz(len(con.zdarzenia) == 3, f"subskrypcja: paczka przy sygnale tej gry i rekordów ({len(con.zdarzenia)})")
    con.subscriptions[10]()
    wyslij(C.SIGNAL_GRA.format("AA:BB"), None)
    wyslij(C.SIGNAL_REKORDY)
    sprawdz(len(con.zdarzenia) == 3 and not any(SLUCHACZE.values()), "po zamknięciu oba nasłuchy odpięte")

    await W.ws_gra_gracz_dodaj(hass, con, {"id": 11, "imie": "Gracz 2"})
    await W.ws_gra_gracz_dodaj(hass, con, {"id": 12, "imie": "gracz 2"})
    sprawdz(con.wyniki.get(11) == {"gracze": ["Gracz 1", "Gracz 2"]} and ZAPISY == [1]
            and con.bledy.get(12, ("",))[0] == "invalid", "dodanie gracza zapisuje; duplikat → invalid bez zapisu")
    await W.ws_gra_gracz_usun(hass, con, {"id": 13, "imie": "Gracz 2"})
    sprawdz(con.wyniki.get(13) == {"gracze": ["Gracz 1"]} and len(ZAPISY) == 2, "usunięcie gracza zapisuje")
    admin = [f.typ for f in W.GRY_WS if getattr(f, "admin", False)]
    sprawdz(admin == ["curtain_studio/gra/gracz_usun"] and len(W.GRY_WS) == 9
            and "curtain_studio/gra/menu" in [f.typ for f in W.GRY_WS],
            f"tylko usunięcie gracza wymaga admina ({admin})")


asyncio.run(main())
print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
