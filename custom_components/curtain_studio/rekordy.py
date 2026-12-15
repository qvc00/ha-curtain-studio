"""Rekordy gier i lista graczy (qvc00 fork, 2.3.0+dk.6) – czysta logika, bez Home Assistanta.

Zapis do `.storage/curtain_studio.gry` robi `__init__.py` (Store, zapis z opóźnieniem). Rekord jest osobny dla każdej
gry, poziomu i gracza; gra bez wybranego gracza zapisuje się pod „Gość”. Usunięcie gracza z listy zostawia jego rekordy.

Format danych: {"wersja": 1, "gracze": [imię…], "rekordy": {gra: {poziom: {gracz: {"wynik": n, "kiedy": "RRRR-MM-DD"}}}}}
"""

from __future__ import annotations

import copy
from typing import Any

GOSC = "Gość"
MAX_GRACZY = 10
MAX_IMIE = 20


class Rekordy:
    def __init__(self, dane: dict[str, Any] | None = None) -> None:
        dane = dane if isinstance(dane, dict) else {}
        self._gracze: list[str] = []
        for imie in dane.get("gracze") or []:
            if isinstance(imie, str) and imie.strip() and len(self._gracze) < MAX_GRACZY:
                self._gracze.append(imie.strip()[:MAX_IMIE])
        self._rekordy: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
        for gra, poziomy in (dane.get("rekordy") or {}).items():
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
        gracz = (gracz or "").strip() or GOSC
        miejsce = self._rekordy.setdefault(gra, {}).setdefault(poziom, {})
        stary = miejsce.get(gracz)
        if stary is not None and wynik <= stary["wynik"]:
            return False
        miejsce[gracz] = {"wynik": wynik, "kiedy": kiedy}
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
        return {"wersja": 1, "gracze": list(self._gracze), "rekordy": copy.deepcopy(self._rekordy)}
