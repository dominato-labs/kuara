# Requisitos: wave-p0-hardening

## Introdução

A Onda P0 (`wave-p0-hardening`) fecha lacunas críticas de segurança nas guardas `PreToolUse` (`SEC-01`..`SEC-06`), isola o diretório temporário de estado do harness por UID em sistemas POSIX (`SEC-07`), externaliza as listas de modelos de `subagent_routing` para configuração declarativa (`SEC-08`), completa os metadados de licença MIT e o empacotamento PEP 639 (`LIC-01`..`LIC-03`) e corrige e expande o catálogo MCP somente leitura (`MCP-01` e `MCP-04`). A entrega preserva integralmente o comportamento existente das `52` skills, `16` packs, `10` guardas e `4` hooks do **Kûara** (`kuara`), mantendo o runtime `stdlib-only` (`[project] dependencies = []`), a raiz de recuperação `scripts/harness/cli.py` editável exclusivamente pelo humano e todos os gates determinísticos em código de saída `0`.

## Glossário

- **Dialeto *fail-closed***: contrato de bloqueio em `PreToolUse` em que toda violação ou falha de inspeção impede a chamada de ferramenta, retornando código de saída `0` com JSON `{"decision": "deny", "reason": ...}` para `--agent antigravity` e código de saída `2` com o motivo em `stderr` para `--agent claude`.
- **Loopback explícito**: URL com esquema `http://` ou `https://` cujo `hostname` parseado é exatamente `127.0.0.1`, `localhost` ou `::1`.
- **Embed auto-carregável**: imagem Markdown remota (`![alt](url)`) ou elemento HTML (`img`, `iframe`, `script`, `link`, `source`, `audio`, `video`, `object`, `embed`) com atributo `src`, `href` ou `data` que o cliente carrega automaticamente ao renderizar (vetor *EchoLeak* / `LLM02`).
- **Raiz de recuperação**: arquivo `scripts/harness/cli.py`, protegido contra edição por agentes (`docs/adr/0001-kuara-bootstrap-and-tamper-baseline.md`), alterável somente pelo mantenedor humano fora da sessão automatizada.
- **Baseline anti-tamper**: manifesto `harness/baseline.json` com digests SHA-256 (LF) dos arquivos monitorados (`scripts/harness/*.py`, `harness/core.toml`, `.agents/hooks.json`), atualizado exclusivamente pelo humano via `check_tamper.py --update`.
- **PEP 639**: especificação de metadados de licença de pacotes Python (`Metadata-Version: 2.4`, `License-Expression`, `License-File` e diretório `<dist-info>/licenses/`).

## Requisitos

### Requisito 1: Hardening de `data_egress` contra exfiltração via `curl`, `wget` e clientes HTTP inline (`SEC-01`..`SEC-04`)

**História:** Como mantenedor de segurança do Kûara, quero fechar bypasses de envio de dados em `curl`, `wget`, `python -c` e `node -e` na guarda `data_egress`, para impedir exfiltração de dados do repositório para destinos externos em ambos os provedores.

#### Critérios de Aceite

