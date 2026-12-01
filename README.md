# 📦 Monitor de Releases · Release Monitor

**🇧🇷 Português** · [🇬🇧 English](#-english)

Aplicativo para Windows que acompanha repositórios do GitHub e avisa quando sai um **novo release**.

<!-- Adicione uma captura de tela aqui: ![Captura de tela](docs/screenshot.png) -->

## Recursos

### Novidades da v1.2.0

- **Autenticação opcional com token do GitHub (PAT)**, guardado com segurança no **Gerenciador de Credenciais do Windows** (nunca em arquivo).
- Nova janela **⚙ Configurações** (no cabeçalho): salvar, validar, substituir e remover o token, com o status da conta e da cota de requisições.
- Mensagens claras para os erros 401, 403, 404 e 429, com a cota restante e a hora em que o limite reinicia.
- Menos requisições: o app para de insistir quando o token é recusado ou o limite da API é atingido.
- **Correção de segurança:** o token não é mais repassado se o GitHub redirecionar a requisição para outro endereço (vale também para a variável `GITHUB_TOKEN`).

### Novidades da v1.1.0

- Seletor de intervalo em **segundos** ou **minutos**.
- Configurações antigas da v1.0.0 são migradas automaticamente, preservando o intervalo em minutos.
- O agendamento interno utiliza segundos para respeitar a unidade escolhida.

- Monitore vários repositórios, cada um em uma aba
- Cartões com a **última** e a **penúltima** versão: data, "há X horas" e selo **NOVO**
- Notas do release no **idioma original** ou **traduzidas para português (BR)**
- Aviso de novo release: som, janela em primeiro plano e título destacado
- Intervalo de checagem configurável em segundos ou minutos, pausar e retomar, opção de incluir pré-releases
- Autenticação opcional com token do GitHub (PAT) guardado no Credential Manager do Windows
- Abertura animada e ícone próprio
- **Sem dependências:** só Python e a biblioteca padrão (tkinter)

## Instalar (Windows)

1. Abra a página de [Releases](../../releases) e baixe o `Monitor_de_Releases_Setup_1.1.0.exe`.
2. Execute o instalador. Ele instala só para o seu usuário (não pede senha de administrador), cria o atalho no Menu Iniciar e oferece atalho na Área de Trabalho e a opção **iniciar com o Windows** (abre minimizado e só aparece quando sai um release novo).
3. Abra o app, clique em **＋ Adicionar repositório** e cole a URL do GitHub ou `dono/repositorio`.

Para remover, use **Configurações → Aplicativos**.

> O instalador não é assinado digitalmente, então o Windows SmartScreen ou o antivírus podem mostrar um aviso ("Mais informações" → "Executar assim mesmo"). Todo o código está neste repositório, e você pode compilar o seu próprio instalador (veja abaixo). O SHA-256 do instalador oficial está na descrição de cada release.

## Rodar pelo código

Requer Python 3.9+ com tkinter (já vem no instalador do Windows):

```bash
python monitor_releases_gui.py
```

## Testes

```bash
python -m unittest discover -s tests
```

Os testes usam um servidor local que imita o GitHub (nada sai do computador). O roteiro para validar o Credential Manager e a interface no Windows está em [`docs/CHECKLIST_WINDOWS.md`](docs/CHECKLIST_WINDOWS.md).

## Compilar manualmente

### Arquivos do repositório

| Arquivo | Para que serve |
|---|---|
| `monitor_releases_gui.py` | Código-fonte do app |
| `icon.ico` | Ícone do programa e do instalador |
| `Monitor de Releases.spec` | Configuração do PyInstaller (nome, ícone, modo sem console) |
| `installer.iss` | Script do instalador ([Inno Setup](https://jrsoftware.org/isinfo.php)) |
| `build_installer.bat` | Faz tudo de uma vez: gera o `.exe` e monta o instalador |
| `tests/` | Testes automatizados |
| `docs/CHECKLIST_WINDOWS.md` | Roteiro de validação no Windows |

### Requisitos

- Windows 64 bits
- [Python](https://www.python.org/downloads/) 3.11 a 3.13, com **pip** e **Add python.exe to PATH** marcados
- [Inno Setup](https://jrsoftware.org/isdl.php) 6.3 ou mais novo (só para montar o instalador; o `build_installer.bat` tenta instalá-lo via `winget` se faltar)

### Jeito rápido

Deixe os cinco arquivos na mesma pasta e dê duplo clique em `build_installer.bat`. O instalador sai em `installer_output\`.

### Passo a passo manual

```bat
:: 1) instalar o PyInstaller
python -m pip install --upgrade pyinstaller

:: 2) gerar o app  ->  dist\Monitor de Releases.exe
python -m PyInstaller --noconfirm --clean "Monitor de Releases.spec"

:: 3) montar o instalador  ->  installer_output\Monitor_de_Releases_Setup_1.1.0.exe
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" installer.iss
```

No passo 3, ajuste o caminho se o Inno Setup estiver em `C:\Program Files (x86)\Inno Setup 6`. Se preferir, abra o `installer.iss` no Inno Setup e clique em **Build → Compile**.

Sem o arquivo `.spec`, o passo 2 pode ser feito direto pelo script:

```bat
python -m PyInstaller --noconfirm --clean --onefile --windowed --name "Monitor de Releases" --icon "icon.ico" monitor_releases_gui.py
```

Para lançar uma nova versão, altere `MyAppVersion` no `installer.iss`. Mantenha o `AppId`: é ele que faz o Windows atualizar por cima da versão anterior.

## Autenticação com token do GitHub (opcional)

O app funciona sem token, mas o GitHub limita requisições sem autenticação a 60 por hora. Com um token o limite sobe (5.000 por hora) e é possível acompanhar repositórios privados.

**Como criar o token:** GitHub → Settings → Developer settings → Personal access tokens. Para repositórios **públicos** o token não precisa de nenhuma permissão. Para repositórios **privados**: um token *fine-grained* com acesso ao repositório e a permissão **Contents: Read-only**, ou um token *classic* com o escopo `repo`.

**Como usar:** clique em **⚙ Configurações**, cole o token e clique em **Salvar token**. O app valida o token no GitHub antes de salvar; se a validação falhar, você decide se quer salvar mesmo assim. Para trocar, salve outro token (**Substituir token**); para apagar, use **Remover token**.

**Ordem de prioridade:** 1) token salvo no Credential Manager; 2) variável de ambiente `GITHUB_TOKEN`; 3) sem autenticação.

**Segurança**

- O token fica no Gerenciador de Credenciais do Windows (Credenciais do Windows → Genéricas, `MonitorDeReleases:github-pat`), vinculado ao seu usuário. Nunca vai para o `.json` de configuração, para logs ou para mensagens de erro.
- Ele só é enviado para `api.github.com` e não é repassado em redirecionamentos para outro endereço.
- O Credential Manager protege o token de outros usuários do computador e de arquivos em texto puro, mas **não** de programas que rodem como o mesmo usuário do Windows. Prefira tokens com o mínimo de permissões e com prazo de validade.
- Se o token salvo for recusado (HTTP 401), as checagens automáticas são pausadas e o app avisa. Não há troca silenciosa para outra fonte de autenticação: abra **⚙ Configurações** para corrigir.
- Ao desinstalar o app, a credencial permanece no Windows, assim como as configurações. Para apagá-la, use **Remover token** antes de desinstalar ou o Gerenciador de Credenciais do Windows.

## Detalhes

- **Limite da API:** sem autenticação, o GitHub permite 60 requisições por hora. Configure um token (veja acima) para aumentar o limite.
- **Configurações:** ficam em `~/.release_monitor_gui.json` (pasta do usuário) e permanecem ao desinstalar.
- **Privacidade:** não há telemetria. O app só se comunica com `api.github.com` (inclusive para validar o token) e, ao traduzir notas, com `translate.googleapis.com`.
- **Tradução:** usa o endpoint público e **não oficial** do Google Tradutor, sem chave. O texto das notas é enviado ao Google, a tradução é automática (pode conter imprecisões) e o serviço pode mudar ou deixar de funcionar sem aviso. O texto original está sempre a um clique.

## Licença

[MIT](LICENSE)

---

# 🇬🇧 English

A Windows app that watches GitHub repositories and alerts you when a **new release** is published.

## Features

### What's new in v1.2.0

- **Optional GitHub token (PAT) authentication**, stored securely in the **Windows Credential Manager** (never in a file).
- New **⚙ Configurações** (Settings) window in the header: save, validate, replace and remove the token, with account and rate-limit status.
- Clear messages for 401, 403, 404 and 429 errors, showing the remaining quota and when the limit resets.
- Fewer requests: the app stops retrying when the token is rejected or the API limit is reached.
- **Security fix:** the token is no longer forwarded if GitHub redirects the request to another origin (also applies to the `GITHUB_TOKEN` variable).

- Watch multiple repositories, one tab each
- Cards for the **latest** and **previous** release: date, relative time and a **NEW** badge
- Release notes in the **original language** or **auto-translated to Brazilian Portuguese**
- New-release alert: sound, window brought to front, highlighted title
- Configurable check interval, pause/resume, optional pre-releases
- Optional GitHub token (PAT) authentication stored in the Windows Credential Manager
- Animated splash screen and custom icon
- **Zero dependencies:** just Python and its standard library (tkinter)

## Install (Windows)

1. Go to the [Releases](../../releases) page and download `Monitor_de_Releases_Setup_1.1.0.exe`.
2. Run the installer. It installs for the current user only (no admin prompt), adds a Start Menu shortcut and offers a desktop shortcut and a **start with Windows** option (starts minimized and only pops up when a new release appears).
3. Open the app, click **＋ Adicionar repositório** (add repository) and paste a GitHub URL or `owner/repo`.

Uninstall via **Settings → Apps**.

> The installer is not code-signed, so Windows SmartScreen or antivirus software may show a warning ("More info" → "Run anyway"). All the source is in this repository and you can build your own installer (see below). The official installer's SHA-256 is in each release description.

## Run from source

Requires Python 3.9+ with tkinter:

```bash
python monitor_releases_gui.py
```

## Tests

```bash
python -m unittest discover -s tests
```

Tests run against a local server that imitates GitHub (nothing leaves your computer). The checklist for validating the Credential Manager and the UI on Windows is in [`docs/CHECKLIST_WINDOWS.md`](docs/CHECKLIST_WINDOWS.md).

## Build manually

### Repository files

| File | Purpose |
|---|---|
| `monitor_releases_gui.py` | App source code |
| `icon.ico` | Program and installer icon |
| `Monitor de Releases.spec` | PyInstaller configuration (name, icon, no console) |
| `installer.iss` | Installer script ([Inno Setup](https://jrsoftware.org/isinfo.php)) |
| `build_installer.bat` | Does everything: builds the `.exe` and the installer |
| `tests/` | Automated tests |
| `docs/CHECKLIST_WINDOWS.md` | Windows validation checklist |

### Requirements

- 64-bit Windows
- [Python](https://www.python.org/downloads/) 3.11–3.13 with **pip** and **Add python.exe to PATH** checked
- [Inno Setup](https://jrsoftware.org/isdl.php) 6.3 or newer (installer step only; `build_installer.bat` tries to install it via `winget` if missing)

### Quick way

Keep the five files in the same folder and double-click `build_installer.bat`. The installer is written to `installer_output\`.

### Manual steps

```bat
:: 1) install PyInstaller
python -m pip install --upgrade pyinstaller

:: 2) build the app  ->  dist\Monitor de Releases.exe
python -m PyInstaller --noconfirm --clean "Monitor de Releases.spec"

