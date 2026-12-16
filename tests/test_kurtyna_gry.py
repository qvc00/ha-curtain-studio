"""Test gier na kurtynie (`gry.py`, 2.3.0+dk.8) – bez HA.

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
for p in ("gora", "dol", "lewo", "prawo", "a", "b", "start", "gora", "dol", "lewo") * 2:
    g._zbocza.append((1, p))
sprawdz(len(g._zbocza) == 16, "kolejka zboczy (strona, przycisk) najwyżej 16")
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
                                                "nowy_rekord", "tryb", "strony", "rekordy"}, "stan(): komplet pól")

# --- dk.8: strony, tryb, gra bez rekordów, etap startowy, liczba od kolumny
g = G.utworz_gre("kropka")
stuknij(g, "start")
tick(g)
x0 = g.x
g.wcisnij("prawo", True, 2)
g.wcisnij("prawo", False, 2)
tick(g)
sprawdz(g.x == x0 + 1, f"gra jednostronna: naciśnięcie strony 2 = strona 1 ({x0} → {g.x})")
s = g.stan()
sprawdz(s["tryb"] is None and s["strony"] == 1 and s["rekordy"] is True, f"stan(): tryb, strony, rekordy ({s})")


class Dwustronna(G.Gra):
    id = "dwustronna"
    name = "Dwustronna"
    przyciski = G.PRZYCISKI

    def setup(self) -> None:
        self.strony = 2
        super().setup()

    def nowa_gra(self) -> None:
        self.y1 = self.y2 = 10
        self.zbocza_kroku: list = []

    def krok(self, zbocza) -> None:
        self.zbocza_kroku.append(list(zbocza))
        if "gora" in zbocza or "gora" in self.trzymane:
            self.y1 -= 1
        if "gora" in self.zbocza_strony[2] or "gora" in self.trzymane_strony[2]:
            self.y2 -= 1


d = Dwustronna(seed=1)
d.next()
d.wcisnij("start", True, 2)
d.wcisnij("start", False, 2)
d.next()
sprawdz(d.faza == "gra", f"gra dwustronna: Start strony 2 rusza grę ({d.faza})")
d.wcisnij("gora", True, 2)
d.wcisnij("gora", False, 2)
d.next()
sprawdz(d.zbocza_kroku[-1] == [] and d.zbocza_strony[2] == ["gora"] and d.y2 == 9 and d.y1 == 10,
        f"zbocze strony 2 → zbocza_strony[2], nie do krok() ({d.zbocza_kroku[-1]}, y1 {d.y1}, y2 {d.y2})")
d.wcisnij("gora", True, 2)
d.next()
d.next()
d.wcisnij("gora", False, 2)
sprawdz(d.y2 == 7 and d.y1 == 10 and not d.trzymane, f"trzymany strony 2 osobno (y2 {d.y2}, y1 {d.y1})")
d.wcisnij("gora", True, 3)
d.wcisnij("gora", False, 3)
d.next()
sprawdz(d.y1 == 9 and d.zbocza_kroku[-1] == ["gora"], f"strona 3 = strona 1 (y1 {d.y1})")
d.wcisnij("start", True, 2)
d.wcisnij("start", False, 2)
d.next()
sprawdz(d.faza == "pauza" and d.stan()["strony"] == 2, f"Start strony 2 → pauza; stan strony 2 ({d.faza})")


class BezRekordu(Kropka):
    @property
    def liczy_rekord(self) -> bool:
        return False


wyniki = []
g = BezRekordu()
g.przy_koncu = lambda w: (wyniki.append(w), True)[1]
stuknij(g, "start")
tick(g)
stuknij(g, "a")
tick(g)
stuknij(g, "b")
tick(g)
sprawdz(g.faza == "koniec" and wyniki == [] and not g.nowy_rekord and g.stan()["rekordy"] is False,
        f"liczy_rekord False: koniec bez przy_koncu i bez rekordu ({wyniki})")

g = G.utworz_gre("kropka")
g.etap_startowy = 4
stuknij(g, "start")
tick(g)
sprawdz(g.etap == 4, f"etap_startowy 4 → partia od etapu 4 ({g.etap})")
g.etap = 6
stuknij(g, "b")
tick(g)
klatki_wyniku(g)
stuknij(g, "start")
tick(g)
sprawdz(g.faza == "gra" and g.etap == 4, f"nowa partia znowu od etapu 4 ({g.faza}, {g.etap})")

opis = {x["id"]: x for x in G.lista_gier()}
sprawdz(all("tryby" in x for x in opis.values())
        and all(opis[i]["tryby"] == [] for i in ("waz", "cegly", "obrona", "pamiec", "kropka")),
        "lista_gier: klucz tryby (pusty dla gier bez trybu)")

ramka = G.blank()
G.liczba(ramka, 8, 0, x0=2)
xs = [i % 20 for i, v in enumerate(ramka) if v != G.blank()[0]]
ramka2 = G.blank()
G.liczba(ramka2, 8, 0)
xs2 = [i % 20 for i, v in enumerate(ramka2) if v != G.blank()[0]]
sprawdz(xs and min(xs) == 2 and min(xs2) > 2, f"liczba(x0=2) od kolumny 2, bez x0 wyśrodkowana ({min(xs)}, {min(xs2)})")

# --- ekrany startu i pauzy w budżecie
g = G.utworz_gre("kropka")
klatki = [tick(g) for _ in range(30)]
sprawdz(max(G.zmiany(a, b) for a, b in zip(klatki, klatki[1:])) <= G.LIMIT_ZMIAN, "ekran startowy: miganie ≤ 79 zmian")
sprawdz(len({tuple(k) for k in klatki}) == 2, "ekran startowy miga (dwie różne klatki)")


# =================================================================== budżet zmian (wspólne dla gier)
def budzet(gra_id: str, poziom: str, ticki: int = 3000, seed: int = 7, przyciski=None,
           params=None, etap: int | None = None) -> tuple[int, int, int]:
    """Losowe wejście przez `ticki` ticków: (największa liczba zmian w fazie „gra” poza przejściem, ticki przejścia
    w grze, liczba skończonych partii). `params` – dodatkowe parametry gry (np. tryb); gra dwustronna dostaje też
    losowe naciśnięcia strony 2."""
    import random

    rng = random.Random(seed)
    g = G.utworz_gre(gra_id, {"poziom": poziom, **(params or {})}, seed=seed)
    if etap:
        g.etap_startowy = etap  # każda partia od tego etapu (fali)
    przyciski = przyciski or [p for p in g.przyciski if p != "start"]
    poprzednia = g.next()
    najwiecej = przejscia = partie = 0
    for _ in range(ticki):
        if g.faza in ("czeka", "koniec") and rng.random() < 0.2:
            stuknij(g, "start")
        elif g.faza == "pauza":
            stuknij(g, "start")
        elif rng.random() < 0.004:
            stuknij(g, "start")  # czasem pauza w trakcie gry
        for p in przyciski:
            r = rng.random()
            if r < 0.08:
                g.wcisnij(p, True)
            elif r < 0.2:
                g.wcisnij(p, False)
            if g.strony == 2:
                r = rng.random()
                if r < 0.08:
                    g.wcisnij(p, True, 2)
                elif r < 0.2:
                    g.wcisnij(p, False, 2)
        faza = g.faza
        klatka = g.next()
        if g.faza == "gra":
            if g.przejscie:
                przejscia += 1
            else:
                najwiecej = max(najwiecej, G.zmiany(poprzednia, klatka))
        if faza == "gra" and g.faza == "koniec":
            partie += 1
        poprzednia = klatka
    return najwiecej, przejscia, partie


def do_gry(g) -> None:
    stuknij(g, "start")
    tick(g)


def kroki_weza(g, n: int = 1) -> None:
    """n kroków węża (każdy to `okres()` ticków)."""
    for _ in range(n):
        tick(g, g.okres())


# =================================================================== Wąż
w = G.utworz_gre("waz", seed=3)
sprawdz(w.body == [(10, 10), (9, 10), (8, 10)] and w.kierunek == "prawo", "Wąż: start – długość 3 na środku, w prawo")
do_gry(w)
w.apple = (11, 10)
w._licznik = 0
kroki_weza(w)
sprawdz(len(w.body) == 4 and w.wynik == 1 and w.body[0] == (11, 10), f"jabłko: wąż dłuższy i punkt ({len(w.body)}, {w.wynik})")
sprawdz(w.apple not in w.body, "nowe jabłko poza wężem")
w.apple = (0, 0)
stuknij(w, "lewo")
kroki_weza(w)
sprawdz(w.kierunek == "prawo" and w.body[0] == (12, 10), f"zawrót o 180° odrzucony ({w.kierunek}, {w.body[0]})")
stuknij(w, "gora")
stuknij(w, "lewo")
tick(w)
sprawdz(w.kierunek == "gora" and w.body[0] == (12, 9), f"skręt od razu: krok w najbliższym ticku ({w.body[0]})")
tick(w)
sprawdz(w.kierunek == "lewo" and w.body[0] == (11, 9), f"…drugi skręt z kolejki w następnym ticku ({w.body[0]})")
tick(w, w.okres() - 1)
sprawdz(w.body[0] == (11, 9), f"po skręcie rytm od nowa: okres() - 1 ticków bez kroku ({w.body[0]})")
tick(w)
sprawdz(w.body[0] == (10, 9), f"…i krok po okres() tickach ({w.body[0]})")
w.wcisnij("dol", True)  # dół to skręt (wąż idzie w lewo); trzymanie nic nie dokłada
tick(w)
sprawdz(w.kierunek == "dol" and w.body[0] == (10, 10), f"trzymany kierunek: skręt od razu ({w.body[0]})")
kroki_weza(w)
w.wcisnij("dol", False)
sprawdz(w.kierunek == "dol" and w.body[0] == (10, 11), f"…potem zwykły rytm, bez dokładania skrętów ({w.body[0]})")

w = G.utworz_gre("waz", seed=3)
do_gry(w)
w.apple = (0, 0)
kroki_weza(w, 9)
sprawdz(w.body[0] == (19, 10) and w._smierc == 0, "normalny: wąż przy ścianie")
kroki_weza(w)
sprawdz(w._smierc and w.przejscie, "normalny: ściana zabija (miganie, tick przejścia)")
tick(w, 4)
sprawdz(w.faza == "koniec", f"po 4 klatkach migania – wynik ({w.faza})")

w = G.utworz_gre("waz", {"poziom": "latwy"}, seed=3)
do_gry(w)
w.apple = (0, 5)
sprawdz(w.okres() == 4, "łatwy: krok co 4 ticki")
kroki_weza(w, 10)
sprawdz(w.body[0] == (0, 10) and w.faza == "gra", f"łatwy: ściana przenosi na drugą stronę ({w.body[0]})")

w = G.utworz_gre("waz", seed=3)
do_gry(w)
w.body = [(x, 10) for x in range(12, 1, -1)]
sprawdz(w.okres() == 2, "normalny: od długości 10 krok co 2 ticki")
w.body = [(5, 5), (6, 5), (6, 6), (5, 6)]  # głowa idzie w lewo, pod nią koniec ogona
w.kierunek = "lewo"
w.apple = (0, 0)
stuknij(w, "dol")
kroki_weza(w)
sprawdz(w._smierc == 0 and w.body[0] == (5, 6), f"wejście na pole ogona, który ucieka, jest dozwolone ({w.body[0]})")
w = G.utworz_gre("waz", seed=3)
do_gry(w)
w.body = [(5, 5), (5, 4), (6, 4), (6, 5), (6, 6), (5, 6), (4, 6)]
w.kierunek = "dol"
w.apple = (0, 0)
kroki_weza(w)
sprawdz(w._smierc > 0, "własne ciało zabija")

ok = True
for n in range(300):
    w = G.utworz_gre("waz", seed=n)
    w.body = [(x, y) for y in range(20) for x in range(20)][: 380 + n % 19]
    w._jablko()
    ok = ok and w.apple is not None and w.apple not in w.body
sprawdz(ok, "jabłko nigdy na ciele (także prawie pełna plansza)")

# wąż na całej planszy = wygrana: ostatnie wolne pole to jabłko przed głową
waz = [(x, y) for y in range(20) for x in (range(20) if y % 2 == 0 else range(19, -1, -1))]
w = G.utworz_gre("waz", seed=1)
do_gry(w)
w.body = list(reversed(waz[:-1]))  # głowa na (1, 19), idzie w lewo, wolne zostaje tylko (0, 19)
w.kierunek = "lewo"
w.apple = (0, 19)
w.wynik = 396
kroki_weza(w)
sprawdz(w.faza == "koniec" and w.wynik == 397 and len(w.body) == 400, f"wąż na całej planszy = wygrana ({w.faza}, {w.wynik})")

# długi wąż (100) ginie na ścianie: każdy tick migania ma przejscie
w = G.utworz_gre("waz", seed=4)
do_gry(w)
w.body = list(reversed(waz[:100]))  # wiersze 0–4 wężykiem, głowa na (19, 4) w prawo
w.kierunek = "prawo"
w.apple = (0, 19)
w._licznik = 0
poprzednia = tick(w)
migniecia = []
for _ in range(20):
    klatka = tick(w)
    if w._smierc or w.faza == "koniec":
        migniecia.append((G.zmiany(poprzednia, klatka), w.przejscie))
    poprzednia = klatka
    if w.faza == "koniec":
        break
sprawdz(len(w.body) == 100 and len(migniecia) == 5 and all(p for _, p in migniecia) and max(z for z, _ in migniecia) > 79,
        f"śmierć węża o długości 100: 4 klatki migania + wynik, wszystkie z przejscie (max {max(z for z, _ in migniecia)} zmian)")

for poziom in ("normalny", "latwy"):
    najwiecej, przejscia, partie = budzet("waz", poziom)
    sprawdz(najwiecej <= G.LIMIT_ZMIAN and partie >= 1,
            f"Wąż {poziom}: 3000 ticków losowo – max {najwiecej} zmian poza przejściem, {przejscia} przejść, {partie} partii")


# =================================================================== Cegły
def ruchy_pilki(g, n: int = 1) -> None:
    for _ in range(n):
        tick(g, g.okres())


c = G.utworz_gre("cegly", seed=2)
do_gry(c)
sprawdz(c.zycia == 3 and c.dl == 4 and len(c.cegly) == 50 and c.na_paletce, "Cegły: 3 życia, paletka 4, 50 cegieł")
stuknij(c, "prawo")
tick(c)
sprawdz(c.px == 9 and c.bx == 10 and c.by == 18, f"piłka leży na paletce i jedzie z nią ({c.px}, {c.bx})")
c.wcisnij("lewo", True)
tick(c, 3)
c.wcisnij("lewo", False)
sprawdz(c.px == 6, f"trzymany kierunek: 1 px na tick ({c.px})")
ruchy_pilki(c, 3)
sprawdz(c.na_paletce and c.by == 18, "bez A piłka czeka na paletce")
stuknij(c, "a")
tick(c)
y0 = c.by
ruchy_pilki(c, 2)
sprawdz(not c.na_paletce and c.by == y0 - 2, f"A wypuszcza piłkę w górę ({y0} → {c.by})")

c = G.utworz_gre("cegly", seed=2)
do_gry(c)
c.na_paletce, c.bx, c.by, c.dx, c.dy = False, 4, 7, 1, -1
wynik0 = len(c.cegly)
ruchy_pilki(c)
sprawdz(len(c.cegly) == wynik0 - 1 and (2, 4) not in c.cegly and c.wynik == 1 and c.dy == 1,
        f"cegła znika, punkt × etap, odbicie w pionie ({c.wynik}, dy {c.dy})")
c.cegly = {(0, 0)}
c.na_paletce, c.bx, c.by, c.dx, c.dy, c._licznik = False, 2, 3, -1, -1, 0
poprzednia = tick(c)
ruchy_pilki(c)
sprawdz(c.etap == 2 and len(c.cegly) == len([z for w in G.UKLADY_CEGIEL[1] for z in w if z == "#"]) and c.na_paletce,
        f"pusta plansza = następny etap, nowy układ (etap {c.etap}, {len(c.cegly)} cegieł)")
c2 = G.utworz_gre("cegly", seed=2)
do_gry(c2)
c2.cegly = {(5, 0)}
c2.na_paletce, c2.bx, c2.by, c2.dx, c2.dy, c2._licznik = False, 9, 3, 1, -1, 0
poprzednia = tick(c2)
przejscia = []
for _ in range(12):
    klatka = tick(c2)
    przejscia.append((G.zmiany(poprzednia, klatka), c2.przejscie))
    poprzednia = klatka
sprawdz(any(p for _, p in przejscia) and all(z <= 79 for z, p in przejscia if not p)
        and max(z for z, p in przejscia if p) > 10, f"tick nowego etapu ma przejscie, kolejne ≤ 79 ({przejscia[:4]})")
c.etap = 3
sprawdz(c.okres() == 1, "od 3. etapu piłka co tick (normalny)")

c = G.utworz_gre("cegly", seed=2)
do_gry(c)
c.na_paletce, c.bx, c.by, c.dx, c.dy, c._licznik = False, 0, 17, -1, 1, 0
c.px = 14
ruchy_pilki(c, 3)
sprawdz(c.zycia == 2 and c.na_paletce, f"piłka pod paletką zabiera życie ({c.zycia})")
c.na_paletce, c.bx, c.by, c.dx, c.dy, c._licznik = False, 13, 18, 1, 1, 0
ruchy_pilki(c)
sprawdz(c.dy == -1 and c.dx == -1 and c.by == 17, f"odbicie od lewej połowy paletki – w lewo ({c.dx}, {c.by})")
c.na_paletce, c.bx, c.by, c.dx, c.dy, c._licznik = False, 17, 18, -1, 1, 0  # wchodzi w pole 16 = prawa połowa
ruchy_pilki(c)
sprawdz(c.dy == -1 and c.dx == 1, f"odbicie od prawej połowy – w prawo ({c.dx})")
c.zycia = 1
c.na_paletce, c.bx, c.by, c.dx, c.dy, c._licznik = False, 0, 18, -1, 1, 0
ruchy_pilki(c, 2)
sprawdz(c.faza == "koniec", f"ostatnie życie stracone = koniec ({c.faza})")

c = G.utworz_gre("cegly", {"poziom": "latwy"}, seed=2)
do_gry(c)
sprawdz(c.zycia == 5 and c.dl == 6 and c.okres() == 3, "łatwy: 5 żyć, paletka 6, piłka co 3 ticki")
x0 = c.px
stuknij(c, "lewo")
tick(c)
sprawdz(c.px == x0 - 1, f"krótkie stuknięcie przesuwa paletkę ({x0} → {c.px})")
c.na_paletce, c.bx, c.by, c.dx, c.dy, c._licznik = False, 0, 1, -1, -1, 0  # róg: lewa ściana i wiersz 1
c.cegly.clear()
c.cegly.add((9, 4))
ruchy_pilki(c)
sprawdz((c.dx, c.dy, c.bx, c.by) == (1, 1, 1, 2), f"róg: odbicie od ściany i od wiersza 1 ({c.dx}, {c.dy}, {c.bx}, {c.by})")

for poziom in ("normalny", "latwy"):
    najwiecej, przejscia, partie = budzet("cegly", poziom)
    sprawdz(najwiecej <= G.LIMIT_ZMIAN and partie >= 1,
            f"Cegły {poziom}: 3000 ticków losowo – max {najwiecej} zmian poza przejściem, {przejscia} przejść, {partie} partii")


# =================================================================== Obrona
o = G.utworz_gre("obrona", seed=5)
do_gry(o)
sprawdz(o.zycia == 3 and len(o.kosmici) == 12 and len(o.oslony) == 24 and o.etap == 1,
        "Obrona: 3 życia, 12 kosmitów (siatka 4 × 3), 3 osłony 4×2")
cel = (4, 0)  # kosmita w górnym rzędzie
x, y = o.pozycja(cel)
o.pociski = [(x + 1, y + 2)]  # pod środkiem dolnego wiersza kształtu „#.#” jest dziura → trafia wyżej
o._licznik = -100  # formacja stoi
tick(o, 2)
sprawdz(cel not in o.kosmici and o.wynik == 1 and not o.pociski, f"trafiony kosmita znika i daje punkt ({o.wynik})")
o.pociski = [(3, 17)]
tick(o)
sprawdz((3, 16) not in o.oslony and (3, 15) in o.oslony and not o.pociski, "osłona kruszy się od dołu po pikselu")
o.pociski_kosmitow = [(9, 14)]
o.t = 0
tick(o, 2)
sprawdz((9, 15) not in o.oslony and (9, 16) in o.oslony and not o.pociski_kosmitow, "…i od góry (pocisk kosmity)")
o.pociski_kosmitow = [(o.cx + 1, 18)]
o.t = 0
zycia = o.zycia
tick(o, 2)
sprawdz(o.zycia == zycia - 1, f"pocisk kosmity w dziale zabiera życie ({o.zycia})")

o = G.utworz_gre("obrona", seed=5)
do_gry(o)
o.rx = [3, 3, 3]  # prawa krawędź: najdalszy piksel w kolumnie 19
o._krok_wiersz, o._licznik = 3, 100
ry0 = list(o.ry)
tick(o, 3)
sprawdz(o.ry == [r + 1 for r in ry0] and o.kier == -1 and o.rx == [3, 3, 3],
        f"formacja na krawędzi schodzi o wiersz i zawraca ({o.ry}, kier {o.kier})")
o._krok_wiersz, o._licznik = 3, 100
tick(o)
sprawdz(o.rx == [3, 3, 2], f"krok rząd po rzędzie: najpierw dolny ({o.rx})")
tick(o, 2)
sprawdz(o.rx == [2, 2, 2], "…potem kolejne")

o = G.utworz_gre("obrona", seed=5)
do_gry(o)
o.ry = [5, 5, 5]  # dolny rząd kończy się w wierszu 13
o.rx = [3, 3, 3]
o._krok_wiersz, o._licznik = 3, 100
tick(o)
sprawdz(o.faza == "koniec", f"kosmita w wierszu 14 kończy grę ({o.faza})")

o = G.utworz_gre("obrona", seed=5)
do_gry(o)
o.kosmici = [(0, 2)]
o._licznik = -100
x, y = o.pozycja((0, 2))
o.pociski = [(x, y + 5)]  # trafi w trzecim ticku (2 px na tick), czyli w mierzonej pętli
poprzednia = tick(o)
przejscia = []
for _ in range(10):
    klatka = tick(o)
    przejscia.append((G.zmiany(poprzednia, klatka), o.przejscie))
    poprzednia = klatka
sprawdz(o.etap == 2 and len(o.kosmici) == 9 and o.fy == o.GORA_FORMACJI + 1,
        f"zestrzelona fala → klin, o wiersz niżej ({len(o.kosmici)}, fy {o.fy})")
sprawdz(any(p for _, p in przejscia) and all(z <= 79 for z, p in przejscia if not p),
        f"tick nowej fali ma przejscie, kolejne ≤ 79 ({przejscia[:3]})")
o.kosmici = [(0, 0), (4, 0), (8, 0), (12, 0), (2, 1), (6, 1), (10, 1), (4, 2), (8, 2)]
o._zabici = 0
okres0 = o.okres()
o._zabici = 3
sprawdz(o.okres() == okres0 - 1, f"mniej kosmitów = szybciej ({okres0} → {o.okres()})")
o._zabici = 30
sprawdz(o.okres() >= 2, "okres najmniej 2 (i nie mniej niż liczba rzędów)")
o = G.utworz_gre("obrona", {"poziom": "latwy"}, seed=5)
do_gry(o)
sprawdz(o.zycia == 5 and o.okres() == 12, f"łatwy: 5 żyć, formacja co 12 ticków ({o.okres()})")
o.pociski, o.kosmici = [(5, 18)], [(0, 0)]  # pocisk 2 px na tick nie przeskakuje osłony
o.oslony = {(5, 16)}
tick(o)
sprawdz(o.oslony == set() and not o.pociski, "pocisk 2 px na tick zatrzymuje się na pierwszej osłonie")
ksztalty = {"".join(k) for k in G.KSZTALTY_KOSMITOW}
sprawdz(len(ksztalty) == 3 and all(len(r) == 3 for k in G.KSZTALTY_KOSMITOW for r in k), "trzy własne kształty 3×2")



# --- Kosmiczne strzelanie (dk.8): nazwa, bomby, ulepszenia, górny wiersz
def obrona(poziom: str = "normalny", seed: int = 5):
    """Kosmiczne strzelanie w grze, formacja stoi, kosmici nie strzelają."""
    o = G.utworz_gre("obrona", {"poziom": poziom}, seed=seed)
    do_gry(o)
    o._licznik = -100
    o._strzal = -10_000
    return o


O = G.Obrona
sprawdz(O.id == "obrona" and O.name == "Kosmiczne strzelanie" and O.przyciski == ("lewo", "prawo", "a", "b", "start"),
        "Kosmiczne strzelanie: id obrona (rekordy), nowa nazwa, B w przyciskach")
o = obrona()
s = o.stan()
sprawdz(s["bomby"] == 3 and s["ulepszenie"] is None and s["ulepszenie_s"] is None, f"stan(): bomby, ulepszenie ({s['bomby']})")
frame = tick(o)
wiersz0 = frame[:20]
sprawdz([x for x in range(20) if wiersz0[x] == 60] == [0, 2, 4] and [x for x in range(20) if wiersz0[x] == 15] == [15, 17, 19]
        and 100 not in wiersz0, f"wiersz 0: życia z lewej, bomby z prawej, bez kropek fali ({wiersz0})")

# bomba: B, lot przez osłony, wybuch 3×3
o = obrona()
cel = (8, 2)  # dolny rząd, kolumna środka nad osłoną 8–11
x0, y0 = o.pozycja(cel)
o.cx = x0  # bomba startuje w cx + 1 = środek kosmity
oslony0, n0 = set(o.oslony), len(o.kosmici)
stuknij(o, "b")
tick(o)
sprawdz(o.bomba == (x0 + 1, 18) and o.bomby == 2, f"B wypuszcza bombę nad działem, bomby − 1 ({o.bomba}, {o.bomby})")
stuknij(o, "b")
tick(o)
sprawdz(o.bomby == 2, "druga bomba nie leci, gdy pierwsza jest w locie")
klatki = [tick(o)]
for _ in range(15):
    if o.wybuch is not None:
        break
    klatki.append(tick(o))
sprawdz(o.wybuch is not None and cel not in o.kosmici and len(o.kosmici) == n0 - 1 and o.oslony == oslony0
        and o.wynik == 1, f"wybuch przy kosmicie: ginie, osłony całe (bomba przeleciała), punkt ({len(o.kosmici)}, {o.wynik})")
sprawdz(max(G.zmiany(a, b) for a, b in zip(klatki, klatki[1:])) <= G.LIMIT_ZMIAN and not o.przejscie,
        "tick wybuchu bomby ≤ 79 zmian, bez przejscie")
tick(o, 3)
sprawdz(o.wybuch is None and o.bomba is None, "błysk bomby gaśnie")
o = obrona()
o.kosmici = [(8, 1), (8, 2), (0, 0)]
o.pociski_kosmitow = [(11, 6), (3, 3)]
o._wybuch(11, 6)
sprawdz(o.kosmici == [(0, 0)] and o.pociski_kosmitow == [(3, 3)] and o.wynik == 2,
        f"wybuch 3×3 zabija dwóch kosmitów i zdejmuje pocisk w kwadracie ({o.kosmici}, {o.pociski_kosmitow})")
o.bomby = 0
stuknij(o, "b")
tick(o)
sprawdz(o.bomba is None, "bez bomb B nic nie robi")

# kropla ulepszenia
o = obrona()
o.SZANSA_ULEPSZENIA = 1.0
k = (4, 2)
x0, y0 = o.pozycja(k)
o._zabij(k)
sprawdz(o.kropla is not None and o.kropla[:2] == (x0 + 1, y0 + 1) and o.kropla[2] in G.ULEPSZENIA,
        f"zestrzelony kosmita: kropla spada z jego miejsca ({o.kropla})")
o._zabij((8, 2))
sprawdz(o.kropla[:2] == (x0 + 1, y0 + 1), "najwyżej jedna kropla naraz")
o.kropla = (10, 16, "podwojny")
o.cx = 9
for _ in range(12):
    tick(o)
    if o.kropla is None:
        break
sprawdz(o.kropla is None and o.ulepszenie == "podwojny" and o.stan()["ulepszenie_s"] == 15,
        f"kropla złapana działem włącza ulepszenie na 15 s ({o.ulepszenie}, {o.stan()['ulepszenie_s']})")
frame = tick(o)
sprawdz(frame[19 * 20 + o.cx] == 90, "działo w kolorze ulepszenia")
o._ulepszenie_ticki = 2
tick(o, 2)
sprawdz(o.ulepszenie is None and o.stan()["ulepszenie_s"] is None, "czas mija → ulepszenie znika")
o.kropla = (2, 16, "laser")
o.cx = 12
tick(o, 12)
sprawdz(o.kropla is None and o.ulepszenie is None, "minięta kropla znika")
o.ulepszenie, o._ulepszenie_ticki, o.kropla = "szybki", 100, (5, 5, "laser")
zycia = o.zycia
o._trafione_dzialo()
sprawdz(o.zycia == zycia - 1 and o.ulepszenie is None and o.kropla is None, "utrata życia kasuje ulepszenie i kroplę")

# podwójny, szybki, laser, tarcza (bez osłon – pociski nie gasną w nich po drodze)
o = obrona()
o.oslony = set()
o.cx = 0  # kolumny 0 i 2: pociski lecą obok formacji
o.ulepszenie, o._ulepszenie_ticki = "podwojny", 1000
stuknij(o, "a")
tick(o)
sprawdz(sorted(x for x, _ in o.pociski) == [0, 2], f"podwójny: 2 pociski z brzegów działa ({o.pociski})")
stuknij(o, "a")
tick(o)
sprawdz(len(o.pociski) == 2, "podwójny: następne dwa dopiero, gdy żaden nie leci")
o = obrona()
o.oslony = set()
o.ulepszenie, o._ulepszenie_ticki = "szybki", 1000
for _ in range(4):
    stuknij(o, "a")
    tick(o)
sprawdz(len(o.pociski) == 3, f"szybki: najwyżej 3 pociski w locie ({len(o.pociski)})")
o = obrona()
o.oslony = set()
for _ in range(2):
    stuknij(o, "a")
    tick(o)
sprawdz(len(o.pociski) == 1, "bez ulepszenia jeden pocisk")
o = obrona()
o.ulepszenie, o._ulepszenie_ticki = "laser", 1000
o.cx = o.fx  # kolumna cx + 1 przechodzi przez trzech kosmitów lewej kolumny formacji
przed = tick(o)
stuknij(o, "a")
po = tick(o)
sprawdz(not {(0, 0), (0, 1), (0, 2)} & set(o.kosmici) and len(o.kosmici) == 9 and o.wynik == 3,
        f"laser trafia wszystkich w kolumnie ({len(o.kosmici)}, {o.wynik})")
sprawdz(G.zmiany(przed, po) <= G.LIMIT_ZMIAN and not o.przejscie and po[10 * 20 + o.fx + 1] == G.WHITE,
        f"tick wystrzału lasera ≤ 79 zmian, bez przejscie ({G.zmiany(przed, po)})")
stuknij(o, "a")
tick(o)
sprawdz(o.laser is not None and o._laser_przerwa > 0, "następny promień dopiero po przerwie")
tick(o, 2)
sprawdz(o.laser is None, "promień świeci 2 ticki")
o = obrona()
o.ulepszenie, o._ulepszenie_ticki = "tarcza", 1000
zycia = o.zycia
o.pociski_kosmitow = [(o.cx + 1, 18)]
o.t = 0
tick(o, 2)
sprawdz(o.zycia == zycia and o.ulepszenie is None, "tarcza: trafienie bez utraty życia, tarcza znika")
o.pociski_kosmitow = [(o.cx + 1, 18)]
o.t = 0
tick(o, 2)
sprawdz(o.zycia == zycia - 1, "…drugie trafienie zabiera życie")

# ostatni kosmita od bomby i od lasera: fala kończy się w krok(), bez wyjątku
for jak in ("bomba", "laser"):
    o = obrona()
    o.kosmici = [(8, 2)]
    x0, _ = o.pozycja((8, 2))
    o.cx = x0
    if jak == "laser":
        o.ulepszenie, o._ulepszenie_ticki = "laser", 1000
    stuknij(o, "b" if jak == "bomba" else "a")
    try:
        tick(o, 50)
        ok = True
    except Exception as err:  # noqa: BLE001
        ok = False
        print("   ", repr(err))
    sprawdz(ok and o.etap == 2 and len(o.kosmici) == 9, f"ostatni kosmita od: {jak} → bez wyjątku, fala 2 ({o.etap})")



# --- Kosmiczne strzelanie, cz. 2: pancerni, strzelcy, nurkowie, statek, boss
def fala(n: int, poziom: str = "normalny", seed: int = 5):
    o = G.utworz_gre("obrona", {"poziom": poziom}, seed=seed)
    o.etap_startowy = n
    do_gry(o)
    o._licznik = -1000
    o._strzal = -10_000
    o._statek_za = None
    return o


o = fala(1)
sprawdz(set(o.rodzaj.values()) == {"zwykly"} and o.boss_zycie is None, "fala 1: sami zwykli, bez bossa")
o = fala(3)
pancerni = [k for k in o.kosmici if o.rodzaj[k] == "pancerny"]
sprawdz(sorted(pancerni) == sorted(k for k in o.kosmici if k[1] == 0) and o.kolor(pancerni[0]) == 140
        and o.ksztalt(pancerni[0]) == G.KSZTALT_PANCERNEGO and o.rodzaj[(0, 1)] == "zwykly",
        "fala 3: górny rząd to pancerni (kształt ###/###, kolor 140), reszta zwykła")
k = pancerni[0]
o._traf(k)
sprawdz(k in o.kosmici and o.kolor(k) == 165 and o.wynik == 0, "pancerny po 1. trafieniu żyje, kolor 165")
o._traf(k)
sprawdz(k not in o.kosmici and o.wynik == 2 * 3, f"…po 2. ginie, 2 × fala punktów ({o.wynik})")
o._wybuch(*o.pozycja(pancerni[1]))
sprawdz(pancerni[1] not in o.kosmici, "bomba zabija pancernego od razu")
o = fala(3)
o.ulepszenie, o._ulepszenie_ticki = "laser", 1000
o.cx = o.fx
stuknij(o, "a")
tick(o)
sprawdz((0, 0) in o.kosmici and o.pancerz[(0, 0)] == 1 and (0, 1) not in o.kosmici, "laser zabiera pancernemu 1 trafienie")

o = fala(6)
strzelcy = [k for k in o.kosmici if o.rodzaj[k] == "strzelec"]
sprawdz(sorted(strzelcy) == sorted(k for k in o.kosmici if k[1] == 1) and o.kolor(strzelcy[0]) == 45
        and o.rodzaj[(0, 0)] == "pancerny", "fala 6: środkowy rząd to strzelcy (kolor 45), pancerni zostają")
k = strzelcy[0]
x0, y0 = o.pozycja(k)
o.cx = x0  # środek działa pod środkiem strzelca
tick(o)
sprawdz(len(o.szybkie_pociski) == 1 and o.szybkie_pociski[0][0] == x0 + 1, f"strzelec nad działem: szybki pocisk ({o.szybkie_pociski})")
y1 = o.szybkie_pociski[0][1]
tick(o)
sprawdz(o.szybkie_pociski and o.szybkie_pociski[0][1] == y1 + 1 and len(o.szybkie_pociski) == 1,
        "szybki pocisk 1 px na tick, strzelec czeka na przerwę")
o.oslony = set()
zycia = o.zycia
tick(o, 30)
sprawdz(o.zycia < zycia, "szybki pocisk trafia działo")

o = fala(9)
nurkowie_f = [k for k in o.kosmici if o.rodzaj[k] == "nurek"]
sprawdz(sorted(nurkowie_f) == sorted(k for k in o.kosmici if k[1] == 2) and o.kolor(nurkowie_f[0]) == 30,
        "fala 9: dolny rząd to nurkowie")
o._nurek_licznik = 10_000
o.oslony = set()
tick(o)
sprawdz(len(o.nurkowie) == 1 and len(o.kosmici) == 11 and o._zabici == 0, "nurek wychodzi z formacji (bez liczenia do zabitych)")
n = o.nurkowie[0]
y_n, wynik0 = n[1], o.wynik
tick(o, 4)
sprawdz(o.nurkowie and o.nurkowie[0][1] == y_n + 2, "nurek: 1 px w dół co 2 ticki")
o._zabij_nurka(o.nurkowie[0])
sprawdz(o.wynik == wynik0 + 3 * 9 and not o.nurkowie, f"zestrzelony nurek: 3 × fala ({o.wynik - wynik0})")
o.nurkowie = [[o.cx, 17]]
zycia = o.zycia
o.t = 0
tick(o, 3)
sprawdz(o.zycia == zycia - 1 and not o.nurkowie, "nurek dotyka działa = trafienie działa")
o.ulepszenie, o._ulepszenie_ticki = "tarcza", 1000
o.nurkowie = [[o.cx, 17]]
o.t = 0
tick(o, 3)
sprawdz(o.zycia == zycia - 1 and o.ulepszenie is None, "…z tarczą bez utraty życia")
o.nurkowie = [[0, 17]]
o.cx = 15
o.oslony = {(1, 18), (2, 19)}  # nurek wchodzi w nie w następnym kroku (w dół i w bok do działa)
tick(o, 8)
sprawdz(not o.nurkowie and o.wynik == wynik0 + 27 and not o.oslony,
        "nurek niszczy osłony po drodze, za wierszem 19 znika bez punktów")

o = fala(9)
o.kosmici = [(4, 2)]
o._nurek_licznik = 10_000
o.cx = 17
o.oslony = set()
try:
    etapy = []
    for _ in range(200):
        tick(o)
        etapy.append(o.etap)
    ok = True
except Exception as err:  # noqa: BLE001
    ok = False
    print("   ", repr(err))
wyszedl = etapy.index(10) if 10 in etapy else None
sprawdz(ok and wyszedl is not None and wyszedl > 5, f"ostatni kosmita jako nurek: bez wyjątku, fala 10 dopiero, gdy nurek "
        f"wyjdzie za planszę (tick {wyszedl})")
o = fala(9)
o.kosmici = [(4, 2)]
o._nurek_licznik = 10_000
o.cx = 17
tick(o)
sprawdz(o.nurkowie and not o.kosmici and o.etap == 9, "formacja pusta, nurek leci – fala trwa")
o._zabij_nurka(o.nurkowie[0])
tick(o)
sprawdz(o.etap == 10, "zestrzelony ostatni nurek = następna fala (boss)")

o = fala(2)
o.kosmici = [k for k in o.kosmici if k[1] == 2]  # wiersze 1–2 wolne
o._statek_za = 1
tick(o)
sprawdz(o.statek is not None and o._statek_za is None, f"statek bonusowy rusza, gdy wiersze 1–2 są wolne ({o.statek})")
frame = tick(o)
sprawdz(sum(1 for x in range(20) if frame[20 + x] == 100) == 3, "statek: 3 px w wierszu 1, kolor 100")
x_s = o.statek[0]
wynik0 = o.wynik
o.pociski = [(x_s + 1, 2)]
tick(o)
sprawdz(o.statek is None and o.wynik == wynik0 + 5 * 2, f"trafiony statek: 5 × fala ({o.wynik - wynik0})")

# poprawki z przeglądu (dk.8): zderzenie nurka co tick, bomba w locie wraca przy końcu fali; luki w testach
for parzysty in (0, 1):
    o = fala(9)
    o._nurek_licznik = -10_000
    o.oslony = set()
    o.cx = 10
    o.nurkowie = [[10, 18]]  # dolny wiersz nurka w wierszu 19, nad działem
    o.t = parzysty
    zycia = o.zycia
    tick(o)
    sprawdz(o.zycia == zycia - 1 and not o.nurkowie, f"nurek nad działem trafia w każdym ticku (t {parzysty})")
o = fala(2)
o.bomba, o.bomby = (5, 15), 2  # bomba w locie, licznik już zmniejszony
for k in list(o.kosmici):
    o._zabij(k)
tick(o)
sprawdz(o.etap == 3 and o.bomba is None and o.bomby == 3, f"bomba w locie wraca do zapasu przy końcu fali ({o.bomby})")
o = fala(4)
o.bomba, o.bomby = (5, 15), G.BOMBY_MAX
for k in list(o.kosmici):
    o._zabij(k)
tick(o)
sprawdz(o.bomby == G.BOMBY_MAX, f"…najwyżej {G.BOMBY_MAX} ({o.bomby})")
o = fala(9)
o._nurek_licznik = -10_000
o.oslony = set()
o.cx = 4
o.nurkowie = [[4, 8]]
dx_n, dy_n = max(((dx, dy) for dy, w in enumerate(G.KSZTALTY_KOSMITOW[2]) for dx, z in enumerate(w) if z == "#"),
                 key=lambda p: p[1])
o.pociski = [(4 + dx_n, 8 + dy_n + 1)]
wynik0 = o.wynik
tick(o)
sprawdz(not o.nurkowie and not o.pociski and o.wynik == wynik0 + 27, f"pocisk gracza zestrzeliwuje nurka ({o.wynik - wynik0})")
for bron in ("laser", "bomba"):
    o = fala(2)
    o.kosmici = []
    o.statek = [6, 1]
    wynik0 = o.wynik
    if bron == "laser":
        o.cx = 6  # promień w kolumnie cx + 1 = środek statku
        o._strzal_lasera()
    else:
        o._wybuch(7, 2)
    sprawdz(o.statek is None and o.wynik == wynik0 + 10, f"statek zestrzelony: {bron} ({o.wynik - wynik0})")
o = fala(2)
o.oslony = set()
o.ulepszenie, o._ulepszenie_ticki = "tarcza", 1000
o.szybkie_pociski = [(o.cx + 1, 18)]
zycia = o.zycia
tick(o)
sprawdz(o.zycia == zycia and o.ulepszenie is None and not o.szybkie_pociski, "tarcza chroni przed szybkim pociskiem")
o = G.utworz_gre("obrona", seed=3)
o.etap_startowy = 4
do_gry(o)
o._licznik = -10_000
o._strzal = -10_000
o.cx = 0
loty = 0
for _ in range(400):
    przed = o.statek
    tick(o)
    loty += przed is None and o.statek is not None
sprawdz(loty == 1, f"statek raz na falę ({loty})")

o = fala(5)
sprawdz(not o.kosmici and o.boss_zycie == 20 and o._statek_za is None and o.stan()["boss"] == 100,
        "fala 5: boss bez formacji i bez statku, życie 20, stan boss 100 %")
frame = tick(o)
sprawdz(sum(1 for x in range(20) if frame[20 + x] == 0) == 20 and sum(1 for v in frame if v == 150) == 21,
        "pasek życia bossa w wierszu 1, boss 21 px w kolorze 150")
o._traf_bossa(10)
frame = tick(o)
sprawdz(sum(1 for x in range(20) if frame[20 + x] == 0) == 10 and o.stan()["boss"] == 50, "pasek maleje z życiem")
o.bomby = 2
o._traf_bossa(10)
tick(o)
sprawdz(o.etap == 6 and o.bomby == 3 and o.boss_zycie is None and o.wynik == 100 and o.kropla is not None,
        f"pokonany boss: 20 × fala, +1 bomba, kropla na pewno, fala 6 ({o.etap}, {o.bomby}, {o.wynik})")
o = fala(10, "latwy")
sprawdz(o.boss_zycie == 17, f"łatwy: drugi boss 12 + 5 ({o.boss_zycie})")
o = fala(5)
o._licznik = 0
o._strzal = 0
try:
    for _ in range(500):
        tick(o)
        if o.faza != "gra":
            stuknij(o, "start")
    ok = True
except Exception as err:  # noqa: BLE001
    ok = False
    print("   ", repr(err))
sprawdz(ok, "fala bossa: 500 ticków bez wyjątku")
o = fala(5)
x0 = o.boss_x
tick(o, 6)
sprawdz(o.boss_x != x0 and 3 <= min(y for _, y in o.piksele_bossa()), "boss chodzi w bok i nie schodzi")
o._boss_salwa = 100
tick(o)
sprawdz(len(o.pociski_kosmitow) == 2, f"salwa bossa: 2 pociski ({o.pociski_kosmitow})")
o.ulepszenie, o._ulepszenie_ticki = "laser", 1000
o.cx = o.boss_x
zycie = o.boss_zycie
stuknij(o, "a")
tick(o)
sprawdz(o.boss_zycie == zycie - 2, "laser zabiera bossowi 2")
o.ulepszenie = None
o.pociski = [(o.boss_x + 3, 8)]
zycie = o.boss_zycie
tick(o)
sprawdz(o.boss_zycie == zycie - 1, "pocisk zabiera bossowi 1")
zycie = o.boss_zycie
o._wybuch(o.boss_x + 3, 6)
sprawdz(o.boss_zycie == zycie - 5, "bomba zabiera bossowi 5")

for etap in (1, 3, 5, 6, 9):
    for poziom in ("normalny", "latwy"):
        najwiecej, przejscia, partie = budzet("obrona", poziom, etap=etap)
        sprawdz(najwiecej <= G.LIMIT_ZMIAN and (partie >= 1 or etap == 5),
                f"Kosmiczne strzelanie fala {etap} {poziom}: 3000 ticków losowo (z B) – max {najwiecej} zmian poza "
                f"przejściem, {przejscia} przejść, {partie} partii")


# =================================================================== Pamięć kolorów
def do_kolejki_gracza(g, limit: int = 2000) -> list[str]:
    """Ticki do końca pokazu; zwraca kierunki, które świeciły (bez powtórzeń z rzędu)."""
    widziane: list[str] = []
    poprzedni = None
    for _ in range(limit):
        if g.tryb == "gracz":
            break
        tick(g)
        if g.swieci and g.swieci != poprzedni:
            widziane.append(g.swieci)
        poprzedni = g.swieci
    return widziane


def powtorz(g, sekwencja: list[str]) -> None:
    for k in sekwencja:
        stuknij(g, k)
        tick(g, 4)


m = G.utworz_gre("pamiec", seed=8)
do_gry(m)
sprawdz(len(m.seq) == 1 and m.tryb == "pokaz" and m.etap == 1, "Pamięć: runda 1, jedna strzałka, najpierw pokaz")
pokazane = do_kolejki_gracza(m)
sprawdz(pokazane == m.seq, f"pokaz świeci sekwencję ({pokazane} = {m.seq})")
zgodne = []
for runda in range(1, 4):
    powtorz(m, m.seq)
    sprawdz(m.wynik == runda and len(m.seq) == runda + 1 and m.etap == runda + 1,
            f"runda {runda} dobrze → sekwencja o 1 dłuższa ({len(m.seq)}), wynik {m.wynik}")
    zgodne.append(do_kolejki_gracza(m) == m.seq)
sprawdz(all(zgodne), f"pokaz każdej rundy świeci całą sekwencję ({zgodne})")
seq = list(m.seq)
zly = next(k for k in G.STRZALKI if k != seq[0])
stuknij(m, zly)
tick(m)
sprawdz(m.faza == "koniec" and m.wynik == 3, f"normalny: błąd kończy grę ({m.faza}, wynik {m.wynik})")

m = G.utworz_gre("pamiec", seed=8)
do_gry(m)
m.wcisnij(m.seq[0], True)  # naciśnięcie w trakcie pokazu
tick(m)
m.wcisnij(m.seq[0], False)
do_kolejki_gracza(m)
sprawdz(m.idx == 0 and m.wynik == 0 and m.faza == "gra", "naciśnięcia w trakcie pokazu się nie liczą")
tick(m, round(10 / 0.1) + 1)
sprawdz(m.faza == "koniec", f"10 s ciszy w kolejce gracza = błąd ({m.faza})")

m = G.utworz_gre("pamiec", {"poziom": "latwy"}, seed=8)
do_gry(m)
sprawdz(m._tempo() == (9, 4), "łatwy: świeci 9 ticków, przerwa 4")
do_kolejki_gracza(m)
zly = next(k for k in G.STRZALKI if k != m.seq[0])
stuknij(m, zly)
tick(m)
sprawdz(m.faza == "gra" and m.tryb == "pokaz" and m._powtorka, "łatwy: pierwszy błąd = pokaz jeszcze raz")
pokazane = do_kolejki_gracza(m)
sprawdz(pokazane == m.seq, "…tej samej sekwencji")
stuknij(m, zly)
tick(m)
sprawdz(m.faza == "koniec", "łatwy: drugi błąd w rundzie = koniec")
m = G.utworz_gre("pamiec", {"poziom": "latwy"}, seed=8)
do_gry(m)
do_kolejki_gracza(m)
stuknij(m, next(k for k in G.STRZALKI if k != m.seq[0]))
tick(m)
do_kolejki_gracza(m)
powtorz(m, m.seq)
sprawdz(m.wynik == 1 and not m._powtorka, "łatwy: powtórka odnawia się w nowej rundzie")
m.etap = 8
m.latwy = False
sprawdz(m._tempo() == (4, 2), "normalny od rundy 8: świeci 4, przerwa 2")
sprawdz(set(k[3] for k in G.STRZALKI.values()) == {15, 140, 90, 165}, "kolory: pomarańczowy, fioletowy, turkusowy, różowy")

for poziom in ("normalny", "latwy"):
    najwiecej, przejscia, partie = budzet("pamiec", poziom)
    sprawdz(najwiecej <= G.LIMIT_ZMIAN and partie >= 1,
            f"Pamięć {poziom}: 3000 ticków losowo – max {najwiecej} zmian poza przejściem, {przejscia} przejść, {partie} partii")

# =================================================================== Paletki
def paletki(tryb: str = "komputer", poziom: str = "normalny", seed: int = 1):
    """Paletki w fazie „gra”, po serwie (piłka w ruchu)."""
    g = G.utworz_gre("paletki", {"poziom": poziom, "tryb": tryb}, seed=seed)
    do_gry(g)
    g._serw = 0
    return g


def pilka(g, bx: int, by: int, kx: int, nach: int, v: float = 1.0, ax: float = 0.0) -> None:
    g.bx, g.by, g.kx, g.nach, g.v, g._ax, g._ay = bx, by, kx, nach, v, ax, 0.0


P = G.Paletki
sprawdz(P.id == "paletki" and P.name == "Paletki" and [k for k, c in G.GRY.items() if k != "kropka" and not c.ukryta]
        == ["waz", "cegly", "obrona", "pamiec", "paletki"], "Paletki: piąta gra (ostatni kafel), nazwa")
sprawdz(P.przyciski == ("gora", "dol", "start") and {x["id"]: x for x in G.lista_gier()}["paletki"]["tryby"]
        == ["komputer", "dwoje"], "Paletki: przyciski góra / dół / Start, tryby komputer i dwoje")

# odbicie od brzegu: wiersze 1 i 19, nigdy 0
g = paletki()
pilka(g, 10, 3, 1, -2)
wiersze = []
for _ in range(5):
    tick(g)
    wiersze.append(g.by)
sprawdz(min(wiersze) == 1 and 0 not in wiersze and g.nach == 2, f"piłka odbija się od wiersza 1 ({wiersze}, nach {g.nach})")
g = paletki()
pilka(g, 10, 17, -1, 2)
wiersze = []
for _ in range(5):
    tick(g)
    wiersze.append(g.by)
sprawdz(max(wiersze) == 19 and g.nach == -2, f"…i od wiersza 19 ({wiersze})")

# odbicie od lewej paletki: kąt z miejsca trafienia, przyspieszenie, VMAX
for y, nach_oczek in ((8, -2), (9, -1), (10, 1), (11, 2)):
    g = paletki()
    g.py[1] = 8
    pilka(g, 1, y, -1, 0, v=0.6, ax=0.5)
    tick(g)
    sprawdz(g.kx == 1 and g.bx == 2 and g.nach == nach_oczek and abs(g.v - 0.63) < 1e-9,
            f"odbicie pikselem {y - 8} paletki: nach {g.nach} (oczek. {nach_oczek}), v {g.v:.2f}")
g = paletki()
g.py[1] = 8
pilka(g, 1, 9, -1, 0, v=0.99, ax=0.5)
tick(g)
sprawdz(g.v == P.VMAX[0], f"prędkość nie przekracza VMAX ({g.v})")
# odbicie od prawej paletki (we dwoje – komputer nie rusza paletki): lustrzanie do lewej
for y, nach_oczek in ((8, -2), (9, -1), (10, 1), (11, 2)):
    g = paletki("dwoje")
    g.py[2] = 8
    pilka(g, 18, y, 1, 0, v=0.6, ax=0.5)
    tick(g)
    sprawdz(g.kx == -1 and g.bx == 17 and g.nach == nach_oczek and abs(g.v - 0.63) < 1e-9,
            f"odbicie od prawej paletki pikselem {y - 8}: nach {g.nach} (oczek. {nach_oczek}), bx {g.bx}")
g = paletki(poziom="latwy")
sprawdz(g.dl == 5 and P.VMAX[1] == 0.8, "łatwy: paletka 5, VMAX 0,8")
g.py[1] = 8
pilka(g, 1, 10, -1, 0, v=0.5, ax=0.5)
tick(g)
sprawdz(g.nach == 0 and abs(g.v - 0.52) < 1e-9, f"łatwy: środek paletki = poziomo, +0,02 ({g.nach}, {g.v:.2f})")

# minięta piłka: przelot przez kolumnę paletki, punkt dla drugiej strony, serw w stronę tracącego
g = paletki()
g.py[1] = 8
pilka(g, 1, 2, -1, 0)
tick(g)
sprawdz(g.bx == 0 and g.punkty == [0, 0], f"minięta piłka wchodzi w kolumnę paletki ({g.bx})")
tick(g)
sprawdz(g.punkty == [0, 1] and g.wynik == 0 and (g.bx, g.by) == (9, 10), f"punkt dla prawej, piłka na środku ({g.punkty})")
stoi = True
for _ in range(g._ticki(1.0)):
    stoi = stoi and (g.bx, g.by) == (9, 10)
    tick(g)
sprawdz(stoi and g._serw == 0 and g.kx == -1, f"serw po 1 s, w stronę tracącego (kx {g.kx})")
tick(g, 2)
sprawdz(g.bx == 8, f"po serwie piłka rusza ({g.bx})")

# z komputerem: sety, etap, koniec i rekord
wyniki = []
g = paletki()
g.przy_koncu = lambda w: (wyniki.append(w), True)[1]
v1 = g._v_startowa()
for _ in range(5):
    g._punkt(1)
sprawdz(g.etap == 2 and g.punkty == [0, 0] and g.przejscie and g.wynik == 5 and g.faza == "gra",
        f"5 punktów gracza: set 2, punkty od zera, przejście ({g.etap}, {g.punkty}, {g.wynik})")
sprawdz(g._v_startowa() > v1 and g._kx_serwu == -1, f"set 2: piłka szybsza ({v1:.2f} → {g._v_startowa():.2f}), serw do gracza")
g._punkt(1)
g._punkt(1)
for _ in range(5):
    g._punkt(2)
sprawdz(g.faza == "koniec" and wyniki == [7], f"5 punktów komputera: koniec, rekord z sumą punktów gracza ({wyniki})")
g = paletki()
x = g.py[1]
g.wcisnij("dol", True, 2)
g.wcisnij("dol", False, 2)
tick(g)
sprawdz(g.py[1] == x + 1, "z komputerem: naciśnięcie strony 2 rusza lewą paletką")
s = g.stan()
sprawdz(s["punkty"] == [0, 0] and s["tryb"] == "komputer" and s["strony"] == 1 and s["rekordy"] is True,
        f"stan(): punkty, tryb, strony, rekordy ({s['punkty']}, {s['tryb']}, {s['strony']}, {s['rekordy']})")

# we dwoje: strona 2 = prawa paletka, bez komputera, mecz do 5 bez rekordu
wyniki = []
g = paletki("dwoje")
g.przy_koncu = lambda w: (wyniki.append(w), True)[1]
l, p = g.py[1], g.py[2]
g.wcisnij("gora", True, 2)
g.wcisnij("gora", False, 2)
tick(g)
sprawdz(g.py[2] == p - 1 and g.py[1] == l, f"we dwoje: strona 2 rusza prawą paletką ({p} → {g.py[2]})")
g.wcisnij("dol", True, 1)
g.wcisnij("dol", False, 1)
tick(g)
sprawdz(g.py[1] == l + 1 and g.py[2] == p - 1, "…strona 1 lewą")
l, p = g.py[1], g.py[2]
tick(g, 60)
sprawdz(g.py[1] == l and g.py[2] == p, "paletka bez naciśnięć stoi (bez komputera)")
s = g.stan()
sprawdz(s["tryb"] == "dwoje" and s["strony"] == 2 and s["rekordy"] is False, f"stan we dwoje ({s['strony']}, {s['rekordy']})")
g.punkty = [0, 0]  # piłka mogła już minąć stojące paletki
for _ in range(4):
    g._punkt(2)
g._punkt(1)
g._punkt(1)
g._punkt(2)
sprawdz(g.faza == "koniec" and wyniki == [] and not g.nowy_rekord and g.punkty == [2, 5],
        f"we dwoje: pierwszy z 5 kończy mecz bez rekordu ({g.punkty}, {wyniki})")
frame = tick(g)
sprawdz(sum(1 for v in frame if v == P.LEWA) >= 5 and sum(1 for v in frame if v == P.PRAWA) >= 5
        and frame[10 * 20 + 9] == G.WHITE and frame[10 * 20 + 10] == G.WHITE, "ekran końca we dwoje: „2 – 5” w kolorach paletek")

# komputer da się ograć, a sam też zdobywa punkty. Autopilot gracza celuje brzegiem paletki i rusza późno (piłka
# w kolumnach 0–7, jak człowiek z opóźnieniem); bez spóźnienia paletka 1 px na tick dogania każdą piłkę.
g = G.utworz_gre("paletki", {"poziom": "normalny"}, seed=5)
zdobyte = {1: 0, 2: 0}
oryg = g._punkt


def licz(strona: int) -> None:
    zdobyte[strona] += 1
    oryg(strona)


g._punkt = licz
for _ in range(3000):
    if g.faza in ("czeka", "koniec") and g._tick_fazy > 15:
        stuknij(g, "start")
    elif g.faza == "gra" and g.kx < 0 and g.bx <= 7 and not g._serw:
        cel = g.by - (g.dl - 1 if g.nach > 0 else 0)  # piłka w brzeg paletki
        if g.py[1] < cel:
            stuknij(g, "dol")
        elif g.py[1] > cel:
            stuknij(g, "gora")
    tick(g)
    if zdobyte[1] and zdobyte[2]:
        break
sprawdz(zdobyte[1] >= 1 and zdobyte[2] >= 1, f"komputer do ogrania i sam zdobywa punkty ({zdobyte})")

for tryb in ("komputer", "dwoje"):
    for poziom in ("normalny", "latwy"):
        najwiecej, przejscia, partie = budzet("paletki", poziom, params={"tryb": tryb})
        sprawdz(najwiecej <= G.LIMIT_ZMIAN and partie >= 1,
                f"Paletki {tryb} {poziom}: 3000 ticków losowo – max {najwiecej} zmian poza przejściem, "
                f"{przejscia} przejść, {partie} partii")

# --- dk.10: menu gier na kurtynie (ukryta „gra”)
KAFLE = [("waz", None), ("cegly", None), ("obrona", None), ("pamiec", None), ("paletki", "komputer"),
         ("paletki", "dwoje"), ("kropka", None)]
sprawdz(G.kafle_menu() == KAFLE, f"menu: kafle widocznych gier w kolejności, Paletki dwa razy ({G.kafle_menu()})")
lista = {g["id"]: g for g in G.lista_gier()}
sprawdz(lista["menu"]["ukryta"] is True and not any(g["ukryta"] for k, g in lista.items() if k != "menu"),
        "menu: lista_gier ma pole ukryta (tylko menu)")
sprawdz(lista["menu"]["przyciski"] == list(G.PRZYCISKI), "menu: przyciski kierunki, A, B, Start")
m = G.utworz_gre("menu")
konce: list = []
m.przy_koncu = lambda w: konce.append(w) or True
sprawdz(m.kafel == 0 and m.faza == "menu" and m.stan()["rekordy"] is False and m.stan()["kafel"] == "waz",
        f"menu bez ostatniej: pierwszy kafel, faza menu, bez rekordu ({m.stan()})")
tick(m)
sprawdz(m.przejscie, "menu: pierwsza klatka to przejście (zastępuje kurtynę)")
tick(m)
sprawdz(not m.przejscie and not m.zakonczona, "menu: klatka bez naciśnięcia – bez przejścia, menu trwa")
for p, oczek in (("prawo", 1), ("prawo", 2), ("dol", 3), ("lewo", 2), ("gora", 1), ("lewo", 0), ("lewo", 6),
                 ("prawo", 0)):
    stuknij(m, p)
    tick(m)
    sprawdz(m.kafel == oczek, f"menu: {p} → kafel {oczek} (jest {m.kafel}, w kółko)")
stuknij(m, "prawo")
stuknij(m, "prawo")
tick(m)
sprawdz(m.kafel == 2, "menu: dwa naciśnięcia w jednym ticku = dwa kafle")
stuknij(m, "start")
tick(m)
sprawdz(m.zakonczona and m.wybor == {"gra": "obrona", "tryb": None} and m.faza == "menu",
        f"menu: Start wybiera (bez pauzy) ({m.wybor}, {m.faza})")
stuknij(m, "prawo")
tick(m)
sprawdz(m.kafel == 2 and m.wybor["gra"] == "obrona", "menu: po wyborze naciśnięcia nic nie zmieniają")
m = G.utworz_gre("menu", {"ostatnia": "paletki:dwoje"})
sprawdz(m.kafel == 5 and m.stan()["kafel_nazwa"] == "Paletki – 2 graczy", f"menu: ostatnia zaznacza kafel ({m.kafel})")
stuknij(m, "a")
tick(m)
sprawdz(m.wybor == {"gra": "paletki", "tryb": "dwoje"}, f"menu: A wybiera Paletki z trybem ({m.wybor})")
m = G.utworz_gre("menu", {"ostatnia": "nie_ma_takiej"})
stuknij(m, "b")
tick(m)
sprawdz(m.kafel == 0 and m.zakonczona and m.wybor is None, "menu: nieznana ostatnia = pierwszy kafel; B bez wyboru")
m = G.utworz_gre("menu", {"ostatnia": "waz"})
m.przy_koncu = lambda w: konce.append(w) or True
fazy = set()
for _ in range(300):
    stuknij(m, "prawo")
    tick(m)
    fazy.add(m.faza)
sprawdz(fazy == {"menu"} and not konce and not m.zakonczona,
        f"menu: 300 ticków – zawsze faza menu, bez rekordu, bez końca ({fazy}, {konce})")
klatki = []
for i in range(len(KAFLE)):
    m.kafel = i
    fr = E.blank()
    m.rysuj(fr)
    klatki.append(fr)
piksele = {k: sum(len(w.replace(".", "")) for _, _, ws, _ in G.PIKTOGRAMY[k] for w in ws)
           for k in G.PIKTOGRAMY}
sprawdz(all(n <= 36 for n in piksele.values()), f"menu: piktogramy ≤ 36 pikseli ({piksele})")
najwiecej = max(G.zmiany(a, b) for a in klatki for b in klatki)
sprawdz(najwiecej <= G.LIMIT_ZMIAN, f"menu: zmiana dowolnego kafla na dowolny ≤ LIMIT_ZMIAN ({najwiecej})")
sprawdz(len({tuple(k) for k in klatki}) == len(KAFLE), "menu: każdy kafel wygląda inaczej (Paletki 1 i 2 kropki)")
sprawdz(sum(1 for x in range(20) if klatki[6][19 * 20 + x] == E.WHITE) == 1
        and sum(1 for x in range(20) if klatki[6][19 * 20 + x] != E.OFF) == len(KAFLE),
        "menu: kropki pozycji w ostatnim wierszu, wybrana biała")
sprawdz(sum(1 for p in klatki[6] if p != E.OFF) > len(KAFLE), "menu: gra bez piktogramu – litera nazwy")

print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
