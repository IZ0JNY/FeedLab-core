# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Identity of the program that uses FeedLab-core (FeedLab, mm-FeedLab, FeedLab cm, ...).

The core never names a program itself: drawings, reports, exported scripts, the settings folder and the
manuals read these values, which each program sets once at start-up with `configure()`, before the user
interface is built. Values are read at call time, so a late `configure()` still applies everywhere.
"""
NAME = "FeedLab"                       # shown in drawings, reports, exported scripts
VERSION = "0.0.0"                      # the program's version (project files keep it as app_version)
DIRNAME = "FeedLab"                    # settings folder (<config>/DIRNAME) and Documents/DIRNAME
REPO = "IZ0JNY/FeedLab"                # GitHub repository of the program
F_MIN_GHZ = 10.0                       # frequency range the program offers
F_MAX_GHZ = 260.0
LOW_BANDS_LAST_GHZ = 0.0               # bands below this go after the others in menus and examples (mm-FeedLab: 20)
MANUALS = {"it": "FeedLab_Manuale_IT.pdf", "en": "FeedLab_User_Manual_EN.pdf"}
FULL_WAVE = False                      # the program has Palace (frequency-domain FEM) next to openEMS
SERVERS = True                         # ... and, with FULL_WAVE, may run them on Linux servers (False: on this PC only)
RENAME: tuple = ()                     # (old, new) names put in every text shown, e.g. (("Full-wave openEMS", "Full-wave"),)
FEED_NAMES: dict = {}                   # names of the program\'s own feeds {kind: Italian name}, for the job lists
TEXTS: list = []                       # the program's own (italiano, English) texts, added to i18n_catalog


def configure(**values) -> None:
    """Set the program's identity, e.g. configure(name="mm-FeedLab", version="0.4")."""
    g = globals()
    for k, v in values.items():
        key = k.upper()
        if key not in g or key.startswith("_") or callable(g[key]):
            raise KeyError(f"feedlab_core.product: unknown setting {k!r}")
        g[key] = v
