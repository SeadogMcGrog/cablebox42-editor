"""The editor's web server and its rules. No Kodi imports here, so it can be tested with plain Python.

What it will do, and nothing else:
  GET  /                     the editor page (the bundled index.html)
  GET  /api/ping             who is this (no PIN: the page needs it to know a box is there)
  GET  /api/file/channels.json            the file, with a hash for the "changed since you loaded it" check
  PUT  /api/file/channels.json            validate, back up, replace in one step
  GET  /api/library                       shows and movies, in the shape the page's JSON import reads
  GET  /api/settings, POST /api/settings  values of the settings the page knows; changed values only
  GET  /api/backups, POST /api/restore    the backup folders this add-on made, and putting one back
  GET  /api/logos, GET /api/logo/<name>   the images in CableBox 42's logo folder (names only from a listing of it)
  GET  /api/schedule                      what CableBox 42 has planned (read only): the channels' schedule files
  POST /api/logos                         add an image there: a new file, named by the server, never over an existing one
Every /api call except ping needs the session PIN. Only private-network clients are answered.
No path or file name from a request is ever used to touch the disk.
"""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import shutil
import threading
import urllib.parse
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CHANNELS = "channels.json"
SETTINGS = "settings.xml"
BACKUPS_KEPT = 20
MAX_BODY = 6 * 1024 * 1024
MAX_WRONG_PINS = 5
BACKUP_RE = re.compile(r"^\d{4}-\d\d-\d\d_\d{6}(_\d+)?$")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
LOGO_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp"}
MAX_LOGO = 2 * 1024 * 1024
MAX_LOGOS_LISTED = 500