1. QUANDO um evento `shell` executar `curl` ou `curl.exe` especificando método HTTP de escrita (`POST`, `PUT`, `PATCH` ou `DELETE`, case-insensitive) nas formas `-X<METHOD>` colado, `--request=<METHOD>`, `-X <METHOD>` ou `--request <METHOD>` para destino fora de loopback explícito, a guarda `data_egress` DEVE bloquear a execução (`SEC-01`).
2. QUANDO um evento `shell` executar `curl` ou `curl.exe` com qualquer prefixo longo de payload `--data=`, `--data-raw=`, `--data-binary=`, `--data-urlencode=`, `--data-ascii=`, `--json=`, `--form=`, `--form-string=` ou `--upload-file=` (comparação case-insensitive para opções longas, mantendo opções curtas `-d`, `-F` e `-T` case-sensitive) para destino fora de loopback explícito, ou com qualquer upload de arquivo/formulário mesmo em loopback, a guarda `data_egress` DEVE bloquear a execução (`SEC-01`).
3. QUANDO `data_egress` avaliar se um comando `curl` ou cmdlet web PowerShell tem alvo exclusivo de loopback, a função `_is_loopback_only_target` DEVE retornar `True` somente se existir ao menos uma URL de loopback explícito (`127.0.0.1`, `localhost` ou `::1` com esquema `http://` ou `https://`) e todos os argumentos posicionais não-flag de destino forem exclusivamente URLs de loopback explícito; SE houver qualquer destino adicional sem esquema ou com esquema diferente de `http`/`https` (como `ftp://` ou `file://`), ENTÃO `_is_loopback_only_target` DEVE retornar `False` e manter o bloqueio ativo (`SEC-02`).
4. QUANDO um evento `shell` executar `wget` ou `wget.exe` com entrada via pipe (`piped_in`), `--post-file`, `--post-data`, `--body-file` (com `=` ou espaço), `--body-data` (com `=` ou espaço) ou `--method` (com `=` ou espaço) definindo `POST`, `PUT`, `PATCH` ou `DELETE` (case-insensitive), a guarda `data_egress` DEVE bloquear a execução, preservando comandos `wget` de download simples `GET` sem flags de envio (`SEC-03`).
5. QUANDO um evento `shell` executar código inline via Python (`python`, `python3`, `python3.x`, `py` e variantes `.exe` com `-c`, reaproveitando `_parse_inline_python`) ou Node.js (`node` e `node.exe` com `-e`, `--eval`, `-p` ou `--print`) referenciando clientes HTTP (`urllib.request`, `http.client`, `requests`, `httpx`, `fetch`, `http.request` ou `https.request`) sem restringir todos os destinos explícitos a loopback explícito, a guarda `data_egress` DEVE bloquear a execução, preservando comandos inline sem clientes HTTP ou direcionados exclusivamente a loopback explícito (`SEC-04`).
6. QUANDO `data_egress` bloquear qualquer evento descrito nos critérios 1.1 a 1.5, o dispatcher `scripts/harness/hook.py` DEVE responder em dialeto *fail-closed* com código de saída `0` e JSON `{"decision": "deny", "reason": ...}` para `--agent antigravity` e código de saída `2` com motivo em `stderr` para `--agent claude`.

### Requisito 2: Hardening de comandos destrutivos em `dangerous_shell` e embeds auto-carregáveis em `exfil_url` (`SEC-05` e `SEC-06`)

**História:** Como mantenedor de segurança do Kûara, quero fechar variações de remoção recursiva destrutiva no Windows/PowerShell e exfiltração zero-click via query string ou fragmento em embeds remotos, para eliminar falsos negativos sem introduzir falsos positivos em operações legítimas.

#### Critérios de Aceite

1. QUANDO um evento `shell` executar `rm.exe` com flags recursiva (`-r`, `-R` ou `--recursive`) e forçada (`-f` ou `--force`) cujo conjunto de alvos não seja exclusivamente formado pelos diretórios seguros de cache ou `scratch/` aceitos por `_rm_rf_targets_all_safe`, a guarda `dangerous_shell` DEVE bloquear a execução (`SEC-05`).
2. QUANDO um evento `shell` executar `rd`, `rmdir`, `del` ou `erase` (incluindo variantes `.exe`) com as chaves `/s` e `/q` em tokens separados ou coladas em um único token sem espaço em qualquer ordem e caixa (como `/s/q` ou `/q/s`), a guarda `dangerous_shell` DEVE bloquear a execução (`SEC-05`).
3. QUANDO um evento `shell` executar `Remove-Item` ou `ri` combinando qualquer prefixo PowerShell válido de `-Recurse` (`-r` até `-recurse`, case-insensitive) com qualquer prefixo PowerShell válido de `-Force` (`-fo` até `-force`, case-insensitive), a guarda `dangerous_shell` DEVE bloquear a execução; SE o comando informar `-f` isolado ou prefixos de `-Filter` (`-fi` até `-filter`) sem prefixo de `-Force`, ENTÃO a guarda `dangerous_shell` DEVE permitir a execução (`SEC-05`).
4. QUANDO um evento `write` contiver imagem Markdown remota ou tag HTML auto-carregável (`img`, `iframe`, `script`, `link`, `source`, `audio`, `video`, `object`, `embed`) com atributo `src`, `href` ou `data` apontando para URL `http://` ou `https://` fora de loopback contendo query string (`?`) ou fragmento (`#`), a guarda `exfil_url` DEVE bloquear a escrita mesmo quando não houver payload codificado detectado por `check_untrusted.has_encoded_payload` (`SEC-06`).
5. QUANDO um evento `write` contiver imagem Markdown remota estática sem query string (`?`), sem fragmento (`#`) e sem payload codificado (como `![logo](https://example.test/logo.png)`), imagem com caminho local relativo ou link Markdown comum sem carregamento automático, a guarda `exfil_url` DEVE permitir a escrita (`SEC-06`).
6. QUANDO `dangerous_shell` ou `exfil_url` bloquear qualquer evento descrito nos critérios 2.1 a 2.4, o dispatcher `scripts/harness/hook.py` DEVE responder em dialeto *fail-closed* com código de saída `0` e JSON `{"decision": "deny", "reason": ...}` para `--agent antigravity` e código de saída `2` com motivo em `stderr` para `--agent claude`.

