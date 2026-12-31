# Higiene Open-Source (`oss-hygiene`)

O gate `oss-hygiene` (`harness/packs/github/scripts/check_oss_hygiene.py`) protege repositórios open-source contra vazamento acidental de contexto operacional que não configura segredo clássico (e por isso passa pelo scanner de credenciais). Ele é `100%` `stdlib-only` (Python `>= 3.11`), determinístico e integrado de forma **opt-in** ao pack `github`.

## Arquitetura em 2 Camadas

| Camada | Onde vive | O que bloqueia | Aceita waiver? |
| :--- | :--- | :--- | :--- |
| **Camada Pública** | Versionável no repositório (`oss-hygiene.toml` / `<repo>/.harness/oss-hygiene.toml`) | `oss-host-path` (caminhos absolutos de máquina e UNC), `oss-private-ip` (RFC 1918), `oss-internal-domain` (`.local`, `.internal`, `.corp`, `.lan`) e `oss-personal-email` (fora de domínios canônicos/RFC 2606 e allowlists) | Sim, apenas na linha exata (`oss-hygiene: allow`) |
| **Camada Privada** | Estritamente fora do Git (`<repo>/.harness/oss-denylist.local`, `KUARA_OSS_DENYLIST_FILE` ou `KUARA_OSS_DENYLIST`) | `oss-private-denylist` (correspondência literal *case-insensitive* via `re.escape`) e `oss-denylist-tracked` (bloqueia denylist rastreada no índice Git) | Não (*fail-closed*) |

### Garantia de Zero Eco em Logs

Na camada privada, o sensor opera com **zero eco**: ao detectar um termo confidencial, ele emite apenas:

```text
caminho/arquivo.md:12: [oss-private-denylist] matched private denylist rule
```

O termo casado, o trecho da linha e o conteúdo da denylist nunca são impressos em `stdout` ou `stderr`.

## Adoção Opt-In no Pack `github`

Projetos que habilitam `[packs] enabled = ["github"]` recebem `SKIPPED` no gate `oss-hygiene` até criarem o manifesto de configuração. Esse comportamento evita quebrar repositórios privados que compartilham o pack.

Para ativar o gate, crie `<repo>/.harness/oss-hygiene.toml` (preferencial) ou `oss-hygiene.toml` na raiz do repositório:

```toml
[oss_hygiene]
exempt_paths = [
    "tests/fixtures/",
]
allowed_emails = []
allowed_email_domains = []
allowed_path_prefixes = []
denylist_file = ".harness/oss-denylist.local"
max_file_bytes = 2097152
```

Precedência de carregamento: `--config <caminho>` > `<repo>/.harness/oss-hygiene.toml` > `oss-hygiene.toml`.

### Chaves Aceitas em `[oss_hygiene]`

| Chave | Padrão | Descrição |
| :--- | :--- | :--- |
| `exempt_paths` | `["tests/fixtures/"]` | Caminhos relativos (ou globs) isentos das regras da camada pública (ex.: guardas anti-SSRF legítimos). |
| `allowed_emails` | `[]` | E-mails específicos permitidos além dos domínios canônicos. |
| `allowed_email_domains` | `[]` | Domínios adicionais permitidos além de `example.com`, `example.org`, `example.net`, `example.invalid`, `example.test`, `users.noreply.github.com` e `github.com`. |
| `allowed_path_prefixes` | `[]` | Prefixos adicionais permitidos além dos placeholders neutros canônicos (`/path/to/`, `/workspace/`, `/home/user/`, `/home/dev/`, `/Users/user/`, segmentos `<...>`). |
| `denylist_file` | `".harness/oss-denylist.local"` | Caminho relativo sob a raiz do repositório para a denylist privada local. |
| `max_file_bytes` | `2097152` (`2 MiB`) | Limite máximo de leitura por arquivo escaneado (inteiro positivo até `10 MiB`). |

Chaves desconhecidas, tabelas extras, valores de tipo inválido, caminhos com `..`/absolutos ou symlinks que escapem da raiz falham em modo *fail-closed* com código de saída `2`.

## Configurando a Denylist Privada Fora do Git

### 1. Proteção no `.gitignore`

Adicione as entradas abaixo ao `.gitignore` antes de criar qualquer denylist local:

```gitignore
.harness/oss-denylist.local
*.oss-denylist.local
```

Se `<repo>/.harness/oss-denylist.local`, qualquer `*.oss-denylist.local` ou o arquivo apontado em `denylist_file` for rastreado pelo Git (`git ls-files`), o sensor falha com `oss-denylist-tracked` (`exit 1`) e não aceita waiver.

### 2. Arquivo Local (Uso em Estação de Trabalho)

Crie `<repo>/.harness/oss-denylist.local` (ignorado pelo Git) com um termo por linha. Linhas em branco e comentários iniciados por `#` são ignorados:

```text
# Termos internos confidenciais (nunca versionar)
projeto-interno-exemplo
cliente-ficticio
```

Também é possível apontar outro arquivo fora do repositório via `--denylist-file <caminho>` ou pela variável de ambiente `KUARA_OSS_DENYLIST_FILE`.

### 3. CI Secret (`KUARA_OSS_DENYLIST`)

Em pipelines de CI/CD, cadastre os termos como secret do repositório (por exemplo, `KUARA_OSS_DENYLIST`) e injete-o apenas no step do gate:

```yaml
- name: Run OSS hygiene gate
  env:
    KUARA_OSS_DENYLIST: ${{ secrets.KUARA_OSS_DENYLIST }}
  run: python harness/packs/github/scripts/check_oss_hygiene.py
```

A variável `KUARA_OSS_DENYLIST` aceita termos separados por quebra de linha (`\n`) ou ponto e vírgula (`;`), ignorando linhas vazias e comentários `#`.

## Waivers Locais (`oss-hygiene: allow`)

Para falsos positivos comprovados da **camada pública**, anote a própria linha da ocorrência com `oss-hygiene: allow` (ou, de forma mais restrita, especificando o identificador da regra):

```text
example_path = "/workspace/demo"
example_ip = "192.0.2.10"
legacy_ref = "10.0.0.1"  # oss-hygiene: allow oss-private-ip
```

Regras de aplicação:

- O marcador vale **somente na mesma linha** da violação.
- Se informar `<rule-id>` divergente, a violação não é suprimida.
- Violações de `oss-private-denylist` e `oss-denylist-tracked` **nunca** são suprimidas por waiver.

## Execução Manual e Códigos de Saída

```bash
python harness/packs/github/scripts/check_oss_hygiene.py
```

| Código | Significado |
| :--- | :--- |
| `0` | Nenhuma violação encontrada. |
| `1` | Uma ou mais violações (`arquivo:linha: [<regra>] <mensagem>`). |
| `2` | Erro de CLI, configuração inválida, caminho inseguro ou symlink rejeitado. |

## Placeholders Neutros Recomendados

Ao escrever documentação, testes ou registros de progresso (ex.: `[APP-042]`), prefira:

- Caminhos relativos (`src/app.py`, `docs/oss-hygiene.md`) ou nomes de branch/worktree.
- Caminhos sintéticos canônicos (`/path/to/repo`, `/workspace/project`, `/home/user/repo`).
- Endereços de documentação RFC 5737 (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`).
- E-mails sintéticos RFC 2606 (`maintainer@example.com`).
