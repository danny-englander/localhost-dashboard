#!/usr/bin/env python3
"""Tiny dashboard for the dev servers listed in ~/.config/localhosts/projects.json.

Run:  python3 localhosts.py      then open http://localhost:9999
The Dashboard tab starts and stops each project, shows its log and takes screenshots of it.
The Add project tab is a form that adds, edits and deletes projects in projects.json.
Screenshots buttons take mobile, tablet and widescreen shots of a site with headless Chrome.
Run:  python3 localhosts.py --screenshots      to take them for every running project, without the page.
"""
import base64, getpass, hashlib, html, json, os, pwd, re, select, shutil, signal, socket, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

PORT = 9999
DEV_COMMANDS = re.compile(r"^(node|python|python3|Python|ruby|php|deno|bun|java|go|uvicorn|gunicorn|hugo|jekyll|caddy|nginx|httpd|vite|next-serv)", re.I)
HELPER_PORTS = 49152         # the first port the system hands out to programs that don't ask for one
# Dev servers that take --port, and the port each starts looking from: Start gives these a free one.
PORT_TOOLS = [(re.compile(r"astro(\s+(dev|--\S+).*)?"), 4321),
              (re.compile(r"vite(\s+(dev|serve|--\S+).*)?"), 5173),
              (re.compile(r"next\s+dev(\s.*)?"), 3000)]
CONFIG = os.path.expanduser("~/.config/localhosts/projects.json")
LOGS = os.path.expanduser("~/Library/Logs/localhosts")
# Screenshot types the page will show. No SVG: opened on its own, an SVG could run script as this dashboard.
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".gif": "image/gif", ".avif": "image/avif"}

# Screenshots: running sites started in this folder get a Screenshots button (projects in projects.json
# get one wherever they are). Each size: file name, label, CSS width and height, pixel density, and
# whether to emulate a touch device (which also makes the page's <meta name="viewport"> apply).
PROJECTS_DIR = os.path.realpath(os.path.expanduser("~/Projects"))
SHOTS = os.path.expanduser("~/.config/localhosts/screenshots")
SIZES = [("mobile", "Mobile", 390, 844, 2, True),
         ("tablet", "Tablet", 768, 1024, 2, True),
         ("wide", "Widescreen", 1920, 1080, 1, False)]
SETTLE = 1.0                 # seconds to wait after the page and its fonts load, for scripts and animations
# Dev-server toolbars hidden in screenshots (Astro's, Next.js's indicator, Nuxt DevTools). Error overlays stay.
HIDE_IN_SHOTS = "astro-dev-toolbar, nextjs-portal, #nuxt-devtools-container { display: none !important; }"
CHROMES = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
           "/Applications/Chromium.app/Contents/MacOS/Chromium",
           "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
           "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]


def listening():
    """{port: [(pid, cmd, family, host)]}: every listener. Two servers can share a port, one on
    [::1] and the other on * (all addresses), say, since the system counts those as different."""
    out = subprocess.run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpctn"],
                         capture_output=True, text=True).stdout
    found, pid, cmd, family = {}, None, None, None
    for line in out.splitlines():
        tag, val = line[0], line[1:]
        if tag == "p": pid = val
        elif tag == "c": cmd = val
        elif tag == "t": family = val
        elif tag == "n":
            host, port = val.rsplit(":", 1)
            found.setdefault(int(port), []).append((pid, cmd, family, host))
    return found


def answering(listeners, name):
    """The pid that answers on a port at "localhost" or "127.0.0.1", or None. An exact address wins
    over *, browsers try localhost as [::1] first, and an IPv6 * takes IPv4 connections too."""
    order = [("IPv4", "127.0.0.1"), ("IPv4", "*"), ("IPv6", "*")]
    if name == "localhost":
        order = [("IPv6", "[::1]"), ("IPv6", "*")] + order
    return next((pid for want in order for pid, _, family, host in listeners if (family, host) == want), None)


def pids_of(ports):
    return sorted({pid for listeners in ports.values() for pid, *_ in listeners})


def cwds(pids):
    if not pids: return {}
    out = subprocess.run(["lsof", "-a", "-d", "cwd", "-p", ",".join(pids), "-Fpn"],
                         capture_output=True, text=True).stdout
    res, pid = {}, None
    for line in out.splitlines():
        if line[0] == "p": pid = line[1:]
        elif line[0] == "n": res[pid] = line[1:]
    return res


def branch(folder):
    """The git branch checked out in folder, a short commit id if detached, or "" outside a repo."""
    if not folder or folder == "/":
        return ""
    def git(*args):
        r = subprocess.run(["/usr/bin/git", "-C", folder, *args], capture_output=True, text=True, timeout=2)
        return r.stdout.strip() if r.returncode == 0 else ""
    try:
        return git("branch", "--show-current") or (f"detached at {sha}" if (sha := git("rev-parse", "--short", "HEAD")) else "")
    except Exception:
        return ""


def glyph(char):
    """An icon drawn from the font itself (▶ ■ ● ↻ …), hidden from screen readers."""
    return f'<span class="glyph" aria-hidden="true">{char}</span>'


# ---------- Projects: dev servers listed in projects.json, started and stopped from the page ----------

started = {}                 # slug -> Popen, for the projects this dashboard started
given = {}                   # slug -> the port Start gave it
lock = threading.Lock()


def load_projects():
    """(projects, problems). projects is None when there's no projects.json; problems is a list of messages."""
    if not os.path.exists(CONFIG):
        return None, []
    try:
        with open(CONFIG) as f:
            data = json.load(f)
    except Exception as e:
        return [], [f"Couldn't read {CONFIG.replace(os.path.expanduser('~'), '~')}: {e}"]
    items = data.get("projects") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return [], ['projects.json should hold a "projects" list.']
    projects, problems, slugs = [], [], set()
    for i, p in enumerate(items, 1):
        if not isinstance(p, dict) or not all(isinstance(p.get(k), str) and p[k].strip() for k in ("dir", "command")):
            problems.append(f'Project {i} needs a "dir" and a "command".')
            continue
        folder = os.path.realpath(os.path.expanduser(p["dir"].strip()))
        port = p.get("port")
        if port is not None and not (isinstance(port, int) and 0 < port < 65536):
            problems.append(f'Project {i}: "port" should be a number like 4321.')
            port = None
        name = p.get("name") if isinstance(p.get("name"), str) and p["name"].strip() else os.path.basename(folder)
        slug = base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "project"
        n = 2
        while slug in slugs:
            slug, n = f"{base}-{n}", n + 1
        slugs.add(slug)
        shot = p.get("screenshot")
        if shot is not None and not (isinstance(shot, str) and shot.strip()):
            problems.append(f'Project {i}: "screenshot" should be the path to an image.')
            shot = None
        elif shot:
            # Relative to the folder projects.json is in, so screenshots can sit beside it
            shot = os.path.realpath(os.path.join(os.path.dirname(CONFIG), os.path.expanduser(shot.strip())))
            if os.path.splitext(shot)[1].lower() not in IMAGE_TYPES:
                problems.append(f'Project {i}: the screenshot should be a PNG, JPEG, WebP, GIF or AVIF file.')
                shot = None
        projects.append({"slug": slug, "name": name.strip(), "dir": folder, "command": p["command"].strip(),
                         "port": port, "screenshot": shot, "index": i - 1})
    return projects, problems


