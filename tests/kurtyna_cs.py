"""Pomocnik: ładuje czyste moduły Curtain Studio (bez Home Assistanta) do testów i narzędzi.

Import przez pakiet `custom_components.curtain_studio` uruchomiłby `__init__.py` (import homeassistant), więc
moduły ładujemy pod sztuczną nazwą pakietu, której `__init__` jest pusty. Moduły bez HA: `const`, `color`,
`protocol`, `font`, `render`, `effects`, `gallery`, `icons`, `calibration`.

    from kurtyna_cs import modul
    color = modul("color")
    stary_render = modul("render", katalog=Path("/tmp/cs-2.3.0"), pakiet="cs_stara")
"""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

KATALOG = Path(__file__).resolve().parents[1] / "custom_components" / "curtain_studio"


def modul(nazwa: str, katalog: Path = KATALOG, pakiet: str = "cs_kopia"):
    """Moduł `nazwa` z folderu `katalog`, załadowany jako `<pakiet>.<nazwa>` (pakiet bez `__init__.py`)."""
    if pakiet not in sys.modules:
        p = types.ModuleType(pakiet)
        p.__path__ = [str(katalog)]
        sys.modules[pakiet] = p
    return importlib.import_module(f"{pakiet}.{nazwa}")
