"""Websocket API for the "Gry" panel (qvc00 fork, 2.3.0+dk.10): games, start, menu, buttons, end, player, records.

`gra/start` takes an optional `tryb` (Paletki: komputer / dwoje); `gra/wejscie` takes an optional `strona` (1 or 2,
default 1 – older panels send none), so two phones can each play one side of a two-player game.

`gra/menu` (dk.10) opens the games menu on the curtain when nothing plays – for an external pad hub (e.g. a service
reading Bluetooth pads that sends `gra/wejscie`): Start on a pad opens the menu, the pad picks the game.

Open to every signed-in user (only removing a player needs an admin). Buttons go through a synchronous command: no
event bus and no recorder rows, nothing runs in a new task. Game state reaches the panel through `gra/subscribe`
(dispatcher signal from the engine), never through the entity status.
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, SIGNAL_GRA, SIGNAL_REKORDY
from .gry import GRY, PRZYCISKI, lista_gier
from .rekordy import MAX_IMIE
from .ws import _engine, _guard

POZIOMY = ["latwy", "normalny"]
TEMPA = [100, 150]
TRYBY = ["komputer", "dwoje"]
STRONY = [1, 2]
CURTAIN = vol.Optional("curtain")
IMIE = vol.Any(None, vol.All(str, vol.Length(max=MAX_IMIE)))


def _rekordy(hass: HomeAssistant):
    return hass.data[DOMAIN]["rekordy"]


def _silnik(hass: HomeAssistant, connection, msg):
    """Engine of the message, or None after sending an error (for the synchronous commands)."""
    try:
        return _engine(hass, msg.get("curtain"))
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return None


def _paczka(hass: HomeAssistant, engine) -> dict:
    rekordy = _rekordy(hass)
    return {"stan": engine.stan_gry(), "gracze": rekordy.gracze(), "rekordy": rekordy.tabela()}


@websocket_api.websocket_command({vol.Required("type"): "curtain_studio/gra/lista", CURTAIN: vol.Any(str, None)})
@websocket_api.async_response
@_guard
async def ws_gra_lista(hass, connection, msg):
    return {"gry": lista_gier(), **_paczka(hass, _engine(hass, msg.get("curtain")))}


@websocket_api.websocket_command(
    {
        vol.Required("type"): "curtain_studio/gra/start",
        CURTAIN: vol.Any(str, None),
        vol.Required("gra"): str,
        vol.Optional("poziom", default="normalny"): vol.In(POZIOMY),
        vol.Optional("tempo", default=100): vol.All(vol.Coerce(int), vol.In(TEMPA)),
        vol.Optional("gracz"): IMIE,
        vol.Optional("tryb"): vol.In(TRYBY),
    }
)
@websocket_api.async_response
@_guard
async def ws_gra_start(hass, connection, msg):
    from . import przy_koncu_dla  # noqa: PLC0415

    cls = GRY.get(msg["gra"])
    if cls is not None and cls.ukryta:  # dk.10: the menu only through gra/menu (it checks for a running game)
        raise ValueError(f"{msg['gra']}: not a game to start, use gra/menu")
    engine = _engine(hass, msg.get("curtain"))
    serial = await engine.graj(
        msg["gra"],
        poziom=msg["poziom"],
        tempo=msg["tempo"],
        przy_koncu=przy_koncu_dla(hass, msg["gra"], msg["poziom"]),
        origin="page",
        gracz=msg.get("gracz") or None,
        tryb=msg.get("tryb"),
    )
    return {"serial": serial}


@websocket_api.websocket_command({vol.Required("type"): "curtain_studio/gra/menu", CURTAIN: vol.Any(str, None)})
@websocket_api.async_response
@_guard
async def ws_gra_menu(hass, connection, msg):
    """The games menu on the curtain, the last game's tile chosen; `{"trwa": true}` while a game (or the menu) is
    on or starting – nothing changes then."""
    engine = _engine(hass, msg.get("curtain"))
    if engine.gra_zajmuje:
        return {"trwa": True}
    return {"serial": await engine.menu(_rekordy(hass).ostatnia)}


@websocket_api.websocket_command(
    {
        vol.Required("type"): "curtain_studio/gra/wejscie",
        CURTAIN: vol.Any(str, None),
        vol.Required("przycisk"): vol.In(PRZYCISKI),
        vol.Required("wcisniety"): bool,
        vol.Optional("strona", default=1): vol.In(STRONY),
    }
)
@callback
def ws_gra_wejscie(hass, connection, msg) -> None:
    engine = _silnik(hass, connection, msg)
    if engine is not None:
        ok = engine.gra_wejscie(msg["przycisk"], msg["wcisniety"], msg.get("strona", 1))
        connection.send_result(msg["id"], {"ok": ok})


@websocket_api.websocket_command({vol.Required("type"): "curtain_studio/gra/zakoncz", CURTAIN: vol.Any(str, None)})
@callback
def ws_gra_zakoncz(hass, connection, msg) -> None:
    engine = _silnik(hass, connection, msg)
    if engine is not None:
        connection.send_result(msg["id"], {"ok": engine.zakoncz_gre()})


@websocket_api.websocket_command(
    {vol.Required("type"): "curtain_studio/gra/gracz", CURTAIN: vol.Any(str, None), vol.Required("gracz"): IMIE}
)
@callback
def ws_gra_gracz(hass, connection, msg) -> None:
    engine = _silnik(hass, connection, msg)
    if engine is not None:
        connection.send_result(msg["id"], {"ok": engine.gra_ustaw_gracza(msg["gracz"] or None)})


@websocket_api.websocket_command({vol.Required("type"): "curtain_studio/gra/subscribe", CURTAIN: vol.Any(str, None)})
@callback
def ws_gra_subscribe(hass, connection, msg) -> None:
    engine = _silnik(hass, connection, msg)
    if engine is None:
        return

    @callback
    def push(*_args) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], _paczka(hass, engine)))

    odpiecia = [
        async_dispatcher_connect(hass, SIGNAL_GRA.format(engine.address), push),
        async_dispatcher_connect(hass, SIGNAL_REKORDY, push),
    ]

    @callback
    def odepnij() -> None:
        for odpiecie in odpiecia:
            odpiecie()

    connection.subscriptions[msg["id"]] = odepnij
    connection.send_result(msg["id"])
    push()


@websocket_api.websocket_command(
    {vol.Required("type"): "curtain_studio/gra/gracz_dodaj", CURTAIN: vol.Any(str, None), vol.Required("imie"): str}
)
@websocket_api.async_response
@_guard
async def ws_gra_gracz_dodaj(hass, connection, msg):
    from . import zapisz_rekordy  # noqa: PLC0415

    _rekordy(hass).dodaj_gracza(msg["imie"])
    zapisz_rekordy(hass)
    return {"gracze": _rekordy(hass).gracze()}


@websocket_api.websocket_command(
    {vol.Required("type"): "curtain_studio/gra/gracz_usun", CURTAIN: vol.Any(str, None), vol.Required("imie"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
@_guard
async def ws_gra_gracz_usun(hass, connection, msg):
    from . import zapisz_rekordy  # noqa: PLC0415

    _rekordy(hass).usun_gracza(msg["imie"])
    zapisz_rekordy(hass)
    return {"gracze": _rekordy(hass).gracze()}


GRY_WS = (
    ws_gra_lista,
    ws_gra_start,
    ws_gra_menu,
    ws_gra_wejscie,
    ws_gra_zakoncz,
    ws_gra_gracz,
    ws_gra_subscribe,
    ws_gra_gracz_dodaj,
    ws_gra_gracz_usun,
)
