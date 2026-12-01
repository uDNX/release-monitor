#!/usr/bin/env python3
"""Monitor de Releases do GitHub — app de janela (tkinter, sem dependências).

Execute:  python monitor_releases_gui.py
Dica: renomeie para .pyw para abrir sem a janela preta do console.
"""

import copy
import ctypes
import json
import math
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from tkinter import messagebox, simpledialog

try:
    import winsound
except ImportError:
    winsound = None

CFG_PATH = Path.home() / ".release_monitor_gui.json"
API = "https://api.github.com/repos/{repo}/releases?per_page=15"
USER_API = "https://api.github.com/user"  # usado só para validar o token
TOKEN_HOSTS = {"api.github.com"}  # o token só é enviado para estes hosts
CRED_TARGET = "MonitorDeReleases:github-pat"  # nome da credencial no Windows Credential Manager
DEFAULT_CFG = {"repos": [], "interval": 10, "interval_value": 10, "interval_unit": "min",
               "prereleases": False, "sound": True, "notes_lang": "pt", "seen": {}}

# Tema escuro (estilo GitHub)
BG, CARD, CARD2, LINE = "#0d1117", "#161b22", "#21262d", "#30363d"
FG, MUTED, GREEN, BLUE, AMBER = "#e6edf3", "#8b949e", "#2ea043", "#388bfd", "#d29922"
FONT = "Segoe UI"


# ----------------------------------------------------------------- utilidades
def load_cfg():
    cfg = copy.deepcopy(DEFAULT_CFG)
    loaded = {}
    try:
        loaded = json.loads(CFG_PATH.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            cfg.update(loaded)
    except (OSError, json.JSONDecodeError):
        pass
    # Compatibilidade: versões anteriores salvavam o intervalo somente em minutos.
    if "interval_value" not in loaded:
        cfg["interval_value"] = cfg.get("interval", DEFAULT_CFG["interval"])
        cfg["interval_unit"] = "min"
    if cfg.get("interval_unit") not in ("sec", "min"):
        cfg["interval_unit"] = "min"
    try:
        cfg["interval_value"] = int(cfg.get("interval_value", 10))
    except (TypeError, ValueError):
        cfg["interval_value"] = 10
    return cfg


def save_cfg(cfg):
    # Segurança: o token vive só no Credential Manager; qualquer chave "token" é descartada ao gravar.
    cfg = {k: v for k, v in cfg.items() if "token" not in str(k).lower()}
    try:
        CFG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except OSError:
        pass


def normalize_repo(text):
    t = (text or "").strip()
    for p in ("https://", "http://"):
        if t.lower().startswith(p):
            t = t[len(p):]
    if t.lower().startswith("www."):
        t = t[4:]
    if t.lower().startswith("github.com/"):
        t = t[len("github.com/"):]
    t = t.strip("/")
    if t.endswith(".git"):
        t = t[:-4]
    parts = [p for p in t.split("/") if p]
    return f"{parts[0]}/{parts[1]}" if len(parts) >= 2 else None


def fmt_date(iso):
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone().strftime("%d/%m/%Y %H:%M")
    except (ValueError, AttributeError):
        return iso or "?"


def ago(iso):
    try:
        s = (datetime.now(timezone.utc) - datetime.fromisoformat(iso.replace("Z", "+00:00"))).total_seconds()
    except (ValueError, AttributeError):
        return ""
    if s < 90:
        return "agora mesmo"
    if s < 3600:
        return f"há {int(s // 60)} min"
    if s < 86400:
        return f"há {int(s // 3600)} h"
    return f"há {int(s // 86400)} d"


# ---------------------------------------------- autenticação (GitHub PAT)
class CredentialError(Exception):
    """Falha ao acessar o Windows Credential Manager. A mensagem nunca contém o token."""


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]


class _CREDENTIALW(ctypes.Structure):  # CREDENTIALW da API do Windows (80 bytes em 64 bits)
    _fields_ = [("Flags", ctypes.c_uint32), ("Type", ctypes.c_uint32), ("TargetName", ctypes.c_wchar_p),
                ("Comment", ctypes.c_wchar_p), ("LastWritten", _FILETIME), ("CredentialBlobSize", ctypes.c_uint32),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", ctypes.c_uint32),
                ("AttributeCount", ctypes.c_uint32), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", ctypes.c_wchar_p), ("UserName", ctypes.c_wchar_p)]


class WindowsCredentialStore:
    """Guarda o token no Gerenciador de Credenciais do Windows, no cofre do usuário atual.
    Usa só ctypes + advapi32 (nenhuma dependência extra). Fora do Windows fica indisponível."""

    CRED_TYPE_GENERIC, CRED_PERSIST_LOCAL_MACHINE = 1, 2
    ERROR_NOT_FOUND, MAX_BLOB = 1168, 2560  # CRED_MAX_CREDENTIAL_BLOB_SIZE

    def __init__(self, target=CRED_TARGET):
        self.target = target
        self.available = os.name == "nt"
        if self.available:
            dll = ctypes.WinDLL("advapi32", use_last_error=True)
            ptr = ctypes.POINTER(_CREDENTIALW)
            dll.CredWriteW.argtypes, dll.CredWriteW.restype = [ptr, ctypes.c_uint32], ctypes.c_int
            dll.CredReadW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ptr)]
            dll.CredReadW.restype = ctypes.c_int
            dll.CredDeleteW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32]
            dll.CredDeleteW.restype = ctypes.c_int
            dll.CredFree.argtypes, dll.CredFree.restype = [ctypes.c_void_p], None
            self._dll = dll

    def read(self):
        """Devolve o token salvo ou None se não houver."""
        if not self.available:
            return None
        ptr = ctypes.POINTER(_CREDENTIALW)()
        if not self._dll.CredReadW(self.target, self.CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
            err = ctypes.get_last_error()
            if err == self.ERROR_NOT_FOUND:
                return None
            raise CredentialError(f"Não foi possível ler o Credential Manager (erro {err}).")
        try:
            cred = ptr.contents
            raw = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize) if cred.CredentialBlobSize else b""
            return raw.decode("utf-16-le").strip() or None
        except UnicodeDecodeError:
            raise CredentialError("A credencial salva está corrompida; remova-a e salve de novo.") from None
        finally:
            self._dll.CredFree(ptr)

    def write(self, token):
        """Grava (ou substitui) o token."""
        if not self.available:
            raise CredentialError("O Credential Manager só está disponível no Windows.")
        blob = token.encode("utf-16-le")
        if not blob or len(blob) > self.MAX_BLOB:
            raise CredentialError("Token vazio ou grande demais para o Credential Manager.")
        buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        cred = _CREDENTIALW()
        cred.Type, cred.Persist = self.CRED_TYPE_GENERIC, self.CRED_PERSIST_LOCAL_MACHINE
        cred.TargetName = self.target
        cred.UserName = os.environ.get("USERNAME") or "github-pat"
        cred.Comment = "Token do GitHub (Monitor de Releases)"
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
        ok = self._dll.CredWriteW(ctypes.byref(cred), 0)
        err = ctypes.get_last_error()
        ctypes.memset(buf, 0, len(blob))  # apaga a cópia do token no buffer
        if not ok:
            raise CredentialError(f"Não foi possível gravar no Credential Manager (erro {err}).")

    def delete(self):
        """Remove o token salvo. Devolve True se existia."""
        if not self.available:
            raise CredentialError("O Credential Manager só está disponível no Windows.")
        if self._dll.CredDeleteW(self.target, self.CRED_TYPE_GENERIC, 0):
            return True
        err = ctypes.get_last_error()
        if err == self.ERROR_NOT_FOUND:
            return False
        raise CredentialError(f"Não foi possível remover do Credential Manager (erro {err}).")


