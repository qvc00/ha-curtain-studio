"""Test kalibracji kolorów kurtyny W (custom_components/curtain_studio/calibration.py, faza 3A) – bez HA.

    python3 tests/test_kurtyna_kalibracja.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kurtyna_cs import modul  # noqa: E402

K = modul("calibration")
BLEDY: list[str] = []


def sprawdz(warunek: bool, opis: str) -> None:
    print(("OK    " if warunek else "BŁĄD  ") + opis)
    if not warunek:
        BLEDY.append(opis)


def blad(punkty) -> str:
    try:
        K.normalizuj(punkty)
    except ValueError as e:
        return str(e)
    return ""


def kolo(a: int, b: int) -> int:
    r = abs(a - b) % 180
    return min(r, 180 - r)


neutr = K.Kalibracja()
sprawdz(neutr.neutralna and [neutr.na_diode(b) for b in range(181)] == list(range(181)), "neutralna: bez zmian (też 180 → 180)")
sprawdz(K.tabela(K.PUNKTY_NEUTRALNE) == list(range(181)), "tabela neutralna = 0..180")

h = K.Kalibracja(K.PUNKTY_HIPOTEZA)
oczek = {30: 18, 15: 9, 45: 39, 60: 60, 120: 120, 0: 0, 180: 180}
sprawdz(all(h.na_diode(z) == d for z, d in oczek.items()), f"hipoteza: {[(z, h.na_diode(z)) for z in oczek]}")
sprawdz(h.na_diode(254) == 254 and h.na_diode(255) == 255, "254 i 255 bez zmian")
tab = K.tabela(K.PUNKTY_HIPOTEZA)
sprawdz(len(tab) == 181 and all(a <= b for a, b in zip(tab, tab[1:])), "tabela hipotezy: 181 wartości, niemalejąca")
sprawdz(all(kolo(h.z_diody(h.na_diode(b)), b) <= 1 for b in range(181)), "z_diody(na_diode(b)) w ±1 na kole")
sprawdz(h.z_diody(254) == 254 and h.z_diody(255) == 255, "z_diody: 254 i 255 bez zmian")

# koło: czerwony „pod zerem” z drabinki
k = K.Kalibracja([(0, -2), (30, 18)])
sprawdz(k.na_diode(0) == 178 and k.na_diode(180) == 178, f"koło: W(0) = W(180) = 178 ({k.na_diode(0)}, {k.na_diode(180)})")
sprawdz(k.na_diode(15) == 8, f"koło: W(15) = 8 ({k.na_diode(15)})")
sprawdz(k.punkty[-1] == (180, 178), f"punkt 180 dokładany jako d0 + 180 ({k.punkty[-1]})")
sprawdz(K.tabela([(30, 18)])[0] == 0, "brak punktu dla 0 → (0, 0)")
t2 = K.tabela([(0, 20), (100, 150)])
sprawdz(t2[180] == 20 and t2[0] == 20 and t2[170] == 194 - 180, f"wynik > 180 zawijany (200 → 20; {t2[0]}, {t2[170]}, {t2[180]})")

# walidacja
sprawdz("cross" in blad([(0, 0), (30, 40), (60, 30)]), "krzyżujące się punkty → ValueError (który punkt)")
sprawdz("60" in blad([(0, 0), (30, 40), (60, 30)]), "opis błędu wskazuje kolor do powtórki (60)")
sprawdz("unique" in blad([(30, 18), (30, 20)]), "powtórzone wejście → ValueError")
sprawdz("out of" in blad([(190, 10)]) and "out of" in blad([(30, 250)]), "wejście > 180 i wyjście > 200 → ValueError")
sprawdz("same red" in blad([(0, 0), (180, 170)]), "punkt 180 niezgodny z 0 + 180 → ValueError")
sprawdz("cross" in blad([(0, 10), (170, 195)]), "dołożony punkt 180 też pilnuje monotoniczności")
sprawdz(blad([[0, 0], [30, 18]]) == "" and "pair" in blad([(1, 2, 3)]), "listy z JSON przechodzą, trójka nie")
sprawdz("number" in blad([(True, 1)]) and "whole" in blad([(1.5, 2)]), "bool i ułamki → ValueError")
try:
    k.ustaw([(0, 0), (30, 40), (60, 30)])
    sprawdz(False, "zła tabela nie podmienia starej")
except ValueError:
    sprawdz(k.na_diode(15) == 8, "zła tabela nie podmienia starej")

# stopnie (kolor jednolity, muzyka)
sprawdz(h.na_diode_stopnie(60) == 36 and h.na_diode_stopnie(0) == 0 and h.na_diode_stopnie(240) == 240,
        f"stopnie: 60° → 36°, 0° → 0°, 240° bez zmian ({h.na_diode_stopnie(60)})")
sprawdz(all(abs((h.z_diody_stopnie(h.na_diode_stopnie(s)) - s + 180) % 360 - 180) <= 1 for s in range(0, 360, 7)),
        "z_diody_stopnie(na_diode_stopnie(s)) w ±1°")
sprawdz(k.na_diode_stopnie(0) == 356, f"stopnie z czerwonym pod zerem: 0° → 356° ({k.na_diode_stopnie(0)})")

# do_wysylki
px = {0: 30, 1: 254, 2: 255, 3: 15}
sprawdz(K.do_wysylki(px, raw=True, kal=h) == px, "do_wysylki raw=True: bajty bez zmian")
sprawdz(K.do_wysylki(px, raw=False, kal=h) == {0: 18, 1: 254, 2: 255, 3: 9}, "do_wysylki raw=False: po W")
sprawdz(K.do_wysylki(px) == px, "domyślna AKTYWNA = neutralna")
sprawdz(h.jako_dane() == {"points": [[0, 0], [30, 18], [60, 60], [180, 180]], "solid": False}, "jako_dane do .storage")

print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
