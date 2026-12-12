#!/usr/bin/env python3
"""moonraker/components/taglet.py with a stand-in Moonraker: the page
without login and the API with it; the G-code written to gcodes/taglet/
and started only when asked and idle; lane_data read when there is no
IFS; the downloads; the Mainsail entry; TAGLET's link.

usage: python3 tests/test_component.py
"""
import asyncio
import base64
import copy
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

import tlh

spec = importlib.util.spec_from_file_location(
    "taglet", os.path.join(tlh.PLUGIN, "moonraker", "components", "taglet.py"))
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)


class ServerError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.status_code = code


class Klippy:
    def __init__(self, status, objects=()):
        self.status = status
        self.objects = list(objects) + list(status)
        self.gcode = []

    async def query_objects(self, objects):
        return {k: copy.deepcopy(v) for k, v in self.status.items() if k in objects}

    async def get_object_list(self):
        return list(self.objects)

    async def run_gcode(self, script):
        self.gcode.append(script)


class DB:
    def __init__(self, ns=None):
        self.ns = ns or {}

    async def get_item(self, ns, key=None, default=None):
        if key is None:
            return copy.deepcopy(self.ns[ns]) if ns in self.ns else default
        return copy.deepcopy(self.ns.get(ns, {}).get(key, default))


class FM:
    def __init__(self, d):
        self.d = d

    def get_directory(self, root):
        return os.path.join(self.d, root)


class Machine:
    def get_system_info(self):
        return {"network": {"wlan0": {"ip_addresses": [
            {"family": "ipv4", "address": "192.0.2.10", "is_link_local": False}]}}}


class Server:
    def __init__(self, d, status, objects=(), db=None):
        self.endpoints, self.remote, self.events = {}, {}, {}
        self.comps = {"file_manager": FM(d), "klippy_apis": Klippy(status, objects),
                      "machine": Machine(), "database": DB(db)}

    def register_endpoint(self, path, methods, cb, wrap_result=True, content_type=None,
                          auth_required=True, **kw):
        self.endpoints[path] = dict(methods=methods, cb=cb, wrap=wrap_result,
                                    ctype=content_type, auth=auth_required)

    def register_remote_method(self, name, cb):
        self.remote[name] = cb

    def register_event_handler(self, name, cb):
        self.events[name] = cb

    def lookup_component(self, name, default=None):
        return self.comps.get(name, default)

    def error(self, msg, code=400):
        return ServerError(msg, code)


class Config:
    def __init__(self, server):
        self.server = server

    def get_server(self):
        return self.server

    def getboolean(self, name, default):
        return default


class Req:
    def __init__(self, args=None):
        self.args = args or {}

    def get_args(self):
        return self.args


class Component(unittest.TestCase):
    def setUp(self, which="ifs"):
        self.tmp = tempfile.mkdtemp()
        for d in ("config", "gcodes"):
            os.makedirs(os.path.join(self.tmp, d))
        st = tlh.status(which)
        st["configfile"] = {"settings": copy.deepcopy(tlh.CFG)}
        self.server = Server(self.tmp, st)
        self.c = K.load_component(Config(self.server))
        self.kl = self.server.comps["klippy_apis"]
        asyncio.run(self.server.events["server:klippy_ready"]())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def call(self, path, args=None):
        return asyncio.run(self.server.endpoints["/server/taglet/" + path]["cb"](Req(args)))

    def test_endpoints(self):
        eps = self.server.endpoints
        for name in ("ui", "app.js", "style.css"):
            self.assertFalse(eps["/server/taglet/" + name]["auth"])
            self.assertFalse(eps["/server/taglet/" + name]["wrap"])
        for name in ("state", "preview", "make", "model"):
            self.assertTrue(eps["/server/taglet/" + name]["auth"], name)
        self.assertIn("<title>Taglet</title>", self.call("ui"))
        self.assertEqual(self.c.cfg["extruder"]["max_temp"], 300)

    def test_state_and_preview(self):
        st = self.call("state")
        self.assertTrue(st["multi"]["available"])
        json.dumps(st)
        p = self.call("preview", {"design": tlh.gift()})
        self.assertEqual(len(p["tags"]), 1)
        with self.assertRaises(ServerError) as cm:
            self.call("preview", {"design": {"template": "gift", "text": {}}})
        self.assertEqual(cm.exception.status_code, 400)
        with self.assertRaises(ServerError):
            self.call("preview", {"design": "gift"})

    def test_make_and_start(self):
        r = self.call("make", {"design": tlh.gift()})
        path = os.path.join(self.tmp, "gcodes", r["filename"])
        self.assertTrue(os.path.exists(path))
        self.assertTrue(r["filename"].startswith("taglet/"))
        self.assertFalse(r["started"])
        self.assertEqual(self.kl.gcode, [])
        r = self.call("make", {"design": tlh.gift(), "start": True})
        self.assertEqual(self.kl.gcode, ['SDCARD_PRINT_FILE FILENAME="%s"' % r["filename"]])

    def test_busy(self):
        self.kl.status["print_stats"]["state"] = "printing"
        with self.assertRaises(ServerError) as cm:
            self.call("make", {"design": tlh.gift(), "start": True})
        self.assertEqual(cm.exception.status_code, 409)
        self.kl.status["print_stats"]["state"] = "standby"
        self.kl.status["ifs"]["busy"] = True
        with self.assertRaises(ServerError) as cm:
            self.call("make", {"design": tlh.gift(), "start": True})
        self.assertIn("Saved as", str(cm.exception))
        self.assertEqual(self.kl.gcode, [])

    def test_model(self):
        r = self.call("model", {"design": tlh.gift(), "format": "stl"})
        self.assertEqual(r["filename"], "gift-annabel.stl")
        self.assertGreater(len(base64.b64decode(r["data"])), 84)

    def test_link(self):
        asyncio.run(self.server.remote["taglet_link"]())
        self.assertIn("http://192.0.2.10/server/taglet/ui", self.kl.gcode[-1])

    def test_menu(self):
        asyncio.run(self.c.component_init())
        with open(os.path.join(self.tmp, "config", ".theme", "navi.json")) as f:
            data = json.load(f)
        self.assertEqual(data[0]["title"], "Taglet")


class Lanes(unittest.TestCase):
    def test_lane_data(self):
        tmp = tempfile.mkdtemp()
        try:
            for d in ("config", "gcodes"):
                os.makedirs(os.path.join(tmp, d))
            server = Server(tmp, tlh.status("lanes"), tlh.TOOL_MACROS,
                            {"lane_data": copy.deepcopy(tlh.LANES)})
            K.load_component(Config(server))
            st = asyncio.run(server.endpoints["/server/taglet/state"]["cb"](Req()))
            self.assertEqual([s["tool"] for s in st["slots"]], [0, 1])
            self.assertTrue(st["multi"]["available"])
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