# ---------- Writing projects.json, for the Add project form ----------

config_lock = threading.Lock()   # one read-change-write of projects.json at a time
FIELDS = ("name", "dir", "command", "port", "screenshot")


def read_config():
    """(data, items): the whole of projects.json as a dict, and its "projects" list (the same list
    object, so changing items changes data). No file gives an empty one. A file that can't be read,
    or isn't laid out as expected, raises ValueError, so the form never writes over it."""
    if not os.path.exists(CONFIG):
        data = {"projects": []}
        return data, data["projects"]
    try:
        with open(CONFIG) as f:
            data = json.load(f)
    except Exception as e:
        raise ValueError(f"Couldn't read {tilde(CONFIG)}, so it wasn't changed: {e}")
    if isinstance(data, list):
        data = {"projects": data}
    if not isinstance(data, dict) or not isinstance(data.get("projects"), list):
        raise ValueError(f'{tilde(CONFIG)} should hold a "projects" list, so it wasn\'t changed.')
    return data, data["projects"]


def entry_hash(entry):
    """A short fingerprint of one projects.json entry, so a save can tell the file changed under it."""
    return hashlib.sha1(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:12]


def write_config(data):
    """Write projects.json one project per line, as the README shows it. The old file is kept as
    projects.json.bak, and the new one is written beside it and swapped in, so it's never half written."""
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    def line(p):
        text = json.dumps(p, ensure_ascii=False)
        return f"{{ {text[1:-1]} }}" if isinstance(p, dict) and p else text
    items = data["projects"]
    body = "[\n" + ",\n".join(f"    {line(p)}" for p in items) + "\n  ]" if items else "[]"
    rest = "".join(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)},\n" for k, v in data.items() if k != "projects")
    tmp = CONFIG + ".tmp"
    with open(tmp, "w") as f:
        f.write(f'{{\n{rest}  "projects": {body}\n}}\n')
    if os.path.exists(CONFIG):
        shutil.copy2(CONFIG, CONFIG + ".bak")
    os.replace(tmp, CONFIG)


