"""Test kopii Curtain Studio w repo: pomocnik ładuje czyste moduły bez HA, stan wyjściowy 2.3.0 (bez sieci).

    python3 tests/test_kurtyna_cs.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

TU = Path(__file__).resolve().parent
sys.path.insert(0, str(TU))
from kurtyna_cs import KATALOG, modul  # noqa: E402

BLEDY: list[str] = []


def sprawdz(warunek: bool, opis: str) -> None:
    print(("OK    " if warunek else "BŁĄD  ") + opis)
    if not warunek:
        BLEDY.append(opis)


CZYSTE = ("const", "color", "protocol", "font", "render", "effects", "gallery", "icons", "animacje", "gry", "rekordy")
for nazwa in CZYSTE:
    try:
        modul(nazwa)
        sprawdz(True, f"{nazwa}.py ładuje się bez HA")
    except Exception as e:  # noqa: BLE001 – test ma pokazać każdy błąd importu
        sprawdz(False, f"{nazwa}.py ładuje się bez HA ({type(e).__name__}: {e})")
sprawdz("homeassistant" not in sys.modules, "żaden czysty moduł nie ciągnie homeassistant")

const, color, effects = modul("const"), modul("color"), modul("effects")
sprawdz((const.WIDTH, const.HEIGHT, const.PIXELS) == (20, 20, 400), "kurtyna 20×20 = 400 pikseli")
sprawdz((const.OFF, const.WHITE, const.MAX_HUE_BYTE) == (254, 255, 180), "bajty: 254 wyłączony, 255 biały, odcień 0–180")
sprawdz(color.NAMED["yellow"] == 30, f"nazwa yellow = bajt 30 (60° HSV; dioda: 18) ({color.NAMED['yellow']})")
sprawdz(color.NAMED["red"] == 0 and color.NAMED["off"] == 254 and color.NAMED["white"] == 255, "red 0, off 254, white 255")

ids = {e["id"] for e in effects.effect_list()}
for e in ("chase", "blocks", "snake", "pong", "xmas_lights", "xmas_tree", "baubles", "advent", "icicles", "sleigh",
          "warm_star", "old_town"):
    sprawdz(e in ids, f"efekt {e} jest na liście")

manifest = json.loads((KATALOG / "manifest.json").read_text())
sprawdz(manifest["domain"] == "curtain_studio", "manifest: domena curtain_studio")
sprawdz(manifest["version"].startswith("2.3.0"), f"manifest: wersja 2.3.0[+dk.N] ({manifest['version']})")
sprawdz((KATALOG.parents[1] / "LICENSE").is_file(), "LICENSE autora (MIT) w repo")

print()
if BLEDY:
    print(f"BŁĘDY: {len(BLEDY)}")
    sys.exit(1)
print("Wszystkie testy OK")
