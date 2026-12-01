"""Testes automatizados da v1.2.0 (autenticação, erros da API, segurança e regressões).

Rodar na pasta do projeto:   python -m unittest discover -s tests -v
Usa só a biblioteca padrão e um servidor HTTP local que imita o GitHub; nada sai para a internet.
O Credential Manager real e a janela são validados à parte, no Windows (veja docs/CHECKLIST_WINDOWS.md).
"""
import ctypes
import json
import os
import queue
import re
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import monitor_releases_gui as mrg  # noqa: E402

TOKEN = "ghp_" + "x" * 36  # token falso, só para os testes


class FakeStore:
    """Credential Manager de mentira (em memória)."""
    available = True

    def __init__(self, token=None, fail=False):
        self.token, self.fail = token, fail

    def read(self):
        if self.fail:
            raise mrg.CredentialError("falha simulada")
        return self.token

    def write(self, token):
        self.token = token

    def delete(self):
        had, self.token = self.token is not None, None
        return had


class Server:
    """Servidor HTTP local. 'handler(path, headers)' devolve (status, headers_extra, corpo_bytes)."""

    def __init__(self):
        self.log, outer = [], self
        self.handler = lambda path, headers: (200, {}, b"[]")

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                hdrs = {k.lower(): v for k, v in self.headers.items()}
                outer.log.append((self.path, hdrs))
                code, extra, body = outer.handler(self.path, hdrs)
                self.send_response(code)
                for k, v in extra.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def releases(*tags):
    return json.dumps([{"tag_name": t, "name": t, "html_url": f"https://x/{t}", "published_at": "2026-01-01T00:00:00Z",
                        "prerelease": False, "draft": False, "body": ""} for t in tags]).encode()


class HttpCase(unittest.TestCase):
    def setUp(self):
        self.srv = Server()
        self._saved = (mrg.API, mrg.USER_API, mrg.TOKEN_HOSTS)
        base = f"http://127.0.0.1:{self.srv.port}"
        mrg.API, mrg.USER_API, mrg.TOKEN_HOSTS = base + "/repos/{repo}/releases?per_page=15", base + "/user", {"127.0.0.1"}

    def tearDown(self):
        mrg.API, mrg.USER_API, mrg.TOKEN_HOSTS = self._saved
        self.srv.close()


