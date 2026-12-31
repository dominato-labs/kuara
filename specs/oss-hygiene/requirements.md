# Requisitos: Recurso Open-Source de Higiene OSS (`oss-hygiene`)

## Introdução

Repositórios open-source operados com agentes frequentemente vazam contexto operacional que não configura credencial clássica (passando ileso pelo scanner de segredos): caminhos absolutos de máquina, endereços IP privados RFC 1918, domínios internos (`.local`, `.internal`, `.corp`, `.lan`), e-mails pessoais e referências acidentais a projetos privados, clientes ou infraestrutura interna em código, comentários, `specs/*/progress.md`, issues e Pull Requests.

Conforme a issue `dominato-labs/kuara#36`, esta especificação transforma a **Higiene Open-Source (`oss-hygiene`)** em um recurso determinístico e reutilizável do Kûara em duas camadas (camada pública versionável + denylist privada estritamente fora do Git), integrado ao pack `github` de forma opt-in, reforçado pelo checklist inferencial `PUBLIC_REPO_HYGIENE` nos revisores e skills, e acompanhado pelo saneamento inicial do próprio repositório `kuara`.

## Glossário

- **Camada Pública (`oss-hygiene`)**: Conjunto de regras determinísticas genéricas e seguras para versionar em repositório aberto (caminhos absolutos de host, IPs privados RFC 1918, domínios internos e e-mails pessoais não canônicos).
- **Camada Privada (Denylist Fora do Git)**: Lista opcional de termos proprietários ou internos carregada exclusivamente de arquivo local ignorado pelo Git (`.harness/oss-denylist.local`) ou de variável de ambiente / CI Secret (`KUARA_OSS_DENYLIST` / `KUARA_OSS_DENYLIST_FILE`), jamais versionada no repositório e jamais ecoada em logs.
- **Marcador `oss-hygiene: allow`**: Anotação explícita na linha exata de uma ocorrência da camada pública que suprime somente um falso positivo comprovado naquela linha.
- **`PUBLIC_REPO_HYGIENE`**: Critério semântico de auditoria nos revisores (`review`, `code-reviewer`, `security-auditor`) e em `issue-craft` para detectar vazamentos contextuais que regras sintáticas não capturam.
- **Placeholder Neutro**: Caminho ou identificador sintético canônico usado em documentação e testes (ex.: `/path/to/...`, `/workspace/...`, `[APP-042]`) sem referência a máquinas, usuários ou projetos reais.

## Requisitos

### Requisito 1: Sensor determinístico `oss-hygiene` (Camada Pública)

**História:** Como mantenedor de um repositório open-source, quero um gate rápido e determinístico (`stdlib-only`) que bloqueie caminhos absolutos de host, IPs privados, domínios internos e e-mails pessoais, para impedir vazamento acidental de contexto operacional antes do commit ou PR.

#### Critérios de Aceite

