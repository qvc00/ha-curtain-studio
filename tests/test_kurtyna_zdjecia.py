"""Test zamiany zdjęć na 20×20 (custom_components/curtain_studio/render.py image_to_frames, faza 3B) – bez HA.

Osiem obrazków generowanych w teście (Pillow): szachownica czerwono-zielona, czarna sylwetka na przezroczystym,
czerwone koło na białym JPEG, JPEG z EXIF orientation 6, piksel-art 20×20, szary gradient, rysunek, GIF z szumem.

    python3 tests/test_kurtyna_zdjecia.py
"""

from __future__ import annotations

import io
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kurtyna_cs import modul  # noqa: E402

R = modul("render")
C = modul("color")
BLEDY: list[str] = []
OFF, WHITE = 254, 255


def sprawdz(warunek: bool, opis: str) -> None:
    print(("OK    " if warunek else "BŁĄD  ") + opis)
    if not warunek:
        BLEDY.append(opis)


def zapisz(img: Image.Image, fmt: str = "PNG", **kw) -> bytes:
    buf = io.BytesIO()
    img.save(buf, fmt, **kw)
    return buf.getvalue()


def odl(a: int, b: int) -> int:
    d = abs(a - b) % 180
    return min(d, 180 - d)


def piksel(frame: list[int], x: int, y: int) -> int:
    return frame[y * 20 + x]


