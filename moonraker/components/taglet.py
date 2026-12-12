# taglet: Moonraker component. Serves the name tag page and its API and
# adds the Mainsail menu entry.
#
# Kiln OS plugin (plugin API 1.22): Moonraker loads this component from the
# plugin's moonraker/components while the plugin is enabled (the plugin's
# moonraker.conf has the [taglet] section). The logic is in the plugin's
# python/taglet_lib; this file is the glue.
#
# Page:  GET /server/taglet/ui  (and /app.js, /style.css)
# API (JSON; the same auth as the rest of Moonraker's API):
#   GET  /server/taglet/state     slots, templates, themes, fonts, bed,
#                                    whether more than one colour can print
#   POST /server/taglet/preview   {design}: the tags as SVG paths, where
#                                    they sit on the bed, notes
#   POST /server/taglet/make      {design, start?: bool}: makes the
#                                    G-code, checks it, uploads it to
#                                    gcodes/taglet/ and, with start, starts
#                                    it (only when the printer is idle)
#   POST /server/taglet/model     {design, format: "3mf"|"stl", role?}:
#                                    {filename, data (base64)} to download
# Remote method taglet_link (the TAGLET macro): the page's link.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

from __future__ import annotations
import asyncio
import logging
import os
import sys
from typing import TYPE_CHECKING, Any, Dict, List

if TYPE_CHECKING:
    from ..confighelper import ConfigHelper
    from ..common import WebRequest

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
PLUGIN_NAME = "taglet"
_py = os.path.join(PLUGIN_DIR, "python")
if _py not in sys.path:
    sys.path.append(_py)

from taglet_lib import VERSION, navi, service  # noqa: E402
from taglet_lib.fileio import write_atomic  # noqa: E402

WEB = {"ui": ("index.html", "text/html; charset=utf-8"),
       "app.js": ("app.js", "application/javascript; charset=utf-8"),
       "style.css": ("style.css", "text/css; charset=utf-8")}
CFG_KEYS = ("extruder", "printer", "heater_bed", "ifs")   # ifs: its purge_mode_variable
LANE_NS = "lane_data"


