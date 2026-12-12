#!/usr/bin/env python3
"""The plugin as Kiln OS loads it: plugin.json (plugin API 1.22: any
printer, the multicolor part), plugin.cfg, moonraker.conf, the page's
files (offline), the root script, no home addresses. With Kiln OS's tools
(KILN_TOOLS=<kiln-os>/tools; tools/check_plugin.py sets it) the plugin
manager enables it and loads multicolor.cfg on the AD5X (four lanes) but
not on a printer with one filament.

usage: KILN_TOOLS=~/kiln-os/tools python3 tests/test_plugin.py
"""
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

import tlh

from taglet_lib import VERSION, navi  # noqa: E402

NAME = "taglet"


def meta():
    with open(os.path.join(tlh.PLUGIN, "plugin.json")) as f:
        return json.load(f)


def walk_text():
    for root, dirs, files in os.walk(tlh.PLUGIN):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", ".dev")]
        for fn in files:
            p = os.path.join(root, fn)
            try:
                with open(p, encoding="utf-8") as f:
                    yield p, f.read()
            except (UnicodeDecodeError, OSError):
                pass


def read_cfg(path):
    import configparser
    cp = configparser.RawConfigParser(strict=False, inline_comment_prefixes=(";", "#"))
    with open(path) as f:
        cp.read_string("\n".join(ln[:ln.find("#")] if "#" in ln else ln
                                 for ln in f.read().split("\n")))
    return cp