### Requisito 3: Isolamento de `STATE_DIR` por UID em sistemas POSIX (`SEC-07`)

**História:** Como usuário do Kûara em ambientes POSIX multiusuário, quero que `STATE_DIR` seja isolado por UID com permissão `0o700` e verificação de posse antes de qualquer leitura ou escrita, para prevenir ataques de symlink ou pré-criação de diretório em `/tmp` por outro usuário local.

#### Critérios de Aceite

1. ONDE o sistema operacional for POSIX (`os.name != "nt"`), `scripts/harness/hook.py` e `scripts/harness/cli.py` DEVEM resolver `STATE_DIR` para o mesmo caminho sob `tempfile.gettempdir()` contendo o identificador numérico de `os.getuid()` e criar o diretório com permissão `0o700`.
2. ONDE o sistema operacional for POSIX (`os.name != "nt"`), antes de ler ou gravar arquivos de lock, contador, flag ou snapshot em `STATE_DIR`, `scripts/harness/hook.py` e `scripts/harness/cli.py` DEVEM inspecionar `STATE_DIR` via `lstat()` e validar que o caminho não é symlink, é diretório regular, possui `st_uid == os.getuid()` e possui `(st_mode & 0o077) == 0`.
3. SE em sistema POSIX `STATE_DIR` for um symlink, pertencer a um `st_uid` diferente de `os.getuid()` ou expor qualquer bit de permissão em `0o077`, ENTÃO `scripts/harness/hook.py` e `scripts/harness/cli.py` DEVEM recusar a leitura e a escrita no diretório, emitir erro explícito e manter eventos `PreToolUse` em dialeto *fail-closed*.
4. ONDE o sistema operacional for Windows (`os.name == "nt"`), `scripts/harness/hook.py` e `scripts/harness/cli.py` DEVEM resolver `STATE_DIR` para o mesmo caminho compatível sob `tempfile.gettempdir()` sem chamar `os.getuid()`.
5. ENQUANTO `scripts/harness/cli.py` for a raiz de recuperação protegida pelo `ADR-0001`, a modificação de `scripts/harness/cli.py` para convergir `STATE_DIR` DEVE ser isolada em uma tarefa dedicada com executor humano (`- _Executor: humano_`), precedendo os testes de convergência e a atualização da baseline anti-tamper.

### Requisito 4: Roteamento de subagentes declarativo em `harness/core.toml` e `scripts/harness/config.py` (`SEC-08`)

**História:** Como mantenedor do Kûara, quero declarar as famílias e tokens de modelos de `subagent_routing` em `harness/core.toml` com validação e mesclagem segura em `scripts/harness/config.py`, para atualizar listas de modelos sem editar Python hardcoded e sem permitir que projetos enfraqueçam a baseline de segurança.

#### Critérios de Aceite

