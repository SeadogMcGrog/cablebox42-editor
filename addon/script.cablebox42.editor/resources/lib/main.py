"""The Kodi side: a dialog with the address and PIN while the server runs. Opening this add-on is the only way it starts."""
import json
import os
import random

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

import server

DATA_ID = "script.cablebox42"
IDLE_SECONDS = 15 * 60
WARN_SECONDS = 60
TITLE = "CableBox 42 Editor"


def _rpc(method, params):
    res = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})))
    return res.get("result") or {}


def library():
    """Same shape the editor page's own library import reads. Read only."""
    shows = _rpc("VideoLibrary.GetTVShows", {"properties": ["title", "year", "genre", "studio", "tag"]})
    movies = _rpc("VideoLibrary.GetMovies", {"properties": ["title", "year", "genre", "studio", "tag", "set"]})
    return server.library_from_rpc(shows, movies)


def get_settings(ids):
    a = xbmcaddon.Addon(DATA_ID)                      # fresh object, read only
    return {i: a.getSetting(i) for i in ids}


def box_version():
    """The installed CableBox 42 version (read only): some settings choices need a newer one."""
    return xbmcaddon.Addon(DATA_ID).getAddonInfo("version")


def set_setting(key, value):
    # A fresh Addon object for every write (CableBox 42's rule: an old object writes back every value it held)
    xbmcaddon.Addon(DATA_ID).setSetting(key, value)


LOGO_NOTE = {"text": ""}


def logo_dir():
    """Where logos are listed and uploaded: CableBox 42's Logo folder when one is set and is a plain
    folder on this box's disk; otherwise CableBox 42's own `logos` folder in its data folder, made on
    first use. Each channel points at its own file, so no setting is needed."""
    path = xbmcaddon.Addon(DATA_ID).getSetting("logo_folder")
    if path:
        local = xbmcvfs.translatePath(path)
        if os.path.isabs(local) and "://" not in local and os.path.isdir(local):
            LOGO_NOTE["text"] = ""
            return local
    own = xbmcvfs.translatePath("special://profile/addon_data/%s/logos/" % DATA_ID)
    try:
        os.makedirs(own, exist_ok=True)
    except OSError:
        return ""
    LOGO_NOTE["text"] = ("CableBox 42's Logo folder is on a network share, so logos are kept in CableBox 42's own logos folder."
                         if path else "No Logo folder is set in CableBox 42, so logos are kept in its own logos folder. Nothing to set up.")
    return own


def schedule_dir():
    """CableBox 42's planned schedules (read only)."""
    return xbmcvfs.translatePath("special://profile/addon_data/%s/schedules/" % DATA_ID)


def run():
    monitor = xbmc.Monitor()
    dlg = xbmcgui.Dialog()
    if not xbmc.getCondVisibility("System.AddonIsEnabled(%s)" % DATA_ID):
        dlg.ok(TITLE, "CableBox 42 is not installed (or not enabled) on this box, so there is nothing to edit.")
        return
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "www", "index.html"), encoding="utf-8") as f:
        html = f.read()
    data_dir = xbmcvfs.translatePath("special://profile/addon_data/%s/" % DATA_ID)
    own = xbmcvfs.translatePath("special://profile/addon_data/%s/backups/" % xbmcaddon.Addon().getAddonInfo("id"))
    pin = "%04d" % random.SystemRandom().randrange(10000)
    ed = server.Editor(data_dir, own, html, pin, {"library": library, "get_settings": get_settings, "set_setting": set_setting, "box_version": box_version, "logo_dir": logo_dir, "schedule_dir": schedule_dir, "logo_note": lambda: LOGO_NOTE["text"]},
                       idle_seconds=IDLE_SECONDS)
    try:
        port = ed.start()
    except OSError as exc:
        dlg.ok(TITLE, "Could not start: %s" % exc)
        return
    addr = "http://%s:%d" % (xbmc.getIPAddress() or "this-box", port)
    prog = xbmcgui.DialogProgress()
    prog.create(TITLE, "Open %s on a phone or computer on your network.\nPIN: %s\nPress Cancel here to stop." % (addr, pin))
    try:
        while not monitor.abortRequested() and not prog.iscanceled():
            left = ed.idle_seconds - ed.idle_for()
            if left <= 0:
                break
            extra = "\nStopping in %d seconds with no activity." % left if left <= WARN_SECONDS else ""
            prog.update(int(100 * left / ed.idle_seconds), "Open %s on a phone or computer on your network.\nPIN: %s\nPress Cancel here to stop.%s" % (addr, pin, extra))
            if monitor.waitForAbort(1):
                break
    finally:
        ed.stop()
        prog.close()
