#!/usr/bin/env python3
# Klipper for Windows: launcher for Klipper + Moonraker + Fluidd
#
# Two layouts are supported:
#  - installed: Python packages in .venv, data in %USERPROFILE%\printer_data
#  - portable: own Python in python\, data in printer_data\ next to it
#    (started by Klipper.exe / Klipper Print.exe / Klipper Stop.exe)
#
#   klipper_launcher.py install   prepare printer_data, the configs and the
#                                 desktop shortcuts (install_and_start.bat)
#   klipper_launcher.py start     start Klipper and Moonraker in the
#                                 background (no console windows) and open
#                                 Fluidd in an app window
#   klipper_launcher.py print [FILE]
#                                 print a G-code file from any folder (asks
#                                 for the file if none is given)
#   klipper_launcher.py stop      stop Klipper and Moonraker
#   klipper_launcher.py status    show what is running
# Options:
#   --console   print messages instead of showing dialog boxes
#   --yes       answer "yes" to questions
#   --no-ui     do not open the Fluidd window
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import sys, os, re, json, time, socket, shutil, logging, subprocess, base64
import urllib.request, urllib.parse
from pathlib import Path

IS_WINDOWS = (os.name == 'nt')
def _russian_ui():
    # Messages in Russian for a Russian / Belarusian Windows, else English
    # (override: environment variable KLIPPER_LANG=ru or en)
    lang = os.environ.get("KLIPPER_LANG", "").lower()
    if lang:
        return lang.startswith("ru")
    if not IS_WINDOWS:
        return False
    try:
        import ctypes
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff
        return lid in (0x19, 0x23)
    except Exception:
        return False
RU = _russian_ui()

def L(ru, en):
    return ru if RU else en

WIN_DIR = Path(__file__).resolve().parent
PKG_DIR = WIN_DIR.parent
KLIPPER_DIR = PKG_DIR / "klipper"
MOONRAKER_DIR = PKG_DIR / "moonraker"
FLUIDD_DIR = PKG_DIR / "fluidd"
FLUIDD_CFG = PKG_DIR / "fluidd-config" / "fluidd.cfg"
TEMPLATE_DIR = WIN_DIR / "templates"
VENV_DIR = PKG_DIR / ".venv"
PORTABLE_PY_DIR = PKG_DIR / "python"
# Portable version: own Python in python\ and all data in printer_data\
# inside the program folder
PORTABLE = (PORTABLE_PY_DIR / "python.exe").exists()
REAL_HOME = Path(os.path.expanduser("~"))
DATA_DIR = (PKG_DIR if PORTABLE else REAL_HOME) / "printer_data"
GCODE_DIR = DATA_DIR / "gcodes"
CONFIG_DIR = DATA_DIR / "config"
LOG_DIR = DATA_DIR / "logs"
COMMS_DIR = DATA_DIR / "comms"
PRINTER_CFG = CONFIG_DIR / "printer.cfg"
MOONRAKER_CONF = CONFIG_DIR / "moonraker.conf"

KLIPPER_API = ("127.0.0.1", 7126)
MOONRAKER_PORT = 7125
UI_URL = "http://127.0.0.1:%d/" % (MOONRAKER_PORT,)
START_TIMEOUT = 90.

SHORTCUT_START = "Klipper"
SHORTCUT_STOP = L("Остановить Klipper", "Stop Klipper")
# Programs of the portable version
EXE_START = "Klipper.exe"
EXE_PRINT = "Klipper Print.exe"
EXE_STOP = "Klipper Stop.exe"
GCODE_EXTS = (".gcode", ".gco", ".g", ".gc", ".nc")

def start_name():
    return EXE_START if PORTABLE else L("ярлык «%s»", "the '%s' shortcut") % (
        SHORTCUT_START,)

IS_WINDOWS = (os.name == 'nt')
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
CREATE_NO_WINDOW = 0x08000000

log = logging.getLogger("launcher")
UI_CONSOLE = False   # set by main(): messages to the console, not dialogs


######################################################################
# Messages (dialog boxes or console)
######################################################################

class UserInterface:
    MB_OK = 0x0
    MB_YESNO = 0x4
    MB_ICONERROR = 0x10
    MB_ICONQUESTION = 0x20
    MB_ICONWARNING = 0x30
    MB_ICONINFORMATION = 0x40
    MB_DEFBUTTON2 = 0x100
    MB_SETFOREGROUND = 0x10000
    MB_TOPMOST = 0x40000
    IDYES = 6
    def __init__(self, console, assume_yes):
        self.console = console or not IS_WINDOWS
        self.assume_yes = assume_yes
    def _box(self, text, flags):
        import ctypes
        flags |= self.MB_SETFOREGROUND | self.MB_TOPMOST
        return ctypes.windll.user32.MessageBoxW(None, text, "Klipper", flags)
    def info(self, text):
        log.info("info: %s", text)
        if self.console:
            print(text)
        else:
            self._box(text, self.MB_OK | self.MB_ICONINFORMATION)
    def error(self, text):
        log.error("error: %s", text)
        if self.console:
            print(L("ОШИБКА: ", "ERROR: ") + text)
        else:
            self._box(text, self.MB_OK | self.MB_ICONERROR)
    def ask(self, text, icon=MB_ICONWARNING):
        if self.assume_yes:
            log.info("question (auto yes): %s", text)
            return True
        if self.console:
            res = input(text + " [y/N] ").strip().lower() in ("y", "yes",
                                                              "д", "да")
        else:
            res = self._box(text, self.MB_YESNO | icon
                            | self.MB_DEFBUTTON2) == self.IDYES
        log.info("question: %s -> %s", text, res)
        return res


######################################################################
# Klipper API (JSON messages over TCP, terminated by 0x03)
######################################################################

class KlipperError(Exception):
    pass

def klipper_request(method, params=None, timeout=5.):
    req = {"id": 1, "method": method, "params": params or {}}
    with socket.create_connection(KLIPPER_API, timeout=timeout) as s:
        s.settimeout(timeout)
        s.sendall(json.dumps(req).encode() + b"\x03")
        data = b""
        while True:
            while b"\x03" not in data:
                chunk = s.recv(65536)
                if not chunk:
                    raise KlipperError("connection closed")
                data += chunk
            msg, data = data.split(b"\x03", 1)
            resp = json.loads(msg.decode("utf-8", "replace"))
            if resp.get("id") != 1:
                continue
            if "error" in resp:
                raise KlipperError(resp["error"].get("message", "error"))
            return resp.get("result")

def klipper_port_open():
    try:
        with socket.create_connection(KLIPPER_API, timeout=0.5):
            return True
    except OSError:
        return False

def klipper_gcode(script, timeout=10.):
    try:
        klipper_request("gcode/script", {"script": script}, timeout)
        log.info("gcode %s: ok", script)
        return True
    except Exception as e:
        log.info("gcode %s: %s", script, e)
        return False

def moonraker_info(timeout=2.):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(UI_URL + "server/info", timeout=timeout) as resp:
            return json.loads(resp.read().decode())["result"]
    except Exception:
        return None


######################################################################
# Windows processes (PID files, process tree termination)
######################################################################

def _win32():
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [
        ctypes.POINTER(wintypes.FILETIME)] * 4
    k32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD)]
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE,
                                       ctypes.POINTER(wintypes.DWORD)]
    k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    return ctypes, wintypes, k32

PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
STILL_ACTIVE = 259

class ProcessHandle:
    def __init__(self, pid, access=PROCESS_QUERY_LIMITED_INFORMATION):
        self.ctypes, self.wintypes, self.k32 = _win32()
        self.pid = pid
        self.handle = self.k32.OpenProcess(access, False, pid)
    def __enter__(self):
        return self
    def __exit__(self, *args):
        if self.handle:
            self.k32.CloseHandle(self.handle)
            self.handle = None
    def is_running(self):
        code = self.wintypes.DWORD()
        if not self.handle or not self.k32.GetExitCodeProcess(
                self.handle, self.ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    def image_name(self):
        buf = self.ctypes.create_unicode_buffer(1024)
        size = self.wintypes.DWORD(len(buf))
        if not self.handle or not self.k32.QueryFullProcessImageNameW(
                self.handle, 0, buf, self.ctypes.byref(size)):
            return ""
        return buf.value
    def creation_time(self):
        ft = [self.wintypes.FILETIME() for i in range(4)]
        if not self.handle or not self.k32.GetProcessTimes(
                self.handle, *[self.ctypes.byref(f) for f in ft]):
            return None
        val = (ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime
        return (val - 116444736000000000) / 10000000.
    def terminate(self, wait=5.):
        if not self.handle:
            return False
        if not self.k32.TerminateProcess(self.handle, 1):
            return False
        self.k32.WaitForSingleObject(self.handle, int(wait * 1000))
        return True

def list_processes():
    ctypes, wintypes, k32 = _win32()
    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE,
                                    ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = k32.Process32FirstW.argtypes
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)   # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    procs = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            procs.append((entry.th32ProcessID, entry.th32ParentProcessID,
                          entry.szExeFile))
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return procs

