#!/usr/bin/env python3
"""Porównanie zamiany zdjęć na kurtynę 20×20: oryginał | stara zamiana (Curtain Studio 2.3.0) | nowa (ten fork).

Kropki LED w odcieniach zamierzonych (bez kalibracji W, tak jak podgląd w panelu). Stara zamiana: moduły `render`,
`color`, `const`, `font`, `icons` z tagu autora `v2.3.0` (`git show`) w katalogu tymczasowym. Zdjęcia
nie trafiają do repo – wynik domyślnie w ~/kurtyna-podglad/ .

    python3 tools/zdjecie.py ~/kurtyna-zdjecia/*.jpg [--wyjscie KATALOG] [--tryb drawing] [--tlo keep]
        [--bez-przyciecia] [--dopasowanie contain|cover|stretch]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from kurtyna_cs import modul  # noqa: E402

TAG = "v2.3.0"  # upstream release the comparison starts from
STARE = ("const", "color", "font", "icons", "render")
BOK = 320  # bok jednego panelu w px
KROPKA = BOK // 20


def stara_kopia(katalog: Path) -> None:
    for nazwa in STARE:
        tresc = subprocess.run(["git", "show", f"{TAG}:custom_components/curtain_studio/{nazwa}.py"], cwd=REPO,
                               capture_output=True, check=True).stdout
        (katalog / f"{nazwa}.py").write_bytes(tresc)


def panel_led(frame: list[int], byte_to_rgb) -> Image.Image:
    img = Image.new("RGB", (BOK, BOK), (12, 12, 12))
    d = ImageDraw.Draw(img)
    for i, p in enumerate(frame):
        x, y = (i % 20) * KROPKA, (i // 20) * KROPKA
        box = (x + 2, y + 2, x + KROPKA - 3, y + KROPKA - 3)
        if p == 254:
            d.ellipse(box, outline=(45, 45, 45))
        else:
            d.ellipse(box, fill=byte_to_rgb(p))
    return img


def porownaj(plik: Path, wyjscie: Path, stary_render, nowy_render, kolor, opcje: dict) -> Path:
    dane = plik.read_bytes()
    stary = stary_render.image_to_frames(dane, fit=opcje["fit"])[0][0]
    nowy = nowy_render.image_to_frames(dane, **opcje)[0][0]
    oryg = ImageOps.exif_transpose(Image.open(plik)).convert("RGB")
    oryg = ImageOps.contain(oryg, (BOK, BOK))
    cale = Image.new("RGB", (3 * BOK + 40, BOK + 30), (30, 30, 30))
    cale.paste(oryg, ((BOK - oryg.width) // 2, 30 + (BOK - oryg.height) // 2))
    cale.paste(panel_led(stary, kolor.byte_to_rgb), (BOK + 20, 30))
    cale.paste(panel_led(nowy, kolor.byte_to_rgb), (2 * BOK + 40, 30))
    d = ImageDraw.Draw(cale)
    for x, tekst in ((5, plik.name), (BOK + 25, "stara (2.3.0)"), (2 * BOK + 45, f"nowa ({opcje['mode']})")):
        d.text((x, 8), tekst, fill=(230, 230, 230))
    wyjscie.mkdir(parents=True, exist_ok=True)
    cel = wyjscie / f"{plik.stem}-porownanie.png"
    cale.save(cel)
    return cel


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="zdjecie.py", description=__doc__.splitlines()[0])
    ap.add_argument("pliki", nargs="+", type=Path)
    ap.add_argument("--wyjscie", type=Path, default=Path.home() / "kurtyna-podglad")
    ap.add_argument("--tryb", choices=["photo", "drawing"], default="photo")
    ap.add_argument("--tlo", choices=["auto", "keep"], default="auto")
    ap.add_argument("--bez-przyciecia", action="store_true")
    ap.add_argument("--dopasowanie", choices=["contain", "cover", "stretch"], default="contain")
    a = ap.parse_args(argv)
    opcje = {"fit": a.dopasowanie, "mode": a.tryb, "background": a.tlo, "crop": not a.bez_przyciecia}
    nowy, kolor = modul("render"), modul("color")
    kod = 0
    with tempfile.TemporaryDirectory(prefix="cs-2.3.0-") as tmp:
        stara_kopia(Path(tmp))
        stary = modul("render", katalog=Path(tmp), pakiet="cs_stara")
        for plik in a.pliki:
            try:
                print(porownaj(plik, a.wyjscie.expanduser(), stary, nowy, kolor, opcje))
            except Exception as e:  # noqa: BLE001 – jedno złe zdjęcie nie przerywa reszty
                print(f"{plik}: BŁĄD {type(e).__name__}: {e}", file=sys.stderr)
                kod = 1
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
