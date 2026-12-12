"""Shared helpers for the tests: the plugin's library on sys.path and
stand-in printers (the objects Moonraker's objects/query returns)."""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PLUGIN, "python"))

BED = {"toolhead": {"axis_minimum": [0.0, 0.0, -2.0, 0.0],
                    "axis_maximum": [220.0, 220.0, 220.0, 0.0]}}
IFS = dict(BED, **{
    "ifs": {"channel": 1, "inserted": [1, 1, 1, 0], "colors": ["", "", "", ""], "busy": False},
    "ifs_materials": {"slots": {
        "1": {"type": "PLA", "color": "#C0392B", "temp": 210, "bed_temp": 60},
        "2": {"type": "PLA", "color": "#F5F5F5"},
        "3": {"type": "PETG", "color": "#27AE60"},
        "4": {"type": ""}}},
    "ad5x_nozzle": {"size": 0.4},
    "print_stats": {"state": "standby", "filename": ""},
    "ad5x_plugins": {"enabled": ["taglet"], "api_version": "1.22"},
    "gcode_macro _TAGLET_MULTI": {}})
# lane_data records and tool change macros, no IFS (a toolchanger or AFC)
LANES_STATUS = dict(BED, **{"print_stats": {"state": "standby"},
                            "kiln_plugins": {"enabled": ["taglet"], "api_version": "1.22"},
                            "gcode_macro _TAGLET_MULTI": {}})
LANES = {"lane1": {"lane": "0", "material": "PLA", "color": "#1E1E1E", "nozzle_temp": 205},
         "lane2": {"lane": "1", "material": "PLA", "color": "#F2C94C", "bed_temp": 55}}
TOOL_MACROS = ["gcode_macro T0", "gcode_macro T1"]
# one filament: the multicolor part isn't loaded, no slots
SINGLE = dict(BED, **{"print_stats": {"state": "standby"},
                      "kiln_plugins": {"enabled": ["taglet"], "api_version": "1.22"}})
CFG = {"extruder": {"max_temp": 300, "nozzle_diameter": 0.4}, "printer": {"max_velocity": 600},
       "heater_bed": {"max_temp": 110}}


# the nopoop plugin's [ifs] setting (on by default on Kiln OS)
CFG_PURGE = dict(CFG, ifs={"purge_mode_variable": "use_trash_on_print"})


def status(which="ifs", purge=None):
    """purge: the printer's use_trash_on_print (None: not set)."""
    st = _status(which)
    if purge is not None:
        st["save_variables"] = {"variables": {"use_trash_on_print": purge}}
    return st


def _status(which):
    return copy.deepcopy({"ifs": IFS, "lanes": LANES_STATUS, "single": SINGLE}[which])


def gift(**kw):
    d = {"template": "gift", "size": "m", "text": {"to": "Annabel", "from": "Grandpa"}}
    d.update(kw)
    return d