class Taglet:
    def __init__(self, config: ConfigHelper) -> None:
        self.server = config.get_server()
        self.menu = config.getboolean("mainsail_menu", True)
        fm = self.server.lookup_component("file_manager")
        self.config_dir = fm.get_directory("config")
        self.gcodes_dir = fm.get_directory("gcodes")
        self.cfg: Dict[str, Any] = {}
        self.lock = asyncio.Lock()
        for name in WEB:
            self.server.register_endpoint(
                "/server/taglet/" + name, ["GET"], self._web_handler(name),
                wrap_result=False, content_type=WEB[name][1], auth_required=False)
        for name, methods, cb in (("state", ["GET"], self._state),
                                  ("preview", ["POST"], self._preview),
                                  ("make", ["POST"], self._make),
                                  ("model", ["POST"], self._model)):
            self.server.register_endpoint("/server/taglet/" + name, methods, cb)
        self.server.register_remote_method("taglet_link", self._remote_link)
        self.server.register_event_handler("server:klippy_ready", self._on_ready)

    async def component_init(self) -> None:
        if self.menu:
            try:
                logging.info("taglet: Mainsail menu %s", navi.add(self.config_dir))
            except OSError as e:
                logging.info("taglet: Mainsail menu: %s", e)

    async def close(self) -> None:
        try:
            if navi.plugin_enabled(self.config_dir, PLUGIN_NAME) is False:
                logging.info("taglet: plugin off, Mainsail menu %s",
                             navi.remove(self.config_dir))
        except OSError:
            logging.exception("taglet: Mainsail menu")

    # --- helpers -------------------------------------------------------
    def _web_handler(self, name: str):
        fname = WEB[name][0]

        async def handler(web_request: WebRequest) -> str:
            with open(os.path.join(PLUGIN_DIR, "web", fname), encoding="utf-8") as f:
                return f.read()
        return handler

    async def _on_ready(self) -> None:
        kapis = self.server.lookup_component("klippy_apis")
        try:
            res = await kapis.query_objects({"configfile": ["settings"]})
            sett = (res.get("configfile") or {}).get("settings") or {}
            self.cfg = {k: sett[k] for k in CFG_KEYS if k in sett}
        except Exception:
            logging.exception("taglet: configfile")

    async def _inputs(self):
        """(status, lane_data records, Klipper's object list)."""
        kapis = self.server.lookup_component("klippy_apis")
        try:
            status = await kapis.query_objects(dict(service.STATUS_OBJECTS))
        except Exception:
            status = {}
        try:
            objects: List[str] = await kapis.get_object_list()
        except Exception:
            objects = []
        lanes: Dict[str, Any] = {}
        if "ifs" not in status:
            try:
                db = self.server.lookup_component("database")
                got = await db.get_item(LANE_NS, None, {})
                lanes = got if isinstance(got, dict) else {}
            except Exception:
                lanes = {}
        return status, lanes, objects

    def _design(self, web_request: WebRequest) -> Dict[str, Any]:
        d = web_request.get_args().get("design")
        if not isinstance(d, dict):
            raise self.server.error("design: an object", 400)
        return d

    def _run(self, fn, *args, **kw):
        loop = asyncio.get_running_loop()
        return loop.run_in_executor(None, lambda: fn(*args, **kw))

    # --- API -----------------------------------------------------------
    async def _state(self, web_request: WebRequest) -> Dict[str, Any]:
        status, lanes, objects = await self._inputs()
        return await self._run(service.state, status, self.cfg, lanes, objects)

    async def _preview(self, web_request: WebRequest) -> Dict[str, Any]:
        design = self._design(web_request)
        status, lanes, objects = await self._inputs()
        try:
            return await self._run(service.preview, design, status, self.cfg, lanes, objects)
        except service.ServiceError as e:
            raise self.server.error(str(e), e.code)

    async def _make(self, web_request: WebRequest) -> Dict[str, Any]:
        design = self._design(web_request)
        start = bool(web_request.get_args().get("start"))
        async with self.lock:
            status, lanes, objects = await self._inputs()
            if start and service.is_printing(status):
                raise self.server.error("A print is running: finish or cancel it first", 409)
            try:
                fname, text, summary = await self._run(
                    service.make, design, status, self.cfg, lanes, objects)
            except service.ServiceError as e:
                raise self.server.error(str(e), e.code)
            path = os.path.join(self.gcodes_dir, fname)
            await self._run(write_atomic, path, text)
            if start:
                ps = (status.get("print_stats") or {}).get("state")
                if ps not in service.IDLE:
                    raise self.server.error(
                        "Saved as %s, not started: the printer is busy (%s)" % (fname, ps), 409)
                if (status.get("ifs") or {}).get("busy"):
                    raise self.server.error(
                        "Saved as %s, not started: the IFS is busy" % fname, 409)
                kapis = self.server.lookup_component("klippy_apis")
                await kapis.run_gcode('SDCARD_PRINT_FILE FILENAME="%s"' % fname)
        return {"filename": fname, "started": start, "summary": summary}

    async def _model(self, web_request: WebRequest) -> Dict[str, Any]:
        design = self._design(web_request)
        args = web_request.get_args()
        fmt = str(args.get("format") or "3mf")
        role = args.get("role") or None
        status, lanes, objects = await self._inputs()
        try:
            fname, data = await self._run(service.models, design, status, self.cfg,
                                          lanes, objects, fmt, role)
        except service.ServiceError as e:
            raise self.server.error(str(e), e.code)
        return {"filename": fname, "data": service.b64(data)}

    async def _remote_link(self) -> None:
        addrs = []
        try:
            machine = self.server.lookup_component("machine")
            net = machine.get_system_info().get("network", {})
            for iface, d in net.items():
                for a in d.get("ip_addresses", []):
                    if a.get("family") == "ipv4" and not a.get(
                            "is_link_local") and \
                            not a.get("address", "").startswith("127."):
                        addrs.append(a["address"])
        except Exception:
            pass
        links = ["http://%s%s" % (a, navi.HREF) for a in addrs] or [navi.HREF]
        kapis = self.server.lookup_component("klippy_apis")
        await kapis.run_gcode(
            'RESPOND MSG="Taglet %s (name tags): open %s (Mainsail: '
            'Taglet in the menu)"' % (VERSION, " or ".join(links)))


def load_component(config: ConfigHelper) -> Taglet:
    return Taglet(config)
