#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Patreon Downloader - interface graphique autour de gallery-dl.

Lancement en script :  py patreon_downloader.py
Version .exe unique :  double-clique sur build_exe.bat (une seule fois)

Telecharge uniquement ce que ton compte a le droit de voir.
Usage personnel : ne redistribue pas les fichiers.
"""

import base64
import ctypes
import json
import multiprocessing
import os
import queue
import socket
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont
from urllib.parse import urlparse

APP_TITLE = "Patreon Downloader"
CONFIG_PATH = Path.home() / ".patreon_downloader.json"
DATA_DIR = Path.home() / ".patreon_downloader"
LOGIN_PROFILE = DATA_DIR / "navigateur"          # profil de navigateur dedie a la connexion
LOGIN_COOKIES = DATA_DIR / "cookies_patreon.txt"  # cookies recuperes par la connexion integree

# Categories de fichiers -> extensions
CATEGORIES = {
    "images": ("Images", ["jpg", "jpeg", "png", "gif", "webp", "bmp", "tiff", "avif"]),
    "videos": ("Vidéos", ["mp4", "mov", "webm", "mkv", "avi", "m4v", "wmv", "flv"]),
    "audio": ("Audio", ["mp3", "wav", "flac", "m4a", "ogg", "aac", "opus"]),
    "archives": ("Archives", ["zip", "rar", "7z", "tar", "gz"]),
    "docs": ("Documents", ["pdf", "txt", "doc", "docx", "epub", "psd", "clip", "kra", "blend"]),
}
ALL_KNOWN = [e for _, exts in CATEGORIES.values() for e in exts]

# Navigateurs dont gallery-dl sait lire les cookies (nom affiche -> nom gallery-dl)
BROWSERS = {
    "Firefox": "firefox",
    "Microsoft Edge": "edge",
    "Google Chrome": "chrome",
    "Brave": "brave",
    "Opera": "opera",
    "Vivaldi": "vivaldi",
    "Chromium": "chromium",
    "LibreWolf": "librewolf",
    "Zen": "zen",
    "Floorp": "floorp",
}

COOKIE_MODES = {
    "login": "Intégrée",
    "browser": "Mon navigateur",
    "file": "cookies.txt",
}

# Texte d'aide : liste de (titre, paragraphe)
HELP = [
    ("À quoi sert ce programme ?",
     "Il télécharge automatiquement les posts d'un créateur Patreon auquel tu es abonné "
     "(images, vidéos, audio, fichiers), au lieu de le faire à la main.\n"
     "Il ne récupère que ce que ton compte a le droit de voir."),
    ("1. Créateurs",
     "Colle l'adresse de la page du créateur, ou juste son nom, une par ligne.\n"
     "Exemples : https://www.patreon.com/NOMDUCREATEUR/posts  ou  NOMDUCREATEUR"),
    ("2. Connexion à Patreon (important)",
     "Patreon doit savoir que c'est toi, avec ton abonnement. Sans connexion, seuls les posts "
     "publics sont téléchargés. Trois méthodes :\n\n"
     "•  Intégrée (recommandée) : clique sur « Se connecter ». Une fenêtre Edge ou "
     "Chrome séparée s'ouvre sur Patreon : connecte-toi normalement. Dès que c'est fait, le "
     "programme récupère la session, ferme la fenêtre et affiche « Connecté ». À ne refaire "
     "que si la session expire.\n\n"
     "•  Mon navigateur : le programme lit directement les cookies de ton navigateur "
     "habituel, où tu es déjà connecté à Patreon. Fonctionne très bien avec Firefox. "
     "Avec Chrome / Edge / Brave il faut fermer complètement le navigateur avant, et les "
     "versions récentes de Chrome chiffrent leurs cookies d'une façon illisible : si le test "
     "échoue, utilise « Intégrée ».\n\n"
     "•  cookies.txt : fichier exporté avec l'extension « Get cookies.txt LOCALLY ».\n\n"
     "Le bouton « Tester » vérifie que la session Patreon est bien trouvée.\n"
     "Attention : ces cookies donnent accès à ton compte. Ne les partage jamais."),
    ("3. Destination",
     "L'endroit où les fichiers sont enregistrés (un sous-dossier par créateur)."),
    ("4. Que télécharger ?",
     "Coche les types voulus. « Autres formats » = tout ce qui n'entre pas dans les catégories "
     "proposées."),
    ("5. Options",
     "•  Infos de chaque post : garde le titre, le texte et la date dans un fichier JSON.\n"
     "•  Ne pas retélécharger : le programme retient ce qui est déjà fait. Tu peux l'arrêter et le "
     "relancer plus tard : il reprend et récupère aussi les nouveaux posts.\n"
     "•  Pause entre requêtes : « 1-3 » = attend 1 à 3 secondes au hasard, pour éviter d'être "
     "bloqué par Patreon."),
    ("6. Compteurs",
     "•  Téléchargés : nouveaux fichiers enregistrés.\n"
     "•  Déjà présents : fichiers ignorés car déjà téléchargés.\n"
     "•  Refusés : posts que Patreon ne te laisse pas voir (palier d'abonnement insuffisant, "
     "contenu à acheter à l'unité, ou session expirée / d'un autre compte).\n"
     "•  Erreurs : problèmes techniques (réseau, fichier introuvable…)."),
    ("Usage personnel uniquement",
     "Ne redistribue pas les fichiers téléchargés."),
]


def build_filter(selected, include_other):
    """Construit l'expression --filter de gallery-dl a partir des cases cochees."""
    parts = []
    for key in selected:
        exts = CATEGORIES[key][1]
        parts.append("extension.lower() in (%s)" % ", ".join(repr(e) for e in exts))
    if include_other:
        parts.append("extension.lower() not in (%s)" % ", ".join(repr(e) for e in ALL_KNOWN))
    return " or ".join(parts) if parts else None