def tilde(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path


def check_form(form):
    """(values, errors) from the form: values is each field's text, errors a message per bad field."""
    v = {k: (form.get(k) or [""])[0].strip() for k in FIELDS}
    errors = {}
    folder = os.path.expanduser(v["dir"])
    if not v["dir"]:
        errors["dir"] = "Enter the project's folder."
    elif not os.path.isabs(folder):
        errors["dir"] = "Enter the full path, starting with ~ or /."
    elif not os.path.isdir(folder):
        errors["dir"] = f"There's no folder at {v['dir']}."
    if not v["command"]:
        errors["command"] = "Enter the command that starts its dev server, like npm run dev."
    if v["port"]:
        if not v["port"].isdigit() or not 0 < int(v["port"]) < 65536:
            errors["port"] = "Enter a port number from 1 to 65535, like 4321, or leave it empty."
        elif int(v["port"]) == PORT:
            errors["port"] = f"Port {PORT} is this dashboard's own."
    if v["screenshot"] and os.path.splitext(v["screenshot"])[1].lower() not in IMAGE_TYPES:
        errors["screenshot"] = "Use a PNG, JPEG, WebP, GIF or AVIF file, or leave it empty."
    return v, errors


def to_entry(values, old):
    """The projects.json entry for the form's values: its fields in the README's order, empty ones left
    out, then any other keys the old entry had, kept as they were."""
    entry = {}
    for k in FIELDS:
        if values[k]:
            entry[k] = int(values[k]) if k == "port" else values[k]
    entry.update({k: v for k, v in old.items() if k not in FIELDS})
    return entry


def folder_suggestions():
    """The folders in ~/Projects, offered as the Folder field is typed."""
    try:
        names = sorted(n for n in os.listdir(PROJECTS_DIR)
                       if not n.startswith(".") and os.path.isdir(os.path.join(PROJECTS_DIR, n)))
    except OSError:
        return []
    return [tilde(os.path.join(PROJECTS_DIR, n)) for n in names]


def log_path(slug):
    return os.path.join(LOGS, f"{slug}.log")


def project_listeners(project, ports, dirs):
    """{port: pids}: the ports a project is listening on, and its processes there. With a "port", just
    that one: the servers on it from the project's folder, or else whichever answers there. Without, dev
    servers (DEV_COMMANDS) started in its folder: not, say, an editor or an AI agent open in the same
    folder, which Stop would otherwise end too."""
    if project["port"]:
        listeners = ports.get(project["port"])
        if not listeners:
            return {}
        own = {pid for pid, *_ in listeners if dirs.get(pid) == project["dir"]}
        return {project["port"]: own or {answering(listeners, "localhost") or listeners[0][0]}}
    found = {}
    for port, listeners in sorted(ports.items()):
        own = {pid for pid, cmd, *_ in listeners
               if dirs.get(pid) == project["dir"] and DEV_COMMANDS.match(cmd or "")}
        if own:
            found[port] = own
    return found


def site_addresses(project, ports, dirs):
    """The addresses to show and link to, like "localhost:4321": a project's ports without the helpers
    its dev server opens next to the site (Netlify's local storage server, say, which answers a browser
    with "access denied"). Helpers take whatever port the system hands out, from HELPER_PORTS up. A
    "port" always counts. When another project's server answers at localhost on the same port, the
    address is 127.0.0.1, if this one answers there."""
    addresses = []
    for port, own in project_listeners(project, ports, dirs).items():
        if port == PORT or (port >= HELPER_PORTS and port != project["port"]):
            continue
        name = next((n for n in ("localhost", "127.0.0.1") if answering(ports[port], n) in own), "localhost")
        addresses.append(f"{name}:{port}")
    return addresses


def find_nvmrc(folder):
    while True:
        if os.path.isfile(os.path.join(folder, ".nvmrc")):
            return True
        parent = os.path.dirname(folder)
        if parent == folder:
            return False
        folder = parent


def port_option(project):
    """(first port to try, text that adds a --port to the project's command), or None to run it as it
    is: it has a "port", names a port itself, or doesn't end in one of PORT_TOOLS. Looks through
    `npm run dev` and the like to the script in package.json."""
    command = project["command"].strip()
    if project["port"]:
        return None
    script, option = command, " --port "
    run = re.fullmatch(r"(npm|pnpm|yarn|bun)\s+(?:run\s+)?([\w:.-]+)(\s+--\s.*)?", command)
    if run:
        try:
            with open(os.path.join(project["dir"], "package.json"), encoding="utf-8") as f:
                script = json.load(f)["scripts"][run.group(2)]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if not isinstance(script, str):
            return None
        if run.group(1) == "npm" and not run.group(3):
            option = " -- --port "          # npm passes on only what follows --
    if re.search(r"(^|\s)(--port|-p)\b|\bPORT=", f"{script} {command}"):
        return None
    # What's added goes at the very end, so only the last command in the script counts
    last = re.sub(r"^(npx\s+|\w+=\S*\s+)+", "", re.split(r"&&|\|\||[;&|]", script)[-1].strip())
    return next(((first, option) for tool, first in PORT_TOOLS if tool.fullmatch(last)), None)


def free_port(first):
    """The first port from `first` up that nothing listens on, at any address, and that no project has
    or was given (one just started may not be listening yet). Dev servers look for a free port too, but
    only at their own address, so two of them can settle on the same one. Call it holding `lock`."""
    taken = set(listening()) | {p["port"] for p in load_projects()[0] or []}
    taken |= {port for slug, port in given.items() if slug in started and started[slug].poll() is None}
    def answers(port):          # lsof doesn't list other users' servers
        for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                if s.connect_ex((host, port)) == 0:
                    return True
        return False
    return next((p for p in range(first, HELPER_PORTS) if p not in taken and not answers(p)), None)


def start_project(project):
    """Run the project's command in its folder, in your login shell, so PATH, nvm and the like are set
    up as in a terminal. With an .nvmrc in the folder or above, `nvm use` runs first. A dev server that
    takes a --port gets a free one of its own. Output goes to its log."""
    with lock:
        proc = started.get(project["slug"])
        if proc and proc.poll() is None:
            return
        if not os.path.isdir(project["dir"]):
            raise FileNotFoundError(project["dir"])
        os.makedirs(LOGS, exist_ok=True)
        command = project["command"]
        given.pop(project["slug"], None)
        option = port_option(project)
        port = free_port(option[0]) if option else None
        if port:
            given[project["slug"]] = port
            command += f"{option[1]}{port}"
        script = command
        if find_nvmrc(project["dir"]):
            script = f"type nvm >/dev/null 2>&1 && nvm use; {script}"
        shell = pwd.getpwuid(os.getuid()).pw_shell or "/bin/zsh"
        with open(log_path(project["slug"]), "ab") as log:
            log.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')}  {command}\n".encode())
            log.flush()
            started[project["slug"]] = subprocess.Popen(
                [shell, "-l", "-i", "-c", script], cwd=project["dir"], stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)


def stop_project(project):
    """Stop what the dashboard started (the shell and everything it ran), or, if it was started some
    other way, the processes listening on the project's ports."""
    with lock:
        proc = started.pop(project["slug"], None)
    if proc and proc.poll() is None:
        for sig, wait in ((signal.SIGTERM, 5), (signal.SIGKILL, 2)):
            try:
                os.killpg(proc.pid, sig)
                proc.wait(timeout=wait)
                break
            except subprocess.TimeoutExpired:
                continue
            except ProcessLookupError:
                break
        return
    ports = listening()
    dirs = cwds(pids_of(ports))
    for pid in {pid for port, own in project_listeners(project, ports, dirs).items() if port != PORT for pid in own}:
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass


# ---------- Screenshots: each site at the SIZES above, with headless Chrome ----------

shot_errors = {}             # key -> why its last screenshots failed
shooting = set()             # keys being captured right now, so a double press doesn't run twice


def find_chrome():
    home_apps = [os.path.expanduser("~" + c) for c in CHROMES]
    found = [c for c in CHROMES + home_apps if os.path.isfile(c)]
    return found[0] if found else shutil.which("google-chrome") or shutil.which("chromium")


def in_projects(folder):
    return bool(folder) and (folder == PROJECTS_DIR or folder.startswith(PROJECTS_DIR + os.sep))


def shot_key(folder):
    """The screenshots' folder name for a site: its path under ~/Projects (or home), as a slug."""
    base = PROJECTS_DIR if in_projects(folder) else os.path.expanduser("~")
    return re.sub(r"[^a-z0-9]+", "-", os.path.relpath(folder, base).lower()).strip("-") or "projects"


class Chrome:
    """Headless Chrome driven over its DevTools pipe: JSON messages, each ending in a NUL byte, that
    Chrome reads on its fd 3 and writes on its fd 4. A pipe needs no websocket library.
    The window itself can't be narrower than 500px, so sizes come from device emulation instead."""

    def __init__(self, binary):
        self.profile = tempfile.mkdtemp(prefix="localhosts-chrome-")
        to_chrome, self.writer = os.pipe()
        self.reader, from_chrome = os.pipe()
        args = [binary, "--headless=new", "--remote-debugging-pipe", f"--user-data-dir={self.profile}",
                "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--hide-scrollbars",
                "--mute-audio", "about:blank"]
        self.proc = subprocess.Popen(["/bin/sh", "-c", f'exec "$0" "$@" 3<&{to_chrome} 4>&{from_chrome}', *args],
                                     pass_fds=(to_chrome, from_chrome), stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        os.close(to_chrome)
        os.close(from_chrome)
        self.buf, self.last_id, self.events = bytearray(), 0, []

    def _message(self, deadline):
        while (end := self.buf.find(b"\0")) < 0:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            if select.select([self.reader], [], [], left)[0]:
                chunk = os.read(self.reader, 1 << 20)
                if not chunk:
                    raise RuntimeError("Chrome quit unexpectedly")
                self.buf += chunk
        msg = json.loads(self.buf[:end])
        del self.buf[:end + 1]
        return msg

    def call(self, method, params=None, session=None, timeout=30):
        self.last_id += 1
        msg = {"id": self.last_id, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        data = json.dumps(msg).encode() + b"\0"
        while data:
            data = data[os.write(self.writer, data):]
        deadline = time.monotonic() + timeout
        while True:
            reply = self._message(deadline)
            if reply.get("id") == self.last_id:
                if "error" in reply:
                    raise RuntimeError(reply["error"].get("message", "Chrome error"))
                return reply.get("result", {})
            self.events.append(reply)

    def wait_for(self, event, timeout):
        deadline = time.monotonic() + timeout
        while not any(e.get("method") == event for e in self.events):
            self.events.append(self._message(deadline))

    def close(self):
        try:
            self.call("Browser.close", timeout=3)
        except Exception:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(self.proc.pid, signal.SIGKILL)
        for fd in (self.reader, self.writer):
            os.close(fd)
        shutil.rmtree(self.profile, ignore_errors=True)


# The page's colors, to tell whether it changes with the system's light or dark setting: the
# background and text color of <html> and <body>, and their color-scheme.
THEME_COLORS = """(() => {
  const look = (e) => { const s = getComputedStyle(e); return [s.backgroundColor, s.color, s.colorScheme].join(" "); };
  return look(document.documentElement) + " / " + (document.body ? look(document.body) : "");
})()"""
MODES = ("light", "dark")


def shot_name(size, mode):
    """A screenshot's file name, without .png: mobile, tablet, wide, and mobile-dark and so on."""
    return size if mode == "light" else f"{size}-{mode}"


def capture(url, key):
    """Take the SIZES screenshots of url into SHOTS/key/, in light mode, and again in dark mode when the
    site has one: when its colors change with the system's light or dark setting, as the kit's do.
    A site without a dark mode loses any dark screenshots from before. Returns an error message, or None."""
    with lock:
        if key in shooting:
            return None
        shooting.add(key)
    try:
        binary = find_chrome()
        if not binary:
            return "Screenshots need Google Chrome (or Chromium, Edge or Brave) in Applications."
        folder = os.path.join(SHOTS, key)
        os.makedirs(folder, exist_ok=True)
        chrome = Chrome(binary)
        try:
            target = chrome.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            session = chrome.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            chrome.call("Page.enable", session=session)

            def load(size, mode):
                """Open the page fresh at a size and in a mode, so it starts out laid out for that screen."""
                _, _, width, height, scale, touch = size
                chrome.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": mode}]}, session)
                chrome.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height,
                            "deviceScaleFactor": scale, "mobile": touch}, session)
                chrome.call("Emulation.setTouchEmulationEnabled", {"enabled": touch}, session)
                chrome.events.clear()
                if err := chrome.call("Page.navigate", {"url": url}, session).get("errorText"):
                    raise RuntimeError(f"Couldn't open {url} ({err})")
                try:
                    chrome.wait_for("Page.loadEventFired", 20)
                    chrome.call("Runtime.evaluate", {"expression": "document.fonts.ready.then(() => 1)",
                                                     "awaitPromise": True}, session, timeout=10)
                    chrome.call("Runtime.evaluate", {"expression": "document.head.append(Object.assign("
                                f"document.createElement('style'), {{textContent: {json.dumps(HIDE_IN_SHOTS)}}}))"},
                                session)
                except TimeoutError:
                    pass                # a page still loading something: take it as it is
                time.sleep(SETTLE)
                return chrome.call("Runtime.evaluate", {"expression": THEME_COLORS, "returnByValue": True},
                                   session).get("result", {}).get("value")

            def save(name):
                png = base64.b64decode(chrome.call("Page.captureScreenshot", {"format": "png"}, session)["data"])
                # Write beside it, then swap in, so the page never shows half a file
                tmp = os.path.join(folder, f".{name}.png")
                with open(tmp, "wb") as f:
                    f.write(png)
                os.replace(tmp, os.path.join(folder, f"{name}.png"))

            light_colors = None
            for i, size in enumerate(SIZES):
                colors = load(size, "light")
                light_colors = light_colors if i else colors
                save(shot_name(size[0], "light"))
            # Dark mode: the first size again, in dark. Same colors as in light, and the site has none.
            for i, size in enumerate(SIZES):
                colors = load(size, "dark")
                if i == 0 and (not colors or colors == light_colors):
                    for s in SIZES:
                        old = os.path.join(folder, f"{shot_name(s[0], 'dark')}.png")
                        if os.path.exists(old):
                            os.remove(old)
                    break
                save(shot_name(size[0], "dark"))
        finally:
            chrome.close()
        shot_errors.pop(key, None)
        return None
    except Exception as e:
        shot_errors[key] = str(e) or type(e).__name__
        return shot_errors[key]
    finally:
        with lock:
            shooting.discard(key)


def shots_html(key):
    """(row, newest): the site's screenshots, smallest first, each a link to the full-size image, and
    the time the newest was taken (0 when there are none). With dark ones too, a row for each mode."""
    rows, newest = [], 0
    for mode in MODES:
        items = []
        for name, label, width, height, _, _ in SIZES:
            file = shot_name(name, mode)
            path = os.path.join(SHOTS, key, f"{file}.png")
            if os.path.isfile(path):
                mtime = int(os.path.getmtime(path))
                newest = max(newest, mtime)
                items.append(f'<a class="shot" href="/screenshots/{key}/{file}.png?v={mtime}" target="_blank" rel="noopener">'
                             f'<img src="/screenshots/{key}/{file}.png?v={mtime}" width="{width}" height="{height}" alt="" '
                             f'loading="lazy" decoding="async"><span class="small muted">{label} · {width}</span>'
                             f'<span class="sr-only"> screenshot, {mode} mode (opens in a new tab)</span></a>')
        if items:
            rows.append((mode, f'<div class="shots">{"".join(items)}</div>'))
    if len(rows) > 1:   # both modes: each row under its name
        return "".join(f'<p class="label shots-mode">{mode.title()}</p>{row}' for mode, row in rows), newest
    return (rows[0][1] if rows else ""), newest


def shots_accordion(key, slug, name, live):
    """The kit's page accordion (PageAccordion), closed: "Screenshots" and when they were taken; open,
    every size and the Screenshots button (while the site is running). Nothing when there are no
    screenshots and none can be taken."""
    row, newest = shots_html(key)
    error = shot_errors.get(key)
    if not row and not live and not error:
        return ""
    if error:
        status = "Last try failed"
    elif newest:
        status = f'Taken {time.strftime("%b %-d, %H:%M", time.localtime(newest))}'
        if os.path.isfile(os.path.join(SHOTS, key, f"{shot_name(SIZES[0][0], 'dark')}.png")):
            status += " · light and dark"
    else:
        status = "None taken yet"
    body = row
    if error:
        body += f'<p class="small muted shots-time">{glyph("×")} Screenshots failed: {html.escape(error)}</p>'
    if live:
        body += f'<div class="shots-actions">{shoot_button(f"project/{slug}", name, "Take screenshots" if not row else "Retake screenshots")}</div>'
    elif row:
        body += '<p class="small muted shots-time">Start the project to take them again.</p>'
    return f"""<details class="page-acc shots-acc">
    <summary><span><span class="page-acc-title">Screenshots</span><span class="page-acc-status">{status}</span></span><span class="acc-icon" aria-hidden="true"><i></i><i></i></span></summary>
    <div class="page-acc-body">{body}</div>
  </details>"""


def open_button(target, name):
    """Opens the folder in Finder. The answer is 204 No Content, so the page stays as it is."""
    return (f'<form method="post" action="/open/{target}">'
            f'<button class="btn-outline btn-outline--tertiary" type="submit" aria-label="Open the folder of {name} in Finder">'
            f'Open folder</button></form>')


def shoot_button(target, name, text="Screenshots"):
    return (f'<form class="shoot" method="post" action="/shoot/{target}">'
            f'<button class="btn-outline btn-outline--tertiary" type="submit" aria-label="Take screenshots of {name}">'
            f'{text}</button></form>')


def project_card(project, number, ports, dirs, branch_name):
    """(card, running): one project's card, and whether it's running."""
    home = os.path.expanduser("~")
    slug = project["slug"]
    live = site_addresses(project, ports, dirs)
    proc = started.get(slug)
    # Only helper ports open so far: the site itself is still on its way
    alive = (proc is not None and proc.poll() is None) or any(
        p != PORT for p in project_listeners(project, ports, dirs))
    if live:
        state = f'{glyph("●")} Running on ' + ", ".join(live)
    elif alive:
        state = f'{glyph("◐")} Starting…'
    elif proc is not None:
        state = f'{glyph("×")} Stopped with exit code {proc.returncode}. See the log.'
    elif not os.path.isdir(project["dir"]):
        state = f'{glyph("×")} Folder not found'
    else:
        state = f'{glyph("●")} Stopped'
    name = html.escape(project["name"])
    title = (f'<a href="http://{live[0]}" target="_blank" rel="noopener">{name}'
             f'<span class="sr-only"> (opens in a new tab)</span></a>' if live else name)
    # Under the title, full width: the widescreen screenshot taken here, in dark mode when the site has
    # one, or else the projects.json image. The file's time in the address, so a new screenshot shows up
    # without a stale cached copy.
    shot, shot_html, hero = project["screenshot"], "", ""
    key = shot_key(project["dir"])
    wide = next((s for s in SIZES if s[0] == "wide"), None)
    hero_file = next((f for f in (shot_name("wide", "dark"), "wide")
                      if os.path.isfile(os.path.join(SHOTS, key, f"{f}.png"))), None) if wide else None
    if any(os.path.isfile(os.path.join(SHOTS, key, f"{s[0]}.png")) for s in SIZES):
        shot = None             # screenshots taken here replace the projects.json one
    if hero_file:
        v = int(os.path.getmtime(os.path.join(SHOTS, key, f"{hero_file}.png")))
        mode = " in dark mode" if hero_file != "wide" else ""
        hero = (f'<a class="project-hero" href="/screenshots/{key}/{hero_file}.png?v={v}" target="_blank" rel="noopener">'
                f'<img src="/screenshots/{key}/{hero_file}.png?v={v}" width="{wide[2]}" height="{wide[3]}" alt="" '
                f'loading="lazy" decoding="async"><span class="sr-only">Widescreen screenshot of {html.escape(project["name"])}{mode} '
                f'(opens in a new tab)</span></a>')
    elif shot and os.path.isfile(shot):
        hero = (f'<img class="project-hero" src="/screenshot/{slug}?v={int(os.path.getmtime(shot))}" '
                f'alt="" loading="lazy" decoding="async">')
    b = branch_name
    details = "<br>".join([f'<code>{html.escape(project["command"])}</code>',
                           html.escape(project["dir"].replace(home, "~"))]
                          + ([html.escape(f"on {b}")] if b else [])
                          + ([f'Port {project["port"]}'] if project["port"] and not live else [])
                          + ([f'{glyph("×")} Screenshot not found: {html.escape(shot.replace(home, "~"))}']
                             if shot and not hero else []))
    shot_html = shots_accordion(key, slug, name, bool(live))
    action = "stop" if live or alive else "start"
    button = (f'<form class="toggle" method="post" action="/{action}/{slug}" data-action="{action}">'
              f'<button class="btn-outline btn-outline--tertiary" type="submit" aria-label="{action.title()} {name}">'
              f'{glyph("■" if action == "stop" else "▶")} {action.title()}</button></form>')
    log = (f'<a class="btn-outline btn-outline--tertiary" href="/log/{slug}" target="_blank" rel="noopener" aria-label="Log for {name} (opens in a new tab)">'
           f'Log<span class="ext-arrow" aria-hidden="true">↗</span></a>' if os.path.exists(log_path(slug)) else "")
    # The kit's card: a 2px rule, the number beside the title, then the summary and the buttons
    if os.path.isdir(project["dir"]):
        log = open_button(f"project/{slug}", name) + log
    log += (f'<a class="btn-outline btn-outline--tertiary" href="/edit?project={slug}" aria-label="Edit {name}">'
            f'Edit</a>')
    card = f"""<li class="card project" id="project-{slug}">
  <span class="label num muted">{number:02d}</span>
  <h3 class="card-title">{title}</h3>
  {hero}
  <p class="card-summary project-state" data-state="{"on" if live else "busy" if alive else "off"}">{state}</p>
  <p class="card-summary project-details">{details}</p>
  <div class="project-actions">{button}{log}</div>
  {shot_html}
</li>"""
    return card, bool(live)


def by_name(projects):
    """Projects in alphabetical order, as the dashboard lists them. projects.json keeps its own order."""
    return sorted(projects, key=lambda p: p["name"].casefold())


def project_rows(projects, ports, dirs, branches):
    """(cards, running): a card per project, and how many are running."""
    cards = [project_card(p, n, ports, dirs, branches.get(p["dir"], "")) for n, p in enumerate(projects, 1)]
    return [c for c, _ in cards], sum(live for _, live in cards)


def card_json(slug):
    """One project's card and state, with the dashboard's running count, for the page's script to
    swap in after Start, Stop or Screenshots, without reloading the page. None for an unknown project."""
    projects = by_name(load_projects()[0] or [])
    found = next(((n, p) for n, p in enumerate(projects, 1) if p["slug"] == slug), None)
    if not found:
        return None
    ports, dirs = scan()
    number, project = found
    card, _ = project_card(project, number, ports, dirs, branch(project["dir"]))
    state = re.search(r'data-state="(\w+)"', card).group(1)
    running = sum(bool(site_addresses(p, ports, dirs)) for p in projects)
    return {"html": card, "state": state, "running": running, "total": len(projects)}


def scan():
    """(ports, dirs): what's listening, and each listener's folder."""
    ports = listening()
    return ports, cwds(pids_of(ports))


def shoot_targets():
    """(key, url) for every site to screenshot with Screenshot all: the running projects from
    projects.json. One per folder, its lowest port."""
    ports, dirs = scan()
    targets = {}
    for project in load_projects()[0] or []:
        live = site_addresses(project, ports, dirs)
        if live:
            targets.setdefault(shot_key(project["dir"]), f"http://{live[0]}/")
    return targets


def shoot_all():
    """Screenshot every target, three sites at a time. Returns {key: error or None}."""
    targets = shoot_targets()
    with ThreadPoolExecutor(3) as pool:
        return dict(zip(targets, pool.map(lambda k: capture(targets[k], k), targets)))


GITHUB_ICON = ('<svg class="github-icon" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true" focusable="false"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>')


# Button icons the font has no glyph for, drawn in 2px flat strokes like the kit's icons, in the
# button's own text color: a folder (Screenshots folder) and a camera (Screenshot all)
FOLDER_ICON = ('<svg class="btn-icon" viewBox="0 0 20 16" aria-hidden="true" focusable="false">'
               '<path d="M1 1h6l2 2.5h10V15H1z" fill="none" stroke="currentColor" stroke-width="2"/></svg>')
CAMERA_ICON = ('<svg class="btn-icon" viewBox="0 0 20 16" aria-hidden="true" focusable="false">'
               '<path d="M1 4h4.5l2-3h5l2 3H19v11H1z" fill="none" stroke="currentColor" stroke-width="2"/>'
               '<circle cx="10" cy="9" r="3.25" fill="none" stroke="currentColor" stroke-width="2"/></svg>')


def shell(title, tab, body, form_tab="Add project"):
    """The page around each tab: title, the two tabs (Dashboard, and the form), the tab's body, footer.
    The tabs are links, one page each, so each works without script and has its own address."""
    current = ' aria-current="page"'
    tabs = "".join(
        f'<a class="panel-tab" href="{href}"{current if i == tab else ""}>'
        f'<span class="panel-tab-num">{i + 1:02d}</span> {label}</a>'
        for i, (href, label) in enumerate([("/", "Dashboard"), ("/edit", form_tab)]))
    return f"""<!doctype html>
<html lang="en" data-theme="dark" data-accent="azure">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="preload" href="/swiss/fonts/OverusedGrotesk-VF.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/swiss/kit/theme.css">
<link rel="stylesheet" href="/site.css">
</head>
<body>
<a class="skip-link" href="#main">Skip to main content</a>
<main id="main" tabindex="-1" class="page">
  <header class="page-title"><h1 class="page-title-text">Local servers on {html.escape(getpass.getuser())}</h1></header>
  <nav class="panel-tabs page-tabs" aria-label="Sections">{tabs}</nav>
{body}
</main>
<footer class="page">
  <div class="site-footer">
    <p class="site-footer-text byline">By Danny Englander · <a class="link github-link" href="https://github.com/danny-englander/localhost-dashboard">{GITHUB_ICON}Source on GitHub</a></p>
  </div>
</footer>
<script src="/dashboard.js" defer></script>
</body>
</html>"""


def dashboard():
    ports, dirs = scan()
    projects, problems = load_projects()
    projects = by_name(projects or [])
    with ThreadPoolExecutor(16) as pool:
        folders = sorted({p["dir"] for p in projects})
        branches = dict(zip(folders, pool.map(branch, folders)))
    rows, running = project_rows(projects, ports, dirs, branches)
    notes = "".join(f'<p class="row-meta muted project-problem">{glyph("×")} {html.escape(m)}</p>' for m in problems)
    if rows:
        count = f"{running} of {len(rows)} running"
        listing = f'<ul class="card-grid">{"".join(rows)}</ul>'
    else:
        count = "No projects yet"
        listing = (f'<p class="lead empty">Add the dev servers you work on, and start, stop and screenshot '
                   f'them from here. <a class="link" href="/edit">Add your first project</a>.</p>')
    shoot_all_button = shoot_button("all", "every running project", f"{CAMERA_ICON}Screenshot all")
    if not running:
        shoot_all_button = shoot_all_button.replace('<form class="shoot"', '<form class="shoot" hidden', 1)
    # Start all: hidden while every project is running
    start_all_button = (f'<form class="start-all" method="post" action="/start-all"{" hidden" if running == len(rows) else ""}>'
                        f'<button class="btn-outline btn-outline--tertiary" type="submit" aria-label="Start every stopped project">'
                        f'{glyph("▶")} Start all</button></form>')
    body = f"""  <section class="rule-thick servers projects" aria-labelledby="projects">
    <div class="servers-head">
      <div class="head-actions">
        <a class="btn-outline btn-outline--tertiary refresh" href="/">{glyph("↻")} Refresh</a>
        {start_all_button}
        {shoot_all_button}
        <a class="btn-outline btn-outline--tertiary refresh" href="/edit">+ Add project</a>
        <form method="post" action="/open/screenshots"><button class="btn-outline btn-outline--tertiary" type="submit" aria-label="Open the screenshots folder in Finder">{FOLDER_ICON}Screenshots</button></form>
      </div>
      {f'<p class="num small muted servers-range">01–{len(rows):02d}</p>' if rows else ""}
      <h2 class="h2" id="projects">{count}</h2>
    </div>
    {notes}
    {listing}
    <p class="sr-only" id="live-status" aria-live="polite"></p>
  </section>"""
    return shell("Local servers", 0, body)


def form_field(key, label, value, error, hint, required=False, attrs=""):
    """One of the kit's underline fields, with its hint, and its error when the last save had one."""
    described = " ".join(x for x in (f"{key}-hint" if hint else "", f"{key}-error" if error else "") if x)
    return f"""      <div class="form-row">
        <label class="field-label" for="field-{key}">{label}</label>
        <input class="field" id="field-{key}" name="{key}" type="text" value="{html.escape(value)}"{" required" if required else ""}{' aria-invalid="true"' if error else ""}{f' aria-describedby="{described}"' if described else ""} {attrs}>
        {f'<p class="small muted field-hint" id="{key}-hint">{hint}</p>' if hint else ""}
        {f'<p class="small field-error" id="{key}-error">{glyph("×")} {html.escape(error)}</p>' if error else ""}
      </div>"""


def form_page(values=None, errors=None, index="", ident="", problem=""):
    """The Add project tab, or Edit when index names a project. values and errors come back from a
    save that didn't pass, so nothing typed is lost."""
    values, errors = values or {k: "" for k in FIELDS}, errors or {}
    editing = index != ""
    title = f"Edit {values['name'] or os.path.basename(values['dir'].rstrip('/')) or 'project'}" if editing else "Add a project"
    alert = ""
    if problem or errors:
        text = problem or ("Fix the field below, then save again." if len(errors) == 1 else "Fix the fields below, then save again.")
        alert = f'<p class="form-alert" role="alert">{glyph("×")} {html.escape(text)}</p>'
    suggestions = "".join(f'<option value="{html.escape(f)}"></option>' for f in folder_suggestions())
    nocheck = 'autocomplete="off" autocapitalize="off" spellcheck="false"'
    fields = "\n".join([
        form_field("name", "Name", values["name"], errors.get("name"),
                   "What the dashboard calls it. Leave it empty to use the folder's name.", attrs='autocomplete="off"'),
        form_field("dir", "Folder", values["dir"], errors.get("dir"),
                   "The project's folder, where you'd run the command in a terminal. Starts with ~ or /.",
                   True, f'list="folders" placeholder="~/Projects/my-site" {nocheck}'),
        form_field("command", "Command", values["command"], errors.get("command"),
                   "What starts its dev server. It runs in your login shell, after <code>nvm use</code> when the folder has an <code>.nvmrc</code>.",
                   True, f'placeholder="npm run dev" {nocheck}'),
        form_field("port", "Port", values["port"], errors.get("port"),
                   "Optional. Leave it empty when the dev server picks its own port, as Astro, Vite and Next.js do: "
                   "the dashboard finds it by the folder the server runs in. Fill it in only when the server always uses one "
                   "port and runs from another folder, or isn't a common dev tool like Node or Python.",
                   attrs='inputmode="numeric" autocomplete="off"'),
        form_field("screenshot", "Screenshot image", values["screenshot"], errors.get("screenshot"),
                   f"Optional. An image for the card until you take screenshots, relative to {html.escape(tilde(os.path.dirname(CONFIG)))} or a full path.",
                   attrs=f'placeholder="screenshots/my-site.png" {nocheck}'),
    ])
    hidden = (f'<input type="hidden" name="index" value="{html.escape(str(index))}">'
              f'<input type="hidden" name="hash" value="{html.escape(ident)}">') if editing else ""
    delete = ""
    if editing:
        delete = f"""
    <form class="delete-form" method="post" action="/delete" data-confirm="Delete {html.escape(values['name'] or 'this project')} from projects.json? Its folder, log and screenshots stay.">
      {hidden}
      <button class="btn-outline btn-outline--tertiary" type="submit">{glyph("×")} Delete project</button>
    </form>"""
    body = f"""  <section class="rule-thick servers project-form-section" aria-labelledby="form-title">
    <div class="form-head">
      <h2 class="h2" id="form-title">{html.escape(title)}</h2>
      <p class="muted form-intro">Saved to <code>{html.escape(tilde(CONFIG))}</code>. The old file is kept beside it as <code>projects.json.bak</code>.</p>
    </div>
    {alert}
    <form class="project-form" method="post" action="/save" novalidate>
      {hidden}
{fields}
      <datalist id="folders">{suggestions}</datalist>
      <div class="btn-group form-actions">
        <button class="btn" type="submit">{"Save changes" if editing else "Add project"}</button>
        <a class="btn-outline btn-outline--tertiary" href="/">Cancel</a>
      </div>
    </form>{delete}
  </section>"""
    return shell(f"{title} · Local servers", 1, body, "Edit project" if editing else "Add project")


STATIC = os.path.dirname(os.path.abspath(__file__))
TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2", ".svg": "image/svg+xml",
         ".txt": "text/plain; charset=utf-8"}