# ------------------------------------------------------------------ autenticação e cabeçalhos
class TestFetchAuth(HttpCase):
    def test_sem_token_nao_envia_authorization(self):
        data, etag, rate = mrg.fetch_releases("o/r", None, None)
        self.assertNotIn("authorization", self.srv.log[0][1])
        self.assertEqual(data, [])

    def test_com_token_envia_bearer(self):
        mrg.fetch_releases("o/r", None, TOKEN)
        self.assertEqual(self.srv.log[0][1]["authorization"], f"Bearer {TOKEN}")

    def test_token_nao_vai_para_host_fora_da_lista(self):
        mrg.TOKEN_HOSTS = {"api.github.com"}
        mrg.fetch_releases("o/r", None, TOKEN)
        self.assertNotIn("authorization", self.srv.log[0][1])

    def test_etag_enviado_e_304_devolve_limites(self):
        self.srv.handler = lambda p, h: (304, {"X-RateLimit-Limit": "5000", "X-RateLimit-Remaining": "4999",
                                               "X-RateLimit-Reset": "1900000000"}, b"")
        data, etag, rate = mrg.fetch_releases("o/r", 'W/"abc"', TOKEN)
        self.assertIsNone(data)
        self.assertEqual(etag, 'W/"abc"')
        self.assertEqual(self.srv.log[0][1]["if-none-match"], 'W/"abc"')
        self.assertEqual(rate, {"limit": 5000, "remaining": 4999, "reset": 1900000000})

    def test_200_le_cabecalhos_de_limite_e_etag(self):
        self.srv.handler = lambda p, h: (200, {"ETag": '"e1"', "X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "59"},
                                         releases("v1"))
        data, etag, rate = mrg.fetch_releases("o/r")
        self.assertEqual((data[0]["tag_name"], etag), ("v1", '"e1"'))
        self.assertEqual((rate["limit"], rate["remaining"], rate["reset"]), (60, 59, None))


# ------------------------------------------------------------------ tratamento de erros HTTP
class TestErrors(HttpCase):
    def err(self, code, headers=None, body=b"{}", token=TOKEN):
        self.srv.handler = lambda p, h: (code, headers or {}, body)
        with self.assertRaises(mrg.GitHubError) as cm:
            mrg.fetch_releases("o/r", None, token)
        return cm.exception

    def test_401_token_invalido(self):
        e = self.err(401)
        self.assertEqual(e.kind, "auth")
        self.assertIn("401", str(e))
        self.assertNotIn(TOKEN, str(e))

    def test_401_sem_token(self):
        self.assertEqual(self.err(401, token=None).kind, "auth")

    def test_403_limite_primario(self):
        reset = int(time.time()) + 1800
        e = self.err(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Limit": "60", "X-RateLimit-Reset": str(reset)})
        self.assertEqual(e.kind, "rate_limit")
        self.assertEqual(e.wait_until, reset + 1)
        self.assertIn(mrg.fmt_clock(reset), str(e))
        self.assertEqual(e.rate["remaining"], 0)

    def test_sugere_token_so_quando_nao_ha_token(self):
        h = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(time.time()) + 60)}
        self.assertIn("Configurações", str(self.err(403, h, token=None)))
        self.assertNotIn("Configurações", str(self.err(403, h, token=TOKEN)))

    def test_403_limite_secundario_com_retry_after(self):
        e = self.err(403, {"Retry-After": "120", "X-RateLimit-Remaining": "4000"})
        self.assertEqual(e.kind, "rate_limit")
        self.assertAlmostEqual(e.wait_until, time.time() + 120, delta=5)
        self.assertIn("120 s", str(e))

    def test_403_limite_pelo_texto_da_resposta(self):
        e = self.err(403, {"X-RateLimit-Remaining": "10"}, b'{"message":"You have exceeded a secondary rate limit"}')
        self.assertEqual(e.kind, "rate_limit")

    def test_403_acesso_negado_nao_e_limite(self):
        e = self.err(403, {"X-RateLimit-Remaining": "4000"}, b'{"message":"Resource not accessible"}')
        self.assertEqual(e.kind, "forbidden")
        self.assertIn("403", str(e))
        self.assertNotIn("Limite", str(e))

    def test_429_e_limite(self):
        self.assertEqual(self.err(429).kind, "rate_limit")

    def test_404(self):
        self.assertEqual(self.err(404).kind, "not_found")
        self.assertIn("privado", str(self.err(404, token=None)))

    def test_outro_codigo(self):
        e = self.err(500)
        self.assertEqual((e.kind, "500" in str(e)), ("http", True))

    def test_corpo_com_token_nao_vaza_na_mensagem(self):
        e = self.err(403, {"X-RateLimit-Remaining": "0"}, f'{{"message":"rate limit {TOKEN}"}}'.encode())
        self.assertNotIn(TOKEN, str(e))

    def test_sem_conexao(self):
        self.srv.close()
        mrg.API = "http://127.0.0.1:9/repos/{repo}/releases"  # porta fechada
        with self.assertRaises(mrg.GitHubError) as cm:
            mrg.fetch_releases("o/r", None, TOKEN)
        self.assertEqual(cm.exception.kind, "network")
        self.assertNotIn(TOKEN, str(cm.exception))
        self.srv = Server()  # para o tearDown


# ------------------------------------------------------------------ redirecionamento (vulnerabilidade corrigida)
class TestRedirect(HttpCase):
    def test_nao_repassa_token_para_outra_origem(self):
        other = Server()
        try:
            self.srv.handler = lambda p, h: (301, {"Location": f"http://127.0.0.1:{other.port}/x"}, b"")
            mrg.fetch_releases("o/r", None, TOKEN)
            self.assertEqual(self.srv.log[0][1]["authorization"], f"Bearer {TOKEN}")
            self.assertEqual(len(other.log), 1)
            self.assertNotIn("authorization", other.log[0][1])
        finally:
            other.close()

    def test_mantem_token_na_mesma_origem(self):
        self.srv.handler = lambda p, h: (301, {"Location": "/final"}, b"") if "/final" not in p else (200, {}, b"[]")
        mrg.fetch_releases("o/r", None, TOKEN)
        self.assertEqual(self.srv.log[-1][0], "/final")
        self.assertEqual(self.srv.log[-1][1]["authorization"], f"Bearer {TOKEN}")