1. O script `harness/packs/github/scripts/check_oss_hygiene.py` DEVE ser `100%` `stdlib-only` (Python `>= 3.11`), com `0` imports de `scripts/harness/`, sem `eval`, `exec`, `pickle` ou `shell=True`, com `timeout` numérico explícito em toda chamada a `subprocess.run`, retornando código `0` quando limpo, `1` quando houver violações (no formato `arquivo:linha: [<regra>] <mensagem>`) e `2` em erro de configuração ou uso.
2. QUANDO o sensor escanear arquivos textuais do repositório (excluindo binários, diretórios podados como `.git`/`.venv`/`node_modules` e `tests/fixtures/` por padrão), o sistema DEVE detectar e bloquear:
   - `oss-host-path`: caminhos absolutos de máquina (`C:\Users\...`, `C:/Users/...`, `/Users/...`, `/home/...`, `/data/...` e caminhos UNC `\\host\share`), isentando placeholders neutros canônicos (como `/path/to/...`, `/workspace/...`, `/home/user/...`, `/home/dev/...`, `/Users/user/...`, `/Users/dev/...`, `C:\Users\user\...`, `C:\Users\dev\...` e segmentos com `<...>`) e caminhos declarados em `exempt_paths`;
   - `oss-private-ip`: endereços IPv4 privados RFC 1918 (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), preservando loopback (`127.0.0.1`), `0.0.0.0` e faixas de documentação RFC 5737 (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`), e isentando caminhos declarados em `exempt_paths` (como guardas anti-SSRF legítimos);
   - `oss-internal-domain`: hostnames terminados em `.local`, `.internal`, `.corp` ou `.lan`, sem gerar falsos positivos em nomes de arquivo locais (como `*.local.md`, `*.local.json`, `*.local.toml`, `*.local`) ou atributos de código, e isentando `exempt_paths`;
   - `oss-personal-email`: endereços de e-mail fora de domínios canônicos/RFC 2606 (`example.com`, `example.org`, `example.net`, `example.invalid`, `example.test`, `users.noreply.github.com`, `github.com`) e fora das listas configuráveis `allowed_emails` e `allowed_email_domains`, sem falsos positivos em decoradores (`@pytest.mark...`) ou pacotes com escopo (`@scope/pkg`).
3. QUANDO uma linha com violação da camada pública contiver o marcador explícito `oss-hygiene: allow` (opcionalmente seguido do `<rule-id>` específico) na própria linha, o sensor DEVE suprimir somente essa ocorrência; SE o marcador estiver em outra linha ou informar `<rule-id>` divergente, ENTÃO o sensor NÃO DEVE suprimir a violação.
4. ENQUANTO ler arquivos de configuração, denylist ou fontes do repositório, o sensor DEVE aplicar contenção estrita sob a raiz (rejeitando symlinks que escapem da raiz ou componentes intermediários symlinkados na configuração), rejeitar arquivos não regulares e impor limite explícito de leitura em bytes (`O_NOFOLLOW` / leitura limitada anti-TOCTOU).

### Requisito 2: Denylist Privada Fora do Git (Zero Eco em Logs)

**História:** Como mantenedor de projetos públicos que coexistem com iniciativas privadas, quero configurar termos confidenciais de bloqueio fora do controle de versão e em CI Secrets, sem jamais expor esses termos no repositório nem nos logs de execução.

#### Critérios de Aceite

1. QUANDO existir o arquivo local `.harness/oss-denylist.local` (ou o caminho indicado em `KUARA_OSS_DENYLIST_FILE` / `--denylist-file`), OU a variável de ambiente `KUARA_OSS_DENYLIST` estiver preenchida (termos separados por quebra de linha ou `;`, ignorando linhas vazias e comentários iniciados por `#`), o sensor DEVE carregar os termos em memória e bloquear ocorrências nos arquivos escaneados de forma *case-insensitive* usando correspondência literal segura (`re.escape`, sem risco de ReDoS).
2. QUANDO um termo da denylist privada casar em qualquer arquivo escaneado, o sensor DEVE falhar (`exit 1`) emitindo apenas `arquivo:linha: [oss-private-denylist] matched private denylist rule`, SEM imprimir o termo casado, o trecho da linha nem o conteúdo da denylist em `stdout` ou `stderr`.
3. O arquivo `.gitignore` do repositório DEVE ignorar `.harness/oss-denylist.local` e `*.oss-denylist.local`; SE o arquivo `.harness/oss-denylist.local` estiver rastreado no índice Git (`git ls-files`), ENTÃO o sensor DEVE falhar (`exit 1`) com a regra `oss-denylist-tracked`.
4. O marcador `oss-hygiene: allow` NÃO DEVE suprimir violações de `oss-denylist-tracked` nem de `oss-private-denylist` (padrão *fail-closed* contra bypass silencioso).

### Requisito 3: Empacotamento Reutilizável no Pack `github` e Documentação de Adoção

**História:** Como usuário do Kûara em um repositório open-source, quero habilitar `oss-hygiene` de forma opt-in sem quebrar projetos privados que usam o pack `github` e sem inflar o orçamento de contexto (`ADR-0011`).

#### Critérios de Aceite

1. O gate `oss-hygiene` (`fast = true`, `group = "stack"`, `requires_glob = ".harness/oss-hygiene.toml, oss-hygiene.toml"`) DEVE ser registrado em `harness/packs/github/pack.toml`, mantendo `0` novas skills e respeitando integralmente o orçamento de frontmatter (`ADR-0011` / `CTX-01 v2`), de modo que projetos privados com o pack `github` continuem com `SKIPPED` até criarem o manifesto opt-in.
2. QUANDO existir `.harness/oss-hygiene.toml` ou `oss-hygiene.toml` (precedência `.harness/oss-hygiene.toml > oss-hygiene.toml`), o sensor DEVE ler via `tomllib` autocontido a tabela `[oss_hygiene]` (`exempt_paths`, `allowed_emails`, `allowed_email_domains`, `allowed_path_prefixes`, `denylist_file`, `max_file_bytes`), encerrando com `exit 2` em TOML inválido, chave desconhecida, tipo inválido ou caminho escapando da raiz; SE o arquivo estiver ausente quando invocado diretamente como gate, ENTÃO o sensor DEVE aplicar padrões seguros.
3. A documentação de adoção DEVE ser publicada em `docs/oss-hygiene.md` e referenciada em `harness/packs/github/rules/github.md`, cobrindo setup de `.harness/oss-hygiene.toml`, `.harness/oss-denylist.local` no `.gitignore` e `KUARA_OSS_DENYLIST` via CI Secret, e os artefatos do catálogo público (`tools/public_catalog.py --write`) e `tests/harness/test_profiles.py` DEVEM refletir o novo gate do pack `github`.

### Requisito 4: Checklist `PUBLIC_REPO_HYGIENE` nos Revisores e Diretrizes em `spec-driven` e `issue-craft`

**História:** Como revisor de entregas em repositórios públicos, quero critérios semânticos explícitos (`PUBLIC_REPO_HYGIENE`) nos revisores e proibição de caminhos absolutos em `progress.md`, para capturar vazamentos conceituais que sensores sintáticos não detectam.

#### Critérios de Aceite

1. `plugin/skills/review/SKILL.md` (mantendo `<= 5.000` bytes LF) e `plugin/skills/review/references/checklist-auditoria-owasp.md` DEVEM incluir o critério `PUBLIC_REPO_HYGIENE` cobrindo vazamentos semânticos em código, comentários, specs, commits e PRs (projetos privados, clientes, infraestrutura/ambientes internos, caminhos absolutos de host e IPs/domínios privados), preservando o bloco de Revisão Inferencial de UI introduzido na `#22`.
2. `plugin/agents/code-reviewer.md` e `plugin/agents/security-auditor.md` DEVEM incluir `PUBLIC_REPO_HYGIENE` em seus checklists/varreduras obrigatórias, mantendo intactos o vocabulário de veredito (`VEREDITO: PASS | FAIL`) e a matriz de ferramentas somente leitura.
3. `plugin/skills/spec-driven/SKILL.md` (mantendo `<= 5.000` bytes LF) e `plugin/skills/spec-driven/resources/progress.md` DEVEM proibir caminhos absolutos de host em `specs/*/progress.md`, exigindo o uso exclusivo de caminhos relativos ou nomes de branch/worktree.
4. `plugin/skills/issue-craft/SKILL.md` (mantendo `<= 5.000` bytes LF) e `plugin/skills/issue-craft/references/triage-and-lifecycle.md` DEVEM incorporar explicitamente o identificador `PUBLIC_REPO_HYGIENE` no checklist de sanitização prévia de issues e comentários públicos.

### Requisito 5: Saneamento do Repositório `kuara`, Ativação do Gate e Testes Determinísticos

**História:** Como mantenedor do Kûara, quero que o próprio repositório esteja saneado, protegido continuamente pelo gate `oss-hygiene` e coberto por testes determinísticos offline.

#### Critérios de Aceite

1. Todos os caminhos absolutos de máquina existentes em `specs/*/progress.md` (incluindo `wave-p1a-marketplace-thin-repo`, `wave-p1b-arch-refactor-fleet`, `frontmatter-budget-adr`, `py-code-hygiene`, `web-ui-sensor`, `web-ui-skills` e quaisquer outras ocorrências reportadas pelo sensor) DEVEM ser substituídos por nomes relativos de worktree/branch, e o exemplo de prefixo interno em `plugin/skills/issue-craft/SKILL.md`, `plugin/skills/issue-craft/references/issue-templates.md` e `tests/harness/test_issue_craft.py` DEVE ser substituído pelo placeholder neutro `[APP-042]`.
2. O gate `oss-hygiene` (`fast = true`, `group = "harness"`) DEVE ser ativado em `harness.toml` junto à configuração pública `oss-hygiene.toml` (isentando estritamente arquivos de testes/guardas anti-SSRF legítimos do próprio repositório), mantendo intocados `harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`.
3. A suíte determinística offline `tests/harness/test_oss_hygiene.py` (`tmp_path`, sem rede real, sem relógio real, sem `sleep`) DEVE cobrir todos os critérios dos Requisitos 1 a 4 (incluindo garantia explícita de que nenhum termo da denylist privada aparece em `stdout`/`stderr`), e `uv run python scripts/harness/verify.py` completo DEVE encerrar com `ALL GATES PASSED` (`exit 0`).

## Fora de Escopo

- Versionar listas de nomes de projetos privados, clientes ou pessoas reais em `harness.toml`, `oss-hygiene.toml`, `harness/core.toml` ou no plugin público.
- Reescrever histórico Git já publicado (`git filter-repo` ou `git push --force`).
- Alterar arquivos selados ou raiz de recuperação (`harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`).
- Abertura de Pull Request antes da liberação da fila de `critical_paths` (coordenação com a issue `#35`).
