# Design: Recurso Open-Source de Higiene OSS (`oss-hygiene`)

## Arquitetura Geral

O recurso `oss-hygiene` segue uma arquitetura em **2 camadas** para proteger repositórios open-source sem jamais versionar termos confidenciais no repositório público:

```mermaid
flowchart LR
    A[Arquivos do Repositório] --> B[Coleta Segura: git ls-files / os.walk]
    C[oss-hygiene.toml / .harness/oss-hygiene.toml] --> D[check_oss_hygiene.py stdlib-only]
    E[.harness/oss-denylist.local ou KUARA_OSS_DENYLIST] --> D
    B --> D
    D --> F[Camada Pública: host-path, private-ip, internal-domain, personal-email]
    D --> G[Camada Privada: match literal case-insensitive + zero eco]
    D --> H[Guarda Anti-Tracking: denylist não pode estar no Git]
    F --> I[exit 0 / exit 1 arquivo:linha / exit 2 erro config]
    G --> I
    H --> I
```

### Decisão de Empacotamento (Opt-In no Pack `github`)

O sensor vive em `harness/packs/github/scripts/check_oss_hygiene.py` e é registrado em `harness/packs/github/pack.toml` como gate condicional (`fast = true`, `group = "stack"`, `requires_glob = ".harness/oss-hygiene.toml, oss-hygiene.toml"`):

- **Impacto zero no orçamento de contexto (`ADR-0011` / `CTX-01 v2`):** nenhuma nova skill é criada (`+0` bytes no orçamento de frontmatter).
- **Opt-in seguro para consumidores do pack `github`:** repositórios privados que habilitam `[packs] enabled = ["github"]` não criam o manifesto e recebem `SKIPPED: oss-hygiene`; repositórios públicos criam `.harness/oss-hygiene.toml` (ou `oss-hygiene.toml`) e ativam o gate imediatamente.
- **Zero modificação de arquivos selados:** não exige editar `scripts/harness/config.py`, `harness/core.toml`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `.agents/hooks.json` ou `harness/baseline.json`.
- **Ativação no próprio `kuara`:** como o `kuara` usa `[packs] enabled = []`, o gate é declarado em `harness.toml` (`group = "harness"`, `fast = true`) com `oss-hygiene.toml` na raiz documentando as isenções públicas estritas de arquivos de teste e guardas anti-SSRF legítimos.

## Componentes e Contratos

### 1. Configuração Pública (`OssHygieneConfig`)

Lida via `tomllib` autocontido com precedência `.harness/oss-hygiene.toml > oss-hygiene.toml` (ou `--config <path>`):

```toml
[oss_hygiene]
exempt_paths = ["tests/fixtures/"]
allowed_emails = []
allowed_email_domains = []
allowed_path_prefixes = []
denylist_file = ".harness/oss-denylist.local"
max_file_bytes = 2097152
```