class Files(unittest.TestCase):
    def test_plugin_json(self):
        m = meta()
        self.assertEqual(m["name"], NAME)
        self.assertEqual(m["version"], VERSION)
        self.assertEqual(m["requires_os"], "1.22")
        self.assertEqual(m["devices"], ["*"])
        self.assertEqual(m["parts"], {"multicolor.cfg": {
            "requires_any": [["filament.lanes", "tool.multi"]]}})
        for p in m["parts"]:
            self.assertTrue(os.path.exists(os.path.join(tlh.PLUGIN, p)))

    def test_changelog_has_version(self):
        with open(os.path.join(tlh.PLUGIN, "CHANGELOG.md")) as f:
            self.assertIn("## %s" % VERSION, f.read())

    def test_cfg(self):
        cp = read_cfg(os.path.join(tlh.PLUGIN, "plugin.cfg"))
        self.assertEqual(cp.sections(), ["gcode_macro TAGLET"])
        part = read_cfg(os.path.join(tlh.PLUGIN, "multicolor.cfg"))
        self.assertEqual(part.sections(), ["gcode_macro _TAGLET_MULTI"])
        from taglet_lib import service
        self.assertEqual(service.PART_MACRO, "gcode_macro _TAGLET_MULTI")
        for c in (cp, part):
            for s in c.sections():
                self.assertTrue(c.has_option(s, "description"), s)

    def test_no_extras(self):
        """Macros, a Moonraker component and python/ only: no Klipper
        module, so it runs on klippy and kiln-host alike."""
        self.assertFalse(os.path.exists(os.path.join(tlh.PLUGIN, "extras")))

    def test_moonraker_conf(self):
        with open(os.path.join(tlh.PLUGIN, "moonraker.conf")) as f:
            text = f.read()
        self.assertIn("[taglet]", text)
        self.assertIn("[update_manager %s]" % NAME, text)
        self.assertIn("path: /data/ad5x/plugins/%s\n" % NAME, text)
        self.assertIn("origin: https://github.com/djvalic/taglet.git", text)

    def test_component_serves_page_files(self):
        with open(os.path.join(tlh.PLUGIN, "moonraker", "components", "taglet.py")) as f:
            src = f.read()
        served = set(re.findall(r'"([\w.]+)": \("([\w.]+)"', src))
        self.assertEqual({b for a, b in served}, set(os.listdir(os.path.join(tlh.PLUGIN, "web"))))
        with open(os.path.join(tlh.PLUGIN, "web", "index.html")) as f:
            html = f.read()
        for a, b in served:
            if a != "ui":
                self.assertIn("/server/taglet/" + a, html)

    def test_no_home_addresses(self):
        bad = [p for p, t in walk_text() if ("192." + "168.") in t or ("10." + "0.0.") in t]
        self.assertEqual(bad, [])

    def test_page_offline(self):
        for fn in os.listdir(os.path.join(tlh.PLUGIN, "web")):
            with open(os.path.join(tlh.PLUGIN, "web", fn)) as f:
                for ln in f:
                    s = ln.strip()
                    if s.startswith(("//", "/*", "*")):
                        continue
                    self.assertNotIn("http://", s, fn)
                    self.assertNotIn("https://", s, fn)
                    self.assertNotIn("@import", s, fn)

    def test_root_script(self):
        spec = importlib.util.spec_from_file_location(
            "navi_remove", os.path.join(tlh.PLUGIN, "root", "navi_remove.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod.HREF, navi.HREF)
        self.assertEqual(sorted(f for f in os.listdir(os.path.join(tlh.PLUGIN, "root"))
                                if f != "__pycache__"),
                         ["navi_remove.py", "uninstall.sh"])


class Navi(unittest.TestCase):
    def test_add_remove(self):
        tmp = tempfile.mkdtemp()
        try:
            other = {"title": "Mine", "href": "/x"}
            os.makedirs(os.path.join(tmp, ".theme"))
            with open(os.path.join(tmp, ".theme", "navi.json"), "w") as f:
                json.dump([other], f)
            navi.add(tmp)
            navi.add(tmp)
            with open(os.path.join(tmp, ".theme", "navi.json")) as f:
                data = json.load(f)
            self.assertEqual(len(data), 2)
            self.assertEqual(data[1]["href"], "/server/taglet/ui")
            navi.remove(tmp)
            with open(os.path.join(tmp, ".theme", "navi.json")) as f:
                self.assertEqual(json.load(f), [other])
        finally:
            shutil.rmtree(tmp)


# a printer with one filament and no multi-tool (made up for the test)
ONE_JSON = {"schema": 1, "id": "plain", "codename": "Plain",
            "compatible": ["example,plain"],
            "features": {"filament.ifs": False, "filament.lanes": False,
                         "tool.multi": False, "probe.bed": True}}
AD5X_JSON = {"schema": 1, "id": "ad5x", "codename": "AD5X",
             "compatible": ["flashforge,ad5x", "ingenic,x2600"],
             "features": {"filament.ifs": True, "filament.lanes": True,
                          "probe.bed": True, "power.relay": True,
                          "camera": True, "tool.multi": False},
             "feature_params": {"filament.lanes": {"count": 4}}}


@unittest.skipUnless(os.environ.get("KILN_TOOLS"), "KILN_TOOLS not set")
class KilnPluginManager(unittest.TestCase):
    def rig(self, tmp, device):
        tools = os.environ["KILN_TOOLS"]
        if tools not in sys.path:
            sys.path.insert(0, tools)
        import plugin_harness as kiln
        repo = os.path.dirname(os.path.abspath(tools))
        sys.path.insert(0, os.path.join(repo, "buildroot", "board", "common"))
        import kiln_device
        rig = kiln.Rig(tmp)
        rig.device_file = os.path.join(tmp, "device.json")
        with open(rig.device_file, "w") as f:
            json.dump(device, f)
        rig.features_file = os.path.join(tmp, "features.json")
        with open(rig.features_file, "w") as f:
            f.write(kiln_device.features_json(kiln_device.load_registry(
                os.path.join(repo, "klipper", "common", "features.toml"))))
        shutil.copytree(tlh.PLUGIN, os.path.join(rig.user, NAME),
                        ignore=shutil.ignore_patterns("__pycache__", ".git", ".dev"))
        m = meta()
        with open(os.path.join(tmp, "catalog.json"), "w") as f:
            json.dump({"plugins": [{
                "name": NAME, "title": "Taglet", "description": m["description"],
                "url": "https://github.com/djvalic/taglet.git",
                "requires_os": m["requires_os"], "components": ["taglet"]}]}, f)
        return kiln, rig

    def enable(self, kiln, rig, **extra):
        rig.start()
        res = rig.gc("ENABLE_PLUGIN", NAME=NAME, RESTART="0", **extra)
        self.assertIn("runs code as root", res)
        res = rig.gc("ENABLE_PLUGIN", NAME=NAME, ROOT="1", RESTART="0", **extra)
        self.assertEqual(res, "ok")
        self.assertTrue(rig.root_answer("ok"))
        rig.start()
        self.assertIn(NAME, rig.mod.active)
        self.assertEqual(rig.mod.warnings, [])
        with open(kiln.ad5x_plugins.active_path(rig.pfile)) as f:
            return f.read()

    def test_ad5x_loads_multicolor(self):
        tmp = tempfile.mkdtemp()
        try:
            kiln, rig = self.rig(tmp, AD5X_JSON)
            active = self.enable(kiln, rig)
            self.assertIn("/%s/plugi" % NAME, active)
            self.assertIn("/%s/multicolor.cfg]" % NAME, active)
        finally:
            shutil.rmtree(tmp)

    def test_one_filament_printer_leaves_it_out(self):
        tmp = tempfile.mkdtemp()
        try:
            kiln, rig = self.rig(tmp, ONE_JSON)
            active = self.enable(kiln, rig, FORCE="1")
            self.assertIn("/%s/plugi" % NAME, active)
            self.assertNotIn("multicolor.cfg", active)
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