# ------------------------------------------------------------------ validação do token
class TestValidate(HttpCase):
    def test_valido(self):
        self.srv.handler = lambda p, h: (200, {"X-RateLimit-Limit": "5000", "X-RateLimit-Remaining": "4990"},
                                         b'{"login":"octocat"}')
        r = mrg.validate_github_token(f"  {TOKEN}\n")
        self.assertTrue(r["ok"])
        self.assertEqual((r["login"], r["rate"]["limit"]), ("octocat", 5000))
        self.assertEqual(self.srv.log[0][1]["authorization"], f"Bearer {TOKEN}")  # espaços removidos

    def test_recusado(self):
        self.srv.handler = lambda p, h: (401, {}, b'{"message":"Bad credentials"}')
        r = mrg.validate_github_token(TOKEN)
        self.assertEqual((r["ok"], r["kind"]), (False, "auth"))
        self.assertNotIn(TOKEN, r["message"])

    def test_inconclusivo_por_limite(self):
        self.srv.handler = lambda p, h: (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1900000000"}, b"{}")
        self.assertEqual(mrg.validate_github_token(TOKEN)["kind"], "rate_limit")

    def test_vazio_e_sem_rede(self):
        self.assertEqual(mrg.validate_github_token("  ")["kind"], "auth")
        self.srv.close()
        mrg.USER_API = "http://127.0.0.1:9/user"
        r = mrg.validate_github_token(TOKEN)
        self.assertEqual(r["kind"], "network")
        self.assertNotIn(TOKEN, r["message"])
        self.srv = Server()

    def test_host_nao_permitido(self):
        mrg.TOKEN_HOSTS = {"api.github.com"}
        self.assertFalse(mrg.validate_github_token(TOKEN)["ok"])
        self.assertEqual(self.srv.log, [])  # nem chegou a enviar


# ------------------------------------------------------------------ prioridade, redação, configuração
class TestTokenPolicy(unittest.TestCase):
    def test_prioridade(self):
        env = {"GITHUB_TOKEN": "env_token_123"}
        self.assertEqual(mrg.resolve_token(FakeStore("cm_token_123"), env), ("cm_token_123", "credential_manager"))
        self.assertEqual(mrg.resolve_token(FakeStore(None), env), ("env_token_123", "env"))
        self.assertEqual(mrg.resolve_token(FakeStore(None), {}), (None, None))
        self.assertEqual(mrg.resolve_token(FakeStore(None), {"GITHUB_TOKEN": "   "}), (None, None))

    def test_credential_manager_com_erro_cai_para_a_variavel(self):
        self.assertEqual(mrg.resolve_token(FakeStore(fail=True), {"GITHUB_TOKEN": "env_token_123"}),
                         ("env_token_123", "env"))

    def test_redact(self):
        out = mrg.redact(f"falhou com {TOKEN} e Bearer abcdefgh12345 e github_pat_{'A' * 30}", TOKEN)
        self.assertNotIn(TOKEN, out)
        self.assertNotIn("abcdefgh12345", out)
        self.assertNotIn("github_pat_", out)
        self.assertEqual(mrg.redact("texto normal"), "texto normal")

    def test_json_de_configuracao_nunca_recebe_token(self):
        with tempfile.TemporaryDirectory() as d:
            old, mrg.CFG_PATH = mrg.CFG_PATH, Path(d) / "cfg.json"
            try:
                mrg.save_cfg({"repos": ["a/b"], "github_token": TOKEN, "Token": TOKEN, "interval": 5})
                text = mrg.CFG_PATH.read_text(encoding="utf-8")
            finally:
                mrg.CFG_PATH = old
        self.assertNotIn(TOKEN, text)
        self.assertEqual(json.loads(text), {"repos": ["a/b"], "interval": 5})

    def test_codigo_sem_print_log_ou_token_literal(self):
        src = (ROOT / "monitor_releases_gui.py").read_text(encoding="utf-8")
        self.assertFalse(re.search(r"^\s*print\(", src, re.M))
        self.assertNotIn("import logging", src)
        self.assertIsNone(re.search(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}", src))
        self.assertNotIn("keyring", src)  # sem dependências novas

    def test_migracao_de_configuracao_da_v1_1(self):
        with tempfile.TemporaryDirectory() as d:
            old, mrg.CFG_PATH = mrg.CFG_PATH, Path(d) / "cfg.json"
            try:
                mrg.CFG_PATH.write_text(json.dumps({"repos": ["a/b"], "interval": 15, "seen": {"a/b": ["v1"]}}))
                cfg = mrg.load_cfg()
            finally:
                mrg.CFG_PATH = old
        self.assertEqual((cfg["interval_value"], cfg["interval_unit"], cfg["repos"], cfg["seen"]),
                         (15, "min", ["a/b"], {"a/b": ["v1"]}))


# ------------------------------------------------------------------ Credential Manager (camada ctypes)
class TestCredentialStore(unittest.TestCase):
    def test_fora_do_windows_fica_indisponivel(self):
        if os.name == "nt":
            self.skipTest("só vale fora do Windows")
        s = mrg.WindowsCredentialStore()
        self.assertFalse(s.available)
        self.assertIsNone(s.read())
        for call in (lambda: s.write(TOKEN), s.delete):
            with self.assertRaises(mrg.CredentialError):
                call()

    @unittest.skipUnless(ctypes.sizeof(ctypes.c_void_p) == 8, "layout de 64 bits")
    def test_layout_da_estrutura_CREDENTIALW(self):
        C = mrg._CREDENTIALW
        self.assertEqual(ctypes.sizeof(C), 80)
        offsets = {n: getattr(C, n).offset for n, _ in C._fields_}
        self.assertEqual(offsets, {"Flags": 0, "Type": 4, "TargetName": 8, "Comment": 16, "LastWritten": 24,
                                   "CredentialBlobSize": 32, "CredentialBlob": 40, "Persist": 48,
                                   "AttributeCount": 52, "Attributes": 56, "TargetAlias": 64, "UserName": 72})

    def _store_com_dll_falsa(self, last_error=0):
        """Exercita write/read/delete com uma advapi32 de mentira (a API real só existe no Windows)."""
        vault, errors = {}, {"code": last_error}

        class Dll:
            def CredWriteW(_, ref, flags):
                c = ref._obj
                vault[c.TargetName] = (ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize), c.Type, c.Persist,
                                       c.UserName)
                return 1

            def CredReadW(_, target, ctype, flags, ref):
                if target not in vault:
                    errors["code"] = 1168
                    return 0
                blob = vault[target][0]
                buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
                cred = mrg._CREDENTIALW()
                cred.CredentialBlobSize, cred.CredentialBlob = len(blob), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
                keep.extend([buf, cred])
                ref._obj.contents = cred
                return 1

            def CredDeleteW(_, target, ctype, flags):
                if target in vault:
                    del vault[target]
                    return 1
                errors["code"] = 1168
                return 0

            def CredFree(_, ptr):
                pass

        keep = []
        s = mrg.WindowsCredentialStore.__new__(mrg.WindowsCredentialStore)
        s.target, s.available, s._dll = mrg.CRED_TARGET, True, Dll()
        patcher = unittest.mock.patch.object(ctypes, "get_last_error", lambda: errors["code"], create=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        return s, vault, errors

    def test_gravar_ler_substituir_remover(self):
        s, vault, _ = self._store_com_dll_falsa()
        self.assertIsNone(s.read())
        s.write(TOKEN)
        blob, ctype, persist, user = vault[mrg.CRED_TARGET]
        self.assertEqual(blob.decode("utf-16-le"), TOKEN)  # formato UTF-16 que o Windows exibe
        self.assertEqual((ctype, persist), (1, 2))  # genérica, persistida para o usuário
        self.assertEqual(s.read(), TOKEN)
        s.write(TOKEN[:-1] + "Z")  # substituir
        self.assertEqual(s.read(), TOKEN[:-1] + "Z")
        self.assertTrue(s.delete())
        self.assertIsNone(s.read())
        self.assertFalse(s.delete())

    def test_erros_do_windows_viram_mensagem_sem_token(self):
        s, vault, errors = self._store_com_dll_falsa()
        s._dll.CredWriteW = lambda ref, flags: 0
        errors["code"] = 5  # acesso negado
        with self.assertRaises(mrg.CredentialError) as cm:
            s.write(TOKEN)
        self.assertIn("5", str(cm.exception))
        self.assertNotIn(TOKEN, str(cm.exception))
        with self.assertRaises(mrg.CredentialError):
            s.write("")
        with self.assertRaises(mrg.CredentialError):
            s.write("x" * 2000)  # maior que o limite do Credential Manager


# ------------------------------------------------------------------ lógica do App (sem abrir janela)
def stub_app(**kw):
    base = dict(q=queue.Queue(), busy=False, cfg={"repos": ["a/b"], "seen": {}}, auth_blocked=False, rate_block_until=0.0,
                rate=None, etags={}, errors={}, token=None, token_source=None, auth_login=None, _recheck=False,
                next_check=0.0, settings_win=None, update_status=lambda: None)
    base.update(kw)
    return types.SimpleNamespace(**base)


def drain(q):
    out = []
    while not q.empty():
        out.append(q.get())
    return out


class TestAppLogic(HttpCase):
    def test_worker_para_no_primeiro_401(self):
        self.srv.handler = lambda p, h: (401, {}, b"{}")
        app = stub_app()
        mrg.App.worker(app, ["a/1", "b/2", "c/3"], {}, TOKEN)
        self.assertEqual(len(self.srv.log), 1)  # não insistiu nos outros repositórios
        kinds = [m[0] for m in drain(app.q)]
        self.assertEqual(kinds[-1], "done")
        self.assertIn("err", kinds)

    def test_worker_para_no_limite(self):
        self.srv.handler = lambda p, h: (429, {}, b"{}")
        mrg.App.worker(stub_app(), ["a/1", "b/2"], {}, None)
        self.assertEqual(len(self.srv.log), 1)

    def test_worker_continua_apos_404_e_mensagens_sem_token(self):
        self.srv.handler = lambda p, h: (404, {}, b"{}") if "/a/1/" in p else (200, {}, releases("v1"))
        app = stub_app()
        mrg.App.worker(app, ["a/1", "b/2"], {}, TOKEN)
        msgs = drain(app.q)
        self.assertEqual(len(self.srv.log), 2)
        self.assertTrue(any(m[0] == "ok" and m[1] == "b/2" for m in msgs))
        self.assertTrue(all(TOKEN not in str(m) for m in msgs))

    def test_checagem_automatica_bloqueada_com_token_recusado(self):
        app = stub_app(auth_blocked=True)
        mrg.App.check_now(app, auto=True)
        self.assertFalse(app.busy)  # não fez requisição

    def test_checagem_manual_tenta_de_novo_com_token_recusado(self):
        started = []
        app = stub_app(auth_blocked=True, worker=lambda *a: started.append(a))
        mrg.App.check_now(app)
        time.sleep(0.2)
        self.assertTrue(app.busy)
        self.assertEqual(started[0][2], app.token)

    def test_nenhuma_checagem_durante_o_limite(self):
        app = stub_app(rate_block_until=time.time() + 600)
        mrg.App.check_now(app)
        mrg.App.check_now(app, auto=True)
        self.assertFalse(app.busy)

    def test_apply_error_e_note_rate(self):
        app = stub_app()
        mrg.App.apply_error(app, "auth")
        self.assertTrue(app.auth_blocked)
        wait = time.time() + 900
        mrg.App.apply_error(app, "rate_limit", wait)
        self.assertEqual(app.rate_block_until, wait)
        mrg.App.note_rate(app, {"limit": 60, "remaining": 3, "reset": 1})
        self.assertEqual(app.rate["remaining"], 3)
        mrg.App.note_rate(app, {"limit": None, "remaining": None, "reset": None})  # sem cabeçalhos: mantém o último
        self.assertEqual(app.rate["remaining"], 3)

    def test_trocar_token_recomeca_do_zero(self):
        calls = []
        store = FakeStore(TOKEN)
        app = stub_app(creds=store, auth_blocked=True, rate_block_until=time.time() + 99, errors={"a/b": "x"},
                       etags={"a/b": "e"}, check_now=lambda: calls.append(1))
        mrg.App.on_token_changed(app, "octocat")
        self.assertEqual((app.token, app.token_source, app.auth_login), (TOKEN, "credential_manager", "octocat"))
        self.assertEqual((app.auth_blocked, app.rate_block_until, app.errors, app.etags), (False, 0.0, {}, {}))
        self.assertEqual(calls, [1])

    def test_trocar_token_durante_checagem_agenda_nova(self):
        app = stub_app(creds=FakeStore(None), busy=True, check_now=lambda: self.fail("não pode checar agora"))
        mrg.App.on_token_changed(app)
        self.assertTrue(app._recheck)

    def _poll(self, app, *msgs):
        for m in msgs:
            app.q.put(m)
        app.poll_queue = lambda: None  # o método real se reagenda; aqui roda uma vez
        app.handle_ok = lambda *a: None
        app.apply_error = lambda *a: mrg.App.apply_error(app, *a)
        app.note_rate = lambda i: None
        app.interval_seconds = lambda: 600
        app.render = lambda: None
        app.root = types.SimpleNamespace(after=lambda *a: None)
        with tempfile.TemporaryDirectory() as d:
            old, mrg.CFG_PATH = mrg.CFG_PATH, Path(d) / "c.json"
            try:
                mrg.App.poll_queue(app)
            finally:
                mrg.CFG_PATH = old

    def test_fim_da_checagem_respeita_o_limite_e_o_recheck(self):
        wait = time.time() + 3600
        app = stub_app(busy=True, rate_block_until=wait)
        self._poll(app, ("done",))
        self.assertFalse(app.busy)
        self.assertGreaterEqual(app.next_check, wait)  # só volta depois do reset
        app2 = stub_app(busy=True, _recheck=True, etags={"a": 1})
        self._poll(app2, ("done",))
        self.assertEqual((app2.next_check, app2.etags, app2._recheck), (0, {}, False))

    def test_erro_401_bloqueia_pela_fila(self):
        app = stub_app(busy=True)
        self._poll(app, ("err", "a/b", "msg", "auth", None), ("done",))
        self.assertTrue(app.auth_blocked)
        self.assertEqual(app.errors["a/b"], "msg")

    def _handle(self, app, rels):
        app.notify = lambda repo, rel: app.notified.append((repo, rel["tag_name"]))
        mrg.App.handle_ok(app, "o/r", "etag", json.loads(releases(*rels)))

    def test_regressao_deteccao_de_novos_releases(self):
        app = stub_app(cfg={"repos": ["o/r"], "seen": {}}, data={}, new_keys=set(), notified=[], auth_blocked=True,
                       pre_var=types.SimpleNamespace(get=lambda: False))
        self._handle(app, ["v1"])
        self.assertEqual(app.notified, [])  # primeira leitura: só registra
        self.assertFalse(app.auth_blocked)  # uma resposta boa desbloqueia
        self._handle(app, ["v2", "v1"])
        self.assertEqual(app.notified, [("o/r", "v2")])
        self.assertIn(("o/r", "v2"), app.new_keys)
        self.assertEqual(sorted(app.cfg["seen"]["o/r"]), ["v1", "v2"])
        self.assertEqual([r["tag_name"] for r in app.data["o/r"]], ["v2", "v1"])  # lista de releases mantida


if __name__ == "__main__":
    unittest.main()