- **Chaves válidas:** `exempt_paths`, `allowed_emails`, `allowed_email_domains`, `allowed_path_prefixes`, `denylist_file`, `max_file_bytes`. Qualquer chave desconhecida ou tabela fora de `[oss_hygiene]` falha *fail-closed* com `exit 2`.
- **Contenção:** `exempt_paths` e `denylist_file` rejeitam caminhos absolutos, `..` e symlinks que escapem da raiz; `max_file_bytes` deve ser inteiro positivo `<= 10_485_760` (rejeitando `bool`).
- **Defaults embutidos:**
  - `DEFAULT_EXEMPT_PATHS = ("tests/fixtures/",)` (sempre mesclado com `exempt_paths`).
  - `DEFAULT_ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "example.net", "example.invalid", "example.test", "users.noreply.github.com", "github.com")`.
  - `DEFAULT_NEUTRAL_PATH_PREFIXES`: `/path/to/`, `/workspace/`, `/home/user/`, `/home/dev/`, `/home/example/`, `/Users/user/`, `/Users/dev/`, `/Users/example/`, `C:\Users\user\`, `C:\Users\dev\`, `C:/Users/user/`, `C:/Users/dev/`, além de qualquer segmento contendo placeholder `<...>`.

### 2. Regras da Camada Pública

Cada violação é emitida como `Violation(path, line, rule, message)` formatada em `f"{path}:{line}: [{rule}] {message}"`:

| Regra | Alvo | Isenções / Anti-Falso-Positivo |
| :--- | :--- | :--- |
| `oss-host-path` | `C:\Users\...`, `C:/Users/...`, `/Users/...`, `/home/...`, `/data/...`, UNC `\\host\share` | Placeholders neutros (`DEFAULT_NEUTRAL_PATH_PREFIXES`, `<...>`), `allowed_path_prefixes`, `exempt_paths`, waiver na linha exata |
| `oss-private-ip` | IPv4 extraído com fronteiras estritas `(?<![0-9.])...(?![0-9.])` e validado por `ipaddress.IPv4Address` nas redes RFC 1918 (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`) | `127.0.0.1`, `0.0.0.0`, RFC 5737 (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`), versões com 4+ segmentos (ex.: `1.10.0.0.1`), `exempt_paths`, waiver na linha exata |
| `oss-internal-domain` | Hostnames terminados em `.local`, `.internal`, `.corp`, `.lan` | Extensões locais (`.local.md`, `.local.json`, `.local.toml`, `.local.yaml`, `.local.env`), glob `*.local`, `oss-denylist.local`, `exempt_paths`, waiver na linha exata |
| `oss-personal-email` | E-mails `<local>@<domain>` fora de domínios canônicos | `DEFAULT_ALLOWED_EMAIL_DOMAINS`, `allowed_email_domains`, `allowed_emails`, decoradores (`@pytest...`), extensões de arquivo comuns após `@` (ex.: `.md`, `.py`), `exempt_paths`, waiver na linha exata |

- **Waiver local (`oss-hygiene: allow`):** aceito apenas na mesma linha da violação da camada pública, nas formas `oss-hygiene: allow` ou `oss-hygiene: allow <rule-id>`. Se informar `<rule-id>` divergente, não suprime.

### 3. Camada Privada (Denylist Fora do Git)

- **Carregamento:**
  1. Arquivo local: `--denylist-file` > env `KUARA_OSS_DENYLIST_FILE` > `cfg.denylist_file` (default `.harness/oss-denylist.local`). Se o caminho padrão não existir, retorna lista vazia; se um caminho explícito (`--denylist-file` ou `KUARA_OSS_DENYLIST_FILE`) não existir ou falhar contenção/tamanho, encerra com `exit 2`.
  2. Env var `KUARA_OSS_DENYLIST`: separa termos por `\n` ou `;`, aplica `strip()`, ignora linhas vazias, comentários `#` e termos com `< 2` caracteres.
- **Correspondência sem ReDoS:** todos os termos passam por `re.escape(term)` com `re.IGNORECASE`; termos compostos apenas por `[A-Za-z0-9_-]` recebem fronteira `(?<![A-Za-z0-9_-])...(?![A-Za-z0-9_-])`.
- **Zero Eco:** a saída de `oss-private-denylist` é estritamente `arquivo:linha: [oss-private-denylist] matched private denylist rule`. Nenhum termo privado, trecho de linha ou nome do termo é impresso em `stdout` ou `stderr`.
- **Guarda Anti-Tracking (`oss-denylist-tracked`):** se a listagem de arquivos rastreados no Git (`git ls-files -z --cached`) incluir `.harness/oss-denylist.local`, qualquer `*.oss-denylist.local` ou o caminho efetivo configurado em `cfg.denylist_file` / `--denylist-file` / `KUARA_OSS_DENYLIST_FILE` (quando dentro da raiz do repositório), o sensor falha com `oss-denylist-tracked` (sem waiver permitido).
- **Auto-exclusão no scan de conteúdo:** o caminho resolvido da denylist efetiva (e `*.oss-denylist.local`) é explicitamente excluído da varredura de conteúdo tanto no modo Git quanto no fallback `os.walk`, evitando auto-detecção em diretórios sem `.git` (como `tmp_path`) sem relaxar a guarda `oss-denylist-tracked`.
- **Waivers na camada privada:** `oss-private-denylist` e `oss-denylist-tracked` não aceitam `oss-hygiene: allow`, garantindo política *fail-closed* contra bypass silencioso.

### 4. Revisores, Skills e Documentação

- `plugin/skills/review/SKILL.md` (`<= 5.000` B LF): menção ao critério `PUBLIC_REPO_HYGIENE` no Passo 3, mantendo intacta a seção de Revisão Inferencial de UI (`#22`).
- `plugin/skills/review/references/checklist-auditoria-owasp.md`: item `PUBLIC_REPO_HYGIENE` no Checklist Semântico.
- `plugin/agents/code-reviewer.md` e `plugin/agents/security-auditor.md`: item `PUBLIC_REPO_HYGIENE` nos checklists obrigatórios.
- `plugin/skills/spec-driven/SKILL.md` (`<= 5.000` B LF) e `plugin/skills/spec-driven/resources/progress.md`: proibição explícita de caminhos absolutos de host em `specs/*/progress.md`.
- `plugin/skills/issue-craft/SKILL.md` (`<= 5.000` B LF), `references/issue-templates.md` e `references/triage-and-lifecycle.md`: substituição do prefixo legado por `[APP-042]` e inclusão do identificador `PUBLIC_REPO_HYGIENE`.
- `docs/oss-hygiene.md` e referência em `harness/packs/github/rules/github.md`: guia de adoção opt-in para repositórios públicos (`.harness/oss-hygiene.toml`, `.harness/oss-denylist.local` no `.gitignore` e `KUARA_OSS_DENYLIST` via CI Secret).

## Segurança

- **Zero vazamento da denylist privada (LLM02 / sigilo em logs públicos):** a camada privada nunca entra no Git (protegida por `.gitignore` + regra `oss-denylist-tracked`), nunca é ecoada em `stdout`/`stderr` e nunca é registrada em mensagens de erro.
- **Anti-TOCTOU e contenção de filesystem (cross-OS):** leitura de configuração, denylist local e arquivos-fonte usa `os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))` combinada com checagem `is_symlink()` de fallback no Windows, valida `stat.S_ISREG(os.fstat(fd).st_mode)`, verifica componentes intermediários contra symlinks na configuração/denylist e impõe leitura limitada (`1 MiB` config/denylist, `max_file_bytes` padrão `2 MiB` para fontes).
- **Prevenção de ReDoS e injeção de comando:** termos da denylist são sempre escapados com `re.escape`; invocações de `git ls-files` usam lista `argv` (`shell=False`) e `timeout=30` explícito.
- **Conteúdo externo como dado (LLM01):** comentários e strings de código analisados pelo sensor são apenas dados textuais; o sensor nunca executa código nem interpreta diretivas.
- **Integridade do harness (ASI03):** nenhum arquivo selado por `harness/baseline.json` ou raiz de recuperação é alterado; o gate é aditivo no pack `github` e no `harness.toml`.

## Estratégia de Testes

- `tests/harness/test_oss_hygiene.py` (`100%` offline, `tmp_path`, zero rede/relógio/`sleep`):
  - **Camada pública:** caminhos absolutos Windows (`C:\Users\...`, `C:/Users/...`), macOS (`/Users/...`), Linux (`/home/...`, `/data/...`), UNC (`\\host\share`), isenção de placeholders neutros e `tests/fixtures/`; IPs RFC 1918 vs `127.0.0.1`/RFC 5737/`exempt_paths`; domínios `.local`/`.internal`/`.corp`/`.lan` vs `*.local.md`/`*.local.json`; e-mails pessoais vs canônicos/`allowed_emails`/`allowed_email_domains` vs decoradores `@pytest`.
  - **Waivers:** `oss-hygiene: allow` na mesma linha, `oss-hygiene: allow <rule-id>` correspondente e divergente, rejeição em outra linha e rejeição para `oss-private-denylist` / `oss-denylist-tracked`.
  - **Camada privada:** arquivo local `.harness/oss-denylist.local`, `KUARA_OSS_DENYLIST_FILE`, `KUARA_OSS_DENYLIST` (`\n` e `;`), garantia explícita `assert secret_term not in stdout and secret_term not in stderr`, bloqueio de denylist rastreada em repo Git temporário (`git init` + `git add`).
  - **Configuração e segurança:** precedência `.harness/oss-hygiene.toml > oss-hygiene.toml`, TOML inválido/chave desconhecida/tipo inválido (`exit 2`), rejeição de symlinks e arquivos acima do limite, `stdlib-only` (zero imports externos ou de `scripts/harness/`).
  - **Revisores, skills e saneamento:** presença de `PUBLIC_REPO_HYGIENE` em `review`, `code-reviewer`, `security-auditor` e `issue-craft`, proibição de caminhos absolutos em `spec-driven`, limites `<= 5.000` B LF e ausência de caminhos absolutos nos `specs/*/progress.md` do próprio `kuara`.
- Atualização de `tests/harness/test_profiles.py` (novo gate `oss-hygiene` no pack `github`) e `tests/harness/test_issue_craft.py` (placeholder `[APP-042]`).