def static_file(path):
    """Serve site.css, dashboard.js, favicon.svg and the kit files under swiss/, nothing else."""
    full = os.path.realpath(os.path.join(STATIC, path.lstrip("/")))
    allowed = full in (os.path.join(STATIC, n) for n in ("site.css", "dashboard.js", "favicon.svg")) \
        or full.startswith(os.path.join(STATIC, "swiss") + os.sep)
    if not allowed or not os.path.isfile(full):
        return None
    with open(full, "rb") as f:
        return TYPES.get(os.path.splitext(full)[1], "application/octet-stream"), f.read()


def log_tail(slug):
    """The last 64 KB of a project's log, without terminal color codes."""
    path = log_path(slug)
    if not re.fullmatch(r"[a-z0-9-]+", slug) or not os.path.isfile(path):
        return None
    with open(path, "rb") as f:
        f.seek(max(0, os.path.getsize(path) - 65536))
        text = f.read().decode("utf-8", "replace")
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    # An interactive shell with no terminal says this on every start; it means nothing here
    return re.sub(r"^\(eval\):\d+: can't change option: zle\n", "", text, flags=re.M)


def screenshot(slug):
    """A project's screenshot, as (type, bytes). Only files named in projects.json are served."""
    projects, _ = load_projects()
    project = next((p for p in projects or [] if p["slug"] == slug), None)
    if not project or not project["screenshot"] or not os.path.isfile(project["screenshot"]):
        return None
    with open(project["screenshot"], "rb") as f:
        return IMAGE_TYPES[os.path.splitext(project["screenshot"])[1].lower()], f.read()