1. O arquivo `harness/core.toml` DEVE declarar as listas de classificação de modelos usadas por `subagent_routing` (tokens de modelos pesados, tokens bloqueados em ações mutáveis de `swarm`, tokens de modelos leves Claude, modelos e tokens leves Antigravity e famílias leves aceitas no `swarm`), reproduzindo 100% das decisões de permissão e bloqueio do baseline atual quando nenhuma customização de projeto estiver presente.
2. QUANDO `scripts/harness/config.py` carregar `harness/core.toml` e mesclar com `harness.toml` ou `.harness/config.toml`, o loader DEVE validar o esquema da seção de roteamento, rejeitar chaves desconhecidas ou tipos inválidos com `ConfigError`, e impedir que a configuração do projeto remova tokens das listas de bloqueio do `harness/core.toml` ou classifique um token bloqueado/pesado da baseline como modelo leve.
3. QUANDO `subagent_routing(event, config_path=None)` em `scripts/harness/guards.py` for invocada diretamente ou via `scripts/harness/hook.py`, a guarda DEVE carregar as regras de roteamento a partir de `config_path` (quando fornecido) ou da configuração resolvida do repositório ativo.
4. SE `config_path` ou a configuração ativa contiver erro de sintaxe, chave inválida ou conflito de roteamento durante um evento `PreToolUse` de subagente, ENTÃO `subagent_routing` DEVE falhar em dialeto *fail-closed* sem liberar a chamada do subagente.

### Requisito 5: Metadados de licença MIT e empacotamento PEP 639 (`LIC-01`..`LIC-03`)

**História:** Como distribuidor e usuário open source do Kûara, quero metadados MIT completos em `pyproject.toml`, no build backend PEP 639, em `plugin/plugin.json` e nas `52` skills, para publicar pacotes determinísticos em conformidade com o padrão PyPA atual.

#### Critérios de Aceite

1. O arquivo `pyproject.toml` DEVE declarar `license = "MIT"`, `license-files = ["LICENSE"]`, `authors` não vazio e `classifiers` com versão Python `>= 3.11` e metadados de projeto, preservando `[project] dependencies = []` e `[build-system] requires = []` (`LIC-01`).
2. QUANDO `src/kuara/_build_backend.py` executar `build_wheel`, `build_editable`, `prepare_metadata_for_build_wheel`, `prepare_metadata_for_build_editable` ou `build_sdist`, o backend DEVE emitir `Metadata-Version: 2.4` contendo `License-Expression: MIT`, `License-File: LICENSE`, `Author` (ou `Author-email`), `Project-URL` e `Classifier` no `METADATA` e no `PKG-INFO`, gravar `LICENSE` em `<dist-info>/licenses/LICENSE` no `.whl` (listado no `RECORD` com digest SHA-256 e tamanho exatos) e gravar `LICENSE` na raiz do `.tar.gz` (`LIC-01`).
3. QUANDO `build_wheel` ou `build_sdist` forem executados duas vezes consecutivas sobre o mesmo código-fonte, o backend `src/kuara/_build_backend.py` DEVE produzir arquivos idênticos byte a byte utilizando exclusivamente a biblioteca padrão do Python `>= 3.11` (`LIC-01`).
4. O arquivo `plugin/plugin.json` DEVE declarar `"license": "MIT"`, `"repository": "https://github.com/MatheusR0drigues/kuara"` e `"homepage": "https://github.com/MatheusR0drigues/kuara"`, mantendo válidos todos os campos verificados por `scripts/harness/check_structure.py` (`LIC-02`).
5. Todas as `52` skills em `plugin/skills/*/SKILL.md` DEVEM declarar `license: MIT` no bloco YAML de frontmatter, mantendo `uv run python scripts/harness/check_structure.py` com código de saída `0` (`LIC-03`).

### Requisito 6: Correção e expansão read-only do catálogo MCP (`MCP-01` e `MCP-04`)

**História:** Como engenheiro que adota o catálogo curado do Kûara, quero referências corretas para o repositório oficial do Kûara no `spec-board-mcp` e três novos servidores MCP somente leitura validados para banco de dados, observabilidade e gestão de issues, para adotar integrações seguras em modo opt-in sem risco de escrita não autorizada.

#### Critérios de Aceite