def sniff_image(data):
    """(extension, content type) from the bytes themselves, or None. The client's name and type are never trusted."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png", "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg", "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif", "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    return None


def safe_stem(label):
    """A file name stem from a channel name: letters, digits, space, dash, underscore, dot; nothing that is a path."""
    stem = re.sub(r"[^A-Za-z0-9 _.-]", "", str(label or "")).strip(" .-_")[:60]
    return stem


class Refused(Exception):
    def __init__(self, status, message, errors=None, extra=None):
        Exception.__init__(self, message)
        self.status, self.message, self.errors, self.extra = status, message, errors or [], extra or {}


def client_allowed(ip):
    """Private networks only: loopback, 10/8, 172.16/12, 192.168/16, link-local, IPv6 unique-local."""
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_private or a.is_loopback or a.is_link_local


def sha(data):
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------ validating channels.json
def validate_channels(text):
    """Returns (parsed, errors). Errors are plain sentences for the viewer."""
    errs = []
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, ["Not valid JSON: %s" % exc]
    if not isinstance(data, dict) or not isinstance(data.get("channels"), list):
        return None, ['The file needs an object with a "channels" list.']
    ids, nums = {}, {}
    for i, c in enumerate(data["channels"]):
        where = "Channel %d" % (i + 1)
        if not isinstance(c, dict):
            errs.append("%s is not an object." % where)
            continue
        if isinstance(c.get("name"), str) and c["name"]:
            where = '"%s"' % c["name"]
        cid = c.get("id")
        if not isinstance(cid, str) or not cid:
            errs.append("%s has no id." % where)
        elif cid in ids:
            errs.append("%s has the same id (%s) as %s." % (where, cid, ids[cid]))
        else:
            ids[cid] = where
        n = c.get("number")
        if isinstance(n, bool) or not isinstance(n, int):
            errs.append("%s needs a whole channel number." % where)
        elif n in nums:
            errs.append("%s has the same number (%d) as %s." % (where, n, nums[n]))
        else:
            nums[n] = where
        if not isinstance(c.get("name"), str) or not c.get("name"):
            errs.append("%s has no name." % where)
        if not isinstance(c.get("type"), str) or not c.get("type"):
            errs.append("%s has no type." % where)
        slots = c.get("slots")
        if isinstance(slots, list):
            seen = set()
            for s in slots:
                sid = s.get("id") if isinstance(s, dict) else None
                if not isinstance(sid, str) or not sid:
                    errs.append("%s has a pinned slot without an id." % where)
                elif sid in seen:
                    errs.append("%s has two pinned slots with the id %s." % (where, sid))
                seen.add(sid)
    return (None if errs else data), errs


# ------------------------------------------------------------------ settings (values for the ids the page knows)
def spec_from_page(html):
    m = re.search(r'<script id="spec" type="application/json">(.*?)</script>', html, re.S)
    spec = json.loads(m.group(1).replace("<\\/", "</"))
    out = {}
    for cat in spec["cats"]:
        for r in cat["rows"]:
            if "id" in r:
                out[r["id"]] = r
    return out


def parse_version(text):
    """(major, minor, patch) from '1.2.3' or '1.2.3~build3'; None when there is no such version."""
    m = re.match(r"\s*(\d+)\.(\d+)\.(\d+)", str(text or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def check_setting(row, value, box_version=""):
    """None if fine, else why not. box_version: the installed CableBox 42 version ('' if unknown)."""
    if not isinstance(value, str):
        return "value must be text"
    t = row["t"]
    if t == "bool":
        return None if value in ("true", "false") else "must be true or false"
    if t == "enum":
        return None if value.isdigit() and int(value) < len(row["o"]) else "not one of the choices"
    if t == "labelenum":
        if value not in row["o"]:
            return "not one of the choices"
        need = (row.get("since") or {}).get(value)          # a choice only newer CableBox 42 versions know
        if need and (parse_version(box_version) or (0, 0, 0)) < parse_version(need):
            if parse_version(box_version) is None:
                return "needs CableBox 42 %s or later (could not read the CableBox 42 version on this box)" % need
            return "needs CableBox 42 %s or later (this box has %s)" % (need, box_version)
        return None
    if t == "number":
        return None if re.fullmatch(r"-?\d{1,9}", value) else "must be a whole number"
    if len(value) > 1024 or CTRL_RE.search(value):
        return "too long or has control characters"
    return None


def parse_settings_values(text):
    """{id: value} from a settings.xml (Kodi's format: <setting id=".." default="true">value</setting>)."""
    def un(t):
        return t.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&")
    out = {}
    for m in re.finditer(r"<setting\b([^>]*?)(/>|>(.*?)</setting>)", text, re.S):
        i = re.search(r'\bid="([^"]*)"', m.group(1))
        if i:
            out[un(i.group(1))] = un(m.group(3) or "")
    return out


# ------------------------------------------------------------------ the library, from JSON-RPC replies
def library_from_rpc(shows_reply, movies_reply):
    def lst(v):
        return [str(x) for x in (v or []) if x]

    def one(it, movie):
        o = {"title": str(it.get("title") or ""), "year": int(it.get("year") or 0), "genre": lst(it.get("genre")),
             "studio": lst(it.get("studio")), "tag": lst(it.get("tag"))}
        if movie:
            o["set"] = str(it.get("set") or "")
        return o
    return {"shows": [one(s, False) for s in (shows_reply or {}).get("tvshows", [])],
            "movies": [one(m, True) for m in (movies_reply or {}).get("movies", [])]}


# ------------------------------------------------------------------ the editor session
class Editor(object):
    """data_dir: CableBox 42's addon_data folder. backup_dir: this add-on's own folder.
    hooks: library() -> dict, get_settings(ids) -> {id: value}, set_setting(id, value),
    box_version() -> the installed CableBox 42 version as text."""

    def __init__(self, data_dir, backup_dir, html, pin, hooks, idle_seconds=900, name="CableBox 42 editor"):
        self.data_dir, self.backup_dir, self.html, self.pin = data_dir, backup_dir, html, str(pin)
        self.hooks, self.idle_seconds, self.name = hooks, idle_seconds, name
        self.spec = spec_from_page(html)
        self.wrong = 0
        self.last_activity = time.time()
        self.lock = threading.Lock()
        self.httpd = None
        self.port = None

    # ---- files
    def _path(self, name):
        assert name in (CHANNELS, SETTINGS)
        return os.path.join(self.data_dir, name)

    def _read(self, name):
        try:
            with open(self._path(name), "rb") as f:
                return f.read()
        except FileNotFoundError:
            return None

    def file_info(self, name=CHANNELS):
        data = self._read(name)
        if data is None:
            return {"text": "", "hash": "", "mtime": 0, "exists": False}
        return {"text": data.decode("utf-8"), "hash": sha(data), "mtime": os.stat(self._path(name)).st_mtime, "exists": True}

    def backup(self):
        """Copy both files into a new timestamped folder of this add-on's own. Refuses when it can't."""
        try:
            os.makedirs(self.backup_dir, exist_ok=True)
            stamp = time.strftime("%Y-%m-%d_%H%M%S")
            dest, n = os.path.join(self.backup_dir, stamp), 1
            while os.path.exists(dest):
                n += 1
                dest = os.path.join(self.backup_dir, "%s_%d" % (stamp, n))
            os.makedirs(dest)
            for name in (CHANNELS, SETTINGS):
                src = self._path(name)
                if os.path.exists(src):
                    shutil.copy2(src, os.path.join(dest, name))
            self._prune()
            return os.path.basename(dest)
        except OSError as exc:
            raise Refused(500, "Could not make a backup first, so nothing was changed (%s)." % exc.strerror)

    def _prune(self):
        names = sorted(n for n in os.listdir(self.backup_dir) if BACKUP_RE.match(n)
                       and os.path.isdir(os.path.join(self.backup_dir, n)))
        for n in names[:-BACKUPS_KEPT]:
            shutil.rmtree(os.path.join(self.backup_dir, n), ignore_errors=True)

    def backups(self):
        try:
            names = sorted((n for n in os.listdir(self.backup_dir) if BACKUP_RE.match(n)), reverse=True)
        except OSError:
            return []
        out = []
        for n in names:
            d = os.path.join(self.backup_dir, n)
            out.append({"name": n, "channels": os.path.exists(os.path.join(d, CHANNELS)),
                        "settings": os.path.exists(os.path.join(d, SETTINGS))})
        return out

    def save_channels(self, text, base=None, force=False, backed_up=False):
        parsed, errs = validate_channels(text)
        if errs:
            raise Refused(422, "The lineup was not saved.", errs)
        raw = text.encode("utf-8")
        with self.lock:
            cur = self._read(CHANNELS)
            if base is not None and not force and (sha(cur) if cur is not None else "") != base:
                raise Refused(409, "channels.json changed on the box since you loaded it.", extra={"changed": True})
            made = None if backed_up else self.backup()
            tmp = self._path(CHANNELS) + ".editor.tmp"
            try:
                with open(tmp, "wb") as f:
                    f.write(raw)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self._path(CHANNELS))
            except OSError as exc:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise Refused(500, "Could not write channels.json (%s). Nothing was changed." % exc.strerror)
        info = self.file_info()
        return {"hash": info["hash"], "mtime": info["mtime"], "backup": made}

    def box_version(self):
        """The installed CableBox 42 version, as text ('' when it cannot be read)."""
        try:
            return str(self.hooks["box_version"]() or "")
        except Exception:                       # unknown: the choices that need a newer version are refused
            return ""

    def settings_values(self):
        return self.hooks["get_settings"](sorted(self.spec))

    def change_settings(self, changes):
        if not isinstance(changes, dict) or not changes:
            raise Refused(422, "No changes were sent.")
        errs = []
        for k, v in changes.items():
            row = self.spec.get(k)
            if row is None:
                errs.append("%s is not a setting this editor may change." % k)
                continue
            why = check_setting(row, v, self.box_version())
            if why:
                errs.append("%s: %s." % (row["l"], why))
        if errs:
            raise Refused(422, "The settings were not saved.", errs)
        with self.lock:
            made = self.backup()
            for k, v in changes.items():
                self.hooks["set_setting"](k, v)      # a fresh Addon object each time, in the hook
        return {"backup": made, "values": self.settings_values()}

    def restore(self, name, what):
        if not isinstance(name, str) or not BACKUP_RE.match(name) or what not in ("channels", "settings"):
            raise Refused(400, "Not a backup this editor made.")
        d = os.path.join(self.backup_dir, name)
        if what == "channels":
            try:
                with open(os.path.join(d, CHANNELS), "rb") as f:
                    text = f.read().decode("utf-8")
            except OSError:
                raise Refused(404, "That backup has no channels.json.")
            return self.save_channels(text)
        try:
            with open(os.path.join(d, SETTINGS), "r", encoding="utf-8") as f:
                old = parse_settings_values(f.read())
        except OSError:
            raise Refused(404, "That backup has no settings.xml.")
        cur = self.settings_values()
        changes = {k: old[k] for k in self.spec if k in old and old[k] != cur.get(k)}
        if not changes:
            return {"backup": None, "values": cur, "unchanged": True}
        return self.change_settings(changes)

    # ---- the planned schedule (CableBox 42's own files, read only)
    def schedule(self, hours_back=2, hours_ahead=48):
        """What the box has planned, per channel from the channels.json ids: only files named <id>.json
        in the schedule folder are read, nothing from the request names a file."""
        d = self.hooks.get("schedule_dir", lambda: "")() or ""
        if not d or not os.path.isdir(d):
            return {"enabled": False, "why": "CableBox 42 has not planned a schedule yet (start it once, or play TV)."}
        try:
            with open(self._path(CHANNELS), "r", encoding="utf-8") as f:
                ids = [str(c.get("id")) for c in json.load(f).get("channels", []) if re.fullmatch(r"[A-Za-z0-9]{1,16}", str(c.get("id", "")))]
        except (OSError, ValueError):
            return {"enabled": False, "why": "channels.json could not be read."}
        now = time.time()
        lo, hi = now - hours_back * 3600, now + hours_ahead * 3600
        out = {}
        for cid in ids:
            path = os.path.join(d, cid + ".json")
            try:
                with open(path, "r", encoding="utf-8") as f:
                    j = json.load(f)
            except (OSError, ValueError):
                continue
            rows = []
            for b in j.get("blocks", []):
                try:
                    if b["e"] > lo and b["s"] < hi:
                        rows.append({"s": b["s"], "e": b["e"], "t": str(b.get("t", ""))[:120], "k": str(b.get("k", ""))[:12],
                                     "sub": str(b.get("sub", ""))[:120], "lb": str(b.get("lb", ""))[:20]})
                except (KeyError, TypeError):
                    continue
            out[cid] = {"until": j.get("until"), "blocks": rows[:600]}
        off = -(time.altzone if time.localtime().tm_isdst > 0 else time.timezone)
        return {"enabled": True, "now": now, "utc_offset": off, "channels": out}

    # ---- logos (CableBox 42's logo folder; its own setting says where)
    def logo_dir(self):
        d = self.hooks.get("logo_dir", lambda: "")() or ""
        return d if d and os.path.isabs(d) and os.path.isdir(d) else ""

    def list_logos(self):
        d = self.logo_dir()
        if not d:
            return {"enabled": False, "folder": "", "files": [],
                    "why": "The editor could not find or make a logo folder on this box."}
        sep = "\\" if "\\" in d and "/" not in d else "/"
        base = d if d.endswith(("/", "\\")) else d + sep
        files = []
        for n in sorted(os.listdir(d), key=str.lower):
            if os.path.splitext(n)[1].lower() in LOGO_EXT and os.path.isfile(os.path.join(d, n)):
                files.append({"name": n, "path": base + n, "size": os.path.getsize(os.path.join(d, n))})
                if len(files) >= MAX_LOGOS_LISTED:
                    break
        return {"enabled": True, "folder": base, "files": files, "note": self.hooks.get("logo_note", lambda: "")()}

    def read_logo(self, name):
        listing = self.list_logos()
        hit = next((f for f in listing["files"] if f["name"] == name), None)      # the name must be one the listing gave
        if not hit:
            raise Refused(404, "No such logo.")
        with open(os.path.join(self.logo_dir(), hit["name"]), "rb") as f:
            return LOGO_EXT[os.path.splitext(name)[1].lower()], f.read()

    def add_logo(self, data, label):
        d = self.logo_dir()
        if not d:
            raise Refused(409, "The editor could not find or make a logo folder on this box.")
        if not data or len(data) > MAX_LOGO:
            raise Refused(413 if data else 422, "A logo must be an image of up to 2 MB.")
        kind = sniff_image(data)
        if not kind:
            raise Refused(422, "That is not a PNG, JPEG, GIF or WebP picture. (Kodi can't show SVG.)")
        stem = safe_stem(label) or "logo"
        name = stem + kind[0]
        final, tmp = os.path.join(d, name), os.path.join(d, "." + stem + ".editor.tmp")
        with self.lock:
            if os.path.lexists(final) or any(n.lower() == name.lower() for n in os.listdir(d)):
                raise Refused(409, "There is already a logo called %s. Nothing was changed." % name, extra={"exists": name})
            try:
                with open(tmp, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                try:
                    os.link(tmp, final)                 # fails if the name has just appeared: never over an existing file
                except FileExistsError:
                    raise Refused(409, "There is already a logo called %s. Nothing was changed." % name, extra={"exists": name})
                except OSError:                         # no hard links on this disk: create the name exclusively instead
                    try:
                        with open(final, "xb") as f:
                            f.write(data)
                    except FileExistsError:
                        raise Refused(409, "There is already a logo called %s. Nothing was changed." % name, extra={"exists": name})
            except OSError as exc:
                raise Refused(500, "Could not save the logo (%s). Nothing was changed." % exc.strerror)
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        return {"name": name, "path": self.list_logos()["folder"] + name}

    # ---- the HTTP side
    def touch(self):
        self.last_activity = time.time()

    def idle_for(self):
        return time.time() - self.last_activity

    def check_pin(self, given):
        with self.lock:
            if self.wrong >= MAX_WRONG_PINS:
                raise Refused(429, "Too many wrong PINs. Stop and start the editor on the box again.")
            if given and hmac.compare_digest(str(given).encode(), self.pin.encode()):
                return
            if not given:        # the page asking before anyone has typed a PIN is not a wrong try
                raise Refused(401, "PIN needed.", extra={"tries_left": MAX_WRONG_PINS - self.wrong})
            self.wrong += 1
        raise Refused(401, "Wrong PIN.", extra={"tries_left": max(0, MAX_WRONG_PINS - self.wrong)})

    def handle(self, method, path, headers, body):
        """(status, content_type, bytes). Raises Refused."""
        path = path.split("?", 1)[0]
        if method == "GET" and path in ("/", "/index.html"):
            self.touch()
            return 200, "text/html; charset=utf-8", self.html.encode("utf-8")
        if method == "GET" and path == "/api/ping":
            return self._json({"ok": True, "name": self.name, "pin": True, "box_version": self.box_version()})
        if not path.startswith("/api/"):
            raise Refused(404, "Not found.")
        self.check_pin(headers.get("X-Editor-Pin"))
        self.touch()
        if method == "GET" and path == "/api/file/" + CHANNELS:
            return self._json(self.file_info())
        if method == "PUT" and path == "/api/file/" + CHANNELS:
            req = self._body(body)
            if not isinstance(req.get("text"), str):
                raise Refused(400, 'Expected {"text": "..."}.')
            return self._json(self.save_channels(req["text"], req.get("base"), bool(req.get("force"))))
        if method == "GET" and path == "/api/library":
            return self._json(self.hooks["library"]())
        if method == "GET" and path == "/api/settings":
            return self._json({"values": self.settings_values()})
        if method == "POST" and path == "/api/settings":
            return self._json(self.change_settings(self._body(body).get("changes")))
        if method == "GET" and path == "/api/schedule":
            return self._json(self.schedule())
        if method == "GET" and path == "/api/logos":
            return self._json(self.list_logos())
        if method == "GET" and path.startswith("/api/logo/"):
            ctype, data = self.read_logo(urllib.parse.unquote(path[len("/api/logo/"):]))
            return 200, ctype, data
        if method == "POST" and path == "/api/logos":
            return self._json(self.add_logo(body, urllib.parse.unquote(headers.get("X-Logo-Label") or "")))
        if method == "GET" and path == "/api/backups":
            return self._json({"backups": self.backups()})
        if method == "POST" and path == "/api/restore":
            req = self._body(body)
            return self._json(self.restore(req.get("name"), req.get("what")))
        raise Refused(404, "Not found.")

    @staticmethod
    def _json(obj):
        return 200, "application/json; charset=utf-8", json.dumps(obj).encode("utf-8")

    @staticmethod
    def _body(body):
        try:
            v = json.loads(body.decode("utf-8") or "{}")
        except ValueError:
            raise Refused(400, "The request was not valid JSON.")
        if not isinstance(v, dict):
            raise Refused(400, "The request must be an object.")
        return v

    # ---- start / stop
    def start(self, ports=range(8042, 8053), host="0.0.0.0"):
        editor = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "CableBox42Editor"
            timeout = 30

            def log_message(self, *a):
                pass

            def _go(self, method):
                try:
                    if not client_allowed(self.client_address[0]):
                        raise Refused(403, "Only devices on your own network may use this.")
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > MAX_BODY:
                        raise Refused(413, "Too big.")
                    body = self.rfile.read(n) if n else b""
                    status, ctype, data = editor.handle(method, self.path, self.headers, body)
                except Refused as r:
                    status, ctype = r.status, "application/json; charset=utf-8"
                    data = json.dumps(dict({"error": r.message, "errors": r.errors}, **r.extra)).encode("utf-8")
                except Exception as exc:                 # never let one request take the server down
                    status, ctype = 500, "application/json; charset=utf-8"
                    data = json.dumps({"error": "The box could not do that (%s)." % exc.__class__.__name__, "errors": []}).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._go("GET")

            def do_PUT(self):
                self._go("PUT")

            def do_POST(self):
                self._go("POST")

        last = None
        for p in ports:
            try:
                self.httpd = ThreadingHTTPServer((host, p), Handler)
                self.port = p
                break
            except OSError as exc:
                last = exc
        if not self.httpd:
            raise last or OSError("no free port")
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        self.thread.start()
        return self.port

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.thread.join(5)
            self.httpd = None