def kill_process_tree(pid):
    # Terminate a process and all its children (the venv python.exe is a
    # small launcher that runs the real python.exe as a child process)
    with ProcessHandle(pid) as root:
        root_time = root.creation_time()
    procs = list_processes()
    children = {}
    for cpid, ppid, exe in procs:
        if cpid != ppid:
            children.setdefault(ppid, []).append(cpid)
    order = []
    todo = [pid]
    while todo:
        cur = todo.pop()
        if cur in order:
            continue
        order.append(cur)
        todo.extend(children.get(cur, []))
    access = PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE
    for cur in reversed(order):
        with ProcessHandle(cur, access) as proc:
            if not proc.is_running():
                continue
            ctime = proc.creation_time()
            if cur != pid and root_time is not None and ctime is not None \
               and ctime < root_time - 1.:
                # PID was reused by an unrelated, older process
                continue
            image = proc.image_name()
            if cur != pid and os.path.basename(image).lower() not in (
                    "python.exe", "pythonw.exe"):
                # conhost.exe and the like exit by themselves
                continue
            log.info("terminating pid %d (%s)", cur, image)
            proc.terminate()

def pid_file(name):
    return COMMS_DIR / ("%s.pid" % (name,))

def write_pid(name, pid):
    COMMS_DIR.mkdir(parents=True, exist_ok=True)
    pid_file(name).write_text("%d\n" % (pid,), encoding="utf-8")

def read_pid(name):
    # Returns the pid of a still running process started by this launcher
    pf = pid_file(name)
    try:
        pid = int(pf.read_text(encoding="utf-8").strip())
        mtime = pf.stat().st_mtime
    except (OSError, ValueError):
        return None
    if IS_WINDOWS:
        with ProcessHandle(pid) as proc:
            image = os.path.basename(proc.image_name()).lower()
            ctime = proc.creation_time()
            valid = (proc.is_running()
                     and image in ("python.exe", "pythonw.exe")
                     and ctime is not None and abs(ctime - mtime) < 120.)
        if valid:
            return pid
    try:
        pf.unlink()
    except OSError:
        pass
    return None

def remove_pid(name):
    try:
        pid_file(name).unlink()
    except OSError:
        pass


######################################################################
# Configuration files
######################################################################

# Header of the stage 1 printer.cfg (Klipper without Fluidd)
OLD_CFG_HEADER = """# WINDOWS: файла fluidd.cfg здесь нет, поэтому вместо него подключены
# базовые секции, которые он давал. PAUSE / RESUME / CANCEL_PRINT
# работают, но без парковки головы из макросов Fluidd.
#[include fluidd.cfg]
[pause_resume]

[display_status]

[respond]
"""
NEW_CFG_HEADER = """# WINDOWS: fluidd.cfg (макросы Fluidd) лежит рядом, как на Pi
[include fluidd.cfg]
"""

def venv_python(gui=False):
    name = "pythonw.exe" if gui else "python.exe"
    base = PORTABLE_PY_DIR if PORTABLE else VENV_DIR / "Scripts"
    py = base / name
    if py.exists():
        return py
    cur = Path(sys.executable)
    alt = cur.with_name(name)
    return alt if alt.exists() else cur

def python_cmd():
    if PORTABLE:
        # Ignore PYTHON* variables and the user site-packages of a Python
        # installed on this computer
        return [str(venv_python()), "-E", "-s", "-u", "-X", "utf8"]
    return [str(venv_python()), "-X", "utf8"]

def child_env():
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    if PORTABLE:
        # "~" in the configs (~/printer_data/gcodes) is the program folder
        env["USERPROFILE"] = str(PKG_DIR)
    return env

def ensure_dirs():
    for d in [CONFIG_DIR, LOG_DIR, COMMS_DIR, GCODE_DIR]:
        d.mkdir(parents=True, exist_ok=True)

def same_path(a, b):
    return os.path.normcase(os.path.abspath(str(a))) == \
        os.path.normcase(os.path.abspath(str(b)))

def read_text(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return f.read()

def write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

def has_include_fluidd(text):
    return re.search(r"^\s*\[include\s+(fluidd|client|mainsail)\.cfg\]", text,
                     re.M | re.I) is not None

def adapt_old_printer_cfg(text):
    if has_include_fluidd(text):
        return text
    if OLD_CFG_HEADER in text:
        text = text.replace(OLD_CFG_HEADER, NEW_CFG_HEADER, 1)
    else:
        # Insert the include after the leading comment lines
        lines = text.split("\n")
        pos = 0
        while pos < len(lines) and lines[pos].lstrip().startswith(("#", ";")):
            pos += 1
        lines[pos:pos] = NEW_CFG_HEADER.rstrip("\n").split("\n") + [""]
        text = "\n".join(lines)
    return text.replace("папку создаёт run_klipper.bat",
                        "папку создаёт установщик")

def printer_cfg_candidates():
    # Existing printer.cfg files to take over on the first start:
    #  - the installed version (%USERPROFILE%\printer_data\config)
    #  - the stage 1 version (config\printer.cfg next to run_klipper.bat)
    #    in this folder, a neighbour folder or klipper-windows* on the desktop
    found = []
    if PORTABLE:
        found.append(REAL_HOME / "printer_data" / "config" / "printer.cfg")
    dirs = [PKG_DIR]
    try:
        dirs += sorted(p for p in PKG_DIR.parent.iterdir()
                       if p.is_dir() and p != PKG_DIR)
    except OSError:
        pass
    for desk in [REAL_HOME / "Desktop", REAL_HOME / "OneDrive" / "Desktop",
                 REAL_HOME / "OneDrive" / "Рабочий стол"]:
        try:
            dirs += sorted(desk.glob("klipper-windows*"))
        except OSError:
            pass
    for d in dirs:
        cfg = d / "config" / "printer.cfg"
        try:
            if cfg.is_file() and (d == PKG_DIR
                                  or (d / "run_klipper.bat").exists()):
                found.append(cfg)
        except OSError:
            pass
    res = []
    for cfg in found:
        try:
            if cfg.is_file() and not same_path(cfg, PRINTER_CFG) \
               and not any(same_path(cfg, r) for r in res):
                res.append(cfg)
        except OSError:
            pass
    return res

def init_printer_cfg():
    # Returns a message about where printer.cfg came from (None: existed)
    if PRINTER_CFG.exists():
        return None
    cands = printer_cfg_candidates()
    if cands:
        old = max(cands, key=lambda p: p.stat().st_mtime)
        write_text(PRINTER_CFG, adapt_old_printer_cfg(read_text(old)))
        log.info("printer.cfg taken from %s", old)
        return L("printer.cfg перенесён из %s (тот файл не тронут)",
             "printer.cfg copied from %s (that file is unchanged)") % (old,)
    shutil.copyfile(TEMPLATE_DIR / "printer.cfg", PRINTER_CFG)
    log.info("printer.cfg created from the template")
    return L("printer.cfg создан из шаблона - замени его своим конфигом",
             "printer.cfg created from a template - replace it with your"
             " printer config")

def initialize_data():
    # Create the printer_data folders and the missing configs; returns
    # a list of messages about what was done
    msgs = []
    ensure_dirs()
    msg = init_printer_cfg()
    if msg:
        msgs.append(msg)
    dest = CONFIG_DIR / "fluidd.cfg"
    if not dest.exists():
        shutil.copyfile(FLUIDD_CFG, dest)
        msgs.append(L("fluidd.cfg (макросы PAUSE/RESUME/CANCEL_PRINT)"
                      " скопирован", "fluidd.cfg (PAUSE/RESUME/CANCEL_PRINT"
                      " macros) added"))
    if ensure_moonraker_conf():
        msgs.append(L("moonraker.conf создан", "moonraker.conf created"))
    return msgs

def ensure_moonraker_conf():
    # Returns True if moonraker.conf was created.  The Fluidd path
    # (web_root) is updated when the program folder was moved.
    web_root = str(FLUIDD_DIR)
    if not MOONRAKER_CONF.exists():
        text = read_text(TEMPLATE_DIR / "moonraker.conf")
        write_text(MOONRAKER_CONF, text.replace("@WEB_ROOT@", web_root))
        log.info("moonraker.conf created")
        return True
    text = read_text(MOONRAKER_CONF)
    m = re.search(r"^web_root\s*[:=][ \t]*(.*?)[ \t]*$", text, re.M)
    if m is not None:
        cur = m.group(1)
        if cur and (Path(cur) / "index.html").exists():
            return False
        text = text[:m.start(1)] + web_root + text[m.end(1):]
    else:
        m = re.search(r"^\[server\][ \t]*$", text, re.M)
        if m is None:
            text = "[server]\nweb_root: %s\n\n%s" % (web_root, text)
        else:
            text = text[:m.end()] + "\nweb_root: " + web_root + text[m.end():]
    write_text(MOONRAKER_CONF, text)
    log.info("moonraker.conf: web_root set to %s", web_root)
    return False

def ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"

def create_shortcuts():
    pyw = venv_python(gui=True)
    script = Path(__file__).resolve()
    items = [
        (SHORTCUT_START, "start", WIN_DIR / "klipper.ico",
         L("Запустить Klipper и открыть Fluidd",
           "Start Klipper and open Fluidd")),
        (SHORTCUT_STOP, "stop", WIN_DIR / "klipper_stop.ico",
         L("Остановить Klipper и Moonraker",
           "Stop Klipper and Moonraker")),
    ]
    ps = ["$ErrorActionPreference = 'Stop'",
          "$desk = [Environment]::GetFolderPath('Desktop')",
          "$ws = New-Object -ComObject WScript.Shell"]
    for name, arg, icon, desc in items:
        ps += ["$s = $ws.CreateShortcut((Join-Path $desk %s))"
               % (ps_quote(name + ".lnk"),),
               "$s.TargetPath = %s" % (ps_quote(pyw),),
               "$s.Arguments = %s" % (ps_quote('"%s" %s' % (script, arg)),),
               "$s.WorkingDirectory = %s" % (ps_quote(PKG_DIR),),
               "$s.IconLocation = %s" % (ps_quote("%s,0" % (icon,)),),
               "$s.Description = %s" % (ps_quote(desc),),
               "$s.Save()"]
    ps.append("Write-Output $desk")
    enc = base64.b64encode("\n".join(ps).encode("utf-16-le")).decode()
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
            creationflags=CREATE_NO_WINDOW if IS_WINDOWS else 0)
    except (OSError, subprocess.SubprocessError) as e:
        print(L("  ! ярлыки не созданы: %s", "  ! shortcuts not created: %s")
              % (e,))
        return False
    out = res.stdout.decode("utf-8", "replace").strip()
    err = res.stderr.decode("utf-8", "replace").strip()
    log.info("shortcuts: rc=%s out=%r err=%r", res.returncode, out, err)
    desk = out.splitlines()[-1].strip() if out else ""
    made = desk and all(os.path.isfile(os.path.join(desk, n + ".lnk"))
                        for n in [SHORTCUT_START, SHORTCUT_STOP])
    if res.returncode != 0 or not made:
        print(L("  ! ярлыки не созданы (PowerShell): %s",
                "  ! shortcuts not created (PowerShell): %s")
              % (err[-300:] or out,))
        print(L("    запускать можно и так: install_and_start.bat",
                "    you can start with install_and_start.bat instead"))
        return False
    print(L("  ярлыки «%s» и «%s» созданы на рабочем столе (%s)",
            "  shortcuts '%s' and '%s' created on the desktop (%s)")
          % (SHORTCUT_START, SHORTCUT_STOP, desk))
    return True


