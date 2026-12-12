# taglet: print settings by kind of filament. The families, their names
# and temperatures are Kiln Edge's (kiln-edge python/kiln_edge_lib/
# materials.py), so a filament prints here as Kiln Edge tunes it; the
# speeds and densities are this plugin's own.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import re

# Per family:
#   title       shown on the page
#   temp        default nozzle °C when the slot names none
#   bed         bed °C when the slot names none
#   fan         part fan 0-255 after the first layer
#   retract     mm; retract_speed mm/s (PLA: 1.4 mm at 35 mm/s, Kiln OS's own
#               AD5X slicer profile for its direct-drive extruder; 0.8 left
#               strings between letters at 220 °C)
#   max_flow    mm³/s the moves stay under (a safe melt rate, a third of
#               the way up Kiln Edge's sweep)
#   density     g/cm³, for the filament weight
FAMILIES = {
    "PLA": dict(title="PLA", temp=210, bed=60, fan=255, retract=1.4,
                retract_speed=35, max_flow=15.0, density=1.24),
    "SPECIAL_PLA": dict(title="Silk, matte or specialty PLA", temp=215, bed=60, fan=255,
                        retract=1.4, retract_speed=35, max_flow=11.0, density=1.24),
    "PETG": dict(title="PETG", temp=240, bed=80, fan=128, retract=1.0,
                 retract_speed=35, max_flow=12.0, density=1.27),
    "ABS": dict(title="ABS, ASA or PC", temp=250, bed=100, fan=40, retract=0.8,
                retract_speed=35, max_flow=14.0, density=1.05),
    "TPU": dict(title="TPU or other flexible", temp=225, bed=50, fan=200, retract=0.4,
                retract_speed=20, max_flow=5.0, density=1.21),
    "OTHER": dict(title="Nylon, carbon fibre or other", temp=250, bed=80, fan=60,
                  retract=1.0, retract_speed=35, max_flow=10.0, density=1.15),
}

TYPE_TEMPS = {"ASA": 255, "PC": 270, "PA": 260, "NYLON": 260, "PA-CF": 270,
              "PETG-CF": 245, "PLA-CF": 215}
TYPE_BEDS = {"PC": 105, "ASA": 100}

# For a printer without slots: the materials the page offers
CHOICES = ("PLA", "PETG", "ABS", "ASA", "TPU")


def family(material_type):
    """Kiln Edge's sorting of a material type into a family (PLA when
    nothing fits better: the safest temperatures)."""
    t = re.sub(r"[^A-Z0-9+]+", " ", str(material_type or "").upper()).strip()
    words = t.split()
    if not t:
        return "PLA"
    if any(w in ("TPU", "TPE", "FLEX", "FLEXIBLE", "TPC") or w.startswith("TPU")
           for w in words):
        return "TPU"
    if t.startswith("PETG") or "PET" in words or "PCTG" in words:
        return "PETG"
    if any(w in ("ABS", "ASA", "PC", "HIPS") or w.startswith(("ABS", "ASA"))
           for w in words) or t.startswith("PC "):
        return "ABS"
    if t.startswith("PLA") or "PLA" in words or t.startswith("PLA+"):
        if any(w in ("SILK", "MATTE", "MARBLE", "WOOD", "GLOW", "GALAXY",
                     "SPARKLE", "METAL", "CF", "SILKPLA") for w in words) or \
                "SILK" in t or "MATTE" in t or "-CF" in str(material_type).upper():
            return "SPECIAL_PLA"
        return "PLA"
    if "SILK" in words or "MATTE" in words:
        return "SPECIAL_PLA"
    return "OTHER"


def profile(material_type):
    fam = family(material_type)
    p = dict(FAMILIES[fam])
    p["family"] = fam
    t = re.sub(r"\s+", "", str(material_type or "").upper())
    if t in TYPE_TEMPS:
        p["temp"] = TYPE_TEMPS[t]
    if t in TYPE_BEDS:
        p["bed"] = TYPE_BEDS[t]
    return p


def temps(material_type, slot_temp=0, slot_bed=0, max_temp=300.0):
    """(nozzle, bed) °C: the slot's own when it names them, else the
    family's; the nozzle kept 10 °C under the hot end's max_temp."""
    p = profile(material_type)
    t = int(slot_temp or p["temp"])
    t = int(min(max(t, 170), max_temp - 10))
    b = int(slot_bed or p["bed"])
    return t, b
