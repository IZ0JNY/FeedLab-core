# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Online CNC machining services suggested next to the cost estimate (links only: FeedLab sends nothing).

Every service takes a STEP file and computes the price online at the upload (only online services: Ivan,
2026-12-04). List checked on 2026-12-04; the sites change: update it when a link dies.
"""
from __future__ import annotations

# three groups, online services only (instant quote at the upload) (Ivan, 2026-12-04: «ASIA EUROPE USA»,
# «metti solo online workshop»); Italy is inside Europe
REGIONS = [("asia", "Asia", "Asia"), ("eu", "Europa", "Europe"), ("na", "USA", "USA")]

# (name, url, city, country IT, country EN, region, instant quote, marketplace = network of many workshops)
SERVICES = [
    ("Weerg", "https://www.weerg.com/", "Gaggio di Marcon (VE)", "Italia", "Italy", "eu", True, False),
    ("Xometry Europe", "https://xometry.eu/en/", "Hohenbrunn (München)", "Germania", "Germany", "eu", True, True),
    ("Protolabs", "https://www.protolabs.com/it-it/servizi/lavorazione-cnc/", "Putzbrunn (München)", "Germania", "Germany", "eu", True, False),
    ("Protolabs Network", "https://www.hubs.com/cnc-machining-service", "Amsterdam", "Paesi Bassi", "Netherlands", "eu", True, True),
    ("Laserhub", "https://laserhub.com/cnc/fraesteile/", "Stuttgart", "Germania", "Germany", "eu", True, True),
    ("InstaWerk", "https://instawerk.com/", "Stuttgart", "Germania", "Germany", "eu", True, True),
    ("MakerVerse", "https://www.makerverse.com/", "Berlin", "Germania", "Germany", "eu", True, True),
    ("Craftcloud", "https://craftcloud3d.com/en/lp/cnc-machining-services", "München", "Germania", "Germany", "eu", True, True),
    ("PartQuote", "https://partquote.eu/en", "", "Paesi Bassi", "Netherlands", "eu", True, False),
    ("Prodimode", "https://prodimode.com/cnc-machining-in-portugal-porto/", "Porto", "Portogallo", "Portugal", "eu", True, False),
    ("Fractory", "https://fractory.com/", "Manchester", "Regno Unito", "United Kingdom", "eu", True, True),
    ("Xometry", "https://www.xometry.com/manufacturing/cnc-machining-service", "Maryland", "USA", "USA", "na", True, True),
    ("Protolabs", "https://www.protolabs.com/", "Maple Plain (MN)", "USA", "USA", "na", True, False),
    ("Fictiv", "https://www.fictiv.com/capabilities/cnc-machining-services", "California", "USA", "USA", "na", True, True),
    ("SendCutSend", "https://sendcutsend.com/services/cnc-machining/", "Reno (NV)", "USA", "USA", "na", True, False),
    ("eMachineShop", "https://www.emachineshop.com/cnc-machining-services/", "Mahwah (NJ)", "USA", "USA", "na", True, False),
    ("PartsBadger", "https://parts-badger.com/", "Cedarburg (WI)", "USA", "USA", "na", True, False),
    ("Quickparts", "https://quickparts.com/", "", "USA", "USA", "na", True, False),
    ("Prototek", "https://prototek.com/", "Contoocook (NH)", "USA", "USA", "na", True, False),
    ("JLCCNC", "https://jlccnc.com/", "Shenzhen", "Cina", "China", "asia", True, False),
    ("PCBWay", "https://www.pcbway.com/rapid-prototyping/CNC-machining/", "Hangzhou", "Cina", "China", "asia", True, False),
    ("RapidDirect", "https://www.rapiddirect.com/services/cnc-machining/", "Shenzhen", "Cina", "China", "asia", True, False),
    ("meviy (MISUMI)", "https://meviy.misumi-ec.com/en_gb-gb/pages/products/cnc-milling", "Tokyo", "Giappone", "Japan", "asia", True, False),
]


def by_region(region: str, lang: str = "it") -> list[tuple]:
    """Services of a region, sorted by country (in the shown language) and then by name."""
    return sorted((s for s in SERVICES if s[5] == region),
                  key=lambda s: ((s[4] if lang == "en" else s[3]).lower(), s[0].lower()))


def line(s: tuple, lang: str = "it") -> str:
    """Markdown line: «[Name](url) — City, Country» (+ «network of workshops» for the marketplaces)."""
    name, url, city, c_it, c_en, _reg, _instant, market = s
    country = c_en if lang == "en" else c_it
    where = f"{city}, {country}" if city else country
    tag = (" · " + ("network of workshops" if lang == "en" else "rete di officine")) if market else ""
    return f"[{name}]({url}) — {where}{tag}"