######################################################################
# Printing a G-code file from any folder
######################################################################

def choose_gcode_file():
    # Standard Windows "Open" dialog
    import ctypes
    from ctypes import wintypes
    class OPENFILENAMEW(ctypes.Structure):
        _fields_ = [("lStructSize", wintypes.DWORD),
                    ("hwndOwner", wintypes.HWND),
                    ("hInstance", wintypes.HINSTANCE),
                    ("lpstrFilter", ctypes.c_void_p),
                    ("lpstrCustomFilter", wintypes.LPWSTR),
                    ("nMaxCustFilter", wintypes.DWORD),
                    ("nFilterIndex", wintypes.DWORD),
                    ("lpstrFile", ctypes.c_void_p),
                    ("nMaxFile", wintypes.DWORD),
                    ("lpstrFileTitle", wintypes.LPWSTR),
                    ("nMaxFileTitle", wintypes.DWORD),
                    ("lpstrInitialDir", wintypes.LPCWSTR),
                    ("lpstrTitle", wintypes.LPCWSTR),
                    ("Flags", wintypes.DWORD),
                    ("nFileOffset", wintypes.WORD),
                    ("nFileExtension", wintypes.WORD),
                    ("lpstrDefExt", wintypes.LPCWSTR),
                    ("lCustData", wintypes.LPARAM),
                    ("lpfnHook", ctypes.c_void_p),
                    ("lpTemplateName", wintypes.LPCWSTR),
                    ("pvReserved", ctypes.c_void_p),
                    ("dwReserved", wintypes.DWORD),
                    ("FlagsEx", wintypes.DWORD)]
    pattern = ";".join("*" + e for e in GCODE_EXTS)
    filt = "G-code (%s)\0%s\0%s (*.*)\0*.*\0\0" % (
        pattern, pattern, L("Все файлы", "All files"))
    filt_buf = (ctypes.c_wchar * len(filt))(*filt)
    file_buf = ctypes.create_unicode_buffer(4096)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.lpstrFilter = ctypes.cast(filt_buf, ctypes.c_void_p)
    ofn.nFilterIndex = 1
    ofn.lpstrFile = ctypes.cast(file_buf, ctypes.c_void_p)
    ofn.nMaxFile = len(file_buf)
    ofn.lpstrTitle = L("Выбери G-code для печати", "Choose a G-code file to print")
    # OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_EXPLORER
    ofn.Flags = 0x1000 | 0x800 | 0x8 | 0x80000
    if not ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return None
    return file_buf.value

def _fmt_seconds(secs):
    secs = int(round(secs))
    h, m = secs // 3600, (secs % 3600) // 60
    if h:
        return L("%d ч %02d мин", "%d h %02d min") % (h, m)
    return L("%d мин", "%d min") % (max(m, 1),)

def gcode_summary(path):
    # Slicer info for the confirmation question (time, filament, slicer)
    info = {}
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(256 * 1024)
            if size > 512 * 1024:
                f.seek(size - 256 * 1024)
            tail = f.read() if size > 256 * 1024 else b""
    except OSError:
        return info
    text = (head + b"\n" + tail).decode("utf-8", "replace")
    m = re.search(r"^;\s*estimated printing time(?: \(normal mode\))?\s*=\s*"
                  r"(.+?)\s*$", text, re.M | re.I)
    if m:
        # "1d 2h 3m 4s" -> "1 д 2 ч 3 мин 4 с"
        units = ({"d": "д", "h": "ч", "m": "мин", "s": "с"} if RU else
                 {"d": "d", "h": "h", "m": "min", "s": "s"})
        info["time"] = re.sub(r"(\d+)\s*([dhms])\b",
                              lambda u: "%s %s" % (u.group(1),
                                                   units[u.group(2)]),
                              m.group(1))
    else:
        m = re.search(r"^;\s*TIME:\s*(\d+)", text, re.M)
        if m:
            info["time"] = _fmt_seconds(int(m.group(1)))
    m = re.search(r"^;\s*total filament used \[g\]\s*=\s*([\d.]+)", text,
                  re.M | re.I)
    if m:
        info["filament"] = L("%s г", "%s g") % (m.group(1),)
    else:
        m = re.search(r"^;\s*filament used \[mm\]\s*=\s*([\d.]+)", text,
                      re.M | re.I)
        if m:
            info["filament"] = L("%.2f м", "%.2f m") % (float(m.group(1)) / 1000.,)
        else:
            m = re.search(r"^;\s*Filament used:\s*([\d.]+)\s*m", text,
                          re.M | re.I)
            if m:
                info["filament"] = L("%s м", "%s m") % (m.group(1),)
    m = re.search(r"^;\s*generated by\s+(.+?)(?:\s+on\s+\d|\s*$)", text,
                  re.M | re.I)
    if m is None:
        m = re.search(r"^;\s*Generated with\s+(.+?)\s*$", text, re.M | re.I)
    if m:
        info["slicer"] = m.group(1).strip()
    return info