# 1. Szachownica czerwono-zielona (pola 30 px, granice nie trafiają w komórki) → tylko czerwone i zielone.
img = Image.new("RGB", (200, 200))
d = ImageDraw.Draw(img)
for y in range(0, 200, 30):
    for x in range(0, 200, 30):
        d.rectangle((x, y, x + 29, y + 29), fill=(255, 0, 0) if (x // 30 + y // 30) % 2 else (0, 255, 0))
f = R.image_to_frames(zapisz(img))[0][0]
odcienie = [p for p in f if p <= 180]
zle = [p for p in odcienie if odl(p, 0) > 6 and odl(p, 60) > 6]
sprawdz(len(odcienie) == 400 and not zle, f"szachownica: tylko czerwone i zielone, bez oliwkowych (złe: {sorted(set(zle))})")
sprawdz(min(sum(1 for p in odcienie if odl(p, 0) <= 6), sum(1 for p in odcienie if odl(p, 60) <= 6)) > 120,
        "szachownica: oba kolory w podobnej liczbie")

# 2. Czarna sylwetka na przezroczystym → sylwetka świeci, tło zgaszone.
img = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
ImageDraw.Draw(img).ellipse((20, 10, 100, 110), fill=(10, 10, 10, 255))
f = R.image_to_frames(zapisz(img))[0][0]
sprawdz(piksel(f, 10, 10) == WHITE, f"sylwetka na przezroczystym świeci ({piksel(f, 10, 10)})")
sprawdz(piksel(f, 0, 0) == OFF and piksel(f, 19, 19) == OFF, "tło przezroczyste zgaszone")
sprawdz(sum(1 for p in f if p == WHITE) > 150, "sylwetka przycięta wypełnia kadr")

# 3. Czerwone koło na białym tle (JPEG) → tło zgaszone, koło przycięte zajmuje ≥ 60 % kadru.
img = Image.new("RGB", (240, 200), (255, 255, 255))
ImageDraw.Draw(img).ellipse((90, 70, 150, 130), fill=(220, 20, 30))
f = R.image_to_frames(zapisz(img, "JPEG", quality=80))[0][0]
zapalone = [(i % 20, i // 20) for i, p in enumerate(f) if p != OFF]
sprawdz(WHITE not in f, f"białe tło JPEG zgaszone ({f.count(WHITE)} białych)")
szer = max(x for x, _ in zapalone) - min(x for x, _ in zapalone) + 1 if zapalone else 0
sprawdz(szer >= 12, f"koło przycięte: szerokość {szer} z 20 (≥ 60 %)")
sprawdz(all(odl(p, 0) <= 6 for p in f if p <= 180), "koło czerwone")
f_stare = R.image_to_frames(zapisz(img, "JPEG", quality=80), background="keep", crop=False)[0][0]
sprawdz(f_stare.count(WHITE) > 250, "background=keep, crop=False: tło zostaje (wyłącznik)")

# 4. JPEG z EXIF orientation 6 → obrócony do pionu (lewa strona zapisu = góra).
img = Image.new("RGB", (160, 80))
d = ImageDraw.Draw(img)
d.rectangle((0, 0, 79, 79), fill=(255, 0, 0))
d.rectangle((80, 0, 159, 79), fill=(0, 0, 255))
exif = Image.Exif()
exif[0x0112] = 6
f = R.image_to_frames(zapisz(img, "JPEG", quality=90, exif=exif.tobytes()))[0][0]
gora, dol = piksel(f, 10, 3), piksel(f, 10, 16)
sprawdz(gora <= 180 and odl(gora, 0) <= 6 and dol <= 180 and odl(dol, 120) <= 6, f"EXIF 6: góra czerwona, dół niebieski ({gora}, {dol})")
sprawdz(piksel(f, 1, 10) == OFF, "EXIF 6: pion w kadrze, boki puste")
# 4b. Zdjęcie z telefonu jako MPO (JPEG z drugim, podglądowym obrazem) → jedna klatka, obrót z EXIF jak JPEG.
podglad = Image.new("RGB", (160, 80), (0, 255, 0))
klatki = R.image_to_frames(zapisz(img, "MPO", quality=90, exif=exif.tobytes(), save_all=True, append_images=[podglad]))
f = klatki[0][0]
gora, dol = piksel(f, 10, 3), piksel(f, 10, 16)
sprawdz(len(klatki) == 1, f"MPO: jedna klatka, bez obrazu podglądowego ({len(klatki)})")
sprawdz(gora <= 180 and odl(gora, 0) <= 6 and dol <= 180 and odl(dol, 120) <= 6, f"MPO z EXIF 6: góra czerwona, dół niebieski ({gora}, {dol})")

# 5. Piksel-art 20×20 PNG → bajty równe nazwom (1:1).
nazwy = ["red", "orange", "yellow", "lime", "green", "cyan", "sky", "blue", "purple", "pink", "white", "off"]
wzor = [C.NAMED[nazwy[(x + y) % len(nazwy)]] for y in range(20) for x in range(20)]
img = Image.new("RGB", (20, 20))
img.putdata([C.byte_to_rgb(b) for b in wzor])
f = R.image_to_frames(zapisz(img))[0][0]
rozne = sorted({(a, b) for a, b in zip(wzor, f) if a != b})
sprawdz(f == wzor, f"piksel-art 20×20: bajty jak nazwy (różne: {rozne[:5]})")

# 6. Szary gradient → tylko 254 / 255.
img = Image.new("RGB", (256, 60))
img.putdata([(x, x, x) for _ in range(60) for x in range(256)])
f = R.image_to_frames(zapisz(img))[0][0]
sprawdz(set(f) <= {OFF, WHITE} and {OFF, WHITE} <= set(f), f"szary gradient: tylko 254/255 ({sorted(set(f))[:6]})")

# 7. Rysunek: czarny kwadrat konturem na białym, mode=drawing → linie świecą, papier zgaszony.
img = Image.new("RGB", (200, 200), (255, 255, 255))
ImageDraw.Draw(img).rectangle((30, 30, 170, 170), outline=(0, 0, 0), width=4)
f = R.image_to_frames(zapisz(img), mode="drawing")[0][0]
srodek = [piksel(f, x, y) for x in range(7, 13) for y in range(7, 13)]
wiersz = [piksel(f, x, 10) for x in range(20)]
sprawdz(set(srodek) == {OFF}, "rysunek: wnętrze (papier) zgaszone")
sprawdz(WHITE in wiersz[:4] and WHITE in wiersz[16:], f"rysunek: boki kwadratu świecą ({wiersz})")
sprawdz(not any(p <= 180 for p in f), "rysunek: czarny tusz = biały, bez odcieni")

# 8. GIF z szumem → histereza daje mniej zmienionych pikseli między klatkami.
random.seed(7)
baza = Image.new("RGB", (100, 100))
baza.putdata([(min(255, 120 + x), 150, max(0, 200 - y)) for y in range(100) for x in range(100)])
klatki = []
for _ in range(6):
    k = baza.copy()
    k.putdata([tuple(max(0, min(255, c + random.randint(-35, 35))) for c in px) for px in baza.getdata()])
    klatki.append(k)
buf = io.BytesIO()
klatki[0].save(buf, "GIF", save_all=True, append_images=klatki[1:], duration=200, loop=0)
dane = buf.getvalue()


def zmiany(frames: list) -> int:
    ff = [f for f, _ in frames]
    return sum(sum(1 for a, b in zip(x, y) if a != b) for x, y in zip(ff, ff[1:]))


z_histereza = zmiany(R.image_to_frames(dane, background="keep"))
oryg = R._cell
R._cell = lambda values, mode, previous: oryg(values, mode, None)
try:
    bez = zmiany(R.image_to_frames(dane, background="keep"))
finally:
    R._cell = oryg
sprawdz(z_histereza < bez, f"GIF z szumem: histereza {z_histereza} zmian < bez {bez}")

print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