def resolve_token(store, environ=None):
    """Prioridade: 1) Credential Manager, 2) variável GITHUB_TOKEN, 3) sem autenticação.
    Devolve (token, origem); origem é 'credential_manager', 'env' ou None."""
    try:
        token = store.read() if store else None
    except CredentialError:
        token = None
    if token:
        return token, "credential_manager"
    token = ((os.environ if environ is None else environ).get("GITHUB_TOKEN") or "").strip()
    return (token, "env") if token else (None, None)


_TOKEN_RE = re.compile(r"github_pat_[A-Za-z0-9_]{10,}|gh[pousr]_[A-Za-z0-9]{10,}|(?i:bearer)\s+[A-Za-z0-9._\-]{8,}")


def redact(text, *secrets):
    """Tira tokens de qualquer texto que vá para a interface."""
    text = str(text)
    for secret in secrets:
        if secret and len(secret) >= 4:
            text = text.replace(secret, "***")
    return _TOKEN_RE.sub("***", text)


class GitHubError(RuntimeError):
    """Erro da API. kind: auth | rate_limit | forbidden | not_found | http | network."""

    def __init__(self, kind, message, rate=None, wait_until=None):
        super().__init__(message)
        self.kind, self.rate, self.wait_until = kind, rate or {}, wait_until


def parse_rate(headers):
    """Lê X-RateLimit-Limit / -Remaining / -Reset (qualquer um pode faltar)."""
    def num(name):
        try:
            return int(headers.get(name))
        except (TypeError, ValueError):
            return None
    return {"limit": num("X-RateLimit-Limit"), "remaining": num("X-RateLimit-Remaining"), "reset": num("X-RateLimit-Reset")}


def fmt_clock(epoch):
    return datetime.fromtimestamp(epoch).strftime("%H:%M")


def _origin(url):
    u = urllib.parse.urlsplit(url)
    return (u.scheme, u.hostname, u.port or {"https": 443, "http": 80}.get(u.scheme))


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Não repassa o Authorization quando o redirecionamento muda de origem (esquema, host ou porta)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and _origin(req.full_url) != _origin(newurl):
            for bag in (new.headers, new.unredirected_hdrs):
                for key in [k for k in bag if k.lower() == "authorization"]:
                    del bag[key]
        return new


_OPENER = urllib.request.build_opener(_SafeRedirect)


def _request(url, token=None, etag=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "release-monitor-gui"}
    if token and urllib.parse.urlsplit(url).hostname in TOKEN_HOSTS:
        headers["Authorization"] = f"Bearer {token}"
    if etag:
        headers["If-None-Match"] = etag
    return urllib.request.Request(url, headers=headers)


def _github_error(e, repo, token):
    """Converte um HTTPError em GitHubError (mensagem em português, sem expor o token)."""
    rate = parse_rate(e.headers)
    try:
        retry = int(e.headers.get("Retry-After"))
    except (TypeError, ValueError):
        retry = None
    if e.code == 401:
        msg = ("Token do GitHub inválido, expirado ou sem autorização (HTTP 401). "
               "Abra ⚙ Configurações para trocá-lo." if token else "O GitHub exigiu autenticação (HTTP 401).")
        return GitHubError("auth", msg, rate)
    if e.code in (403, 429):
        try:
            body = e.read(2048).decode("utf-8", "replace").lower()
        except Exception:  # noqa: BLE001
            body = ""
        if e.code == 429 or retry is not None or rate.get("remaining") == 0 or "rate limit" in body:
            wait = None
            if retry is not None:
                wait, when = time.time() + retry, f"tente de novo em {retry} s"
            elif rate.get("reset"):
                wait, when = rate["reset"] + 1, f"volta às {fmt_clock(rate['reset'])}"
            else:
                when = "tente mais tarde"
            tip = "" if token else " Configure um token em ⚙ Configurações para aumentar o limite."
            return GitHubError("rate_limit", f"Limite de requisições da API do GitHub atingido; {when}.{tip}", rate, wait)
        extra = " O token pode não ter acesso a este repositório (ou exigir autorização SSO)." if token else ""
        return GitHubError("forbidden", f"Acesso negado a '{repo}' (HTTP 403).{extra}", rate)
    if e.code == 404:
        what = "não encontrado (ou o token não tem acesso a ele)" if token else "não encontrado (ou é privado)"
        return GitHubError("not_found", f"'{repo}' {what}.", rate)
    return GitHubError("http", f"Erro HTTP {e.code} em '{repo}'.", rate)


def fetch_releases(repo, etag=None, token=None):
    """Consulta os releases. Devolve (lista | None se 304, etag, limites da API)."""
    url = API.format(repo=repo)
    try:
        with _OPENER.open(_request(url, token, etag), timeout=20) as r:
            return json.loads(r.read()), r.headers.get("ETag"), parse_rate(r.headers)
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None, etag, parse_rate(e.headers)
        raise _github_error(e, repo, token) from None
    except urllib.error.URLError as e:
        raise GitHubError("network", redact(f"Sem conexão: {e.reason}", token)) from None