def fmt_size(size):
    if size >= 1024 * 1024:
        return L("%.1f МБ", "%.1f MB") % (size / (1024. * 1024.),)
    return L("%d КБ", "%d KB") % (max(1, size // 1024),)

def moonraker_get(path, timeout=5.):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(UI_URL + path.lstrip("/"), timeout=timeout) as resp:
        return json.loads(resp.read().decode())["result"]

def wait_klipper_ready(timeout=60.):
    # Returns (state, message) once Klipper is ready or has failed
    deadline = time.monotonic() + timeout
    state, msg = "unknown", ""
    while True:
        try:
            info = moonraker_get("printer/info", timeout=3.)
            state = info.get("state", "unknown")
            msg = info.get("state_message", "")
        except Exception as e:
            state, msg = "disconnected", str(e)
        if state in ("ready", "error", "shutdown"):
            return state, msg
        if time.monotonic() > deadline:
            return state, msg
        time.sleep(1.)

def moonraker_upload(path, start_print):
    # Upload a file into printer_data\gcodes through Moonraker (like Fluidd
    # and OrcaSlicer do), optionally starting the print
    import http.client, uuid
    boundary = "----KlipperWindows" + uuid.uuid4().hex
    fname = os.path.basename(path).replace('"', "'")
    def field(name, value):
        return ('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n'
                '%s\r\n' % (boundary, name, value)).encode("utf-8")
    head = (field("root", "gcodes")
            + field("print", "true" if start_print else "false")
            + ('--%s\r\nContent-Disposition: form-data; name="file"; '
               'filename="%s"\r\nContent-Type: application/octet-stream'
               '\r\n\r\n' % (boundary, fname)).encode("utf-8"))
    tail = ("\r\n--%s--\r\n" % (boundary,)).encode("utf-8")
    size = os.path.getsize(path)
    conn = http.client.HTTPConnection("127.0.0.1", MOONRAKER_PORT,
                                      timeout=600)
    try:
        conn.putrequest("POST", "/server/files/upload")
        conn.putheader("Content-Type",
                       "multipart/form-data; boundary=" + boundary)
        conn.putheader("Content-Length", str(len(head) + size + len(tail)))
        conn.endheaders()
        conn.send(head)
        with open(path, "rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                conn.send(chunk)
        conn.send(tail)
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", "replace")
    finally:
        conn.close()
    log.info("upload %s (print=%s): %s %s", path, start_print, resp.status,
             body[:300])
    if resp.status not in (200, 201):
        try:
            msg = json.loads(body)["error"]["message"]
        except Exception:
            msg = body[:300]
        raise RuntimeError("Moonraker: %s" % (msg,))
    data = json.loads(body)
    # The upload endpoint answers without the usual "result" wrapper
    return data.get("result", data)

def cmd_print(ui, args, files):
    if not files:
        path = choose_gcode_file() if IS_WINDOWS and not ui.console else None
        if not path:
            if ui.console:
                print(L("Укажи файл", "Give a file") + ": klipper_launcher.py print FILE")
            return 0
        files = [path]
    if len(files) > 1:
        ui.error(L("Перетаскивай по одному файлу: Klipper печатает один файл"
                   " за раз.", "Drop one file at a time: Klipper prints one"
                   " file at a time."))
        return 1
    path = os.path.abspath(files[0])
    if not os.path.isfile(path):
        ui.error(L("Файл не найден:\n%s", "File not found:\n%s") % (path,))
        return 1
    name = os.path.basename(path)
    gdir = os.path.normcase(os.path.abspath(str(GCODE_DIR))) + os.sep
    in_gcodes = os.path.normcase(path).startswith(gdir)
    if not name.lower().endswith(GCODE_EXTS):
        if not ui.ask(L("Это не похоже на G-code:\n%s\n\nВсё равно печатать?",
                        "This does not look like G-code:\n%s\n\nPrint it"
                        " anyway?") % (name,)):
            return 1
    info = gcode_summary(path)
    lines = [name, L("Папка: %s", "Folder: %s") % (os.path.dirname(path),),
             L("Размер: %s", "Size: %s") % (fmt_size(os.path.getsize(path)),)]
    if "time" in info:
        lines.append(L("Время по слайсеру: %s", "Slicer time: %s") % (info["time"],))
    if "filament" in info:
        lines.append(L("Пластик: %s", "Filament: %s") % (info["filament"],))
    if "slicer" in info:
        lines.append(L("Слайсер: %s", "Slicer: %s") % (info["slicer"],))
    if not ui.ask(L("Печатать этот файл?\n\n%s\n\nФайл скопируется в принтер"
                    " (printer_data\\gcodes) и печать начнётся сразу.",
                    "Print this file?\n\n%s\n\nThe file is copied to the"
                    " printer (printer_data\\gcodes) and the print starts"
                    " right away.") % ("\n".join(lines),),
                  icon=ui.MB_ICONQUESTION):
        return 1
    rc, started = ensure_running(ui)
    if rc:
        return rc
    start_tray()
    state, msg = wait_klipper_ready(60. if started else 20.)
    log.info("klipper state before print: %s %s", state, msg)
    if state != "ready":
        if not in_gcodes:
            moonraker_upload(path, False)
        if "--no-ui" not in args:
            open_fluidd(new_window="Moonraker" in started)
        ui.error(L("Принтер не готов, печать не запущена.\n\n%s\n\nФайл"
                   " уже в списке Fluidd. Если принтер был выключен: включи"
                   " его, нажми во Fluidd FIRMWARE RESTART и запусти печать"
                   " там.", "The printer is not ready, the print was not"
                   " started.\n\n%s\n\nThe file is in the Fluidd job list."
                   " If the printer was off: power it on, press FIRMWARE"
                   " RESTART in Fluidd and start the print there.")
                 % (msg.strip()[:400] or state,))
        return 1
    try:
        ps = moonraker_get("printer/objects/query?print_stats=state,filename"
                           )["status"]["print_stats"]
    except Exception:
        ps = {}
    if ps.get("state") in ("printing", "paused"):
        if not ui.ask(L("Принтер занят: печатает %s.\n\nЗагрузить %s в список"
                        " Fluidd без запуска печати?", "The printer is busy"
                        " printing %s.\n\nUpload %s to the Fluidd job list"
                        " without printing it?")
                      % (ps.get("filename"), name)):
            return 1
        if not same_path(os.path.join(GCODE_DIR, name), path):
            moonraker_upload(path, False)
        if "--no-ui" not in args:
            open_fluidd(new_window="Moonraker" in started)
        return 0
    if in_gcodes:
        # Already in the printer folder: just start it
        rel = os.path.relpath(path, GCODE_DIR).replace(os.sep, "/")
        req = urllib.request.Request(
            UI_URL + "printer/print/start?filename="
            + urllib.parse.quote(rel), data=b"", method="POST")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=30.) as resp:
            resp.read()
        result = {"print_started": True}
    else:
        result = moonraker_upload(path, True)
    if "--no-ui" not in args:
        open_fluidd(new_window="Moonraker" in started)
    if not result.get("print_started"):
        ui.error(L("Файл загружен, но печать не запустилась.\nПосмотри"
                   " состояние во Fluidd.", "The file was uploaded but the"
                   " print did not start.\nCheck the state in Fluidd."))
        return 1
    if ui.console:
        print(L("Печать запущена: %s", "Print started: %s") % (name,))
    return 0


######################################################################
# Settings
######################################################################

# windows/defaults.json (set by the build: tray version or not) and the
# user's choices in printer_data/launcher_settings.json
SETTINGS_FILE = DATA_DIR / "launcher_settings.json"

def load_settings():
    settings = {"tray": False, "stop_on_window_close": True}
    for path in [WIN_DIR / "defaults.json", SETTINGS_FILE]:
        try:
            settings.update(json.loads(read_text(path)))
        except (OSError, ValueError):
            pass
    return settings

def save_setting(name, value):
    user = {}
    try:
        user = json.loads(read_text(SETTINGS_FILE))
    except (OSError, ValueError):
        pass
    user[name] = value
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    write_text(SETTINGS_FILE, json.dumps(user, indent=2) + "\n")

def run_launcher(*args):
    # Start another launcher command in the background (no window)
    cmd = ([str(venv_python(gui=True))] + python_cmd()[1:]
           + [str(Path(__file__).resolve())] + list(args))
    for flags in [CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB,
                  CREATE_NEW_PROCESS_GROUP]:
        try:
            subprocess.Popen(cmd, cwd=str(PKG_DIR), close_fds=True,
                             stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, creationflags=flags)
            return
        except OSError:
            pass
    log.error("unable to start launcher %s", args)

def running_print():
    # File name of the print in progress on a working printer, else None
    # (after a shutdown the print is over anyway - no need to ask)
    if not klipper_port_open():
        return None
    try:
        res = klipper_request("objects/query", {"objects": {
            "webhooks": ["state"], "print_stats": ["state", "filename"]}},
            timeout=3.)
        status = res["status"]
    except Exception:
        return None
    if status.get("webhooks", {}).get("state") != "ready":
        return None
    ps = status.get("print_stats", {})
    if ps.get("state") in ("printing", "paused"):
        return ps.get("filename") or "?"
    return None


######################################################################
# Commands
######################################################################

def spawn(name, args, console_log):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    env = child_env()
    out = open(LOG_DIR / console_log, "wb")
    try:
        flags = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
        try:
            proc = subprocess.Popen(
                args, cwd=str(PKG_DIR), env=env, stdin=subprocess.DEVNULL,
                stdout=out, stderr=subprocess.STDOUT, close_fds=True,
                creationflags=flags | CREATE_BREAKAWAY_FROM_JOB)
        except OSError:
            proc = subprocess.Popen(
                args, cwd=str(PKG_DIR), env=env, stdin=subprocess.DEVNULL,
                stdout=out, stderr=subprocess.STDOUT, close_fds=True,
                creationflags=flags)
    finally:
        out.close()
    write_pid(name, proc.pid)
    log.info("started %s: pid %d: %s", name, proc.pid, args)
    return proc

def start_klipper():
    args = python_cmd() + [
            str(KLIPPER_DIR / "klippy" / "klippy.py"), str(PRINTER_CFG),
            "-a", "%s:%d" % KLIPPER_API, "-l", str(LOG_DIR / "klippy.log")]
    return spawn("klipper", args, "klippy_console.log")

def start_moonraker():
    args = python_cmd() + [
            str(MOONRAKER_DIR / "moonraker" / "moonraker.py"),
            "-d", str(DATA_DIR)]
    return spawn("moonraker", args, "moonraker_console.log")

def find_browser():
    names = ["msedge.exe", "chrome.exe", "brave.exe", "vivaldi.exe"]
    if IS_WINDOWS:
        import winreg
        for exe in names:
            for hive in [winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE]:
                try:
                    with winreg.OpenKey(hive, "SOFTWARE\\Microsoft\\Windows\\"
                                        "CurrentVersion\\App Paths\\" + exe) as k:
                        path = winreg.QueryValue(k, None).strip().strip('"')
                except OSError:
                    continue
                if path and os.path.isfile(path):
                    return path
    for env in ["ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"]:
        base = os.environ.get(env)
        if not base:
            continue
        for rel in ["Microsoft\\Edge\\Application\\msedge.exe",
                    "Google\\Chrome\\Application\\chrome.exe",
                    "BraveSoftware\\Brave-Browser\\Application\\brave.exe",
                    "Vivaldi\\Application\\vivaldi.exe"]:
            path = os.path.join(base, rel)
            if os.path.isfile(path):
                return path
    return None

def find_fluidd_window():
    # An already open Fluidd window (Edge/Chrome window with "fluidd" in
    # its title)
    if not IS_WINDOWS:
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        if "fluidd" in title.value.lower() \
           and (cls.value.startswith("Chrome_WidgetWin")
                or cls.value == "MozillaWindowClass"):
            found.append(hwnd)
            return False
        return True
    try:
        user32.EnumWindows(callback, 0)
    except Exception:
        log.exception("EnumWindows")
    return found[0] if found else None

def focus_window(hwnd):
    import ctypes
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)   # SW_RESTORE
    user32.SetForegroundWindow(hwnd)

def start_watcher():
    # Background process that stops Klipper and Moonraker when the Fluidd
    # window is closed (see cmd_watch) - if that is switched on
    if IS_WINDOWS and load_settings()["stop_on_window_close"]:
        run_launcher("watch")

def default_browser_is_ie():
    # Windows 8.1 and older: Internet Explorer can't run Fluidd
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            "Software\\Microsoft\\Windows\\Shell\\Associations"
                            "\\UrlAssociations\\http\\UserChoice") as key:
            progid = str(winreg.QueryValueEx(key, "ProgId")[0])
    except OSError:
        progid = ""
    log.info("default browser: %r", progid)
    if progid:
        return progid.upper().startswith("IE.")
    return sys.getwindowsversion().major < 10

