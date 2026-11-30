# 📦 Monitor de Releases · Release Monitor

**🇧🇷 Português** · [🇬🇧 English](#-english)

Aplicativo para Windows que acompanha repositórios do GitHub e avisa quando sai um **novo release**.

<!-- Adicione uma captura de tela aqui: ![Captura de tela](docs/screenshot.png) -->

## Recursos

- Monitore vários repositórios, cada um em uma aba
- Cartões com a **última** e a **penúltima** versão: data, "há X horas" e selo **NOVO**
- Notas do release no **idioma original** ou **traduzidas para português (BR)**
- Aviso de novo release: som, janela em primeiro plano e título destacado
- Intervalo de checagem configurável, pausar e retomar, opção de incluir pré-releases
- Abertura animada e ícone próprio
- **Sem dependências:** só Python e a biblioteca padrão (tkinter)

## Instalar (Windows)

1. Abra a página de [Releases](../../releases) e baixe o `Monitor_de_Releases_Setup_1.0.0.exe`.
2. Execute o instalador. Ele instala só para o seu usuário (não pede senha de administrador), cria o atalho no Menu Iniciar e oferece atalho na Área de Trabalho e a opção **iniciar com o Windows** (abre minimizado e só aparece quando sai um release novo).
3. Abra o app, clique em **＋ Adicionar repositório** e cole a URL do GitHub ou `dono/repositorio`.

Para remover, use **Configurações → Aplicativos**.

> O instalador não é assinado digitalmente, então o Windows SmartScreen ou o antivírus podem mostrar um aviso ("Mais informações" → "Executar assim mesmo"). Todo o código está neste repositório, e você pode compilar o seu próprio instalador (veja abaixo). O SHA-256 do instalador oficial está na descrição de cada release.

## Rodar pelo código

Requer Python 3.9+ com tkinter (já vem no instalador do Windows):

```bash
python monitor_releases_gui.py
```

## Compilar manualmente

### Arquivos do repositório

| Arquivo | Para que serve |
|---|---|
| `monitor_releases_gui.py` | Código-fonte do app |
| `icon.ico` | Ícone do programa e do instalador |
| `Monitor de Releases.spec` | Configuração do PyInstaller (nome, ícone, modo sem console) |
| `installer.iss` | Script do instalador ([Inno Setup](https://jrsoftware.org/isinfo.php)) |
| `build_installer.bat` | Faz tudo de uma vez: gera o `.exe` e monta o instalador |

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

:: 3) montar o instalador  ->  installer_output\Monitor_de_Releases_Setup_1.0.0.exe
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" installer.iss
```

No passo 3, ajuste o caminho se o Inno Setup estiver em `C:\Program Files (x86)\Inno Setup 6`. Se preferir, abra o `installer.iss` no Inno Setup e clique em **Build → Compile**.

Sem o arquivo `.spec`, o passo 2 pode ser feito direto pelo script:

```bat
python -m PyInstaller --noconfirm --clean --onefile --windowed --name "Monitor de Releases" --icon "icon.ico" monitor_releases_gui.py
```

Para lançar uma nova versão, altere `MyAppVersion` no `installer.iss`. Mantenha o `AppId`: é ele que faz o Windows atualizar por cima da versão anterior.

## Detalhes

- **Limite da API:** sem autenticação, o GitHub permite 60 requisições por hora. Para aumentar, defina a variável de ambiente `GITHUB_TOKEN` com um token pessoal.
- **Configurações:** ficam em `~/.release_monitor_gui.json` (pasta do usuário) e permanecem ao desinstalar.
- **Privacidade:** não há telemetria. O app só se comunica com `api.github.com` e, ao traduzir notas, com `translate.googleapis.com`.
- **Tradução:** usa o endpoint público e **não oficial** do Google Tradutor, sem chave. O texto das notas é enviado ao Google, a tradução é automática (pode conter imprecisões) e o serviço pode mudar ou deixar de funcionar sem aviso. O texto original está sempre a um clique.

## Licença

[MIT](LICENSE)

---

# 🇬🇧 English

A Windows app that watches GitHub repositories and alerts you when a **new release** is published.

## Features

- Watch multiple repositories, one tab each
- Cards for the **latest** and **previous** release: date, relative time and a **NEW** badge
- Release notes in the **original language** or **auto-translated to Brazilian Portuguese**
- New-release alert: sound, window brought to front, highlighted title
- Configurable check interval, pause/resume, optional pre-releases
- Animated splash screen and custom icon
- **Zero dependencies:** just Python and its standard library (tkinter)

## Install (Windows)

1. Go to the [Releases](../../releases) page and download `Monitor_de_Releases_Setup_1.0.0.exe`.
2. Run the installer. It installs for the current user only (no admin prompt), adds a Start Menu shortcut and offers a desktop shortcut and a **start with Windows** option (starts minimized and only pops up when a new release appears).
3. Open the app, click **＋ Adicionar repositório** (add repository) and paste a GitHub URL or `owner/repo`.

Uninstall via **Settings → Apps**.

> The installer is not code-signed, so Windows SmartScreen or antivirus software may show a warning ("More info" → "Run anyway"). All the source is in this repository and you can build your own installer (see below). The official installer's SHA-256 is in each release description.

## Run from source

Requires Python 3.9+ with tkinter:

```bash
python monitor_releases_gui.py
```

## Build manually

### Repository files

| File | Purpose |
|---|---|
| `monitor_releases_gui.py` | App source code |
| `icon.ico` | Program and installer icon |
| `Monitor de Releases.spec` | PyInstaller configuration (name, icon, no console) |
| `installer.iss` | Installer script ([Inno Setup](https://jrsoftware.org/isinfo.php)) |
| `build_installer.bat` | Does everything: builds the `.exe` and the installer |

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

:: 3) build the installer  ->  installer_output\Monitor_de_Releases_Setup_1.0.0.exe
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" installer.iss
```

In step 3, adjust the path if Inno Setup lives in `C:\Program Files (x86)\Inno Setup 6`, or open `installer.iss` in Inno Setup and click **Build → Compile**.

Without the `.spec` file, step 2 can be done straight from the script:

```bat
python -m PyInstaller --noconfirm --clean --onefile --windowed --name "Monitor de Releases" --icon "icon.ico" monitor_releases_gui.py
```

To ship a new version, bump `MyAppVersion` in `installer.iss`. Keep the `AppId`: it lets Windows upgrade over the previous version.

## Notes

- **Rate limit:** unauthenticated GitHub API access allows 60 requests/hour. Set the `GITHUB_TOKEN` environment variable to raise it.
- **Settings** are stored in `~/.release_monitor_gui.json` and are kept on uninstall.
- **Privacy:** no telemetry. The app only talks to `api.github.com` and, when translating notes, `translate.googleapis.com`.
- **Translation** uses Google Translate's public, **unofficial** endpoint (no API key). Note text is sent to Google, results are machine-generated, and the service may change or stop working at any time. The original text is one click away.

## License

[MIT](LICENSE)