:: 3) build the installer  ->  installer_output\Monitor_de_Releases_Setup_1.1.0.exe
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" installer.iss
```

In step 3, adjust the path if Inno Setup lives in `C:\Program Files (x86)\Inno Setup 6`, or open `installer.iss` in Inno Setup and click **Build → Compile**.

Without the `.spec` file, step 2 can be done straight from the script:

```bat
python -m PyInstaller --noconfirm --clean --onefile --windowed --name "Monitor de Releases" --icon "icon.ico" monitor_releases_gui.py
```

To ship a new version, bump `MyAppVersion` in `installer.iss`. Keep the `AppId`: it lets Windows upgrade over the previous version.

## GitHub token authentication (optional)

The app works without a token, but GitHub limits unauthenticated requests to 60 per hour. With a token the limit rises (5,000 per hour) and you can follow private repositories.

**Creating the token:** GitHub → Settings → Developer settings → Personal access tokens. For **public** repositories the token needs no permissions. For **private** repositories: a *fine-grained* token with access to the repository and the **Contents: Read-only** permission, or a *classic* token with the `repo` scope.

**Using it:** click **⚙ Configurações**, paste the token and click **Salvar token** (Save token). The app validates the token with GitHub before saving; if validation fails you can choose to save anyway. To change it, save another token (**Substituir token**); to delete it, use **Remover token**.

**Priority order:** 1) token saved in the Credential Manager; 2) `GITHUB_TOKEN` environment variable; 3) unauthenticated.

**Security**

- The token lives in the Windows Credential Manager (Windows Credentials → Generic, `MonitorDeReleases:github-pat`), tied to your user. It is never written to the JSON settings file, logs or error messages.
- It is only sent to `api.github.com` and is not forwarded on redirects to another origin.
- The Credential Manager protects the token from other users of the computer and from plain-text files, but **not** from programs running as the same Windows user. Prefer least-privilege, expiring tokens.
- If the saved token is rejected (HTTP 401), automatic checks are paused and the app tells you. There is no silent fallback to another credential source: open **⚙ Configurações** to fix it.
- Uninstalling the app leaves the credential in Windows, just like the settings. To delete it, use **Remover token** before uninstalling, or the Windows Credential Manager.

## Notes

- **Rate limit:** unauthenticated GitHub API access allows 60 requests/hour. Configure a token (see above) to raise it.
- **Settings** are stored in `~/.release_monitor_gui.json` and are kept on uninstall.
- **Privacy:** no telemetry. The app only talks to `api.github.com` (including to validate the token) and, when translating notes, `translate.googleapis.com`.
- **Translation** uses Google Translate's public, **unofficial** endpoint (no API key). Note text is sent to Google, results are machine-generated, and the service may change or stop working at any time. The original text is one click away.

## License

[MIT](LICENSE)