def open_fluidd(new_window=False):
    # new_window: Moonraker was just started, an old Fluidd page would
    # still show "no connection" - open a fresh one instead
    start_watcher()
    hwnd = None if new_window else find_fluidd_window()
    if hwnd:
        log.info("Fluidd window already open, bringing it to the front")
        focus_window(hwnd)
        return
    browser = find_browser()
    if browser is not None:
        args = [browser, "--app=" + UI_URL]
        try:
            import ctypes
            sw = ctypes.windll.user32.GetSystemMetrics(0)
            sh = ctypes.windll.user32.GetSystemMetrics(1)
            if sw > 0 and sh > 0:
                args.append("--window-size=%d,%d" % (min(1600, int(sw * .85)),
                                                     min(1000, int(sh * .85))))
        except Exception:
            pass
        try:
            subprocess.Popen(args, close_fds=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            log.info("opened UI: %s", args)
            return
        except OSError:
            log.exception("unable to start %s", browser)
    log.info("opening UI in the default browser")
    if IS_WINDOWS:
        os.startfile(UI_URL)
        if default_browser_is_ie():
            UserInterface(UI_CONSOLE, False).info(L(
                "Fluidd не работает в Internet Explorer.\n\nОткрой %s в"
                " Chrome, Opera или Firefox (или установи один из них), либо"
                " с телефона: http://<IP компьютера>:%d",
                "Fluidd does not work in Internet Explorer.\n\nOpen %s in"
                " Chrome, Opera or Firefox (or install one), or from a phone:"
                " http://<PC IP address>:%d") % (UI_URL, MOONRAKER_PORT))
    else:
        import webbrowser
        webbrowser.open(UI_URL)

def klipper_running():
    return read_pid("klipper") is not None or klipper_port_open()

def moonraker_running():
    return read_pid("moonraker") is not None or moonraker_info() is not None

def cmd_install(ui, args):
    print(L("Klipper для Windows: подготовка папки %s",
            "Klipper for Windows: preparing %s") % (DATA_DIR,))
    msgs = initialize_data()
    for msg in msgs or [L("конфиги уже на месте, не трогаю",
                          "configs already exist, not changed")]:
        print("  " + msg)
    if "--no-shortcuts" not in args:
        create_shortcuts()
    print(L("Готово. Если Windows спросит про брандмауэр для Python - разреши"
            " «Частные сети»:\n  это нужно только чтобы открывать Fluidd с"
            " телефона по Wi-Fi, на этом компьютере работает и без этого.",
            "Done. If Windows asks about the firewall for Python, allow"
            " private networks:\n  this is only needed to open Fluidd from"
            " a phone over Wi-Fi."))
    return 0

def ensure_running(ui):
    # Start Klipper and Moonraker if needed and wait for Moonraker.
    # Returns (exit code, names of the started programs).
    with launcher_lock():
        msgs = initialize_data()
        if msgs and PORTABLE and not ui.console:
            ui.info(L("Первый запуск: данные лежат в папке\n%s\n\n%s",
                      "First start: the data folder is\n%s\n\n%s")
                    % (DATA_DIR, "\n".join(msgs)))
        for msg in msgs:
            log.info("init: %s", msg)
        return _ensure_running(ui)

def _ensure_running(ui):
    procs = {}
    if klipper_running():
        info = None
        try:
            info = klipper_request("info", {}, timeout=3.)
        except Exception:
            pass
        cfg = (info or {}).get("config_file")
        if cfg and not same_path(cfg, PRINTER_CFG):
            ui.error(L("Уже запущен другой Klipper с конфигом:\n%s\n\n"
                       "Останови его (другая версия или старое окно"
                       " run_klipper.bat) и запусти %s снова.",
                       "Another Klipper is already running with the config"
                       ":\n%s\n\nStop it (another copy of this program)"
                       " and start %s again.") % (cfg, start_name()))
            return 1, []
    else:
        procs["Klipper"] = start_klipper()
    if not moonraker_running():
        procs["Moonraker"] = start_moonraker()
    deadline = time.monotonic() + START_TIMEOUT
    while moonraker_info() is None:
        for name, proc in procs.items():
            if proc.poll() is not None:
                lname = name.lower().replace("klipper", "klippy")
                ui.error(L("%s не запустился (код %s).\nПодробности в папке"
                           " логов:\n%s\\%s.log и %s_console.log",
                           "%s did not start (exit code %s).\nSee the log"
                           " files:\n%s\\%s.log and %s_console.log")
                         % (name, proc.returncode, LOG_DIR, lname, lname))
                return 1, list(procs)
        if time.monotonic() > deadline:
            ui.error(L("Moonraker не ответил за %d секунд.\nЛоги: %s",
                       "Moonraker did not answer within %d seconds.\nLogs: %s")
                     % (START_TIMEOUT, LOG_DIR))
            return 1, list(procs)
        time.sleep(.5)
    log.info("moonraker is up")
    return 0, list(procs)

def cmd_start(ui, args):
    rc, started = ensure_running(ui)
    if rc:
        return rc
    start_tray()
    if "--no-ui" not in args:
        open_fluidd(new_window="Moonraker" in started)
    if ui.console:
        print(L("Запущено: %s. Fluidd: %s", "Started: %s. Fluidd: %s")
              % (", ".join(started) or L("ничего (всё уже работало)",
                                         "nothing (already running)"),
                                             UI_URL))
        if PORTABLE:
            print(L("Дальше: %s, %s, %s.", "Next time: %s, %s, %s.")
                  % (EXE_START, EXE_PRINT, EXE_STOP))
        else:
            print(L("Дальше пользуйся ярлыками «%s» и «%s» на рабочем столе.",
                    "From now on use the desktop shortcuts '%s' and '%s'.")
                  % (SHORTCUT_START, SHORTCUT_STOP))
    return 0

def cmd_stop(ui, args):
    k_pid = read_pid("klipper")
    m_pid = read_pid("moonraker")
    k_up = klipper_port_open()
    m_up = moonraker_info(timeout=1.) is not None
    if not (k_pid or m_pid or k_up or m_up):
        if "--keep-tray" not in args:
            signal_tray_quit()
        if "--quiet" not in args:
            ui.info(L("Klipper и Moonraker не запущены.",
                      "Klipper and Moonraker are not running."))
        return 0
    safe = False
    if k_up:
        filename = running_print()
        if filename is not None:
            if not ui.ask(L("Сейчас идёт печать: %s\n\nОтменить печать и"
                            " остановить Klipper?", "A print is running: %s"
                            "\n\nCancel the print and stop Klipper?")
                          % (filename,)):
                return 1
            if not klipper_gcode("CANCEL_PRINT", timeout=60.):
                klipper_gcode("SDCARD_RESET_FILE")
        safe = klipper_gcode("TURN_OFF_HEATERS")
        klipper_gcode("M107")
        # M84 first waits for the queued moves (parking after a cancel)
        klipper_gcode("M84", timeout=60.)
        klipper_gcode("M400", timeout=30.)
        if safe:
            # Let Klipper send the heater "off" updates to the MCU (they go
            # out with the next temperature reading, every 0.3 seconds)
            time.sleep(1.5)
    for name, pid in [("moonraker", m_pid), ("klipper", k_pid)]:
        if pid:
            kill_process_tree(pid)
            remove_pid(name)
    still = []
    for i in range(20):
        still = []
        if klipper_port_open():
            still.append("Klipper")
        if moonraker_info(timeout=.5) is not None:
            still.append("Moonraker")
        if not still:
            break
        time.sleep(.25)
    if still:
        ui.error(L("Не удалось остановить: %s.\nВидимо, это запущено"
                   " не отсюда (другая версия или старое окно"
                   " run_klipper.bat) - останови там.", "Could not stop: %s."
                   "\nIt was probably started by another copy of this"
                   " program - stop it there.") % (", ".join(still),))
        return 1
    msg = L("Klipper и Moonraker остановлены.", "Klipper and Moonraker stopped.")
    if safe:
        msg += L("\nНагреватели и моторы выключены.",
                 "\nHeaters and motors are off.")
    if "--keep-tray" not in args:
        signal_tray_quit()
    if "--quiet" not in args:
        ui.info(msg)
    return 0

def cmd_restart(ui, args):
    # Stop and start Klipper and Moonraker again (tray menu)
    filename = running_print()
    if filename is not None:
        if not ui.ask(L("Сейчас идёт печать: %s\n\nОтменить печать и"
                        " перезапустить Klipper?", "A print is running: %s"
                        "\n\nCancel the print and restart Klipper?")
                      % (filename,)):
            return 1
    with launcher_lock():
        cmd_stop(UserInterface(ui.console, True),
                 ["--quiet", "--keep-tray"])
    rc = cmd_start(ui, args + ["--no-ui"])
    if rc == 0:
        # Restarting Klipper does not reset a board that is in shutdown
        state, msg = wait_klipper_ready(30.)
        if state != "ready" and "as it is shutdown" in msg:
            log.info("restart: the board is in shutdown - FIRMWARE_RESTART")
            try:
                klipper_request("gcode/firmware_restart", timeout=5.)
            except Exception as e:
                log.info("FIRMWARE_RESTART: %s", e)
    return rc

def cmd_watch(ui, args):
    # Runs in the background while the Fluidd window is open.  When the
    # window is closed: stop Klipper and Moonraker; during a print ask
    # first (default: keep printing in the background).
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool,
                                 ctypes.c_wchar_p]
    mutex = k32.CreateMutexW(None, True, "Local\\KlipperFluiddWatcher")
    if not mutex or ctypes.get_last_error() == 183:   # already running
        return 0
    user32 = ctypes.windll.user32
    hwnd = None
    deadline = time.monotonic() + 90.
    while hwnd is None:
        hwnd = find_fluidd_window()
        if hwnd is None:
            if time.monotonic() > deadline:
                log.info("watch: no Fluidd window found")
                return 0
            time.sleep(1.)
    log.info("watch: watching Fluidd window %s", hwnd)
    while True:
        time.sleep(2.)
        if user32.IsWindow(hwnd):
            continue
        other = find_fluidd_window()
        if other is not None:
            hwnd = other
            continue
        break
    log.info("watch: Fluidd window closed")
    if not load_settings()["stop_on_window_close"]:
        log.info("watch: switched off, keep running")
        return 0
    if not (klipper_running() or moonraker_running()):
        return 0
    filename = running_print()
    if filename is not None:
        if not ui.ask(L("Окно Fluidd закрыто, а сейчас идёт печать: %s\n\n"
                        "Остановить печать и Klipper?\n\nНет - печать"
                        " продолжится в фоне, Fluidd снова откроет %s.",
                        "The Fluidd window was closed while printing: %s"
                        "\n\nStop the print and Klipper?\n\nNo - the print"
                        " continues in the background, %s opens Fluidd"
                        " again.") % (filename, start_name())):
            log.info("watch: keep printing in the background")
            return 0
    with launcher_lock():
        return cmd_stop(UserInterface(ui.console, True), args + ["--quiet"])

