# Checklist de validação no Windows — v1.2.0

Estes itens exigem Windows e **não puderam ser executados no ambiente de desenvolvimento** (Linux): o
Credential Manager real, o visual com a fonte Segoe UI e o instalador. Marque cada item ao testar.
Use um token de teste (de preferência *fine-grained*, só leitura, com validade curta) e revogue-o no final.

## 1. Instalação
- [ ] `build_installer.bat` termina sem erro e gera `installer_output\Monitor_de_Releases_Setup_1.2.0.exe`.
- [ ] Instalar **por cima** da v1.1.x: o app abre, a lista de repositórios e o intervalo foram mantidos.
- [ ] Em Configurações → Aplicativos aparece a versão **1.2.0** com o editor correto.

## 2. Sem token (compatibilidade)
- [ ] Sem token salvo e sem `GITHUB_TOKEN`, o monitoramento funciona e a etiqueta mostra **Monitorando**.
- [ ] O botão **⚙ Configurações** aparece ao lado de **Verificar agora**; o rodapé continua igual.
- [ ] Na janela: origem **Nenhum (sem autenticação)**, status **Sem autenticação**.

## 3. Credential Manager (o ponto principal)
- [ ] Colar um token **válido** → **Salvar token** → mensagem verde "autenticado como SEU_USUARIO"; o campo é limpo.
- [ ] Painel de Controle → **Gerenciador de Credenciais** → **Credenciais do Windows** → *Credenciais Genéricas*:
      existe a entrada **`MonitorDeReleases:github-pat`**, com o seu nome de usuário do Windows.
- [ ] (Opcional) "Mostrar" a senha da entrada (o Windows pede sua senha) e conferir que é o token.
- [ ] Abrir `%USERPROFILE%\.release_monitor_gui.json` no Bloco de Notas e procurar por `ghp_` e `github_pat_`:
      **não pode aparecer o token**.
- [ ] Origem na janela: **Credential Manager do Windows**; cota **restam N de 5000**.
- [ ] Fechar e reabrir o app: continua autenticado (a credencial persiste).
- [ ] **Substituir:** salvar outro token → continua existindo uma única entrada; a conta/cota atualizam.
- [ ] **Remover token** → confirmar → a entrada some do Gerenciador de Credenciais; origem volta a **Nenhum**.
- [ ] Outro usuário do Windows (se houver) **não** vê essa credencial no próprio cofre.

## 4. Token inválido e erros
- [ ] Digitar `abc123` → **Salvar token** → aviso de token recusado (HTTP 401) com a pergunta "Salvar mesmo assim?".
      **Não** = nada é salvo. **Sim** = salvo, e a etiqueta passa a **Token inválido**.
- [ ] Com o token inválido salvo: não há novas checagens automáticas; **Verificar agora** tenta uma vez.
- [ ] Substituir por um token válido: as checagens voltam sozinhas.
- [ ] **Validar** com o campo vazio testa o token em uso; com um token digitado, testa o digitado sem salvar.
- [ ] Desligar a internet → mensagem "Sem conexão"; religar → volta ao normal.
- [ ] Nenhuma mensagem, em nenhum momento, exibe o token.

## 5. Prioridade das fontes
- [ ] Sem credencial salva, abrir o app a partir de um terminal com `set GITHUB_TOKEN=...`: origem **Variável de ambiente**.
- [ ] Salvar um token no Credential Manager com a variável definida: a origem passa a ser **Credential Manager**.

## 6. Interface
- [ ] A janela de configurações abre centralizada sobre o app, com o mesmo tema escuro e fontes legíveis.
- [ ] Textos e botões não ficam cortados nem sobrepostos (teste também com escala de tela de 125% e 150%).
- [ ] O campo é mascarado; **mostrar** revela e oculta; **Enter** salva; **Esc** fecha.
- [ ] Abrir **Configurações** duas vezes não cria duas janelas.

## 7. Limite de requisições (opcional)
- [ ] Sem token, com vários repositórios e intervalo curto, ao atingir o limite aparece **Limite da API**, a mensagem
      informa a hora em que volta, e o app não faz novas requisições até lá.

## 8. Desinstalação
- [ ] Desinstalar mantém a configuração e a credencial (comportamento definido); remover a credencial
      pelo Gerenciador de Credenciais do Windows funciona.

## Testes automatizados (qualquer sistema)
```
python -m unittest discover -s tests
```
