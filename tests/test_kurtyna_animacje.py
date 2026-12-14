"""Test własnych animacji (custom_components/curtain_studio/animacje.py) i ich efektów – bez Home Assistanta.

Reguły: 400 wartości 0–180/254/255, 2–300 klatek, ≤ 79 zmienionych pikseli między kolejnymi klatkami i z ostatniej do
pierwszej, bez kolizji postaci, własne kolory (bez żółtego w labiryncie, bez zielonego przy ptaku). Efekty `labirynt`,
`strzelec`, `ptak`: klatki w kółko, czas klatki z parametru `ms`.

    python3 tests/test_kurtyna_animacje.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kurtyna_cs import modul  # noqa: E402

A = modul("animacje")
E = modul("effects")

BLEDY: list[str] = []


def sprawdz(warunek: bool, opis: str) -> None:
    print(("OK    " if warunek else "BŁĄD  ") + opis)
    if not warunek:
        BLEDY.append(opis)


def odcien_w(klatki: list[list[int]], od: int, do: int) -> list[int]:
    return sorted({p for k in klatki for p in k if od <= p <= do})


for nazwa in A.ANIMACJE:
    klatki = A.klatki(nazwa)
    zle = [p for k in klatki for p in k if not (0 <= p <= 180 or p in (254, 255))]
    sprawdz(all(len(k) == 400 for k in klatki) and not zle, f"{nazwa}: klatki po 400 poprawnych wartości")
    sprawdz(2 <= len(klatki) <= 300, f"{nazwa}: {len(klatki)} klatek (2–300)")
    zmiany = [A.zmiany(klatki[i], klatki[(i + 1) % len(klatki)]) for i in range(len(klatki))]
    sprawdz(max(zmiany) <= A.LIMIT_ZMIAN, f"{nazwa}: najwięcej {max(zmiany)} zmian między klatkami, też ostatnia → pierwsza (≤ 79)")
    sprawdz(min(zmiany) > 0, f"{nazwa}: każda klatka coś zmienia")
    sprawdz(A.KOLIZJE.get(nazwa, []) == [], f"{nazwa}: bez kolizji ({A.KOLIZJE.get(nazwa, [])[:5]})")

sprawdz(odcien_w(A.labirynt(), 15, 40) == [], "Labirynt: bez żółtego i pomarańczowego (nie ta znana gra)")
sprawdz(odcien_w(A.ptak(), 40, 80) == [], "Ptak: bez zielonego (lód, nie rury)")
o = A.CO_ILE * len(A.KAMIENIE)
k, zdarzenia = A._symulacja_strzelca(4)
sprawdz(k[-2 * o:-o] == k[-o:], "Strzelec: okres się powtarza (pętla bez skoku)")
sprawdz(not [z for z in zdarzenia if "DOLECIAŁ" in z], "Strzelec: żaden kamień nie doleciał do statku")
sprawdz(sum(1 for z in zdarzenia[-len(A.KAMIENIE):] if "trafiony" in z) == len(A.KAMIENIE), "Strzelec: każdy kamień trafiony")
o = A.ODSTEP_LODU * len(A.LUKI)
k = A._symulacja_ptaka(3)
sprawdz(k[-2 * o:-o] == k[-o:], "Ptak: okres się powtarza (pętla bez skoku)")

# Efekty w zakładce Effects i na liście efektów światła.
lista = {e["id"]: e for e in E.effect_list()}
for eid, nazwa in (("labirynt", "Labirynt"), ("strzelec", "Strzelec"), ("ptak", "Ptak")):
    sprawdz(eid in lista and lista[eid]["kind"] == "live" and lista[eid]["params"][0]["key"] == "ms",
            f"efekt {eid}: na liście, live, suwak ms")
    ef = E.make_effect(eid)
    wzor = A.klatki(nazwa)
    pierwsze = [ef.next() for _ in range(len(wzor) + 1)]
    sprawdz(pierwsze[:len(wzor)] == wzor and pierwsze[-1] == wzor[0], f"efekt {eid}: klatki animacji w kółko")
    sprawdz(ef.interval == 0.0, f"efekt {eid}: domyślnie bez pauzy ({ef.interval})")
    pierwsze[0][0] = 7
    sprawdz(E.make_effect(eid).next() == wzor[0], f"efekt {eid}: zmiana zwróconej klatki nie psuje pamięci")
sprawdz(E.make_effect("ptak", {"ms": 400}).interval == 0.4, "ms 400 → 0,4 s")
sprawdz(E.make_effect("ptak", {"ms": 50}).interval == 0.05, "ms 50 → 0,05 s")
sprawdz(E.make_effect("ptak", {"ms": -5}).interval == 0.0, "ms poniżej 0 → 0 (granica suwaka)")
sprawdz(len(E.preview_frames(E.make_effect("labirynt"), 30)) == 30, "podgląd panelu: 30 klatek")

print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
