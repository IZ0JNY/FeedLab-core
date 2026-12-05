# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""FeedLab-core — the engine shared by the FeedLab programs (FeedLab, FeedLab mm, FeedLab LSCX).

Design and analysis of microwave dish feeds: geometry, mode matching, openEMS, mechanics (flanges, λ/4 plate,
mounting, CNC), 3D, drawings, STEP/STL, reports, project files and the IT/EN interface texts. Each program sets
its name, version and frequency range with `feedlab_core.product.configure()`.

Knowledge base: W1GHZ Online Microwave Antenna Book (Paul W1GHZ), OE2IGL design guides (Gerald OE2IGL),
Kildal, Milligan, Baars. See docs/KNOWLEDGE_BASE.md.
"""
from . import product  # noqa: F401  (first: the program configures it before using the rest)
from . import waveguide, reflector, patterns, efficiency, horns, cassegrain, noise  # noqa: F401

__version__ = "1.0.0"                  # version of the core (the program has its own: product.VERSION)