1. Em `harness/mcp-catalog.toml`, a entrada `spec-board-mcp` DEVE declarar `official_docs_url = "https://github.com/MatheusR0drigues/kuara"`, `maintainer = "kuara"` e caminhos de snippet apontando para `/path/to/kuara/packages/spec-board-mcp/dist/server.mjs`, sem nenhuma ocorrência de `github.com/devinato/ai-harness` ou `/path/to/ai-harness/` (`MCP-01`).
2. O arquivo `harness/mcp-catalog.toml` DEVE adicionar `3` novos servidores MCP somente leitura curados cobrindo: (a) banco de dados PostgreSQL/SQL RO (`dbhub`), (b) observabilidade e rastreamento de erros RO (`sentry-mcp`) e (c) gestão de produto e issues RO (`linear` ou `atlassian`, conforme escolha fechada na fase Design) (`MCP-04`).
3. QUANDO `scripts/harness/mcp_catalog.py` validar `harness/mcp-catalog.toml`, cada um dos `3` novos servidores DEVE atender a todas as regras do validador: `read_only_enforced = true`, `read_only_mechanism` não vazio, `required_ro_markers` coerentes com os snippets, tabela `trifecta` com os 3 sinalizadores booleanos, `snippets` válidos para `antigravity`, `claude_code` e `claude_desktop`, pinagem exata (zero `@latest`, zero `:latest`, zero `npx -y`, zero `uvx` sem versão exata e zero URL `http://`) e zero segredos literais (`MCP-04`).
4. ENQUANTO o catálogo MCP for mantido e validado pelo harness, nenhuma rotina em `scripts/harness/mcp_catalog.py` ou nos testes DEVE criar ou modificar arquivos `mcp_config.json`, `.mcp.json` ou `claude_desktop_config.json` do usuário ou do repositório.

### Requisito 7: Governança de versão, ADR de controles, baseline anti-tamper e verificação integral

**História:** Como mantenedor do repositório Kûara, quero sincronizar a versão SemVer, registrar um ADR para as mudanças de controles, atualizar a baseline anti-tamper sob controle humano e validar toda a suíte com revisão independente, para garantir rastreabilidade e integridade mecânica da Onda P0.

#### Critérios de Aceite

1. Os arquivos `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `scripts/harness/doctor.py`, `README.md`, `CHANGELOG.md`, `tests/harness/test_version_sync.py` e `tests/harness/test_packaging_cli.py` DEVEM declarar de forma sincronizada a nova versão SemVer acordada para a Onda P0, desacoplando em `tests/harness/test_version_sync.py` a asserção da versão histórica `0.1.0` registrada no `docs/adr/0001-kuara-bootstrap-and-tamper-baseline.md`.
2. Todas as mudanças nos arquivos de controle (`scripts/harness/guards.py`, `scripts/harness/hook.py`, `scripts/harness/cli.py`, `scripts/harness/config.py`, `harness/core.toml` e `scripts/harness/doctor.py`) DEVEM estar documentadas em um novo ADR `docs/adr/0004-*.md` entregue no mesmo conjunto de mudanças.
3. QUANDO todas as edições em arquivos monitorados estiverem concluídas (incluindo a edição humana de `scripts/harness/cli.py`), o humano DEVE atualizar `harness/baseline.json` executando `uv run python scripts/harness/check_tamper.py --update`, em tarefa dedicada com `- _Executor: humano_`, fazendo com que `uv run python scripts/harness/check_tamper.py` encerre com código `0`.
4. QUANDO a implementação da Onda P0 estiver concluída, a execução de `uv run python scripts/harness/verify.py` DEVE encerrar com código `0` e imprimir `ALL GATES PASSED`, preservando todas as `52` skills, `16` packs, `10` guardas e `4` hooks sem dependências externas de runtime, e os subagentes independentes `code-reviewer` e `security-auditor` DEVEM emitir `VEREDITO: PASS`.

## Fora de Escopo

- **Itens das ondas P1, P2 e P3:** refatorações de módulos fora dos itens `SEC-01`..`SEC-08`, `LIC-01`..`LIC-03` e `MCP-01`/`MCP-04`, novos packs de stack, novas skills, alterações de arquitetura de hooks ou expansão adicional do catálogo MCP além dos 3 servidores definidos em `MCP-04`.
- **Etapa 4 (deploy global no host do usuário):** agentes não instalam nem alteram arquivos em `~/.gemini/config/` nem modificam `mcp_config.json` / `.mcp.json` / `claude_desktop_config.json` locais do usuário.
- **Publicação externa no PyPI / GitHub Releases / abertura automática de Pull Request:** a criação de tag, release ou PR ocorre somente após validação integral e permissão explícita do humano ao fim da demanda.
- **Edição de `scripts/harness/cli.py` ou `harness/baseline.json` por agentes:** ambas permanecem estritamente restritas a etapas humanas dedicadas (`- _Executor: humano_`).
