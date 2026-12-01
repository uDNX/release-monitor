"""Teste de fumaça da interface (abre as janelas de verdade e clica nos botões).

Linux:   xvfb-run -a -s "-screen 0 1280x900x24" python tests/ui_smoke.py [pasta_das_capturas]
Windows: python tests\\ui_smoke.py   (sem capturas de tela)
Usa um servidor local imitando o GitHub e um Credential Manager de mentira: nada sai do computador.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ.pop("GITHUB_TOKEN", None)
import monitor_releases_gui as mrg  # noqa: E402
from test_auth import TOKEN, FakeStore, Server, releases  # noqa: E402

SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
BAD = "bad_token_1234"
state = {"mode": "ok", "answer": True}
passed = []


def check(cond, label):
    passed.append(label)
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        raise SystemExit(f"Falhou: {label}")


def handler(path, h):
    auth = h.get("authorization")
    if path.startswith("/user"):
        if auth == f"Bearer {TOKEN}":
            return 200, {"X-RateLimit-Limit": "5000", "X-RateLimit-Remaining": "4999"}, b'{"login":"octocat"}'
        return 401, {}, b'{"message":"Bad credentials"}'
    if state["mode"] == "limit":
        return 403, {"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "0",
                     "X-RateLimit-Reset": str(int(time.time()) + 1800)}, b"{}"
    if auth == f"Bearer {BAD}":
        return 401, {}, b"{}"
    return 200, {"X-RateLimit-Limit": "5000" if auth else "60", "X-RateLimit-Remaining": "4990" if auth else "58"}, \
        releases("v2", "v1")


def repo_hits(srv):
    return [(p, hd.get("authorization")) for p, hd in srv.log if p.startswith("/repos")]


def main():
    tmp = Path(tempfile.mkdtemp())
    mrg.CFG_PATH = tmp / "cfg.json"
    mrg.CFG_PATH.write_text('{"repos": ["o/r"], "interval": 10}')
    srv = Server()
    srv.handler = handler
    base = f"http://127.0.0.1:{srv.port}"
    mrg.API, mrg.USER_API, mrg.TOKEN_HOSTS = base + "/repos/{repo}/releases?per_page=15", base + "/user", {"127.0.0.1"}
    mrg.messagebox.askyesno = lambda *a, **k: state["answer"]
    mrg.messagebox.showwarning = mrg.messagebox.showinfo = lambda *a, **k: None

    root = tk.Tk()
    root.geometry("880x780+0+0")
    store = FakeStore()
    app = mrg.App(root, creds=store)

    def pump(cond, timeout=8.0):
        end = time.time() + timeout
        while time.time() < end:
            root.update()
            if cond():
                return True
            time.sleep(0.02)
        return cond()

    def shot(name):
        if SHOTS and shutil.which("import"):
            SHOTS.mkdir(parents=True, exist_ok=True)
            root.update()
            subprocess.run(["import", "-window", "root", str(SHOTS / f"{name}.png")], check=False)

    # 1) sem token: o app continua funcionando
    check(pump(lambda: app.last_check is not None), "sem token: primeira checagem concluída")
    check(repo_hits(srv)[0][1] is None, "sem token: requisição sem Authorization")
    check("Monitorando" in app.pill.cget("text"), "sem token: etiqueta mostra 'Monitorando'")
    check(app.token_source is None, "sem token: origem = nenhuma")
    shot("1_principal_sem_token")

    # 2) botão Configurações abre a janela
    header_buttons = [w for w in root.winfo_children()[0].winfo_children()[1].winfo_children() if isinstance(w, tk.Button)]
    check([b.cget("text") for b in header_buttons][-2:] == ["↻  Verificar agora", "⚙  Configurações"],
          "botão 'Configurações' ao lado de 'Verificar agora'")
    header_buttons[-1].invoke()
    root.update()
    win = app.settings_win
    check(win is not None and win.top.winfo_exists(), "janela de configurações abriu")
    check(win.vars["source"].get().startswith("Nenhum") and win.vars["status"].get() == "Sem autenticação",
          "status inicial: sem autenticação")
    check(win.entry.cget("show") == "•", "campo do token mascarado")
    win.show_var.set(True)
    win.toggle_show()
    check(win.entry.cget("show") == "", "alternar 'mostrar' revela o campo")
    win.show_var.set(False)
    win.toggle_show()
    app.open_settings()
    check(len([w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]) == 1, "segunda abertura não duplica a janela")
    shot("2_configuracoes_vazia")

    # 3) token inválido: pergunta antes de salvar
    win.token_var.set(BAD)
    state["answer"] = False
    win.save_btn.invoke()
    check(pump(lambda: not win.busy and "não salvo" in win.msg.cget("text").lower()), "token inválido + 'Não': avisa que não salvou")
    check("401" in win.msg.cget("text"), "aviso explica o motivo (HTTP 401)")
    check(store.token is None, "token inválido + 'Não': nada foi salvo")
    check(BAD not in win.msg.cget("text"), "mensagem de erro não contém o token")
    state["answer"] = True
    win.save_btn.invoke()
    check(pump(lambda: store.token == BAD), "token inválido + 'salvar mesmo assim': gravado no Credential Manager")
    check(win.token_var.get() == "", "campo é limpo depois de salvar")
    check(pump(lambda: app.auth_blocked), "401 no monitoramento: checagens automáticas bloqueadas")
    check("Token inválido" in app.pill.cget("text"), "etiqueta mostra 'Token inválido'")
    check("401" in app.sub.get(), "barra de status explica o HTTP 401")
    win.refresh()
    check("recusado" in win.vars["status"].get(), "janela mostra token recusado")
    n = len(repo_hits(srv))
    app.next_check = 0
    pump(lambda: False, 2.6)
    check(len(repo_hits(srv)) == n, "bloqueado: nenhuma requisição automática nova")
    shot("3_token_recusado")

    # 4) substituir por um token válido
    check(win.save_btn.cget("text") == "Substituir token", "botão vira 'Substituir token'")
    win.token_var.set(TOKEN)
    win.save_btn.invoke()
    check(pump(lambda: store.token == TOKEN), "token válido substitui o anterior")
    check(pump(lambda: not app.auth_blocked and app.last_check and repo_hits(srv)[-1][1] == f"Bearer {TOKEN}"),
          "monitoramento volta e já usa o token novo")
    check(win.vars["status"].get() == "✓ Autenticado" and win.vars["account"].get() == "octocat", "status: autenticado como octocat")
    check(pump(lambda: "5000" in win.vars["quota"].get()), "cota exibida (5000)")
    check("Monitorando" in app.pill.cget("text"), "etiqueta volta a 'Monitorando'")
    shot("4_autenticado")

    # 5) validar o token em uso
    win.val_btn.invoke()
    check(pump(lambda: "octocat" in win.msg.cget("text") and not win.busy), "'Validar' sem digitar valida o token em uso")

    # 6) remover
    state["answer"] = False
    win.del_btn.invoke()
    check(store.token == TOKEN, "remover + 'Não': token permanece")
    state["answer"] = True
    win.del_btn.invoke()
    check(store.token is None and app.token_source is None, "remover + 'Sim': credencial apagada")
    check(pump(lambda: repo_hits(srv)[-1][1] is None), "depois de remover, requisições voltam sem Authorization")
    check(win.del_btn.cget("state") == "disabled", "botão remover desativa sem token salvo")

    # 7) variável de ambiente (2ª prioridade)
    os.environ["GITHUB_TOKEN"] = TOKEN
    app.on_token_changed()
    root.update()
    check(app.token_source == "env" and "GITHUB_TOKEN" in win.vars["source"].get() or
          (win.refresh() or "GITHUB_TOKEN" in win.vars["source"].get()), "sem credencial salva: usa GITHUB_TOKEN")
    check(pump(lambda: repo_hits(srv)[-1][1] == f"Bearer {TOKEN}"), "requisição usa o token da variável")
    store.write("cm_token_5678")
    app.on_token_changed()
    check(app.token == "cm_token_5678", "Credential Manager tem prioridade sobre a variável")
    store.delete()
    del os.environ["GITHUB_TOKEN"]
    app.on_token_changed()

    # 8) limite da API atingido
    state["mode"] = "limit"
    app.check_now()
    check(pump(lambda: app.rate_block_until > time.time()), "403 com Remaining=0: limite detectado")
    check("Limite" in app.pill.cget("text"), "etiqueta mostra 'Limite da API'")
    check("volta às" in app.sub.get(), "mensagem informa a hora do reset")
    check(app.next_check >= app.rate_block_until, "próxima checagem só depois do reset")
    n = len(repo_hits(srv))
    app.check_now()
    pump(lambda: False, 1.5)
    check(len(repo_hits(srv)) == n, "durante o limite: nenhuma requisição nova (nem manual)")
    win.refresh()
    check("restam 0 de 60" in win.vars["quota"].get(), "janela mostra 'restam 0 de 60'")
    shot("5_limite_atingido")

    # 8b) falha ao ler o Credential Manager aparece na janela (sem derrubar o app)
    state["mode"] = "ok"
    store.fail = True
    win.refresh()
    check("falha simulada" in win.msg.cget("text") and "outra fonte" in win.msg.cget("text"),
          "erro de leitura do Credential Manager é mostrado na janela")
    store.fail = False

    # 9) fechar
    win.close()
    root.update()
    check(app.settings_win is None, "janela fecha e libera a referência")
    check(not any(TOKEN in str(v) for v in (mrg.CFG_PATH.read_text(),)), "arquivo de configuração sem token")
    root.destroy()
    srv.close()
    print(f"\nOK: {len(passed)} verificações da interface")


main()
