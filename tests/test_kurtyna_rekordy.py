"""Test rekordów gier i listy graczy (`rekordy.py`, 2.3.0+dk.10) – bez HA.

Sprawdza: dodanie gracza, duplikat (bez względu na wielkość liter), limit 10, za długie / puste imię; `zglos` – nowy
rekord, słabszy wynik, wynik 0, gość; `tabela` malejąco; `Rekordy(r.dane())` daje to samo; usunięcie gracza zostawia
jego rekordy; zepsuty plik nie psuje reszty; dk.10: ostatnia gra (zapis, odczyt, stary plik, zepsute wartości).

    python3 tests/test_kurtyna_rekordy.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kurtyna_cs import modul  # noqa: E402

R = modul("rekordy")
BLEDY: list[str] = []


def sprawdz(warunek: bool, opis: str) -> None:
    print(("OK    " if warunek else "BŁĄD  ") + opis)
    if not warunek:
        BLEDY.append(opis)


def blad(f) -> bool:
    try:
        f()
    except ValueError:
        return True
    return False


r = R.Rekordy()
sprawdz(r.gracze() == [] and r.tabela() == {}, "pusty plik: brak graczy i rekordów")
r.dodaj_gracza("  Gracz 1 ")
r.dodaj_gracza("Gracz 2")
sprawdz(r.gracze() == ["Gracz 1", "Gracz 2"], f"dodanie gracza (imię bez spacji na brzegach) {r.gracze()}")
sprawdz(blad(lambda: r.dodaj_gracza("gracz 1")), "duplikat bez względu na wielkość liter → ValueError")
sprawdz(blad(lambda: r.dodaj_gracza("")) and blad(lambda: r.dodaj_gracza("   ")), "puste imię → ValueError")
sprawdz(blad(lambda: r.dodaj_gracza("x" * 21)) and not blad(lambda: r.dodaj_gracza("y" * 20)), "imię 1–20 znaków")
for n in range(3, 10):
    r.dodaj_gracza(f"Gracz {n}")
sprawdz(len(r.gracze()) == 10 and blad(lambda: r.dodaj_gracza("Gracz 11")), "najwyżej 10 graczy")

sprawdz(r.zglos("waz", "normalny", "Gracz 1", 12, "2026-12-15"), "pierwszy wynik = rekord")
sprawdz(not r.zglos("waz", "normalny", "Gracz 1", 12, "2026-12-16"), "ten sam wynik to nie nowy rekord")
sprawdz(not r.zglos("waz", "normalny", "Gracz 1", 7, "2026-12-16"), "słabszy wynik to nie rekord")
sprawdz(r.zglos("waz", "normalny", "Gracz 1", 15, "2026-12-16"), "lepszy wynik = nowy rekord")
sprawdz(not r.zglos("waz", "normalny", "Gracz 2", 0, "2026-12-16"), "wynik 0 nie jest rekordem")
sprawdz(r.zglos("waz", "normalny", None, 3, "2026-12-16") and r.zglos("waz", "latwy", "Gracz 2", 20, "2026-12-16"),
        "gość (bez gracza) i inny poziom – osobne rekordy")
sprawdz(r.zglos("waz", "normalny", "Gracz 2", 9, "2026-12-16"), "inny gracz – własny rekord")
t = r.tabela()
sprawdz([w["gracz"] for w in t["waz"]["normalny"]] == ["Gracz 1", "Gracz 2", R.GOSC]
        and t["waz"]["normalny"][0] == {"gracz": "Gracz 1", "wynik": 15, "kiedy": "2026-12-16"},
        f"tabela malejąco ({t['waz']['normalny']})")
sprawdz(t["waz"]["latwy"][0]["wynik"] == 20 and "cegly" not in t, "tabela: poziomy osobno, gry bez wyników nie ma")

kopia = R.Rekordy(json.loads(json.dumps(r.dane())))
sprawdz(kopia.dane() == r.dane() and kopia.tabela() == r.tabela() and kopia.gracze() == r.gracze(),
        "Rekordy(r.dane()) po JSON daje to samo")
sprawdz(r.dane()["wersja"] == 1 and r.dane() is not r.dane(), "dane(): wersja 1, kopia")

r.usun_gracza("gracz 2")
sprawdz("Gracz 2" not in r.gracze() and any(w["gracz"] == "Gracz 2" for w in r.tabela()["waz"]["normalny"]),
        "usunięcie gracza: znika z listy, rekordy zostają")
sprawdz(blad(lambda: r.usun_gracza("Nie Ma")), "usunięcie nieznanego → ValueError")

zepsute = R.Rekordy({"gracze": ["A", 5, "", "B"], "rekordy": {"waz": {"normalny": {"A": {"wynik": "x"}, "B": {"wynik": 4}},
                                                                    "latwy": "zle"}, "cegly": None}})
sprawdz(zepsute.gracze() == ["A", "B"] and zepsute.tabela() == {"waz": {"normalny": [{"gracz": "B", "wynik": 4, "kiedy": ""}]}},
        f"zepsute wpisy pominięte, reszta zostaje ({zepsute.tabela()})")
sprawdz(R.Rekordy("nie słownik").gracze() == [], "plik nie-słownik = pusto")
sprawdz(R.Rekordy({"gracze": 5, "rekordy": [1]}).tabela() == {} and R.Rekordy({"gracze": 5}).gracze() == [],
        "zły typ list w pliku = pusto, bez wyjątku")

r = R.Rekordy()
r.dodaj_gracza("Gracz 1")
sprawdz(r.zglos("cegly", "normalny", "Ktoś Obcy", 5, "2026-12-15")
        and [w["gracz"] for w in r.tabela()["cegly"]["normalny"]] == [R.GOSC], "imię spoza listy graczy = Gość")
sprawdz(r.zglos("cegly", "normalny", "gracz 1", 6, "2026-12-15")
        and r.tabela()["cegly"]["normalny"][0]["gracz"] == "Gracz 1", "imię z listy bez względu na wielkość liter")
r = R.Rekordy({"gracze": [], "rekordy": {"waz": {"latwy": {f"Dawny {n}": {"wynik": n + 1, "kiedy": "2026-12-01"}
                                                           for n in range(R.MAX_WPISOW)}}}})
sprawdz(not r.zglos("waz", "latwy", None, 1, "2026-12-15") and len(r.tabela()["waz"]["latwy"]) == R.MAX_WPISOW,
        "pełna tabela: wynik słabszy od wszystkich nie wchodzi")
sprawdz(r.zglos("waz", "latwy", None, 50, "2026-12-15") and len(r.tabela()["waz"]["latwy"]) == R.MAX_WPISOW
        and r.tabela()["waz"]["latwy"][0]["gracz"] == R.GOSC
        and all(w["gracz"] != "Dawny 0" for w in r.tabela()["waz"]["latwy"]),
        f"pełna tabela: lepszy wynik wypiera najsłabszy (najwyżej {R.MAX_WPISOW})")

# --- dk.10: ostatnia gra (menu na kurtynie)
r = R.Rekordy()
sprawdz(r.ostatnia is None and r.dane()["ostatnia"] is None, "ostatnia: nowa tabela – brak")
sprawdz(R.Rekordy({"gracze": ["A"], "rekordy": {}}).ostatnia is None, "ostatnia: stary plik bez pola = None")
sprawdz(r.ustaw_ostatnia({"gra": "paletki", "poziom": "latwy", "tempo": 150, "tryb": "dwoje"}), "ostatnia: ustawiona → True")
sprawdz(not r.ustaw_ostatnia({"gra": "paletki", "poziom": "latwy", "tempo": 150, "tryb": "dwoje"}), "ta sama → False (bez zapisu)")
kopia = R.Rekordy(json.loads(json.dumps(r.dane())))
sprawdz(kopia.ostatnia == {"gra": "paletki", "poziom": "latwy", "tempo": 150, "tryb": "dwoje"}, "ostatnia: zapis i odczyt")
sprawdz(r.ustaw_ostatnia({"gra": "waz", "poziom": "x", "tempo": "zle", "tryb": ""})
        and r.ostatnia == {"gra": "waz", "poziom": "normalny", "tempo": 100, "tryb": None},
        f"ostatnia: wartości spoza list → domyślne ({r.ostatnia})")
sprawdz(not r.ustaw_ostatnia({"poziom": "latwy"}) and not r.ustaw_ostatnia("waz") and r.ostatnia["gra"] == "waz",
        "ostatnia: zepsuta nie nadpisuje")
sprawdz(R.Rekordy({"ostatnia": {"gra": 5}}).ostatnia is None and R.Rekordy({"ostatnia": [1]}).ostatnia is None,
        "ostatnia: zepsuta w pliku = None")

print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
