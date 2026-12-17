"""Rekordy gier, lista graczy i ostatnia gra (qvc00 fork, 2.3.0+dk.10) – czysta logika, bez Home Assistanta.

Zapis do `.storage/curtain_studio.gry` robi `__init__.py` (Store, zapis z opóźnieniem). Rekord jest osobny dla każdej
gry, poziomu i gracza; gra bez wybranego gracza zapisuje się pod „Gość”. Usunięcie gracza z listy zostawia jego rekordy.

Imię spoza listy graczy (np. z usługi play_game) liczy się jako „Gość” – nikt bez admina nie dopisze do tabeli imienia,
którego potem nie da się usunąć; w każdej grze i na każdym poziomie zostaje najwyżej MAX_WPISOW najlepszych wyników.

Ostatnia gra (dk.10): {gra, poziom, tempo, tryb} ostatniej włączonej gry poza menu – menu na kurtynie zaznacza jej
kafel i bierze jej poziom i tempo. Stary plik bez pola = brak ostatniej.

Format danych: {"wersja": 1, "gracze": [imię…], "rekordy": {gra: {poziom: {gracz: {"wynik": n, "kiedy": "RRRR-MM-DD"}}}},
"ostatnia": {"gra", "poziom", "tempo", "tryb"} | null}
"""

from __future__ import annotations

import copy
from typing import Any

GOSC = "Gość"
MAX_GRACZY = 10
MAX_IMIE = 20
MAX_WPISOW = 20
POZIOMY = ("latwy", "normalny")
TEMPA = (100, 150)


def _ostatnia(o: Any) -> dict[str, Any] | None:
    """Ostatnia gra z pliku albo z silnika; zepsuta = None, wartości spoza list = domyślne."""
    if not isinstance(o, dict) or not isinstance(o.get("gra"), str) or not o["gra"]:
        return None
    try:
        tempo = int(o.get("tempo") or 100)
    except (TypeError, ValueError):
        tempo = 100
    tryb = o.get("tryb")
    return {
        "gra": o["gra"],
        "poziom": o.get("poziom") if o.get("poziom") in POZIOMY else "normalny",
        "tempo": tempo if tempo in TEMPA else 100,
        "tryb": tryb if isinstance(tryb, str) and tryb else None,
    }


class Rekordy:
    def __init__(self, dane: dict[str, Any] | None = None) -> None:
        dane = dane if isinstance(dane, dict) else {}
        self._gracze: list[str] = []
        gracze = dane.get("gracze")
        for imie in gracze if isinstance(gracze, list) else []:
            if isinstance(imie, str) and imie.strip() and len(self._gracze) < MAX_GRACZY:
                self._gracze.append(imie.strip()[:MAX_IMIE])
        self._rekordy: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
        rekordy = dane.get("rekordy")
        for gra, poziomy in (rekordy if isinstance(rekordy, dict) else {}).items():
            if not isinstance(poziomy, dict):
                continue
            for poziom, gracze in poziomy.items():
                if not isinstance(gracze, dict):
                    continue
                for gracz, r in gracze.items():
                    try:
                        wpis = {"wynik": int(r["wynik"]), "kiedy": str(r.get("kiedy") or "")}
                    except (TypeError, ValueError, KeyError):
                        continue  # zepsuty wpis w pliku – pomijamy, reszta zostaje
                    self._rekordy.setdefault(str(gra), {}).setdefault(str(poziom), {})[str(gracz)] = wpis
        self.ostatnia: dict[str, Any] | None = _ostatnia(dane.get("ostatnia"))

    # ------------------------------------------------------------- ostatnia gra
    def ustaw_ostatnia(self, ostatnia: dict[str, Any]) -> bool:
        """Ostatnia włączona gra; True, gdy się zmieniła (wtedy zapis)."""
        nowa = _ostatnia(ostatnia)
        if nowa is None or nowa == self.ostatnia:
            return False
        self.ostatnia = nowa
        return True

    # ------------------------------------------------------------------ gracze
    def gracze(self) -> list[str]:
        return list(self._gracze)

    def dodaj_gracza(self, imie: str) -> None:
        imie = str(imie or "").strip()
        if not 1 <= len(imie) <= MAX_IMIE:
            raise ValueError(f"the name needs 1 to {MAX_IMIE} characters")
        if any(g.casefold() == imie.casefold() for g in self._gracze):
            raise ValueError(f"{imie} is already on the list")
        if len(self._gracze) >= MAX_GRACZY:
            raise ValueError(f"at most {MAX_GRACZY} players")
        self._gracze.append(imie)

    def usun_gracza(self, imie: str) -> None:
        """Gracz znika z listy; jego rekordy zostają w tabeli."""
        klucz = str(imie or "").strip().casefold()
        przed = len(self._gracze)
        self._gracze = [g for g in self._gracze if g.casefold() != klucz]
        if len(self._gracze) == przed:
            raise ValueError(f"no player {imie!r}")

    # ----------------------------------------------------------------- rekordy
    def zglos(self, gra: str, poziom: str, gracz: str | None, wynik: int, kiedy: str) -> bool:
        """Wynik partii; True (i zapis) przy nowym rekordzie tego gracza w tej grze i na tym poziomie."""
        wynik = int(wynik)
        if wynik <= 0:
            return False
        klucz = (gracz or "").strip().casefold()
        gracz = next((g for g in self._gracze if g.casefold() == klucz), GOSC)  # spoza listy = gość
        miejsce = self._rekordy.setdefault(gra, {}).setdefault(poziom, {})
        stary = miejsce.get(gracz)
        if stary is not None and wynik <= stary["wynik"]:
            return False
        miejsce[gracz] = {"wynik": wynik, "kiedy": kiedy}
        if len(miejsce) > MAX_WPISOW:  # the order of tabela(): the last one goes
            ostatni = sorted(miejsce, key=lambda g: (-miejsce[g]["wynik"], miejsce[g]["kiedy"], g))[-1]
            del miejsce[ostatni]
            return ostatni != gracz
        return True

    def tabela(self) -> dict[str, dict[str, list[dict[str, Any]]]]:
        """{gra: {poziom: [{"gracz", "wynik", "kiedy"}] od najlepszego}}."""
        return {
            gra: {
                poziom: sorted(
                    ({"gracz": g, **r} for g, r in gracze.items()), key=lambda w: (-w["wynik"], w["kiedy"], w["gracz"])
                )
                for poziom, gracze in poziomy.items()
            }
            for gra, poziomy in self._rekordy.items()
        }

    def dane(self) -> dict[str, Any]:
        """Kopia do zapisu w Store."""
        return {
            "wersja": 1,
            "gracze": list(self._gracze),
            "rekordy": copy.deepcopy(self._rekordy),
            "ostatnia": copy.deepcopy(self.ostatnia),
        }