class Handler(BaseHTTPRequestHandler):
    def own_host(self):
        """Only answer requests addressed to this dashboard. Stops another site from reaching it
        through a hostname that points at 127.0.0.1 (DNS rebinding)."""
        return self.headers.get("Host") in (f"localhost:{PORT}", f"127.0.0.1:{PORT}")

    def send(self, status, ctype=None, data=b"", location=None):
        self.send_response(status)
        if ctype: self.send_header("Content-Type", ctype)
        if location: self.send_header("Location", location)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")                       # no clickjacking the buttons
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass                    # the browser left before the page arrived

    def do_GET(self):
        if not self.own_host():
            return self.send_error(403)
        url = urlparse(self.path)
        if url.path == "/":
            return self.html(dashboard())
        if m := re.fullmatch(r"/card/([a-z0-9-]+)", url.path):
            found = card_json(m.group(1))
            if not found:
                return self.send_error(404)
            return self.send(200, "application/json", json.dumps(found).encode())
        if url.path == "/edit":
            return self.edit_form(parse_qs(url.query).get("project", [""])[0])
        if url.path.startswith("/log/"):
            text = log_tail(url.path[5:])
            if text is None:
                return self.send_error(404)
            return self.send(200, "text/plain; charset=utf-8", text.encode())
        if m := re.fullmatch(r"/screenshots/([a-z0-9-]+)/([a-z-]+)\.png", url.path):
            path = os.path.join(SHOTS, m.group(1), m.group(2) + ".png")
            if m.group(2) not in [shot_name(s[0], mode) for s in SIZES for mode in MODES] or not os.path.isfile(path):
                return self.send_error(404)
            with open(path, "rb") as f:
                return self.send(200, "image/png", f.read())
        if url.path.startswith("/screenshot/"):
            found = screenshot(url.path[12:])
            if not found:
                return self.send_error(404)
            return self.send(200, *found)
        found = static_file(url.path)
        if not found:
            return self.send_error(404)
        self.send(200, *found)

    def html(self, text):
        self.send(200, "text/html; charset=utf-8", text.encode())

    def do_POST(self):
        """The page's buttons and form, from the page itself only: the browser's Origin header has to
        be this dashboard, so another site you visit can't press them, or save a project, for you."""
        size = int(self.headers.get("Content-Length") or 0)
        if size > 65536:
            return self.send_error(413)
        form = parse_qs(self.rfile.read(size).decode("utf-8", "replace"), keep_blank_values=True)
        origin = self.headers.get("Origin")
        if not self.own_host() or origin not in (f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}"):
            return self.send_error(403)
        url = urlparse(self.path)
        if url.path == "/save":
            return self.save(form)
        if url.path == "/delete":
            return self.delete(form)
        if url.path == "/start-all":
            return self.start_all()
        if url.path == "/open/screenshots":
            # The screenshots folder in Finder, made first if no screenshots have been taken yet
            os.makedirs(SHOTS, exist_ok=True)
            subprocess.run(["/usr/bin/open", SHOTS])
            return self.send(204)
        if m := re.fullmatch(r"/open/project/([a-z0-9-]+)", url.path):
            return self.open_folder(m.group(1))
        if url.path.startswith("/shoot/"):
            return self.shoot(url.path[7:])
        m = re.fullmatch(r"/(start|stop)/([a-z0-9-]+)", url.path)
        projects, _ = load_projects()
        project = next((p for p in projects or [] if m and p["slug"] == m.group(2)), None)
        if not project:
            return self.send_error(404)
        try:
            (start_project if m.group(1) == "start" else stop_project)(project)
        except FileNotFoundError:
            pass                    # the page shows "Folder not found"
        self.done(f"/#project-{project['slug']}")

    def done(self, location):
        """After a button: back to the page, or for the page's own script (which then fetches the
        card) just "done", so the page stays where it is."""
        if self.headers.get("X-Localhosts-Fetch"):
            return self.send(204)
        self.send(303, location=location)

    def start_all(self):
        """Start every project that isn't running or starting. A missing folder is skipped (its card
        says "Folder not found")."""
        ports, dirs = scan()
        for project in load_projects()[0] or []:
            if not [p for p in project_listeners(project, ports, dirs) if p != PORT]:
                try:
                    start_project(project)
                except FileNotFoundError:
                    pass
        self.done("/")

    def edit_form(self, slug):
        """The form tab: empty to add a project, or filled in from projects.json to edit one."""
        if not slug:
            return self.html(form_page())
        project = next((p for p in load_projects()[0] or [] if p["slug"] == slug), None)
        try:
            items = read_config()[1]
        except ValueError as e:
            return self.html(form_page(problem=str(e)))
        if not project or project["index"] >= len(items):
            return self.send(303, location="/edit")
        entry = items[project["index"]]
        values = {k: "" if entry.get(k) is None else str(entry.get(k)) for k in FIELDS}
        self.html(form_page(values, index=str(project["index"]), ident=entry_hash(entry)))

    def find_entry(self, form, items):
        """The index of the projects.json entry the form was opened on, or an error message when the
        file changed since (edited by hand, or in another tab), so a save never lands on the wrong one."""
        index, ident = (form.get("index") or [""])[0], (form.get("hash") or [""])[0]
        if not index.isdigit() or int(index) >= len(items) or entry_hash(items[int(index)]) != ident:
            return None, "projects.json changed since this form was opened, so nothing was saved. Go back to the Dashboard and open the project again."
        return int(index), None

    def save(self, form):
        """Add a project to projects.json, or change one. A form with mistakes comes back with them marked."""
        values, errors = check_form(form)
        editing = bool((form.get("index") or [""])[0])
        index, problem = None, ""
        with config_lock:
            try:
                data, items = read_config()
                if editing:
                    index, problem = self.find_entry(form, items)
                if not errors and not problem:
                    if editing:
                        items[index] = to_entry(values, items[index])
                    else:
                        items.append(to_entry(values, {}))
                        index = len(items) - 1
                    write_config(data)
            except (ValueError, OSError) as e:
                problem = str(e)
        if errors or problem:
            return self.html(form_page(values, errors, (form.get("index") or [""])[0],
                                       (form.get("hash") or [""])[0], problem))
        project = next((p for p in load_projects()[0] or [] if p["index"] == index), None)
        self.send(303, location=f"/#project-{project['slug']}" if project else "/")

    def delete(self, form):
        with config_lock:
            try:
                data, items = read_config()
                index, problem = self.find_entry(form, items)
                if not problem:
                    del items[index]
                    write_config(data)
            except (ValueError, OSError) as e:
                problem = str(e)
        if problem:
            return self.html(form_page(problem=problem))
        self.send(303, location="/")

    def open_folder(self, slug):
        """Open a project's folder in Finder."""
        project = next((p for p in load_projects()[0] or [] if p["slug"] == slug), None)
        folder = project and project["dir"]
        if not folder or folder == "/" or not os.path.isdir(folder):
            return self.send_error(404)
        subprocess.run(["/usr/bin/open", folder])
        self.send(204)

    def shoot(self, what):
        """Screenshots of one running project (project/slug), or all of them. Back to the page once
        they're taken, at the project's card."""
        if what == "all":
            shoot_all()
            return self.send(303, location="/")
        kind, _, ident = what.partition("/")
        ports, dirs = scan()
        url = key = None
        if kind == "project":
            project = next((p for p in load_projects()[0] or [] if p["slug"] == ident), None)
            live = site_addresses(project, ports, dirs) if project else []
            if live:
                url, key = f"http://{live[0]}/", shot_key(project["dir"])
        if not url:
            return self.send_error(404)
        capture(url, key)
        self.done(f"/#project-{ident}")

    def log_message(self, *a): pass


if __name__ == "__main__":
    if "--screenshots" in sys.argv[1:]:
        results = shoot_all()
        for key, err in results.items():
            print(f"{'×' if err else '✓'} {key}: {err or os.path.join(SHOTS, key).replace(os.path.expanduser('~'), '~')}")
        if not results:
            print("No running projects in projects.json.")
        sys.exit(1 if any(results.values()) else 0)
    print(f"Local servers dashboard at http://localhost:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