def cmd_status(ui, args):
    k_pid = read_pid("klipper")
    m_pid = read_pid("moonraker")
    print("Klipper:   pid %s, API %s" % (k_pid, "ok" if klipper_port_open()
                                         else "-"))
    info = moonraker_info()
    print("Moonraker: pid %s, %s" % (m_pid, "ok (klippy: %s)"
                                     % (info.get("klippy_state"),) if info
                                     else "-"))
    print("Fluidd:    %s" % (UI_URL,))
    print("Data:      %s (%s)" % (DATA_DIR, "portable" if PORTABLE
                                   else "installed"))
    return 0


######################################################################
# Tray icon (next to the clock, under "hidden icons")
######################################################################

TRAY_MUTEX = "Local\\KlipperForWindowsTray"
TRAY_QUIT_EVENT = "Local\\KlipperForWindowsTrayQuit"
TRAY_CLASS = "KlipperForWindowsTray"
WM_TRAYICON = 0x8000 + 1
WM_TRAYCOMMAND = 0x8000 + 3
ID_OPEN, ID_PRINT, ID_FOLDER, ID_RESTART, ID_STOPCLOSE, ID_EXIT = range(
    1001, 1007)

def tray_running():
    if not IS_WINDOWS:
        return False
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenMutexW.restype = ctypes.c_void_p
    k32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_bool,
                               ctypes.c_wchar_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.OpenMutexW(0x00100000, False, TRAY_MUTEX)   # SYNCHRONIZE
    if handle:
        k32.CloseHandle(handle)
        return True
    return False

def start_tray():
    if IS_WINDOWS and load_settings()["tray"] and not tray_running():
        run_launcher("tray")

def signal_tray_quit():
    # Ask a running tray icon to go away (Klipper was stopped elsewhere)
    if not IS_WINDOWS:
        return
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenEventW.restype = ctypes.c_void_p
    k32.OpenEventW.argtypes = [ctypes.c_uint32, ctypes.c_bool,
                               ctypes.c_wchar_p]
    k32.SetEvent.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.OpenEventW(0x0002, False, TRAY_QUIT_EVENT)  # MODIFY_STATE
    if handle:
        k32.SetEvent(handle)
        k32.CloseHandle(handle)

