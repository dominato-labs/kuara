# Tarefas: Recurso Open-Source de Higiene OSS (`oss-hygiene`)

## Plano de Execução

- [x] 1. Implementar o sensor `check_oss_hygiene.py` (`stdlib-only`), `.gitignore` e suíte determinística `test_oss_hygiene.py`
  - _Requisitos: 1.1, 1.2, 1.3, 1.4, 2.1, 2.2, 2.3, 2.4, 3.2, 5.3_
  - Escrever testes determinísticos offline (`tmp_path`) em `tests/harness/test_oss_hygiene.py` cobrindo:
    - camada pública: caminhos absolutos Windows (`C:\Users\...`, `C:/Users/...`), macOS (`/Users/...`), Linux (`/home/...`, `/data/...`), UNC (`\\host\share`), isenção de placeholders neutros e `tests/fixtures/`; IPs RFC 1918 vs `127.0.0.1`/RFC 5737/versões 4+ segmentos (`1.10.0.0.1`)/`exempt_paths`; domínios `.local`/`.internal`/`.corp`/`.lan` vs `*.local.md`/`*.local.json`/`oss-denylist.local`; e-mails pessoais vs canônicos/`allowed_emails`/`allowed_email_domains`/decoradores `@pytest`;
    - waivers `oss-hygiene: allow` e `oss-hygiene: allow <rule-id>` na linha exata, rejeição em outra linha/ID divergente e rejeição para `oss-private-denylist` e `oss-denylist-tracked`;
    - camada privada: `.harness/oss-denylist.local`, `KUARA_OSS_DENYLIST_FILE`, `--denylist-file`, `KUARA_OSS_DENYLIST` (`\n` e `;`), garantia de zero eco do termo privado em `stdout`/`stderr`, auto-exclusão no fallback `os.walk` e bloqueio `oss-denylist-tracked` em repositório Git temporário (inclusive para `denylist_file` customizado);
    - configuração `[oss_hygiene]` (precedência `.harness/oss-hygiene.toml > oss-hygiene.toml`, TOML inválido, chave desconhecida, tipo inválido, `..`/absoluto, symlinks e leitura limitada) e contrato `stdlib-only` (zero imports externos ou de `scripts/harness/`).
  - Implementar `harness/packs/github/scripts/check_oss_hygiene.py` seguindo integralmente o design (cross-OS `getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)` + `is_symlink()`, `re.escape`, `shell=False` + `timeout=30`) e adicionar `.harness/oss-denylist.local` e `*.oss-denylist.local` em `.gitignore`.
  - **Verificação:** `uv run pytest tests/harness/test_oss_hygiene.py tests/harness/test_security_fitness.py -q && uv run python scripts/harness/verify.py --fast`

- [ ] 2. Empacotar `oss-hygiene` como gate opt-in no pack `github`, documentar adoção e sincronizar catálogo público
  - _Requisitos: 3.1, 3.3_
  - _Depende de: 1_
  - Adicionar testes em `tests/harness/test_oss_hygiene.py` validando registro do gate `oss-hygiene` em `harness/packs/github/pack.toml` (`fast = true`, `group = "stack"`, `requires_glob = ".harness/oss-hygiene.toml, oss-hygiene.toml"`), comportamento `SKIPPED` quando sem manifesto e ativação quando o manifesto existe.
  - Registrar `[[gates]] name = "oss-hygiene"` em `harness/packs/github/pack.toml`, atualizar `tests/harness/test_profiles.py`, criar `docs/oss-hygiene.md` (setup de `.harness/oss-hygiene.toml`, `.harness/oss-denylist.local` no `.gitignore` e CI Secret `KUARA_OSS_DENYLIST`), referenciar em `harness/packs/github/rules/github.md` e regenerar o catálogo público com `uv run python tools/public_catalog.py --write`.
  - **Verificação:** `uv run pytest tests/harness/test_oss_hygiene.py tests/harness/test_profiles.py tests/harness/test_public_catalog.py -q && uv run python scripts/harness/verify.py --fast`

- [ ] 3. Adicionar checklist `PUBLIC_REPO_HYGIENE` nos revisores/skills e regra de `progress.md` em `spec-driven`
  - _Requisitos: 4.1, 4.2, 4.3, 4.4_
  - _Depende de: 1_
  - Escrever testes determinísticos em `tests/harness/test_oss_hygiene.py` validando presença de `PUBLIC_REPO_HYGIENE` em `plugin/skills/review/SKILL.md`, `plugin/skills/review/references/checklist-auditoria-owasp.md`, `plugin/agents/code-reviewer.md`, `plugin/agents/security-auditor.md`, `plugin/skills/issue-craft/SKILL.md` e `plugin/skills/issue-craft/references/triage-and-lifecycle.md`, proibição de caminhos absolutos de host em `plugin/skills/spec-driven/SKILL.md` e `plugin/skills/spec-driven/resources/progress.md`, preservação da Revisão Inferencial de UI (`#22`) e respeito ao limite `<= 5.000` bytes LF nos `SKILL.md`.
  - Atualizar de forma cirúrgica os arquivos de revisores e skills mantendo os limites de bytes (`ADR-0011`) e o vocabulário de veredito intactos.
  - **Verificação:** `uv run pytest tests/harness/test_oss_hygiene.py tests/harness/test_check_structure.py tests/harness/test_issue_craft.py -q && uv run python scripts/harness/verify.py --fast`

- [ ] 4. Sanear o repositório `kuara`, ativar `oss-hygiene` em `harness.toml` e executar verificação integral
  - _Requisitos: 5.1, 5.2, 5.3_
  - _Depende de: 2, 3_
  - Substituir todos os caminhos absolutos de máquina em `specs/*/progress.md` (`wave-p1a-marketplace-thin-repo`, `wave-p1b-arch-refactor-fleet`, `frontmatter-budget-adr`, `py-code-hygiene`, `web-ui-sensor`, `web-ui-skills` e quaisquer outros reportados pelo sensor) por nomes relativos de worktree/branch, e substituir o prefixo legado em `plugin/skills/issue-craft/SKILL.md`, `plugin/skills/issue-craft/references/issue-templates.md` e `tests/harness/test_issue_craft.py` por `[APP-042]`.
  - Criar `oss-hygiene.toml` na raiz do `kuara` com isenções estritas e documentadas para arquivos de teste/guardas anti-SSRF legítimos, registrar o gate `oss-hygiene` (`fast = true`, `group = "harness"`) em `harness.toml` e confirmar que `check_oss_hygiene.py` retorna `exit 0` sobre o repositório inteiro.
  - Validar com `uv run python scripts/harness/verify.py` completo (`ALL GATES PASSED`, `exit 0`) e confirmar que nenhum arquivo selado (`harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`) foi alterado.
  - **Verificação:** `uv run python harness/packs/github/scripts/check_oss_hygiene.py && uv run python scripts/harness/verify.py`