def validate_github_token(token):
    """Testa o token em GET /user. Devolve {ok, login, rate, kind, message}.
    kind: None (válido) | 'auth' (recusado) | 'rate_limit' / 'forbidden' / 'network' / 'http' (inconclusivo)."""
    token = (token or "").strip()
    bad = {"ok": False, "login": None, "rate": {}}
    if not token:
        return {**bad, "kind": "auth", "message": "Nenhum token informado."}
    if urllib.parse.urlsplit(USER_API).hostname not in TOKEN_HOSTS:
        return {**bad, "kind": "http", "message": "Endereço de validação não permitido."}
    try:
        with _OPENER.open(_request(USER_API, token), timeout=20) as r:
            body = json.loads(r.read())
            return {"ok": True, "login": body.get("login"), "rate": parse_rate(r.headers), "kind": None, "message": ""}
    except urllib.error.HTTPError as e:
        err = _github_error(e, "validação", token)
        msg = "Token inválido, expirado ou sem autorização (HTTP 401)." if err.kind == "auth" else str(err)
        return {**bad, "rate": err.rate, "kind": err.kind, "message": redact(msg, token)}
    except urllib.error.URLError as e:
        return {**bad, "kind": "network", "message": redact(f"Sem conexão: {e.reason}", token)}
    except (ValueError, OSError) as e:
        return {**bad, "kind": "http", "message": f"Resposta inesperada do GitHub ({e.__class__.__name__})."}


def _translate_chunk(text):
    qs = urllib.parse.urlencode({"client": "gtx", "sl": "auto", "tl": "pt-BR", "dt": "t", "q": text})
    req = urllib.request.Request(f"https://translate.googleapis.com/translate_a/single?{qs}",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read())
    return "".join(seg[0] for seg in data[0] if seg and seg[0])


def translate_notes(body, limit=1200):
    """Traduz para PT-BR linha a linha em blocos; blocos de código ficam como estão."""
    out, buf, size, in_code = [], [], 0, False

    def flush():
        nonlocal buf, size
        if buf and "\n".join(buf).strip():
            out.append(_translate_chunk("\n".join(buf)).rstrip("\n"))
        elif buf:
            out.extend(buf)
        buf, size = [], 0

    for line in body.splitlines():
        if line.strip().startswith("```"):
            flush()
            in_code = not in_code
            out.append(line)
        elif in_code:
            out.append(line)
        else:
            if size + len(line) > limit:
                flush()
            buf.append(line)
            size += len(line) + 1
    flush()
    return "\n".join(out)


# ------------------------------------------------------ abertura animada
def clamp(x):
    return max(0.0, min(1.0, x))


def ease_out(x):
    return 1 - (1 - x) ** 3


def ease_back(x):  # com leve "pulinho" no final
    c1 = 1.70158
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


def mix(a, b, t):
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(pa[i] + (pb[i] - pa[i]) * clamp(t)) for i in range(3))


class Splash:
    W, H, DURATION = 520, 340, 3.3

    def __init__(self, root, on_done):
        self.on_done = on_done
        self.k = max(1.0, root.winfo_fpixels("1i") / 96)  # escala para telas de alta resolução
        self.w, self.h = int(self.W * self.k), int(self.H * self.k)
        t = self.top = tk.Toplevel(root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.geometry(f"{self.w}x{self.h}+{(t.winfo_screenwidth() - self.w) // 2}+{(t.winfo_screenheight() - self.h) // 2}")
        try:
            t.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        self.c = tk.Canvas(t, width=self.w, height=self.h, bg=BG, highlightthickness=1, highlightbackground=LINE)
        self.c.pack()
        self.t0 = time.time()
        self.frame()

    def cube(self, cx, cy, s):
        if s <= 0:
            return
        h = s * 0.866
        top, ur, lr, bot = (cx, cy - s), (cx + h, cy - s / 2), (cx + h, cy + s / 2), (cx, cy + s)
        ll, ul, ce = (cx - h, cy + s / 2), (cx - h, cy - s / 2), (cx, cy)
        for pts, col in (((top, ur, ce, ul), "#96baff"), ((ul, ce, bot, ll), "#4a7ae8"), ((ce, ur, lr, bot), "#2c53bd")):
            self.c.create_polygon(*[v for pt in pts for v in pt], fill=col, outline=BG, width=max(1, int(2 * self.k)))

    def frame(self):
        t, D, k, c = time.time() - self.t0, self.DURATION, self.k, self.c
        if t >= D:
            self.top.destroy()
            self.on_done()
            return
        try:  # surge e some suavemente
            self.top.attributes("-alpha", clamp(min(t / 0.35, (D - t) / 0.35)))
        except tk.TclError:
            pass
        c.delete("all")
        cx, cy = self.w / 2, 128 * k
        for r, f in ((150, .10), (115, .16), (85, .24)):  # brilho de fundo
            c.create_oval(cx - r * k, cy - r * k, cx + r * k, cy + r * k, fill=mix(BG, BLUE, f * clamp(t / 0.8)), outline="")
        if t > 0.6:  # anéis de pulso
            for i in range(2):
                ph = ((t - 0.6) * 0.9 + i * 0.5) % 1
                r = (62 + ph * 100) * k
                c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=mix(BLUE, BG, ph), width=max(1, int(2 * k)))
        bob = math.sin((t - 0.9) * 3.2) * 3 * k if t > 0.9 else 0  # cubo entra com pulinho e flutua
        self.cube(cx, cy + bob, 56 * k * ease_back(clamp((t - 0.15) / 0.75)))
        q = ease_back(clamp((t - 1.1) / 0.45))  # selo verde de "novo"
        if q > 0:
            bx, by, br = cx + 54 * k, cy - 46 * k + bob, 17 * k * q
            c.create_oval(bx - br - 4 * k, by - br - 4 * k, bx + br + 4 * k, by + br + 4 * k, fill=BG, outline="")
            c.create_oval(bx - br, by - br, bx + br, by + br, fill="#2ecc71", outline="")
            c.create_line(bx - .5 * br, by + .05 * br, bx - .12 * br, by + .45 * br, bx + .55 * br, by - .4 * br,
                          fill="white", width=max(2, int(3 * k * q)), capstyle="round", joinstyle="round")
        a = clamp((t - 1.0) / 0.6)
        c.create_text(cx, 232 * k + 10 * k * (1 - ease_out(a)), text="Monitor de Releases",
                      fill=mix(BG, FG, a), font=(FONT, 20, "bold"))
        c.create_text(cx, 262 * k, text="Acompanhe cada novo release do GitHub",
                      fill=mix(BG, MUTED, (t - 1.4) / 0.6), font=(FONT, 10))
        x0, x1, y = 70 * k, self.w - 70 * k, self.h - 46 * k  # barra de progresso
        prog = ease_out(clamp(t / (D - 0.35)))
        c.create_line(x0, y, x1, y, fill=LINE, width=4 * k, capstyle="round")
        if prog > 0.01:
            c.create_line(x0, y, x0 + (x1 - x0) * prog, y, fill=BLUE, width=4 * k, capstyle="round")
        label = "Iniciando…" if prog < .3 else "Conectando ao GitHub…" if prog < .65 else "Buscando releases…" if prog < .95 else "Tudo pronto!"
        c.create_text(cx, self.h - 24 * k, text=label, fill=MUTED, font=(FONT, 9))
        self.top.after(16, self.frame)