class TrayIcon:
    def __init__(self, ui):
        import ctypes, threading
        from ctypes import wintypes
        self.ui = ui
        self.ct, self.wt = ctypes, wintypes
        self.lock = threading.Lock()
        self.tip = L("Klipper: запуск...", "Klipper: starting...")
        self.shown_tip = None
        self.balloons = []
        self.last = {}
        self.running = True
        self.hwnd = None
        self.icon_added = False
        self.last_open = 0.
        LRESULT = ctypes.c_ssize_t
        self.WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND,
                                          wintypes.UINT, wintypes.WPARAM,
                                          wintypes.LPARAM)
        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT),
                        ("lpfnWndProc", self.WNDPROC),
                        ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int),
                        ("hInstance", wintypes.HINSTANCE),
                        ("hIcon", wintypes.HICON),
                        ("hCursor", wintypes.HANDLE),
                        ("hbrBackground", wintypes.HBRUSH),
                        ("lpszMenuName", wintypes.LPCWSTR),
                        ("lpszClassName", wintypes.LPCWSTR)]
        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                        ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]
        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD),
                        ("hWnd", wintypes.HWND),
                        ("uID", wintypes.UINT),
                        ("uFlags", wintypes.UINT),
                        ("uCallbackMessage", wintypes.UINT),
                        ("hIcon", wintypes.HICON),
                        ("szTip", ctypes.c_wchar * 128),
                        ("dwState", wintypes.DWORD),
                        ("dwStateMask", wintypes.DWORD),
                        ("szInfo", ctypes.c_wchar * 256),
                        ("uVersion", wintypes.UINT),
                        ("szInfoTitle", ctypes.c_wchar * 64),
                        ("dwInfoFlags", wintypes.DWORD),
                        ("guidItem", GUID),
                        ("hBalloonIcon", wintypes.HICON)]
        self.WNDCLASSW, self.NOTIFYICONDATAW = WNDCLASSW, NOTIFYICONDATAW
        u32 = self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        s32 = self.shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        k32 = self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        W = wintypes
        u32.DefWindowProcW.restype = LRESULT
        u32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        u32.RegisterClassW.restype = W.ATOM
        u32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        u32.CreateWindowExW.restype = W.HWND
        u32.CreateWindowExW.argtypes = [
            W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU,
            W.HINSTANCE, W.LPVOID]
        u32.DestroyWindow.argtypes = [W.HWND]
        u32.GetMessageW.restype = W.BOOL
        u32.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND,
                                    W.UINT, W.UINT]
        u32.TranslateMessage.argtypes = [ctypes.POINTER(W.MSG)]
        u32.DispatchMessageW.restype = LRESULT
        u32.DispatchMessageW.argtypes = [ctypes.POINTER(W.MSG)]
        u32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        u32.RegisterWindowMessageW.restype = W.UINT
        u32.RegisterWindowMessageW.argtypes = [W.LPCWSTR]
        u32.LoadImageW.restype = W.HANDLE
        u32.LoadImageW.argtypes = [W.HINSTANCE, W.LPCWSTR, W.UINT,
                                   ctypes.c_int, ctypes.c_int, W.UINT]
        u32.CreatePopupMenu.restype = W.HMENU
        u32.AppendMenuW.argtypes = [W.HMENU, W.UINT, ctypes.c_size_t,
                                    W.LPCWSTR]
        u32.SetMenuDefaultItem.argtypes = [W.HMENU, W.UINT, W.UINT]
        u32.TrackPopupMenu.restype = W.BOOL
        u32.TrackPopupMenu.argtypes = [W.HMENU, W.UINT, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, W.HWND,
                                       W.LPVOID]
        u32.DestroyMenu.argtypes = [W.HMENU]
        u32.GetCursorPos.argtypes = [ctypes.POINTER(W.POINT)]
        u32.SetForegroundWindow.argtypes = [W.HWND]
        u32.SetTimer.restype = ctypes.c_size_t
        u32.SetTimer.argtypes = [W.HWND, ctypes.c_size_t, W.UINT, W.LPVOID]
        s32.Shell_NotifyIconW.restype = W.BOOL
        s32.Shell_NotifyIconW.argtypes = [W.DWORD,
                                          ctypes.POINTER(NOTIFYICONDATAW)]
        k32.GetModuleHandleW.restype = W.HMODULE
        k32.GetModuleHandleW.argtypes = [W.LPCWSTR]
        k32.CreateEventW.restype = ctypes.c_void_p
        k32.CreateEventW.argtypes = [ctypes.c_void_p, W.BOOL, W.BOOL,
                                     W.LPCWSTR]
        k32.WaitForSingleObject.restype = W.DWORD
        k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, W.DWORD]
    def _nid(self, flags):
        nid = self.NOTIFYICONDATAW()
        nid.cbSize = self.ct.sizeof(self.NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = flags
        return nid
    def _add_icon(self):
        nid = self._nid(0x1 | 0x2 | 0x4)   # NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self.hicon
        nid.szTip = self.tip[:127]
        self.icon_added = bool(self.shell32.Shell_NotifyIconW(
            0, self.ct.byref(nid)))                  # NIM_ADD
        self.shown_tip = self.tip
        log.info("tray: icon added: %s", self.icon_added)
    def _remove_icon(self):
        if self.icon_added:
            nid = self._nid(0)
            self.shell32.Shell_NotifyIconW(2, self.ct.byref(nid))  # NIM_DELETE
            self.icon_added = False
    def _set_tip(self, tip):
        nid = self._nid(0x4)                          # NIF_TIP
        nid.szTip = tip[:127]
        self.shell32.Shell_NotifyIconW(1, self.ct.byref(nid))    # NIM_MODIFY
        self.shown_tip = tip
    def _balloon(self, title, text, kind):
        nid = self._nid(0x10)                         # NIF_INFO
        nid.szInfoTitle = title[:63]
        nid.szInfo = text[:255]
        nid.dwInfoFlags = kind          # 1 info, 2 warning, 3 error
        self.shell32.Shell_NotifyIconW(1, self.ct.byref(nid))
        log.info("tray: notification: %s: %s", title, text)
    # Printer state (background thread)
    def _status_loop(self):
        while self.running:
            try:
                tip, events = self._read_status()
            except Exception:
                log.exception("tray status")
                tip, events = None, []
            with self.lock:
                if tip:
                    self.tip = tip
                self.balloons.extend(events)
            time.sleep(3.)
    def _read_status(self):
        try:
            res = moonraker_get(
                "printer/objects/query?webhooks=state,state_message"
                "&print_stats=state,filename&display_status=progress",
                timeout=2.)["status"]
        except Exception:
            info = moonraker_info(timeout=1.)
            if info is None:
                return L("Klipper: Moonraker не отвечает",
                         "Klipper: Moonraker does not answer"), []
            kstate = info.get("klippy_state")
            names = {"startup": L("запуск...", "starting..."),
                     "disconnected": L("нет связи", "not connected"),
                     "shutdown": L("аварийная остановка", "shutdown"),
                     "error": L("ошибка", "error"),
                     "ready": L("готов", "ready")}
            return "Klipper: %s" % (names.get(kstate, kstate),), []
        wh = res.get("webhooks", {})
        ps = res.get("print_stats", {})
        kstate = wh.get("state")
        msg = (wh.get("state_message") or "").strip().split("\n")[0]
        pstate = ps.get("state")
        name = ps.get("filename") or ""
        progress = int(100 * (res.get("display_status", {})
                              .get("progress") or 0))
        if kstate != "ready":
            tip = "Klipper: %s" % (msg or kstate,)
        elif pstate == "printing":
            tip = L("Печать %d%%: %s", "Printing %d%%: %s") % (progress, name)
        elif pstate == "paused":
            tip = L("Пауза: %s", "Paused: %s") % (name,)
        else:
            tip = L("Klipper: готов", "Klipper: ready")
        events = []
        last_k, last_p = self.last.get("k"), self.last.get("p")
        if last_p in ("printing", "paused") and pstate == "complete":
            events.append((L("Печать завершена", "Print finished"), name, 1))
        elif last_p in ("printing", "paused") and pstate == "error":
            events.append((L("Печать прервана", "Print stopped"),
                           name, 3))
        if last_k == "ready" and kstate in ("shutdown", "error"):
            events.append(("Klipper", msg or kstate, 2))
        elif last_k in ("shutdown", "error") and kstate == "ready":
            events.append(("Klipper", L("Принтер снова на связи",
                                        "The printer is back"), 1))
        self.last = {"k": kstate, "p": pstate}
        return "Klipper - " + tip if not tip.startswith("Klipper") else tip, \
            events
    # Window messages (GUI thread)
    def _on_timer(self):
        if self.k32.WaitForSingleObject(self.quit_event, 0) == 0:
            log.info("tray: asked to quit")
            self._quit()
            return
        with self.lock:
            tip = self.tip
            balloons, self.balloons = self.balloons, []
        if tip != self.shown_tip:
            log.info("tray: %s", tip)
            self._set_tip(tip)
        for title, text, kind in balloons:
            self._balloon(title, text, kind)
    def _show_menu(self):
        u32 = self.user32
        stop_on_close = load_settings()["stop_on_window_close"]
        menu = u32.CreatePopupMenu()
        MF_STRING, MF_SEPARATOR, MF_CHECKED = 0x0, 0x800, 0x8
        u32.AppendMenuW(menu, MF_STRING, ID_OPEN,
                        L("Открыть Fluidd", "Open Fluidd"))
        u32.SetMenuDefaultItem(menu, ID_OPEN, False)
        u32.AppendMenuW(menu, MF_STRING, ID_PRINT,
                        L("Печать файла...", "Print a file..."))
        u32.AppendMenuW(menu, MF_STRING, ID_FOLDER,
                        L("Папка printer_data", "printer_data folder"))
        u32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        u32.AppendMenuW(menu, MF_STRING, ID_RESTART,
                        L("Перезапустить Klipper и Moonraker",
                          "Restart Klipper and Moonraker"))
        u32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if stop_on_close
                                           else 0), ID_STOPCLOSE,
                        L("Выключать при закрытии окна Fluidd",
                          "Stop when the Fluidd window is closed"))
        u32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        u32.AppendMenuW(menu, MF_STRING, ID_EXIT,
                        L("Выход (остановить Klipper)",
                          "Exit (stop Klipper)"))
        pt = self.wt.POINT()
        u32.GetCursorPos(self.ct.byref(pt))
        u32.SetForegroundWindow(self.hwnd)
        # TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_NONOTIFY
        cmd = u32.TrackPopupMenu(menu, 0x100 | 0x2 | 0x80, pt.x, pt.y, 0,
                                 self.hwnd, None)
        u32.PostMessageW(self.hwnd, 0, 0, 0)          # WM_NULL
        u32.DestroyMenu(menu)
        if cmd:
            self._command(cmd)
    def _command(self, cmd):
        log.info("tray: command %d", cmd)
        if cmd == ID_OPEN:
            if time.monotonic() - self.last_open < 3.:
                return              # double click / impatient clicks
            self.last_open = time.monotonic()
            run_launcher("start")
        elif cmd == ID_PRINT:
            run_launcher("print")
        elif cmd == ID_FOLDER:
            os.startfile(str(DATA_DIR))
        elif cmd == ID_RESTART:
            run_launcher("restart")
        elif cmd == ID_STOPCLOSE:
            value = not load_settings()["stop_on_window_close"]
            save_setting("stop_on_window_close", value)
            if value and find_fluidd_window():
                start_watcher()
        elif cmd == ID_EXIT:
            self._exit()
    def _exit(self):
        filename = running_print()
        if filename is not None:
            if not self.ui.ask(L("Сейчас идёт печать: %s\n\nОстановить"
                                 " печать и выйти?", "A print is running:"
                                 " %s\n\nStop the print and exit?")
                               % (filename,)):
                return
        self._remove_icon()
        with launcher_lock():
            cmd_stop(UserInterface(self.ui.console, True),
                     ["--quiet", "--keep-tray"])
        self._quit()
    def _quit(self):
        self.running = False
        self._remove_icon()
        if self.hwnd:
            self.user32.DestroyWindow(self.hwnd)
    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAYICON:
                event = lparam & 0xffff
                if event == 0x0202:               # left button up
                    self._command(ID_OPEN)
                elif event in (0x0205, 0x007B):   # right button up / menu
                    self._show_menu()
                return 0
            if msg == WM_TRAYCOMMAND:
                self._command(int(wparam))
                return 0
            if msg == 0x0113:                     # WM_TIMER
                self._on_timer()
                return 0
            if msg == self.taskbar_created:       # Explorer restarted
                self._add_icon()
                return 0
            if msg == 0x0002:                     # WM_DESTROY
                self.user32.PostQuitMessage(0)
                return 0
        except Exception:
            log.exception("tray window message %s", msg)
        return self.user32.DefWindowProcW(hwnd, msg, wparam, lparam)
    def run(self):
        import threading
        ct, u32, k32 = self.ct, self.user32, self.k32
        self.quit_event = k32.CreateEventW(None, False, False,
                                           TRAY_QUIT_EVENT)
        hinst = k32.GetModuleHandleW(None)
        self._wndproc_ref = self.WNDPROC(self._wndproc)
        wc = self.WNDCLASSW()
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = TRAY_CLASS
        u32.RegisterClassW(ct.byref(wc))
        self.taskbar_created = u32.RegisterWindowMessageW("TaskbarCreated")
        self.hwnd = u32.CreateWindowExW(0, TRAY_CLASS, "Klipper", 0, 0, 0,
                                        0, 0, None, None, hinst, None)
        size = u32.GetSystemMetrics(49) or 16          # SM_CXSMICON
        self.hicon = u32.LoadImageW(None, str(WIN_DIR / "klipper.ico"), 1,
                                    size, size, 0x10)  # LR_LOADFROMFILE
        self._add_icon()
        u32.SetTimer(self.hwnd, 1, 1000, None)
        threading.Thread(target=self._status_loop, daemon=True).start()
        msg = self.wt.MSG()
        while u32.GetMessageW(ct.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ct.byref(msg))
            u32.DispatchMessageW(ct.byref(msg))
        self.running = False
        self._remove_icon()
        log.info("tray: exit")
        return 0