def normalize_url(s):
    """Accepte une adresse complete ou juste le nom du createur."""
    s = s.strip()
    if not s:
        return None
    if "://" not in s and "patreon.com" not in s and "/" not in s:
        return "https://www.patreon.com/%s/posts" % s.lstrip("@")
    if "://" not in s:
        s = "https://" + s
    return s


# ---------------------------------------------------------------------------
# Cookies : connexion integree via un navigateur Chromium (protocole DevTools)
# ---------------------------------------------------------------------------
def find_chromium():
    """Cherche Edge puis Chrome (chemins d'installation habituels sous Windows)."""
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(pf86) / "Microsoft/Edge/Application/msedge.exe",
        Path(pf) / "Microsoft/Edge/Application/msedge.exe",
        Path(pf) / "Google/Chrome/Application/chrome.exe",
        Path(pf86) / "Google/Chrome/Application/chrome.exe",
        Path(local) / "Google/Chrome/Application/chrome.exe",
        Path(pf) / "BraveSoftware/Brave-Browser/Application/brave.exe",
        Path(local) / "BraveSoftware/Brave-Browser/Application/brave.exe",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("connexion fermée")
        buf += chunk
    return buf


def cdp_call(ws_url, method, params=None, timeout=5):
    """Appel minimal au protocole DevTools via WebSocket (bibliotheque standard seulement)."""
    u = urlparse(ws_url)
    sock = socket.create_connection((u.hostname, u.port), timeout=timeout)
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall((
            "GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n"
            % (u.path, u.hostname, u.port, key)).encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += _recv_exact(sock, 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("WebSocket refusé")

        payload = json.dumps({"id": 1, "method": method, "params": params or {}}).encode()
        n = len(payload)
        header = bytearray([0x81])
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        mask = os.urandom(4)
        header += mask
        sock.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

        message = b""
        while True:
            b1, b2 = _recv_exact(sock, 2)
            fin, opcode, length = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if length == 126:
                length = struct.unpack(">H", _recv_exact(sock, 2))[0]
            elif length == 127:
                length = struct.unpack(">Q", _recv_exact(sock, 8))[0]
            data = _recv_exact(sock, length) if length else b""
            if opcode == 0x8:
                raise ConnectionError("WebSocket fermé")
            if opcode in (0x9, 0xA):
                continue
            message += data
            if not fin:
                continue
            msg = json.loads(message.decode("utf-8"))
            message = b""
            if msg.get("id") == 1:
                if "error" in msg:
                    raise RuntimeError(msg["error"].get("message", "erreur DevTools"))
                return msg.get("result", {})
    finally:
        sock.close()


def write_cookies_txt(cookies, path):
    lines = ["# Netscape HTTP Cookie File", "# Généré par Patreon Downloader - NE PAS PARTAGER", ""]
    for c in cookies:
        domain = c.get("domain", "")
        expires = c.get("expires", -1)
        lines.append("\t".join([
            domain,
            "TRUE" if domain.startswith(".") else "FALSE",
            c.get("path", "/"),
            "TRUE" if c.get("secure") else "FALSE",
            str(int(expires)) if expires and expires > 0 else "0",
            c.get("name", ""),
            c.get("value", ""),
        ]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def cookies_file_has_session(path):
    """Verifie qu'un cookies.txt contient la session Patreon (sans lire les valeurs)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) == 7 and "patreon.com" in parts[0] and parts[5] == "session_id" and parts[6]:
                    return True
    except OSError:
        pass
    return False


class LoginSession:
    """Ouvre une fenetre de navigateur dediee et surveille l'apparition de la session Patreon."""

    def __init__(self, exe):
        self.exe = exe
        self.port = _free_port()
        self.proc = None

    def launch(self):
        LOGIN_PROFILE.mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen([
            str(self.exe),
            "--remote-debugging-port=%d" % self.port,
            "--user-data-dir=%s" % LOGIN_PROFILE,
            "--no-first-run", "--no-default-browser-check",
            "--new-window", "https://www.patreon.com/login",
        ])

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def _ws_url(self):
        with urllib.request.urlopen("http://127.0.0.1:%d/json/version" % self.port, timeout=3) as r:
            return json.loads(r.read().decode())["webSocketDebuggerUrl"]

    def patreon_cookies(self):
        res = cdp_call(self._ws_url(), "Storage.getCookies")
        return [c for c in res.get("cookies", []) if c.get("domain", "").endswith("patreon.com")]

    def close(self):
        try:
            cdp_call(self._ws_url(), "Browser.close", timeout=2)
        except Exception:
            pass
        if self.proc is not None:
            try:
                self.proc.wait(timeout=5)
            except Exception:
                try:
                    self.proc.terminate()
                except Exception:
                    pass


def probe_browser_cookies(browser):
    """Lit les cookies Patreon d'un navigateur installe. Renvoie (ok, message)."""
    try:
        import gallery_dl.cookies as gc
        import logging

        logging.getLogger("cookies").setLevel(logging.CRITICAL)
        jar = gc.load_cookies((browser, None, None, None, ".patreon.com"))
        names = [c.name for c in jar]
    except PermissionError:
        return False, ("Fichier de cookies verrouillé : ferme complètement le navigateur "
                       "(y compris en arrière-plan) puis réessaie.")
    except FileNotFoundError:
        return False, "Ce navigateur n'est pas installé, ou n'a jamais été utilisé sur ce compte Windows."
    except Exception as e:
        return False, "Lecture impossible : %s" % e
    if "session_id" in names:
        return True, "Session Patreon trouvée (%d cookies)." % len(names)
    if names:
        return False, ("Cookies Patreon trouvés mais pas de session : connecte-toi à Patreon dans ce "
                       "navigateur, ou utilise la connexion intégrée (Chrome récent chiffre ses cookies).")
    return False, ("Aucun cookie Patreon lisible. Connecte-toi à Patreon dans ce navigateur, "
                   "ou utilise la connexion intégrée.")


# ---------------------------------------------------------------------------
# Processus de telechargement (gallery-dl integre, aucun Python externe requis)
# ---------------------------------------------------------------------------
class _QueueWriter:
    """Flux de remplacement : envoie chaque ligne produite par gallery-dl dans la file."""

    encoding = "utf-8"
    errors = "replace"

    def __init__(self, q):
        self.q = q
        self.buf = ""

    def write(self, s):
        if not isinstance(s, str):
            s = s.decode("utf-8", "replace")
        self.buf += s.replace("\r\n", "\n").replace("\r", "\n")
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self.q.put(("line", line))
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False

    def writable(self):
        return True

    def reconfigure(self, **kwargs):
        pass


def _worker(argv, q):
    code = 0
    sys.stdout = _QueueWriter(q)
    sys.stderr = sys.stdout
    sys.argv = ["gallery-dl"] + list(argv)
    try:
        import gallery_dl

        gallery_dl.main()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except BaseException:
        q.put(("line", "[error] " + traceback.format_exc().strip().splitlines()[-1]))
        code = 1
    q.put(("done", code))


def enable_hidpi():
    """Evite le texte flou sur Windows (ecrans a mise a l'echelle 125 %, 150 %...)."""
    if not sys.platform.startswith("win"):
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Interface
# ---------------------------------------------------------------------------
BG = "#eef0f4"
CARD = "#ffffff"
BORDER = "#dde1e8"
HEADER = "#1b1e26"
ACCENT = "#ff424d"
ACCENT_DARK = "#e0333d"
TEXT = "#1f2933"
MUTED = "#6b7785"
LOG_BG = "#14171c"
GREEN = "#1f9d55"
GREEN_BG = "#e3f6eb"
ORANGE = "#b7791f"
ORANGE_BG = "#fdf3e1"
RED = "#d64545"
RED_BG = "#fde8e8"
GREY_BG = "#eef0f3"


class ScrollFrame(ttk.Frame):
    """Colonne qui defile a la molette si la fenetre est trop petite."""

    def __init__(self, parent, **kw):
        super().__init__(parent, **kw)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner.bind("<Configure>", self._update)
        self.canvas.bind("<Configure>", self._update)
        self.bind_all("<MouseWheel>", self._wheel, add="+")

    def _update(self, _=None):
        self.canvas.itemconfigure(self._win, width=self.canvas.winfo_width())
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        need = self.inner.winfo_reqheight() > self.canvas.winfo_height()
        if need and not self.sb.winfo_ismapped():
            self.sb.pack(side="right", fill="y")
        elif not need and self.sb.winfo_ismapped():
            self.sb.pack_forget()
            self.canvas.yview_moveto(0)

    def _wheel(self, e):
        if not self.sb.winfo_ismapped():
            return
        w = self.winfo_containing(e.x_root, e.y_root)
        while w is not None:
            if w is self:
                self.canvas.yview_scroll(int(-e.delta / 120), "units")
                return
            if isinstance(w, tk.Text):
                return
            w = w.master


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.configure(bg=BG)
        # Taille adaptee a la mise a l'echelle Windows (100 %, 125 %, 150 %...)
        self.k = max(1.0, self.winfo_fpixels("1i") / 96.0)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(int(1060 * self.k), sw - 40), min(int(780 * self.k), sh - 80)
        self.minsize(min(int(900 * self.k), w), min(int(600 * self.k), h))
        self.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 3)))

        self.proc = None
        self.q = None
        self.running = False
        self.stopped = False
        self.started_at = None
        self.stats = {"files": 0, "skipped": 0, "denied": 0, "errors": 0}
        self.vars = {}
        self.login = None
        self.ui_q = queue.Queue()   # resultats des threads (tests de cookies, connexion)

        self._setup_style()
        self._build_ui()
        self._load_config()
        self._on_mode_change()
        self.after(100, self._poll_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._check_gallery_dl()

    # ----------------------------------------------------------------- style
    def _setup_style(self):
        families = set(tkfont.families())
        self.font_family = "Segoe UI" if "Segoe UI" in families else (
            "Helvetica Neue" if "Helvetica Neue" in families else "DejaVu Sans"
        )
        self.mono_family = "Cascadia Mono" if "Cascadia Mono" in families else (
            "Consolas" if "Consolas" in families else "DejaVu Sans Mono"
        )
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            try:
                tkfont.nametofont(name).configure(family=self.font_family, size=10)
            except tk.TclError:
                pass
        self.option_add("*Font", (self.font_family, 10))

        F = lambda size, weight="normal": tkfont.Font(family=self.font_family, size=size, weight=weight)
        self.f_base, self.f_small = F(10), F(9)
        self.f_title, self.f_card, self.f_bold = F(16, "bold"), F(11, "bold"), F(10, "bold")
        self.f_big = F(20, "bold")

        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure(".", background=BG, foreground=TEXT, font=self.f_base)
        st.configure("TFrame", background=BG)
        st.configure("Card.TFrame", background=CARD)
        st.configure("TLabel", background=BG, foreground=TEXT)
        st.configure("Card.TLabel", background=CARD, foreground=TEXT)
        st.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=self.f_small)
        st.configure("TCheckbutton", background=CARD, foreground=TEXT, focuscolor=CARD,
                     indicatorbackground="#ffffff", indicatorforeground="#ffffff",
                     indicatormargin=(0, 0, 8, 0), indicatorsize=int(13 * self.k), upperbordercolor=BORDER,
                     lowerbordercolor=BORDER)
        st.map("TCheckbutton", background=[("active", CARD)],
               indicatorbackground=[("selected", ACCENT), ("active", "#f3f4f6")],
               upperbordercolor=[("selected", ACCENT)], lowerbordercolor=[("selected", ACCENT)])
        st.configure("TEntry", fieldbackground="#ffffff", bordercolor=BORDER, lightcolor=BORDER,
                     darkcolor=BORDER, padding=5)
        st.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)])
        st.configure("TCombobox", fieldbackground="#ffffff", background="#ffffff", bordercolor=BORDER,
                     lightcolor=BORDER, darkcolor=BORDER, arrowcolor=MUTED, padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", "#ffffff")],
               selectbackground=[("readonly", "#ffffff")], selectforeground=[("readonly", TEXT)])
        st.configure("TButton", padding=(12, 6), background="#e9ecf1", bordercolor=BORDER,
                     lightcolor="#e9ecf1", darkcolor="#e9ecf1", focuscolor="#e9ecf1")
        st.map("TButton", background=[("active", "#dde2ea"), ("disabled", "#eef0f3")],
               foreground=[("disabled", "#a0a8b3")])
        st.configure("Accent.TButton", background=ACCENT, foreground="#ffffff",
                     lightcolor=ACCENT, darkcolor=ACCENT, bordercolor=ACCENT, focuscolor=ACCENT,
                     padding=(22, 10), font=self.f_bold)
        st.map("Accent.TButton", background=[("active", ACCENT_DARK), ("disabled", "#f5b3b7")],
               foreground=[("disabled", "#ffffff")])
        st.configure("Big.TButton", padding=(16, 10))
        st.configure("Seg.TButton", padding=(10, 5), background=GREY_BG, lightcolor=GREY_BG,
                     darkcolor=GREY_BG, bordercolor=BORDER, foreground=MUTED, focuscolor=GREY_BG)
        st.map("Seg.TButton", background=[("active", "#e2e6ec")])
        st.configure("SegOn.TButton", padding=(10, 5), background=TEXT, lightcolor=TEXT,
                     darkcolor=TEXT, bordercolor=TEXT, foreground="#ffffff", focuscolor=TEXT,
                     font=self.f_bold)
        st.map("SegOn.TButton", background=[("active", TEXT)])
        st.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor="#e1e5eb",
                     bordercolor="#e1e5eb", lightcolor=ACCENT, darkcolor=ACCENT, thickness=6)
        st.configure("Vertical.TScrollbar", background="#d5dae1", troughcolor=BG, bordercolor=BG,
                     arrowcolor=MUTED, lightcolor="#d5dae1", darkcolor="#d5dae1")

    def _card(self, parent, title, step=None, expand=False):
        outer = tk.Frame(parent, bg=BORDER, padx=1, pady=1)
        outer.pack(fill="both" if expand else "x", expand=expand, pady=(0, 12))
        card = tk.Frame(outer, bg=CARD, padx=16, pady=12)
        card.pack(fill="both", expand=True)
        head = tk.Frame(card, bg=CARD)
        head.pack(fill="x", pady=(0, 8))
        if step is not None:
            tk.Label(head, text=str(step), bg=ACCENT, fg="#ffffff", font=self.f_bold, width=2).pack(
                side="left", padx=(0, 8))
        tk.Label(head, text=title, bg=CARD, fg=TEXT, font=self.f_card).pack(side="left")
        body = ttk.Frame(card, style="Card.TFrame")
        body.pack(fill="both", expand=True)
        return body, head

    def _hint(self, parent, text):
        """Petit texte d'explication qui se replie selon la largeur disponible."""
        lbl = ttk.Label(parent, text=text, style="Muted.TLabel", justify="left")
        lbl.pack(anchor="w", fill="x", pady=(8, 0))
        lbl.bind("<Configure>", lambda e: lbl.configure(wraplength=max(100, e.width - 4)))
        return lbl

    def _pill(self, parent):
        return tk.Label(parent, text="", font=self.f_small, padx=10, pady=2)

    def _set_pill(self, pill, text, kind):
        fg, bg = {"ok": (GREEN, GREEN_BG), "warn": (ORANGE, ORANGE_BG),
                  "err": (RED, RED_BG), "idle": (MUTED, GREY_BG)}[kind]
        pill.configure(text="●  " + text, fg=fg, bg=bg)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        # Bandeau
        header = tk.Frame(self, bg=HEADER, padx=22, pady=14)
        header.pack(fill="x")
        logo = tk.Canvas(header, width=34, height=34, bg=HEADER, highlightthickness=0)
        logo.create_oval(2, 2, 32, 32, fill=ACCENT, outline="")
        logo.create_text(17, 17, text="↓", fill="#ffffff", font=(self.font_family, 14, "bold"))
        logo.pack(side="left", padx=(0, 12))
        titles = tk.Frame(header, bg=HEADER)
        titles.pack(side="left")
        tk.Label(titles, text=APP_TITLE, bg=HEADER, fg="#ffffff", font=self.f_title).pack(anchor="w")
        tk.Label(titles, text="Télécharge le contenu des créateurs auxquels tu es abonné",
                 bg=HEADER, fg="#9aa4b2", font=self.f_small).pack(anchor="w")
        help_btn = tk.Label(header, text="?  Aide", bg="#2a2f3a", fg="#ffffff", font=self.f_bold,
                            padx=14, pady=6, cursor="hand2")
        help_btn.pack(side="right")
        help_btn.bind("<Button-1>", lambda e: self._show_help())
        help_btn.bind("<Enter>", lambda e: help_btn.configure(bg="#3a4150"))
        help_btn.bind("<Leave>", lambda e: help_btn.configure(bg="#2a2f3a"))

        body = ttk.Frame(self, padding=(18, 16, 18, 14))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=5, uniform="col")
        body.columnconfigure(1, weight=6, uniform="col")
        body.rowconfigure(0, weight=1)

        left = ScrollFrame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        right = ttk.Frame(body)
        right.grid(row=0, column=1, sticky="nsew")
        self._build_settings(left.inner)
        self._build_activity(right)

    def _build_settings(self, root):
        # 1. Createurs
        c, _ = self._card(root, "Créateurs", 1)
        self.txt_urls = tk.Text(c, height=4, wrap="none", relief="flat", bd=0, highlightthickness=1,
                                highlightbackground=BORDER, highlightcolor=ACCENT,
                                font=(self.font_family, 10), padx=8, pady=6, undo=True)
        self.txt_urls.pack(fill="x")
        self._hint(c, "Une adresse ou un nom par ligne, ex. patreon.com/NOMDUCREATEUR/posts")

        # 2. Connexion
        c, head = self._card(root, "Connexion à Patreon", 2)
        self.pill = self._pill(head)
        self.pill.pack(side="right")
        self.vars["cookie_mode"] = tk.StringVar(value="login")
        seg = ttk.Frame(c, style="Card.TFrame")
        seg.pack(fill="x", pady=(0, 10))
        self.seg_btns = {}
        for i, (key, label) in enumerate(COOKIE_MODES.items()):
            seg.columnconfigure(i, weight=1, uniform="seg")
            b = ttk.Button(seg, text=label, style="Seg.TButton",
                           command=lambda k=key: self._set_mode(k))
            b.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
            self.seg_btns[key] = b

        self.mode_frames = {}
        # -- connexion integree
        f = ttk.Frame(c, style="Card.TFrame")
        self.mode_frames["login"] = f
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        self.btn_login = ttk.Button(row, text="Se connecter…", command=self._login_start)
        self.btn_login.pack(side="left")
        self.btn_logout = ttk.Button(row, text="Oublier la session", command=self._login_forget)
        self.btn_logout.pack(side="left", padx=8)
        self._hint(f, "Recommandé. Ouvre une fenêtre Edge/Chrome séparée sur Patreon : connecte-toi, "
                      "la session est récupérée automatiquement et gardée pour les prochaines fois.")
        # -- navigateur installe
        f = ttk.Frame(c, style="Card.TFrame")
        self.mode_frames["browser"] = f
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        self.vars["browser"] = tk.StringVar(value="Firefox")
        cb = ttk.Combobox(row, textvariable=self.vars["browser"], values=list(BROWSERS),
                          state="readonly", width=18)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self._refresh_status())
        self.btn_probe = ttk.Button(row, text="Tester", command=self._probe_browser)
        self.btn_probe.pack(side="left", padx=8)
        self._hint(f, "Lit directement les cookies de ton navigateur habituel, où tu es déjà connecté. "
                      "Idéal avec Firefox ; Chrome/Edge doivent être fermés et peuvent refuser "
                      "(chiffrement récent) : dans ce cas, utilise « Intégrée ».")
        # -- fichier
        f = ttk.Frame(c, style="Card.TFrame")
        self.mode_frames["file"] = f
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        row.columnconfigure(0, weight=1)
        self.vars["cookies"] = tk.StringVar()
        self.vars["cookies"].trace_add("write", lambda *a: self._refresh_status())
        ttk.Entry(row, textvariable=self.vars["cookies"]).grid(row=0, column=0, sticky="ew")
        ttk.Button(row, text="Parcourir…", command=self._pick_cookies).grid(row=0, column=1, padx=(8, 0))
        self._hint(f, "Fichier exporté avec l'extension « Get cookies.txt LOCALLY ».")

        # 3. Destination
        c, _ = self._card(root, "Destination", 3)
        c.columnconfigure(0, weight=1)
        self.vars["outdir"] = tk.StringVar(value=str(Path.home() / "Patreon"))
        ttk.Entry(c, textvariable=self.vars["outdir"]).grid(row=0, column=0, sticky="ew")
        ttk.Button(c, text="Parcourir…", command=self._pick_outdir).grid(row=0, column=1, padx=(8, 0))

        # 4. Types
        c, head = self._card(root, "Que télécharger ?", 4)
        lnk = tk.Label(head, text="Aucun", bg=CARD, fg=MUTED, font=self.f_small, cursor="hand2")
        lnk.pack(side="right")
        lnk.bind("<Button-1>", lambda e: self._set_all(False))
        lnk = tk.Label(head, text="Tout  ·", bg=CARD, fg=MUTED, font=self.f_small, cursor="hand2")
        lnk.pack(side="right")
        lnk.bind("<Button-1>", lambda e: self._set_all(True))
        grid = ttk.Frame(c, style="Card.TFrame")
        grid.pack(fill="x")
        for i in range(3):
            grid.columnconfigure(i, weight=1)
        items = [(k, lbl) for k, (lbl, _) in CATEGORIES.items()] + [("other", "Autres formats")]
        for i, (key, label) in enumerate(items):
            self.vars["cat_" + key] = tk.BooleanVar(value=key in ("images", "videos"))
            ttk.Checkbutton(grid, text=label, variable=self.vars["cat_" + key]).grid(
                row=i // 3, column=i % 3, sticky="w", pady=3)

        # 5. Options
        c, _ = self._card(root, "Options", 5)
        self.vars["metadata"] = tk.BooleanVar(value=True)
        self.vars["archive"] = tk.BooleanVar(value=True)
        self.vars["sleep"] = tk.StringVar(value="1-3")
        ttk.Checkbutton(c, text="Sauvegarder les infos de chaque post (titre, texte, date)",
                        variable=self.vars["metadata"]).pack(anchor="w", pady=2)
        ttk.Checkbutton(c, text="Ne pas retélécharger ce qui l'a déjà été (reprise possible)",
                        variable=self.vars["archive"]).pack(anchor="w", pady=2)
        row = ttk.Frame(c, style="Card.TFrame")
        row.pack(anchor="w", pady=(6, 0))
        ttk.Label(row, text="Pause entre requêtes", style="Card.TLabel").pack(side="left")
        ttk.Entry(row, textvariable=self.vars["sleep"], width=7).pack(side="left", padx=8)
        ttk.Label(row, text="secondes (ex. 1-3)", style="Muted.TLabel").pack(side="left")

    def _build_activity(self, root):
        # Actions
        act = ttk.Frame(root)
        act.pack(fill="x", pady=(0, 12))
        self.btn_start = ttk.Button(act, text="▶  Télécharger", style="Accent.TButton", command=self.start)
        self.btn_start.pack(side="left")
        self.btn_stop = ttk.Button(act, text="■  Arrêter", style="Big.TButton", command=self.stop,
                                   state="disabled")
        self.btn_stop.pack(side="left", padx=8)
        ttk.Button(act, text="📁  Ouvrir le dossier", style="Big.TButton",
                   command=self._open_outdir).pack(side="right")

        # Compteurs
        tiles = ttk.Frame(root)
        tiles.pack(fill="x", pady=(0, 12))
        self.tile_vals = {}
        spec = [("files", "Téléchargés", GREEN), ("skipped", "Déjà présents", MUTED),
                ("denied", "Refusés", ORANGE), ("errors", "Erreurs", RED)]
        for i, (key, label, color) in enumerate(spec):
            tiles.columnconfigure(i, weight=1, uniform="tile")
            outer = tk.Frame(tiles, bg=BORDER, padx=1, pady=1)
            outer.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))
            t = tk.Frame(outer, bg=CARD, padx=14, pady=8)
            t.pack(fill="both")
            v = tk.Label(t, text="0", bg=CARD, fg=color, font=self.f_big)
            v.pack(anchor="w")
            tk.Label(t, text=label, bg=CARD, fg=MUTED, font=self.f_small).pack(anchor="w")
            self.tile_vals[key] = v

        # Etat + progression
        state = ttk.Frame(root)
        state.pack(fill="x", pady=(0, 6))
        self.lbl_state = tk.Label(state, text="En attente", bg=BG, fg=TEXT, font=self.f_bold, anchor="w")
        self.lbl_state.pack(side="left")
        self.lbl_time = tk.Label(state, text="", bg=BG, fg=MUTED, font=self.f_small)
        self.lbl_time.pack(side="right")
        self.lbl_current = tk.Label(root, text="", bg=BG, fg=MUTED, font=self.f_small, anchor="w")
        self.lbl_current.pack(fill="x")
        self.progress = ttk.Progressbar(root, mode="determinate", value=0, style="Horizontal.TProgressbar")
        self.progress.pack(fill="x", pady=(4, 12))

        # Journal
        loghead = ttk.Frame(root)
        loghead.pack(fill="x", pady=(0, 4))
        tk.Label(loghead, text="Journal", bg=BG, fg=TEXT, font=self.f_card).pack(side="left")
        clr = tk.Label(loghead, text="Effacer", bg=BG, fg=MUTED, font=self.f_small, cursor="hand2")
        clr.pack(side="right")
        clr.bind("<Button-1>", lambda e: self._clear_log())
        logf = tk.Frame(root, bg=LOG_BG)
        logf.pack(fill="both", expand=True)
        self.log = tk.Text(logf, height=8, wrap="none", state="disabled", bg=LOG_BG, fg="#d6dbe1",
                           relief="flat", bd=0, padx=12, pady=10, font=(self.mono_family, 9),
                           insertbackground="#ffffff", selectbackground="#3a4150")
        sb = ttk.Scrollbar(logf, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)
        self.log.tag_configure("warn", foreground="#f0c24b")
        self.log.tag_configure("err", foreground="#ff7b72")
        self.log.tag_configure("ok", foreground="#7ee787")
        self.log.tag_configure("dim", foreground="#7d8590")
        self.log.tag_configure("info", foreground="#79c0ff")
        self._update_stats()

    # ------------------------------------------------------------- connexion
    def _set_mode(self, mode):
        self.vars["cookie_mode"].set(mode)
        self._on_mode_change()

    def _on_mode_change(self):
        mode = self.vars["cookie_mode"].get()
        if mode not in COOKIE_MODES:
            mode = "login"
            self.vars["cookie_mode"].set(mode)
        for k, b in self.seg_btns.items():
            b.configure(style="SegOn.TButton" if k == mode else "Seg.TButton")
        for k, f in self.mode_frames.items():
            if k == mode:
                f.pack(fill="x")
            else:
                f.pack_forget()
        self._refresh_status()

    def _refresh_status(self):
        mode = self.vars["cookie_mode"].get()
        if mode == "login":
            if self.login is not None:
                self._set_pill(self.pill, "Connexion en cours…", "warn")
            elif cookies_file_has_session(LOGIN_COOKIES):
                self._set_pill(self.pill, "Connecté", "ok")
            else:
                self._set_pill(self.pill, "Non connecté", "idle")
            self.btn_logout.configure(state="normal" if LOGIN_COOKIES.exists() else "disabled")
        elif mode == "browser":
            self._set_pill(self.pill, "À tester", "idle")
        else:
            p = self.vars["cookies"].get().strip()
            if not p:
                self._set_pill(self.pill, "Aucun fichier", "idle")
            elif not os.path.isfile(p):
                self._set_pill(self.pill, "Fichier introuvable", "err")
            elif cookies_file_has_session(p):
                self._set_pill(self.pill, "Session trouvée", "ok")
            else:
                self._set_pill(self.pill, "Pas de session Patreon", "warn")

    def _probe_browser(self):
        name = self.vars["browser"].get()
        self.btn_probe.configure(state="disabled")
        self._set_pill(self.pill, "Lecture…", "warn")

        def run():
            ok, msg = probe_browser_cookies(BROWSERS.get(name, "firefox"))
            self.ui_q.put(("probe", (name, ok, msg)))

        threading.Thread(target=run, daemon=True).start()

    def _login_start(self):
        if self.login is not None:
            return
        exe = find_chromium()
        if exe is None:
            messagebox.showerror(APP_TITLE, "Ni Microsoft Edge ni Google Chrome n'ont été trouvés.\n"
                                            "Utilise « Mon navigateur » ou « cookies.txt ».")
            return
        try:
            self.login = LoginSession(exe)
            self.login.launch()
        except Exception as e:
            self.login = None
            messagebox.showerror(APP_TITLE, "Impossible d'ouvrir le navigateur :\n%s" % e)
            return
        self.btn_login.configure(state="disabled")
        self._append("Fenêtre %s ouverte : connecte-toi à Patreon, la session sera récupérée "
                     "automatiquement." % exe.stem, "info")
        self._refresh_status()
        self.after(2500, self._login_poll)

    def _login_poll(self):
        sess = self.login
        if sess is None:
            return
        if not sess.alive():
            # Edge peut deleguer a une instance deja ouverte : on continue tant que le port repond
            pass

        def run():
            try:
                cookies = sess.patreon_cookies()
                self.ui_q.put(("login", (sess, cookies, None)))
            except Exception as e:
                self.ui_q.put(("login", (sess, None, e)))

        threading.Thread(target=run, daemon=True).start()

    def _login_result(self, sess, cookies, err):
        if sess is not self.login:
            return
        if err is not None:
            if not sess.alive():
                self.login = None
                self.btn_login.configure(state="normal")
                self._append("Fenêtre de connexion fermée avant la fin de la connexion.", "warn")
                self._refresh_status()
                return
            self.after(2000, self._login_poll)
            return
        if any(c.get("name") == "session_id" and c.get("value") for c in cookies):
            write_cookies_txt(cookies, LOGIN_COOKIES)
            self._append("Connecté à Patreon : session enregistrée.", "ok")
            self.login = None
            self.btn_login.configure(state="normal")
            self._refresh_status()
            threading.Thread(target=sess.close, daemon=True).start()
            self.lift()
            self.focus_force()
        else:
            self.after(2000, self._login_poll)

    def _login_forget(self):
        if not messagebox.askyesno(APP_TITLE, "Oublier la session Patreon enregistrée ?\n"
                                              "Il faudra te reconnecter avant le prochain téléchargement."):
            return
        try:
            LOGIN_COOKIES.unlink()
        except OSError:
            pass
        self._append("Session Patreon oubliée.", "dim")
        self._refresh_status()

    # ------------------------------------------------------------- helpers
    def _show_help(self):
        win = tk.Toplevel(self)
        win.title("Aide - " + APP_TITLE)
        win.configure(bg=CARD)
        win.geometry("720x680")
        win.transient(self)
        frame = ttk.Frame(win, style="Card.TFrame")
        frame.pack(fill="both", expand=True)
        txt = tk.Text(frame, wrap="word", relief="flat", bd=0, bg=CARD, fg=TEXT, padx=24, pady=18,
                      font=(self.font_family, 10), spacing3=2, cursor="arrow")
        sb = ttk.Scrollbar(frame, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)
        txt.tag_configure("h", font=(self.font_family, 12, "bold"), foreground=ACCENT,
                          spacing1=14, spacing3=4)
        txt.tag_configure("p", font=(self.font_family, 10), lmargin1=2, lmargin2=2, spacing3=2)
        for i, (title, body) in enumerate(HELP):
            txt.insert("end", ("\n" if i else "") + title + "\n", "h")
            txt.insert("end", body + "\n", "p")
        txt.configure(state="disabled")

    def _set_all(self, value):
        for k, v in self.vars.items():
            if k.startswith("cat_"):
                v.set(value)

    def _pick_cookies(self):
        p = filedialog.askopenfilename(title="Choisir cookies.txt",
                                       filetypes=[("Texte", "*.txt"), ("Tous", "*.*")])
        if p:
            self.vars["cookies"].set(p)

    def _pick_outdir(self):
        p = filedialog.askdirectory(title="Choisir le dossier de destination")
        if p:
            self.vars["outdir"].set(p)

    def _open_outdir(self):
        d = self.vars["outdir"].get()
        if not os.path.isdir(d):
            messagebox.showinfo(APP_TITLE, "Ce dossier n'existe pas encore.")
            return
        if sys.platform.startswith("win"):
            os.startfile(d)  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", d])
        else:
            subprocess.Popen(["xdg-open", d])

    def _append(self, text, tag=None):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", tag)
        if int(self.log.index("end-1c").split(".")[0]) > 5000:
            self.log.delete("1.0", "1000.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _check_gallery_dl(self):
        try:
            import gallery_dl.version as v

            self._append("Prêt. Moteur gallery-dl %s intégré." % v.__version__, "ok")
        except Exception:
            self._append("gallery-dl est introuvable (py -m pip install -U gallery-dl).", "err")

    # -------------------------------------------------------------- config
    def _load_config(self):
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return
        self.txt_urls.insert("1.0", cfg.get("urls", ""))
        vals = cfg.get("vars", {})
        # ancienne version : un cookies.txt etait renseigne -> on garde ce mode
        if "cookie_mode" not in vals and vals.get("cookies"):
            vals["cookie_mode"] = "file"
        for k, v in vals.items():
            if k in self.vars:
                try:
                    self.vars[k].set(v)
                except tk.TclError:
                    pass

    def _save_config(self):
        cfg = {"urls": self.txt_urls.get("1.0", "end").strip(),
               "vars": {k: v.get() for k, v in self.vars.items()}}
        try:
            CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    # ------------------------------------------------------------ download
    def _cookie_args(self):
        mode = self.vars["cookie_mode"].get()
        if mode == "login":
            return ["--cookies", str(LOGIN_COOKIES)] if LOGIN_COOKIES.is_file() else []
        if mode == "browser":
            return ["--cookies-from-browser",
                    "%s/.patreon.com" % BROWSERS.get(self.vars["browser"].get(), "firefox")]
        p = self.vars["cookies"].get().strip()
        return ["--cookies", p] if p and os.path.isfile(p) else []

    def _build_args(self, urls):
        outdir = self.vars["outdir"].get().strip()
        args = ["-d", outdir] + self._cookie_args()
        if self.vars["archive"].get():
            args += ["--download-archive", str(Path(outdir) / "archive.sqlite")]
        if self.vars["metadata"].get():
            args += ["--write-metadata"]
        sleep = self.vars["sleep"].get().strip()
        if sleep:
            args += ["--sleep", sleep]
        selected = [k for k in CATEGORIES if self.vars["cat_" + k].get()]
        flt = build_filter(selected, self.vars["cat_other"].get())
        if flt:
            args += ["--filter", flt]
        return args + urls

    def start(self):
        if self.running:
            return
        urls = [u for u in (normalize_url(s) for s in self.txt_urls.get("1.0", "end").splitlines()) if u]
        if not urls:
            messagebox.showwarning(APP_TITLE, "Ajoute au moins un créateur (adresse ou nom).")
            return
        if not self._cookie_args():
            msg = {"login": "Tu n'es pas connecté à Patreon (bouton « Se connecter… »).",
                   "file": "Aucun fichier cookies.txt valide."}.get(self.vars["cookie_mode"].get(), "")
            if not messagebox.askyesno(APP_TITLE, msg + "\n\nSans connexion, seuls les posts publics "
                                                        "seront téléchargés. Continuer quand même ?"):
                return
        selected = [k for k in CATEGORIES if self.vars["cat_" + k].get()]
        if not selected and not self.vars["cat_other"].get():
            messagebox.showwarning(APP_TITLE, "Coche au moins un type de contenu.")
            return
        outdir = self.vars["outdir"].get().strip()
        try:
            os.makedirs(outdir, exist_ok=True)
        except OSError as e:
            messagebox.showerror(APP_TITLE, "Impossible de créer le dossier :\n%s" % e)
            return

        self._save_config()
        self.stats = {"files": 0, "skipped": 0, "denied": 0, "errors": 0}
        self._update_stats()
        self._append("— Démarrage : %d créateur(s) —" % len(urls), "info")

        ctx = multiprocessing.get_context("spawn")
        self.q = ctx.Queue()
        self.proc = ctx.Process(target=_worker, args=(self._build_args(urls), self.q), daemon=True)
        self.proc.start()
        self.running = True
        self.stopped = False
        self.started_at = time.time()
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.lbl_state.configure(text="Téléchargement en cours…", fg=ACCENT)
        self.lbl_current.configure(text="Récupération de la liste des posts…")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self._tick()

    def _tick(self):
        if not self.running:
            return
        s = int(time.time() - self.started_at)
        self.lbl_time.configure(text="%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60))
        self.after(1000, self._tick)

    def stop(self):
        if self.proc and self.running:
            self.stopped = True
            try:
                self.proc.terminate()
            except Exception:
                pass
            self._append("— Arrêt demandé —", "warn")
            self._finish("arrêté")

    def _poll_queue(self):
        try:
            while True:
                kind, val = self.ui_q.get_nowait()
                if kind == "probe":
                    name, ok, msg = val
                    self.btn_probe.configure(state="normal")
                    if self.vars["cookie_mode"].get() == "browser":
                        self._set_pill(self.pill, "Session trouvée" if ok else "Échec", "ok" if ok else "err")
                    self._append("%s : %s" % (name, msg), "ok" if ok else "warn")
                elif kind == "login":
                    self._login_result(*val)
        except queue.Empty:
            pass

        if self.q is not None:
            try:
                while True:
                    kind, val = self.q.get_nowait()
                    if not self.running:
                        continue
                    if kind == "line":
                        self._handle_line(val)
                    else:
                        self._finish(val)
            except queue.Empty:
                pass
            if self.running and self.proc is not None and not self.proc.is_alive():
                # processus mort sans message de fin : on vide une derniere fois puis on conclut
                try:
                    while True:
                        kind, val = self.q.get_nowait()
                        if kind == "line":
                            self._handle_line(val)
                except queue.Empty:
                    pass
                self._finish(self.proc.exitcode)
        self.after(100, self._poll_queue)

    def _handle_line(self, line):
        if not line:
            return
        low = line.lower()
        if "not allowed to view" in low:
            self.stats["denied"] += 1
        elif "[error]" in low:
            self.stats["errors"] += 1
            self._append(line, "err")
        elif "[warning]" in low:
            self._append(line, "warn")
        elif line.startswith("# "):
            self.stats["skipped"] += 1
            self._append("déjà présent : " + line[2:], "dim")
        elif not line.startswith("["):
            self.stats["files"] += 1
            self._append(line, "ok")
            self.lbl_current.configure(text=os.path.basename(line))
        else:
            self._append(line)
        self._update_stats()

    def _update_stats(self):
        for k, lbl in self.tile_vals.items():
            lbl.configure(text=str(self.stats[k]))

    def _finish(self, code):
        if not self.running:
            return
        self.running = False
        self.progress.stop()
        self.progress.configure(mode="determinate", value=100 if code == 0 else 0)
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.lbl_current.configure(text="")
        if code == "arrêté":
            self.lbl_state.configure(text="Arrêté", fg=ORANGE)
        elif code == 0:
            self.lbl_state.configure(text="Terminé ✓", fg=GREEN)
        else:
            self.lbl_state.configure(text="Terminé avec des problèmes (code %s)" % code, fg=ORANGE)
        self._append("— Terminé (%s) —" % code, "ok" if code == 0 else "warn")
        if self.stats["denied"]:
            self._append(
                "%d posts refusés par Patreon : palier insuffisant, contenu à acheter à l'unité, "
                "ou session expirée / d'un autre compte." % self.stats["denied"], "warn")
        if not self.focus_displayof():
            self.bell()

    def _on_close(self):
        self._save_config()
        if self.running and self.proc:
            try:
                self.proc.terminate()
            except Exception:
                pass
        if self.login is not None:
            threading.Thread(target=self.login.close, daemon=True).start()
        self.destroy()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    enable_hidpi()
    App().mainloop()