def set_app_icon(root):
    try:
        root._icons = [tk.PhotoImage(data=d) for d in ICON_PNGS_B64]  # guarda referência
        root.iconphoto(True, *root._icons)
    except tk.TclError:
        pass


# ------------------------------------------------------------ widgets simples
def button(parent, text, cmd, kind="ghost"):
    bg, hover = (BLUE, "#1f6feb") if kind == "primary" else (CARD2, LINE)
    b = tk.Button(parent, text=text, command=cmd, bg=bg, fg="#ffffff" if kind == "primary" else FG,
                  activebackground=hover, activeforeground="#ffffff", relief="flat", bd=0, padx=14, pady=7,
                  font=(FONT, 10, "bold"), cursor="hand2", disabledforeground=MUTED)
    b.bind("<Enter>", lambda e: b["state"] == "normal" and b.config(bg=hover))
    b.bind("<Leave>", lambda e: b.config(bg=bg))
    return b


def card(parent):
    return tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightcolor=LINE, highlightthickness=1)


# ------------------------------------------------------------------ aplicação
class SettingsWindow:
    """Janela de configurações: autenticação no GitHub com Personal Access Token (PAT)."""

    SOURCES = {"credential_manager": "Credential Manager do Windows", "env": "Variável de ambiente GITHUB_TOKEN"}

    def __init__(self, app):
        self.app, self.busy, self.q = app, False, queue.Queue()
        t = self.top = tk.Toplevel(app.root)
        t.title("Configurações")
        t.configure(bg=BG)
        t.resizable(False, False)
        t.transient(app.root)
        t.protocol("WM_DELETE_WINDOW", self.close)
        t.bind("<Escape>", lambda e: self.close())

        body = tk.Frame(t, bg=BG)
        body.pack(fill="both", expand=True, padx=22, pady=18)
        tk.Label(body, text="🔑  Autenticação no GitHub", bg=BG, fg=FG, font=(FONT, 15, "bold")).pack(anchor="w")
        tk.Label(body, bg=BG, fg=MUTED, font=(FONT, 10), wraplength=480, justify="left",
                 text="Um Personal Access Token (PAT) aumenta o limite de requisições e permite acompanhar "
                      "repositórios privados. Para repositórios públicos ele não precisa de nenhuma permissão."
                 ).pack(anchor="w", pady=(2, 12))

        box = card(body)
        box.pack(fill="x")
        inner = tk.Frame(box, bg=CARD)
        inner.pack(fill="x", padx=16, pady=12)
        self.vars = {k: tk.StringVar() for k in ("source", "account", "status", "quota")}
        for key, label in (("source", "Origem do token"), ("account", "Conta"), ("status", "Status"),
                           ("quota", "Limite de requisições")):
            row = tk.Frame(inner, bg=CARD)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=label, bg=CARD, fg=MUTED, font=(FONT, 10), width=18, anchor="w").pack(side="left")
            tk.Label(row, textvariable=self.vars[key], bg=CARD, fg=FG, font=(FONT, 10, "bold"), anchor="w",
                     justify="left", wraplength=270).pack(side="left")

        tk.Label(body, text="Token", bg=BG, fg=MUTED, font=(FONT, 10)).pack(anchor="w", pady=(14, 4))
        erow = tk.Frame(body, bg=BG)
        erow.pack(fill="x")
        self.token_var = tk.StringVar()
        self.entry = tk.Entry(erow, textvariable=self.token_var, show="•", bg=CARD2, fg=FG, insertbackground=FG,
                              relief="flat", highlightthickness=1, highlightbackground=LINE, highlightcolor=BLUE,
                              font=(FONT, 11))
        self.entry.pack(side="left", fill="x", expand=True, ipady=6)
        self.entry.bind("<Return>", lambda e: self.on_save())
        self.show_var = tk.BooleanVar(value=False)
        tk.Checkbutton(erow, text="mostrar", variable=self.show_var, command=self.toggle_show, bg=BG, fg=FG,
                       selectcolor=CARD2, activebackground=BG, activeforeground=FG, bd=0, highlightthickness=0,
                       font=(FONT, 10)).pack(side="left", padx=(10, 0))
        self.msg = tk.Label(body, bg=BG, fg=MUTED, font=(FONT, 10), wraplength=480, justify="left", anchor="w")
        self.msg.pack(fill="x", pady=(10, 0))

        brow = tk.Frame(body, bg=BG)
        brow.pack(fill="x", pady=(14, 0))
        self.save_btn = button(brow, "Salvar token", self.on_save, "primary")
        self.save_btn.pack(side="left")
        self.val_btn = button(brow, "Validar", self.on_validate)
        self.val_btn.pack(side="left", padx=8)
        self.del_btn = button(brow, "Remover token", self.on_remove)
        self.del_btn.pack(side="left")
        button(brow, "Fechar", self.close).pack(side="right")
        tk.Label(body, bg=BG, fg=MUTED, font=(FONT, 9), wraplength=480, justify="left",
                 text="O token fica guardado no Gerenciador de Credenciais do Windows, vinculado ao seu usuário. "
                      "Nunca é gravado em arquivo de configuração."
                 ).pack(anchor="w", pady=(14, 0))

        self.refresh()
        t.update_idletasks()
        r = app.root
        t.geometry(f"+{r.winfo_rootx() + max(0, (r.winfo_width() - t.winfo_width()) // 2)}"
                   f"+{r.winfo_rooty() + 60}")
        try:
            t.wait_visibility()
            t.grab_set()
        except tk.TclError:
            pass
        self.entry.focus_set()

    # ---------------------------------------------------------------- estado
    def toggle_show(self):
        self.entry.config(show="" if self.show_var.get() else "•")

    def set_msg(self, text, kind="info"):
        self.msg.config(text=text, fg={"ok": "#56d364", "err": "#ff7b72", "warn": AMBER}.get(kind, MUTED))

    def refresh(self):
        app, v = self.app, self.vars
        v["source"].set(self.SOURCES.get(app.token_source, "Nenhum (sem autenticação)"))
        v["account"].set(app.auth_login or "—")
        if app.auth_blocked:
            v["status"].set("⚠ Token recusado pelo GitHub (HTTP 401)")
        elif app.token_source and app.auth_login:
            v["status"].set("✓ Autenticado")
        elif app.token_source:
            v["status"].set("Em uso (ainda não validado)")
        else:
            v["status"].set("Sem autenticação")
        r = app.rate
        if r and r.get("limit") is not None and r.get("remaining") is not None:
            when = f" · reinicia às {fmt_clock(r['reset'])}" if r.get("reset") else ""
            v["quota"].set(f"restam {r['remaining']} de {r['limit']}{when}")
        else:
            v["quota"].set("ainda não consultado")
        if not app.creds.available:
            self.set_msg("O Credential Manager só está disponível no Windows: não é possível salvar o token aqui.", "warn")
        try:
            app.creds.read()
        except CredentialError as e:  # o Windows negou a leitura: o app seguiu para as outras fontes, e isso precisa aparecer
            self.set_msg(f"⚠ {e} Usando outra fonte de autenticação.", "err")
        self.save_btn.config(text="Substituir token" if app.token_source == "credential_manager" else "Salvar token")
        self.apply_states()

    def apply_states(self):
        idle = "disabled" if self.busy else "normal"
        self.save_btn.config(state=idle if self.app.creds.available else "disabled")
        self.val_btn.config(state=idle)
        self.del_btn.config(state=idle if self.app.token_source == "credential_manager" else "disabled")

    # ---------------------------------------------------------------- validação (em thread)
    def run_validation(self, token, then):
        if self.busy:
            return
        self.busy = True
        self.apply_states()
        self.set_msg("Validando com o GitHub…")
        threading.Thread(target=lambda: self.q.put((token, then, validate_github_token(token))), daemon=True).start()
        self.top.after(100, self.poll)

    def poll(self):
        if not self.top.winfo_exists():
            return
        try:
            token, then, result = self.q.get_nowait()
        except queue.Empty:
            self.top.after(100, self.poll)
            return
        self.busy = False
        self.apply_states()
        self.app.note_rate(result.get("rate"))
        then(token, result)

    def on_validate(self):
        typed = self.token_var.get().strip()
        token = typed or self.app.token
        if not token:
            self.set_msg("Cole um token no campo acima (ou configure um) para validar.", "warn")
            return
        self.run_validation(token, lambda tok, r: self.after_validate(r, bool(typed)))

    def after_validate(self, r, typed):
        if r["ok"]:
            if not typed:
                self.app.auth_login = r["login"]
            self.set_msg(f"✓ Token válido — conta {r['login']}." + ("" if typed else " (token em uso)"), "ok")
        elif r["kind"] == "auth":
            self.set_msg(f"✗ O GitHub recusou o token: {r['message']}", "err")
        else:
            self.set_msg(f"Não foi possível validar agora: {r['message']}", "warn")
        self.refresh()

    # ---------------------------------------------------------------- salvar / remover
    def on_save(self):
        token = self.token_var.get().strip()
        if not token:
            self.set_msg("Cole o token no campo acima.", "warn")
        elif self.app.creds.available:
            self.run_validation(token, self.after_save_validation)

    def after_save_validation(self, token, r):
        if r["ok"]:
            self.store(token, r["login"])
            return
        why = "O GitHub recusou este token." if r["kind"] == "auth" else "Não foi possível validar o token agora."
        if messagebox.askyesno("Salvar mesmo assim?", f"{why}\n\n{r['message']}\n\nDeseja salvar mesmo assim?",
                               parent=self.top):
            self.store(token, None)
        else:
            self.set_msg(f"Token não salvo. {r['message']}", "warn")
            self.refresh()

    def store(self, token, login):
        try:
            self.app.creds.write(token)
        except CredentialError as e:
            self.set_msg(redact(e, token), "err")
            return
        self.token_var.set("")
        self.app.on_token_changed(login)
        self.refresh()
        self.set_msg("✓ Token salvo no Credential Manager" +
                     (f" — autenticado como {login}." if login else " (sem validação)."), "ok")

    def on_remove(self):
        if self.app.token_source != "credential_manager":
            self.set_msg("Não há token salvo no Credential Manager.", "warn")
            return
        if not messagebox.askyesno("Remover token", "Remover o token salvo no Credential Manager?\n\n"
                                   "O app voltará a usar a variável GITHUB_TOKEN (se existir) ou funcionará "
                                   "sem autenticação.", parent=self.top):
            return
        try:
            self.app.creds.delete()
        except CredentialError as e:
            self.set_msg(str(e), "err")
            return
        self.app.on_token_changed()
        self.refresh()
        self.set_msg("Token removido.", "ok")

    def close(self):
        self.token_var.set("")
        self.app.settings_win = None
        self.top.destroy()


