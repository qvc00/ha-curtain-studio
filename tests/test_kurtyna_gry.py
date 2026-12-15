"""Test gier na kurtynie (`gry.py`, 2.3.0+dk.6) – bez HA.

Baza gry na grze testowej `Kropka` (punkt chodzi kierunkami, A = +1 do wyniku, B = koniec partii): fazy
czeka → gra → pauza → gra → koniec → czeka, kolejka zboczy (krótkie stuknięcie), rekord, czas ekranu wyniku, tempo,
rejestr oddzielny od efektów, pole `przejscie`.

    python3 tests/test_kurtyna_gry.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kurtyna_cs import modul  # noqa: E402

G = modul("gry")
E = modul("effects")
BLEDY: list[str] = []


def sprawdz(warunek: bool, opis: str) -> None:
    print(("OK    " if warunek else "BŁĄD  ") + opis)
    if not warunek:
        BLEDY.append(opis)


@G.zarejestruj
class Kropka(G.Gra):
    id = "kropka"
    name = "Kropka"
    przyciski = G.PRZYCISKI

    def nowa_gra(self) -> None:
        self.x, self.y = 10, 10
        self.zycia = 1

    def krok(self, zbocza: list[str]) -> None:
        for k, (dx, dy) in G.KIERUNKI.items():
            if k in zbocza or k in self.trzymane:
                self.x = max(0, min(19, self.x + dx))
                self.y = max(0, min(19, self.y + dy))
        if "a" in zbocza:
            self.wynik += 1
            self.przejscie = True  # test: gra oznacza tick przejścia
        if "b" in zbocza:
            self.przegrana()

    def rysuj(self, frame) -> None:
        G.put(frame, self.x, self.y, 90)


def stuknij(g, przycisk: str) -> None:
    """Wciśnij i puść przed następnym tickiem."""
    g.wcisnij(przycisk, True)
    g.wcisnij(przycisk, False)


def tick(g, n: int = 1):
    frame = None
    for _ in range(n):
        frame = g.next()
    return frame


def klatki_wyniku(g) -> int:
    """Ile klatek pokazuje ekran wyniku (licząc tick przegranej), zanim wróci ekran startowy."""
    n = 1
    while n < 500:
        tick(g)
        if g.faza != "koniec":
            break
        n += 1
    return n


# --- fazy
g = G.utworz_gre("kropka", seed=1)
tick(g)
sprawdz(g.faza == "czeka", f"start: czeka ({g.faza})")
stuknij(g, "start")
tick(g)
sprawdz(g.faza == "gra" and g.przejscie, f"Start → gra, tick przejścia ({g.faza}, {g.przejscie})")
tick(g)
sprawdz(not g.przejscie, "przejscie wyzerowane w następnym ticku")
stuknij(g, "start")
tick(g)
sprawdz(g.faza == "pauza", f"Start → pauza ({g.faza})")
x0 = g.x
g.wcisnij("prawo", True)
tick(g, 3)
sprawdz(g.x == x0, "w pauzie gra stoi")
g.wcisnij("prawo", False)
stuknij(g, "start")
tick(g)
sprawdz(g.faza == "gra", f"Start → znowu gra ({g.faza})")
stuknij(g, "b")
tick(g)
sprawdz(g.faza == "koniec", f"B (przegrana) → koniec ({g.faza})")
n = klatki_wyniku(g)
sprawdz(g.faza == "czeka" and n == round(10 / 0.1), f"ekran wyniku ok. 10 s ({n} klatek po 0,1 s)")

g2 = G.utworz_gre("kropka", {"tempo": "150"})
stuknij(g2, "a")  # A też zaczyna grę
tick(g2)
stuknij(g2, "b")
tick(g2)
n = klatki_wyniku(g2)
sprawdz(n == round(10 / 0.15), f"tempo 150: ekran wyniku też ok. 10 s ({n} klatek)")

# Start na ekranie wyniku: dopiero po ≥ 1 s
g3 = G.utworz_gre("kropka")
stuknij(g3, "start")
tick(g3)
stuknij(g3, "b")
tick(g3)
tick(g3, 3)
stuknij(g3, "start")
tick(g3)
sprawdz(g3.faza == "koniec", "Start po 0,4 s wyniku nic nie robi")
tick(g3, 8)
stuknij(g3, "start")
tick(g3)
sprawdz(g3.faza == "czeka", f"Start po ≥ 1 s wyniku → ekran startowy ({g3.faza})")

# --- wejście
g = G.utworz_gre("kropka")
stuknij(g, "start")
tick(g)
x0 = g.x
stuknij(g, "prawo")  # wciśnij i puść między tickami
tick(g)
sprawdz(g.x == x0 + 1, f"krótkie stuknięcie działa w następnym ticku ({x0} → {g.x})")
g.wcisnij("prawo", True)
tick(g, 3)
sprawdz(g.x == x0 + 4, f"trzymany kierunek: krok na tick ({g.x})")
g.wcisnij("prawo", True)  # powtórzenie trzymanego nie dodaje zbocza
tick(g)
sprawdz(g.x == x0 + 5, f"powtórne „wciśnij” trzymanego nie dubluje ruchu ({g.x})")
g.wcisnij("prawo", False)
try:
    g.wcisnij("turbo", True)
    g.wcisnij("", False)
    tick(g)
    ok = True
except Exception:  # noqa: BLE001
    ok = False
sprawdz(ok and "turbo" not in g.trzymane, "nieznany przycisk nie rzuca i nic nie zmienia")
for _ in range(20):
    g.wcisnij("a", True)
    g.wcisnij("a", False)
wynik0 = g.wynik
tick(g)
sprawdz(g.wynik == wynik0 + 1, "kolejka zboczy: wiele stuknięć jednego przycisku w ticku = jedno zbocze w krok()")
sprawdz(len(g._zbocza) == 0, "kolejka zboczy pusta po ticku")
for p in ("gora", "dol", "lewo", "prawo", "a", "b", "start", "gora", "dol", "lewo"):
    g._zbocza.append(p)
sprawdz(len(g._zbocza) == 8, "kolejka zboczy najwyżej 8")
g._zbocza.clear()

# --- rekord
wyniki: list[int] = []
g = G.utworz_gre("kropka")
g.przy_koncu = lambda w: (wyniki.append(w), True)[1]
stuknij(g, "start")
tick(g)
for _ in range(3):
    stuknij(g, "a")
    tick(g)
stuknij(g, "b")
tick(g)
g.przegrana()  # drugi raz – już po końcu
sprawdz(wyniki == [3], f"przy_koncu wołany raz, z wynikiem ({wyniki})")
sprawdz(g.nowy_rekord and g.stan()["nowy_rekord"], "nowy rekord w stanie gry")
frame = tick(g)
sprawdz(frame.count(255) >= 5, "ekran wyniku: cyfry bieli")
sprawdz(any(p == 30 for p in frame) or any(p == 30 for p in tick(g, 5)), "ekran wyniku: migająca gwiazdka rekordu")
g = G.utworz_gre("kropka")
g.przy_koncu = lambda w: 1 / 0  # błąd zapisu rekordu nie zatrzymuje gry
stuknij(g, "start")
tick(g)
stuknij(g, "b")
logging.disable(logging.CRITICAL)  # oczekiwany wpis „could not report the score”
tick(g)
logging.disable(logging.NOTSET)
sprawdz(g.faza == "koniec" and not g.nowy_rekord, "błąd w przy_koncu: koniec partii bez rekordu")

# --- tempo, rejestr, stan
for tempo, oczek in (("100", 0.1), ("150", 0.15), ("50", 0.1), ("0", 0.1)):
    gt = G.utworz_gre("kropka", {"tempo": tempo})
    sprawdz(abs(gt.interval - oczek) < 1e-9 and gt.interval >= 0.1, f"tempo {tempo}: interval {gt.interval}")
sprawdz(G.utworz_gre("kropka", {"poziom": "latwy"}).latwy, "poziom łatwy")
sprawdz(not G.utworz_gre("kropka", {"poziom": "trudny"}).latwy, "nieznany poziom = normalny")
try:
    G.utworz_gre("nie_ma")
    ok = False
except ValueError:
    ok = True
sprawdz(ok, "utworz_gre(nieznana) → ValueError")
sprawdz("kropka" not in E.EFFECTS and not any(issubclass(c, G.Gra) for c in E.EFFECTS.values()),
        "gier nie ma w effects.EFFECTS (światło, harmonogram, playlisty)")
opis = {x["id"]: x for x in G.lista_gier()}
sprawdz("kropka" in opis and opis["kropka"]["przyciski"] == list(G.PRZYCISKI), "lista_gier z przyciskami")
sprawdz(set(G.utworz_gre("kropka").stan()) == {"gra", "nazwa", "poziom", "tempo", "faza", "wynik", "zycia", "etap",
                                                "nowy_rekord"}, "stan(): komplet pól")

# --- ekrany startu i pauzy w budżecie
g = G.utworz_gre("kropka")
klatki = [tick(g) for _ in range(30)]
sprawdz(max(G.zmiany(a, b) for a, b in zip(klatki, klatki[1:])) <= G.LIMIT_ZMIAN, "ekran startowy: miganie ≤ 79 zmian")
sprawdz(len({tuple(k) for k in klatki}) == 2, "ekran startowy miga (dwie różne klatki)")

print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