def cmd_tray(ui, args):
    if not IS_WINDOWS:
        return 1
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool,
                                 ctypes.c_wchar_p]
    mutex = k32.CreateMutexW(None, True, TRAY_MUTEX)
    if not mutex or ctypes.get_last_error() == 183:   # already running
        return 0
    return TrayIcon(ui).run()


class launcher_lock:
    # Only one launcher starts or stops things at a time (double clicks)
    def __init__(self, timeout=120.):
        self.timeout = timeout
        self.k32 = self.handle = None
        self.owned = False
    def __enter__(self):
        if not IS_WINDOWS:
            return self
        import ctypes
        self.k32 = k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool,
                                     ctypes.c_wchar_p]
        k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.ReleaseMutex.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        self.handle = k32.CreateMutexW(None, False,
                                       "Local\\KlipperForWindowsLauncher")
        if self.handle:
            res = k32.WaitForSingleObject(self.handle,
                                          int(self.timeout * 1000))
            self.owned = res in (0, 0x80)
            log.info("launcher lock: %s", "ok" if self.owned else res)
        return self
    def __exit__(self, *args):
        if self.handle:
            if self.owned:
                self.k32.ReleaseMutex(self.handle)
            self.k32.CloseHandle(self.handle)
            self.handle = None

def setup_logging():
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        lfile = LOG_DIR / "launcher.log"
        if lfile.exists() and lfile.stat().st_size > 1000000:
            lfile.replace(LOG_DIR / "launcher.log.old")
        handler = logging.FileHandler(lfile, encoding="utf-8")
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)

def main():
    args = sys.argv[1:]
    cmds = {"install": cmd_install, "start": cmd_start, "stop": cmd_stop,
            "status": cmd_status, "print": None, "watch": cmd_watch,
            "tray": cmd_tray, "restart": cmd_restart}
    words = [a for a in args if not a.startswith("--")]
    cmd = words[0] if words else "start"
    files = words[1:]
    if cmd not in cmds:
        if os.path.isfile(cmd):
            # A file dropped on Klipper.exe: print it
            cmd, files = "print", words
        else:
            print("usage: klipper_launcher.py"
                  " install|start|print [FILE]|stop|status")
            return 2
    elif cmd == "start" and files:
        cmd = "print"
    console = "--console" in args or cmd in ("install", "status")
    global UI_CONSOLE
    UI_CONSOLE = console
    ui = UserInterface(console, "--yes" in args)
    setup_logging()
    log.info("=== %s %s (python %s)", cmd, " ".join(args), sys.executable)
    try:
        if cmd == "stop":
            with launcher_lock():
                return cmd_stop(ui, args)
        if cmd == "print":
            return cmd_print(ui, args, files)
        return cmds[cmd](ui, args)
    except Exception as e:
        log.exception("launcher error")
        ui.error(L("Ошибка: %s\nПодробности: %s", "Error: %s\nDetails: %s")
                 % (e, LOG_DIR / "launcher.log"))
        return 1

if __name__ == '__main__':
    sys.exit(main())