class App:
    TITLE = "Monitor de Releases"

    def __init__(self, root, creds=None):
        self.root = root
        self.cfg = load_cfg()
        self.creds = creds if creds is not None else WindowsCredentialStore()
        self.token, self.token_source = resolve_token(self.creds)  # nunca vai para o JSON de configuração
        self.auth_login = None  # conta do token, depois de validado
        self.auth_blocked = False  # 401: sem checagens automáticas até o token mudar
        self.rate_block_until = 0.0  # limite da API atingido: sem checagens até esta hora
        self.rate = None  # últimos limites vistos (limit/remaining/reset)
        self.settings_win = None
        self._recheck = False
        self.data = {}  # repo -> lista de releases
        self.new_keys = set()
        self.trans = {}  # (repo, tag) -> {'state': 'loading'|'ok'|'err', 'text': str}
        self.etags, self.errors = {}, {}
        self.sel_repo = self.cfg["repos"][0] if self.cfg["repos"] else None
        self.sel_card = 0
        self.running, self.busy = True, False
        self.next_check, self.last_check = 0.0, None
        self.q = queue.Queue()

        root.title(self.TITLE)
        root.configure(bg=BG)
        root.geometry("880x780")
        root.minsize(780, 700)
        self.build()
        self.render()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<FocusIn>", lambda e: root.title(self.TITLE))
        root.after(200, self.poll_queue)
        root.after(1000, self.tick)

    # ------------------------------------------------------------- interface
    def build(self):
        r = self.root
        # Cabeçalho
        head = tk.Frame(r, bg=BG)
        head.pack(fill="x", padx=22, pady=(18, 6))
        left = tk.Frame(head, bg=BG)
        left.pack(side="left")
        tk.Label(left, text="📦  Monitor de Releases", bg=BG, fg=FG, font=(FONT, 18, "bold")).pack(anchor="w")
        self.sub = tk.StringVar()
        tk.Label(left, textvariable=self.sub, bg=BG, fg=MUTED, font=(FONT, 10)).pack(anchor="w")
        right = tk.Frame(head, bg=BG)
        right.pack(side="right")
        self.pill = tk.Label(right, font=(FONT, 10, "bold"), padx=12, pady=5)
        self.pill.pack(side="left", padx=(0, 10))
        button(right, "↻  Verificar agora", self.check_now).pack(side="left")
        button(right, "⚙  Configurações", self.open_settings).pack(side="left", padx=(10, 0))

        # Repositórios (abas)
        self.chips = tk.Frame(r, bg=BG)
        self.chips.pack(fill="x", padx=22, pady=(6, 12))

        # Cartões: última e penúltima versão
        row = tk.Frame(r, bg=BG)
        row.pack(fill="x", padx=22)
        row.columnconfigure(0, weight=3, uniform="c")
        row.columnconfigure(1, weight=2, uniform="c")
        self.cards = [self.make_card(row, 0, "ÚLTIMA VERSÃO", 28), self.make_card(row, 1, "PENÚLTIMA VERSÃO", 20)]

        # Notas
        nf = card(r)
        nf.pack(fill="both", expand=True, padx=22, pady=12)
        nh = tk.Frame(nf, bg=CARD)
        nh.pack(fill="x", padx=16, pady=(12, 4))
        self.notes_title = tk.Label(nh, bg=CARD, fg=FG, font=(FONT, 11, "bold"), anchor="w")
        self.notes_title.pack(side="left")
        self.lang_chips = {}
        for code, label in (("pt", "🇧🇷  Português (BR)"), ("orig", "🌐  Original")):  # empilha da direita p/ esquerda
            chip = tk.Label(nh, text=label, font=(FONT, 9, "bold"), padx=10, pady=4, cursor="hand2")
            chip.pack(side="right", padx=(6, 0))
            chip.bind("<Button-1>", lambda e, c=code: self.set_lang(c))
            self.lang_chips[code] = chip
        self.notes_hint = tk.Label(nh, bg=CARD, fg=MUTED, font=(FONT, 9))
        self.notes_hint.pack(side="right", padx=(0, 10))
        self.notes = tk.Text(nf, bg=CARD, fg=FG, wrap="word", relief="flat", bd=0, font=(FONT, 10), padx=16,
                             pady=4, height=8, state="disabled", highlightthickness=0, spacing3=3)
        self.notes.pack(fill="both", expand=True, pady=(0, 12))

        # Rodapé: configurações discretas
        foot = tk.Frame(r, bg=BG)
        foot.pack(fill="x", padx=22, pady=(0, 16))
        self.toggle = button(foot, "⏸  Pausar", self.toggle_running)
        self.toggle.pack(side="left")
        tk.Label(foot, text="Verificar a cada", bg=BG, fg=MUTED, font=(FONT, 10)).pack(side="left", padx=(16, 6))
        self.interval_var = tk.IntVar(value=int(self.cfg.get("interval_value", self.cfg["interval"])))
        self.interval_unit_var = tk.StringVar(value="segundos" if self.cfg.get("interval_unit") == "sec" else "minutos")
        sp = tk.Spinbox(foot, from_=1, to=3600, width=5, textvariable=self.interval_var, command=self.on_options,
                        bg=CARD2, fg=FG, buttonbackground=CARD2, relief="flat", insertbackground=FG,
                        highlightthickness=1, highlightbackground=LINE, font=(FONT, 10))
        sp.pack(side="left")
        sp.bind("<FocusOut>", lambda e: self.on_options())
        sp.bind("<Return>", lambda e: self.on_options())
        unit = tk.OptionMenu(foot, self.interval_unit_var, "segundos", "minutos", command=lambda _v: self.on_options())
        unit.config(bg=CARD2, fg=FG, activebackground=CARD2, activeforeground=FG,
                    highlightthickness=1, highlightbackground=LINE, relief="flat", bd=0, font=(FONT, 9))
        unit["menu"].config(bg=CARD2, fg=FG, activebackground=BLUE, activeforeground="white")
        unit.pack(side="left", padx=(6, 14))
        self.pre_var = tk.BooleanVar(value=self.cfg["prereleases"])
        self.sound_var = tk.BooleanVar(value=self.cfg["sound"])
        for text, var in (("Incluir pré-releases", self.pre_var), ("Som ao avisar", self.sound_var)):
            tk.Checkbutton(foot, text=text, variable=var, command=self.on_options, bg=BG, fg=FG, selectcolor=CARD2,
                           activebackground=BG, activeforeground=FG, bd=0, highlightthickness=0,
                           font=(FONT, 10)).pack(side="left", padx=(0, 10))
        button(foot, "Remover repositório", self.remove_repo).pack(side="right")

    def make_card(self, parent, i, title, size):
        f = card(parent)
        f.grid(row=0, column=i, sticky="nsew", padx=(0, 10) if i == 0 else 0)
        inner = tk.Frame(f, bg=CARD)
        inner.pack(fill="both", expand=True, padx=16, pady=14)
        top = tk.Frame(inner, bg=CARD)
        top.pack(fill="x")
        tk.Label(top, text=title, bg=CARD, fg=MUTED, font=(FONT, 9, "bold")).pack(side="left")
        badge = tk.Label(top, text="NOVO", bg=GREEN, fg="white", font=(FONT, 8, "bold"), padx=7)
        tag = tk.Label(inner, bg=CARD, fg=FG, font=(FONT, size, "bold"), anchor="w")
        tag.pack(fill="x", pady=(6, 0))
        name = tk.Label(inner, bg=CARD, fg=MUTED, font=(FONT, 10), anchor="w", justify="left", wraplength=330)
        name.pack(fill="x")
        meta = tk.Label(inner, bg=CARD, fg=MUTED, font=(FONT, 10), anchor="w")
        meta.pack(fill="x", pady=(2, 12))
        btn = button(inner, "Abrir release  ↗", lambda: self.open_card(i), "primary" if i == 0 else "ghost")
        btn.pack(anchor="w")
        for w in (f, inner, top, tag, name, meta):
            w.bind("<Button-1>", lambda e, i=i: self.select_card(i))
        return {"frame": f, "badge": badge, "tag": tag, "name": name, "meta": meta, "btn": btn}

    # --------------------------------------------------------------- exibição
    def current_list(self):
        lst = self.data.get(self.sel_repo, [])
        if not self.pre_var.get():
            lst = [x for x in lst if not x.get("prerelease")]
        return sorted(lst, key=lambda x: x.get("published_at") or "", reverse=True)

    def refresh_chips(self):
        for w in self.chips.winfo_children():
            w.destroy()
        for repo in self.cfg["repos"]:
            on = repo == self.sel_repo
            lb = tk.Label(self.chips, text=repo, bg=BLUE if on else CARD2, fg="#ffffff" if on else FG,
                          font=(FONT, 10, "bold"), padx=12, pady=6, cursor="hand2")
            lb.pack(side="left", padx=(0, 6))
            lb.bind("<Button-1>", lambda e, rp=repo: self.select_repo(rp))
        button(self.chips, "＋  Adicionar repositório", self.add_repo).pack(side="left")

    def render(self):
        self.refresh_chips()
        lst = self.current_list()
        empty_hint = "Clique em “Adicionar repositório” para começar." if not self.cfg["repos"] else "Ainda sem dados."
        for i, c in enumerate(self.cards):
            if i < len(lst):
                rel = lst[i]
                key = (self.sel_repo, rel["tag_name"])
                kind = "  •  pré-release" if rel.get("prerelease") else ""
                name = rel.get("name") or ""
                c["tag"].config(text=rel["tag_name"])
                c["name"].config(text=name if name != rel["tag_name"] else "")
                c["meta"].config(text=f"{fmt_date(rel.get('published_at'))}  •  {ago(rel.get('published_at'))}{kind}")
                c["btn"].config(state="normal")
                if key in self.new_keys:
                    c["badge"].pack(side="right")
                else:
                    c["badge"].pack_forget()
            else:
                c["tag"].config(text="—")
                c["name"].config(text=empty_hint if not lst else "Não há versão anterior.")
                c["meta"].config(text="")
                c["btn"].config(state="disabled")
                c["badge"].pack_forget()
            color = BLUE if i == self.sel_card else LINE
            c["frame"].config(highlightbackground=color, highlightcolor=color)
        self.render_notes(lst)
        self.update_status()

    def render_notes(self, lst):
        lang = self.cfg.get("notes_lang", "pt")
        for code, chip in self.lang_chips.items():
            on = code == lang
            chip.config(bg=BLUE if on else CARD2, fg="#ffffff" if on else FG)
        self.notes_hint.config(text="tradução automática" if lang == "pt" else "texto original do autor")
        title, text = "Notas da versão", ""
        if self.sel_card < len(lst):
            rel = lst[self.sel_card]
            body = (rel.get("body") or "").strip()
            title = f"Notas da versão {rel['tag_name']}"
            if not body:
                text = "(Sem notas neste release.)"
            elif lang == "orig":
                text = body
            else:
                key = (self.sel_repo, rel["tag_name"])
                t = self.trans.get(key)
                if t is None:
                    self.start_translation(key, body)
                    t = self.trans[key]
                if t["state"] == "loading":
                    text = "Traduzindo para português…"
                elif t["state"] == "err":
                    text = (f"Não foi possível traduzir agora ({t['text']}).\n\n"
                            "Clique em “Português (BR)” para tentar de novo, ou veja o texto em “Original”.")
                else:
                    text = t["text"]
        self.notes_title.config(text=title)
        self.notes.config(state="normal")
        self.notes.delete("1.0", "end")
        self.notes.insert("1.0", text)
        self.notes.config(state="disabled")

    def set_lang(self, lang):
        self.cfg["notes_lang"] = lang
        lst = self.current_list()
        if lang == "pt" and self.sel_card < len(lst):  # clicar de novo tenta outra vez após um erro
            key = (self.sel_repo, lst[self.sel_card]["tag_name"])
            if self.trans.get(key, {}).get("state") == "err":
                self.trans.pop(key)
        save_cfg(self.cfg)
        self.render()

    def start_translation(self, key, body):
        self.trans[key] = {"state": "loading", "text": ""}

        def run():
            try:
                self.q.put(("trans", key, translate_notes(body), None))
            except Exception as e:  # noqa: BLE001
                self.q.put(("trans", key, None, str(e) or e.__class__.__name__))

        threading.Thread(target=run, daemon=True).start()

    def update_status(self):
        if not self.cfg["repos"]:
            self.pill.config(text="＋  Comece adicionando", bg=CARD2, fg=MUTED)
            self.sub.set("Cole a URL de um repositório do GitHub para acompanhar os releases.")
            return
        if self.auth_blocked:
            text, bg, fg = "🔒  Token inválido", "#4a1d1d", "#ff7b72"
        elif time.time() < self.rate_block_until:
            text, bg, fg = "⏳  Limite da API", "#3d2e0a", AMBER
        elif self.errors:
            text, bg, fg = "⚠  Problema", "#4a1d1d", "#ff7b72"
        elif self.busy:
            text, bg, fg = "↻  Verificando…", "#10294d", BLUE
        elif self.running:
            text, bg, fg = "●  Monitorando", "#12361d", "#56d364"
        else:
            text, bg, fg = "⏸  Pausado", "#3d2e0a", AMBER
        self.pill.config(text=text, bg=bg, fg=fg)
        if self.errors:
            self.sub.set(next(iter(self.errors.values())))
            return
        last = f"Última checagem às {self.last_check:%H:%M:%S}" if self.last_check else "Aguardando primeira checagem"
        if self.running and not self.busy and self.last_check:
            left = max(0, int(self.next_check - time.time()))
            last += f"  •  próxima em {left // 60}:{left % 60:02d}"
        self.sub.set(last)

    # ------------------------------------------------------------------ ações
    def select_repo(self, repo):
        self.sel_repo, self.sel_card = repo, 0
        self.render()

    def select_card(self, i):
        self.sel_card = i
        lst = self.current_list()
        if i < len(lst):
            self.new_keys.discard((self.sel_repo, lst[i]["tag_name"]))
        self.render()

    def open_card(self, i):
        lst = self.current_list()
        if i < len(lst):
            self.new_keys.discard((self.sel_repo, lst[i]["tag_name"]))
            webbrowser.open(lst[i]["html_url"])
            self.render()

    def add_repo(self):
        text = simpledialog.askstring(self.TITLE, "Cole a URL do GitHub ou digite dono/repositorio:", parent=self.root)
        if text is None:
            return
        repo = normalize_repo(text)
        if not repo:
            messagebox.showwarning(self.TITLE, "Não entendi. Use 'dono/repositorio' ou a URL do GitHub.")
            return
        if repo.lower() in (x.lower() for x in self.cfg["repos"]):
            messagebox.showinfo(self.TITLE, f"'{repo}' já está na lista.")
            return
        self.cfg["repos"].append(repo)
        self.sel_repo, self.sel_card = repo, 0
        save_cfg(self.cfg)
        self.render()
        self.check_now()

    def remove_repo(self):
        repo = self.sel_repo
        if not repo or not messagebox.askyesno(self.TITLE, f"Parar de monitorar '{repo}'?"):
            return
        self.cfg["repos"].remove(repo)
        for d in (self.cfg["seen"], self.etags, self.errors, self.data):
            d.pop(repo, None)
        self.new_keys = {k for k in self.new_keys if k[0] != repo}
        self.sel_repo = self.cfg["repos"][0] if self.cfg["repos"] else None
        self.sel_card = 0
        save_cfg(self.cfg)
        self.render()

    def toggle_running(self):
        self.running = not self.running
        self.toggle.config(text="⏸  Pausar" if self.running else "▶  Retomar")
        if self.running:
            self.next_check = 0
        self.update_status()

    def interval_seconds(self):
        value = int(self.cfg.get("interval_value", self.cfg.get("interval", 10)))
        return value if self.cfg.get("interval_unit") == "sec" else value * 60

    def on_options(self):
        unit = "sec" if self.interval_unit_var.get() == "segundos" else "min"
        try:
            value = int(self.interval_var.get())
        except (tk.TclError, ValueError):
            value = int(self.cfg.get("interval_value", self.cfg.get("interval", 10)))
        # Evita polling excessivo contra a API do GitHub; segundos aceitam 5–3600.
        value = max(5, min(3600, value)) if unit == "sec" else max(1, min(120, value))
        self.interval_var.set(value)
        self.interval_unit_var.set("segundos" if unit == "sec" else "minutos")
        self.cfg.update(interval_value=value, interval_unit=unit,
                        prereleases=self.pre_var.get(), sound=self.sound_var.get())
        # Mantém a chave legada em minutos para versões antigas do aplicativo.
        if unit == "min":
            self.cfg["interval"] = value
        save_cfg(self.cfg)
        self.next_check = time.time() + self.interval_seconds()
        self.render()

    # --------------------------------------------------------------- checagem
    def check_now(self, auto=False):
        if self.busy or not self.cfg["repos"]:
            return
        # Menos requisições: não insiste com token recusado (nas checagens automáticas) nem durante o limite da API.
        if (auto and self.auth_blocked) or time.time() < self.rate_block_until:
            return
        self.busy = True
        self.update_status()
        threading.Thread(target=self.worker, args=(list(self.cfg["repos"]), dict(self.etags), self.token),
                         daemon=True).start()

    def worker(self, repos, etags, token=None):
        for repo in repos:
            try:
                data, etag, rate = fetch_releases(repo, etags.get(repo), token)
                self.q.put(("rate", rate))
                self.q.put(("ok", repo, etag, data))
            except GitHubError as e:
                self.q.put(("rate", e.rate))
                self.q.put(("err", repo, redact(e, token), e.kind, e.wait_until))
                if e.kind in ("auth", "rate_limit"):
                    break  # não adianta insistir nos demais repositórios
            except Exception as e:  # noqa: BLE001
                self.q.put(("err", repo, redact(e, token), "other", None))
        self.q.put(("done",))

    def poll_queue(self):
        try:
            while True:
                msg = self.q.get_nowait()
                if msg[0] == "ok":
                    self.handle_ok(*msg[1:])
                elif msg[0] == "err":
                    self.errors[msg[1]] = msg[2]
                    self.apply_error(*msg[3:])
                elif msg[0] == "rate":
                    self.note_rate(msg[1])
                elif msg[0] == "trans":
                    _, key, text, err = msg
                    self.trans[key] = {"state": "err", "text": err} if err else {"state": "ok", "text": text}
                    self.render()
                else:
                    self.busy = False
                    self.last_check = datetime.now()
                    self.next_check = max(time.time() + self.interval_seconds(), self.rate_block_until)
                    if self._recheck:  # o token mudou durante a checagem: refaz já, do zero
                        self._recheck, self.next_check = False, 0
                        self.etags.clear()
                    save_cfg(self.cfg)
                    self.render()
        except queue.Empty:
            pass
        self.root.after(200, self.poll_queue)

    def handle_ok(self, repo, etag, data):
        self.auth_blocked = False
        self.errors.pop(repo, None)
        self.etags[repo] = etag
        if data is None or repo not in self.cfg["repos"]:
            return
        rels = [x for x in data if not x.get("draft")]
        self.data[repo] = rels
        seen = self.cfg["seen"].get(repo)
        new = []
        if seen is not None:
            for rel in rels:
                if rel["tag_name"] not in seen:
                    self.new_keys.add((repo, rel["tag_name"]))
                    if self.pre_var.get() or not rel.get("prerelease"):
                        new.append(rel)
        self.cfg["seen"][repo] = sorted(set(seen or []) | {x["tag_name"] for x in rels})[-100:]
        if new:
            self.notify(repo, max(new, key=lambda x: x.get("published_at") or ""))

    def notify(self, repo, rel):
        self.sel_repo, self.sel_card = repo, 0
        self.root.title(f"🚀 NOVO RELEASE: {rel['tag_name']}")
        if self.sound_var.get() and winsound:
            try:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except RuntimeError:
                pass
        if self.root.state() != "withdrawn":  # durante a abertura a janela ainda está escondida
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(4000, lambda: self.root.attributes("-topmost", False))

    def apply_error(self, kind="other", wait_until=None):
        if kind == "auth":
            self.auth_blocked = True
        elif kind == "rate_limit":
            self.rate_block_until = max(self.rate_block_until, wait_until or time.time() + 60)

    def note_rate(self, info):
        if info and info.get("remaining") is not None:
            self.rate = dict(info)
            if self.settings_win:
                self.settings_win.refresh()

    def open_settings(self):
        if self.settings_win and self.settings_win.top.winfo_exists():
            self.settings_win.top.lift()
            self.settings_win.top.focus_force()
        else:
            self.settings_win = SettingsWindow(self)

    def on_token_changed(self, login=None):
        """Depois de salvar ou remover o token: relê a origem ativa e recomeça as checagens do zero."""
        self.token, self.token_source = resolve_token(self.creds)
        self.auth_login = login
        self.auth_blocked, self.rate_block_until, self.rate = False, 0.0, None
        self.errors.clear()
        self.etags.clear()
        self.next_check = 0
        if self.busy:
            self._recheck = True
        else:
            self.check_now()
        self.update_status()

    def tick(self):
        if self.running and not self.busy and time.time() >= self.next_check:
            self.check_now(auto=True)
        elif not self.busy:
            self.update_status()
        self.root.after(1000, self.tick)

    def on_close(self):
        save_cfg(self.cfg)
        self.root.destroy()


# Ícone do app (PNG 128 px e 48 px embutidos, para funcionar também dentro do .exe)
ICON_PNGS_B64 = [
    (
    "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"
    ),
    (
    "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"
    ),
]


def main():
    try:  # texto nítido em telas de alta resolução + ícone próprio na barra de tarefas
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MonitorDeReleases.App.1")
    except Exception:  # noqa: BLE001
        pass
    root = tk.Tk()
    root.withdraw()  # a janela principal só aparece depois da abertura animada
    set_app_icon(root)
    App(root)  # já começa a buscar os releases enquanto a abertura roda

    def show():
        root.deiconify()
        root.lift()
        root.focus_force()

    if "--minimizado" in sys.argv:  # início automático com o Windows: sem abertura, fica na barra de tarefas
        root.iconify()  # a janela só se abre sozinha quando sai um release novo
    else:
        Splash(root, show)
    root.mainloop()


if __name__ == "__main__":
    main()
