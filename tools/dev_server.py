#!/usr/bin/env python3
"""The page on a laptop: serves web/ and the API (/server/taglet/...)
with a stand-in printer, using the plugin's own library as the Moonraker
component does. G-code is written to .dev/gcodes; nothing is printed.

usage: python3 tools/dev_server.py [PORT] [--printer ifs|lanes|single] [--purge 0|1|2]
       then open http://localhost:PORT/server/taglet/ui
  ifs     an AD5X-like printer: four IFS slots (the default)
  lanes   a printer with lane_data records and T0-T3 macros (no IFS)
  single  one filament, no slots: tags in one colour
  --purge the IFS printer's use_trash_on_print (default 1: the purge box;
          0 or 2: the tags print a purge tower)
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PLUGIN, "python"))

from taglet_lib import service  # noqa: E402
from taglet_lib.fileio import write_atomic  # noqa: E402

BASE = {
    "toolhead": {"axis_minimum": [0.0, 0.0, -2.0, 0.0], "axis_maximum": [220.0, 220.0, 220.0, 0.0]},
    "ad5x_nozzle": {"size": 0.4},
    "print_stats": {"state": "standby", "filename": ""},
    "ad5x_plugins": {"enabled": ["taglet"], "api_version": "1.22"},
}
PRINTERS = {
    "ifs": dict(BASE, **{
        "ifs": {"channel": 1, "inserted": [1, 1, 1, 0], "colors": ["", "", "", ""], "busy": False},
        "ifs_materials": {"slots": {
            "1": {"type": "PLA", "color": "#C0392B", "temp": 210, "bed_temp": 60},
            "2": {"type": "PLA", "color": "#F5F5F5", "temp": 210},
            "3": {"type": "PLA", "color": "#27AE60"},
            "4": {"type": ""}}},
        service.PART_MACRO: {},
        "save_variables": {"variables": {"use_trash_on_print": 1}}}),
    "lanes": dict(BASE, **{service.PART_MACRO: {}}),
    "single": dict(BASE),
}
LANES = {"lane1": {"lane": "0", "material": "PLA", "color": "#1E1E1E", "nozzle_temp": 205},
         "lane2": {"lane": "1", "material": "PETG", "color": "#F2C94C", "nozzle_temp": 235,
                   "bed_temp": 75}}
OBJECTS = ["gcode_macro T0", "gcode_macro T1", "gcode_macro T2", "gcode_macro T3"]
CFG = {"extruder": {"max_temp": 300, "nozzle_diameter": 0.4}, "printer": {"max_velocity": 600},
       "heater_bed": {"max_temp": 110},
       # the nopoop plugin's setting (on by default on Kiln OS)
       "ifs": {"purge_mode_variable": "use_trash_on_print"}}
WEB = {"ui": ("index.html", "text/html"), "app.js": ("app.js", "application/javascript"),
       "style.css": ("style.css", "text/css")}
OUT = os.path.join(PLUGIN, ".dev", "gcodes")
PRINTER = "ifs"


def inputs():
    st = PRINTERS[PRINTER]
    return st, (LANES if PRINTER == "lanes" else {}), (OBJECTS if PRINTER == "lanes" else [])


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def ok(self, result):
        self.send(200, json.dumps({"result": result}))

    def fail(self, e, code=400):
        self.send(code, json.dumps({"error": {"message": str(e), "code": code}}))

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        name = u.path.rsplit("/", 1)[-1]
        if u.path.startswith("/server/taglet/") and name in WEB:
            fn, ct = WEB[name]
            with open(os.path.join(PLUGIN, "web", fn), "rb") as f:
                return self.send(200, f.read(), ct)
        if u.path == "/machine/kiln_os/info":
            return self.ok({"device": {"id": "dev", "name": "Stand-in printer (%s)" % PRINTER}})
        if name == "state":
            st, lanes, objs = inputs()
            return self.ok(service.state(st, CFG, lanes, objs))
        self.fail("not found", 404)

    def do_POST(self):
        name = urlparse(self.path).path.rsplit("/", 1)[-1]
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        st, lanes, objs = inputs()
        design = body.get("design") or {}
        try:
            if name == "preview":
                return self.ok(service.preview(design, st, CFG, lanes, objs))
            if name == "make":
                fn, text, summary = service.make(design, st, CFG, lanes, objs)
                write_atomic(os.path.join(OUT, fn), text)
                return self.ok({"filename": fn, "started": bool(body.get("start")),
                                "summary": summary})
            if name == "model":
                fn, data = service.models(design, st, CFG, lanes, objs,
                                          body.get("format") or "3mf", body.get("role"))
                return self.ok({"filename": fn, "data": service.b64(data)})
        except service.ServiceError as e:
            return self.fail(e, e.code)
        self.fail("not found", 404)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--printer" in sys.argv:
        PRINTER = sys.argv[sys.argv.index("--printer") + 1]
        args = [a for a in args if a != PRINTER]
    if "--purge" in sys.argv:
        v = sys.argv[sys.argv.index("--purge") + 1]
        args = [a for a in args if a != v]
        PRINTERS["ifs"]["save_variables"]["variables"]["use_trash_on_print"] = int(v)
    port = int(args[0]) if args else 8766
    print("http://localhost:%d/server/taglet/ui  (printer: %s)" % (port, PRINTER))
    # TAGLET_DEV_BIND=0.0.0.0 to open it from a phone on the same network
    ThreadingHTTPServer((os.environ.get("TAGLET_DEV_BIND", "127.0.0.1"), port), Handler).serve_forever()
