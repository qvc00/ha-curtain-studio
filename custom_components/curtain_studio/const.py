"""Constants for Curtain Studio for Hello Fairy (curtain_studio)."""

DOMAIN = "curtain_studio"
HF_DOMAIN = "hello_fairy_ble"

WIDTH = 20
HEIGHT = 20
PIXELS = WIDTH * HEIGHT
OFF = 254
WHITE = 255
MAX_HUE_BYTE = 180

CONF_ADDRESS = "address"
CONF_PROFILE = "profile"

PANEL_URL = "curtain-studio"
PANEL_COMPONENT = "curtain-studio-panel"
# The "Gry" page (games): every signed-in user, no admin.
PANEL_GRY_URL = "curtain-games"
PANEL_GRY_COMPONENT = "curtain-studio-gry"
STATIC_URL = "/curtain_studio_static"

SIGNAL_STATUS = "curtain_studio_status_{}"
# Game state (score, lives, phase) for the "Gry" panel; never through the entity status (recorder rows).
SIGNAL_GRA = f"{DOMAIN}_gra_{{}}"
# Players or records changed (rekordy.py, saved to .storage/curtain_studio.gry).
SIGNAL_REKORDY = f"{DOMAIN}_rekordy"
# A game ends by itself after this many seconds without a button press, and the curtain gets back what it showed.
GRA_BEZCZYNNOSC_S = 120

# Upload pacing profiles (seconds). "safe" reproduces Hello Fairy's captured timing.
PROFILES: dict[str, dict[str, float]] = {
    "safe": {"init": 0.0165, "draw": 0.25, "packet": 0.30, "process": 1.20, "commit": 0.02, "show": 0.20},
    "fast": {"init": 0.0165, "draw": 0.12, "packet": 0.12, "process": 0.45, "commit": 0.02, "show": 0.06},
    # Between fast (clean on the curtain) and turbo (curtain falls behind after ~5 pictures).
    "quick": {"init": 0.0125, "draw": 0.08, "packet": 0.08, "process": 0.30, "commit": 0.015, "show": 0.04},
    "turbo": {"init": 0.01, "draw": 0.06, "packet": 0.05, "process": 0.18, "commit": 0.01, "show": 0.02},
    "max": {"init": 0.005, "draw": 0.03, "packet": 0.02, "process": 0.06, "commit": 0.005, "show": 0.0},
}
DEFAULT_PROFILE = "safe"

# Native movement ids for the final D0 "show" packet (DIY type 3 curtains).
MOVEMENTS = {
    "still": 0,
    "up": 1,
    "down": 2,
    "left": 3,
    "right": 4,
    "blink": 5,
    "breathe": 6,
    "loop_up": 7,
    "loop_down": 8,
    "loop_left": 9,
    "loop_right": 10,
}
