# Fluxo Standalone, Diagnóstico e Comandos (`harness-setup`)

Referência operacional detalhada do modelo standalone, diagnóstico por `--recommend` e passos `1` a `10` de configuração e migração de contexto.

## 1. Modelo Único Standalone (Core Bundle + Packs)

O `cli.py init` (também disponível via `ai-harness init` e `tools/install.py --agent`) opera em modo único **100% standalone**, projetando o kit localmente no repositório alvo em um único `.harness/` **sem exigir plugin global pré-instalado** em `~/.gemini/config/` ou `~/.claude/`:

- **Provedores (`--agent antigravity|claude|all|auto`):** selecione `antigravity` (projeta `.agents/`), `claude` (projeta `.claude/` e ponte `CLAUDE.md` importando `@AGENTS.md`), `all` (times mistos com `.agents/` e `.claude/` compartilhando um único `.harness/` e `AGENTS.md`) ou `auto` (detecta `[project].providers` ou diretórios já existentes).
- **Core Bundle (`kit-owned` em todo repositório):** `4` regras universais (`.agents/rules/{security,ai-security,behavior,testing}.md`), `5` subagentes core (`.agents/agents/{researcher,planner,implementer,code-reviewer,security-auditor}.md`) e `6` skills de workflow (`.agents/skills/{spec-fast-track,spec-driven,review,fix-bug,write-tests,git-worktree-flow}/`).
- **Packs declarativos:** além de regras, gates e hooks, cada pack selecionado em `--packs` projeta suas regras e `skills` declarados em `pack.toml` (e eventuais `agents` de packs customizados), com deduplicação automática de skills compartilhadas.

## 2. Detalhamento dos Passos `1` a `10`

1. **Diagnosticar o repositório e revisar MCPs recomendados (opt-in):**
   - Execute `python <ai-harness>/scripts/harness/cli.py init --recommend --target <repo> --json` (somente leitura) para inspecionar sinais objetivos de stack/arquitetura e revise com o humano o **Perfil** (`1`, `2` ou `3`), os packs recomendados entre os `13` disponíveis (`10` Core + `3` Contrib) e eventuais skills `standalone` (`--skills`), confirmando gerenciador de pacotes, comandos de teste e restrições de segurança.
   - Em projetos multi-repositório (com `docs/context/ecosystem-contracts.md`) ou ciclos de auditoria e hardening do ecossistema, avalie incluir opcionalmente via `--skills` as skills `standalone` `ecosystem-audit-triage` e `ecosystem-delivery-orchestrator`.
   - **Revisão opt-in de MCPs (`recommended_mcps`, `snippets` e `trifecta_audit`):** o payload `--json` lista os servidores MCP curados recomendados (`recommended_mcps`), `snippets` prontos por cliente e a pré-checagem de Tríade Letal (`trifecta_audit`). Apresente essas recomendações aplicando [mcp-governance](../../mcp-governance/SKILL.md) quando houver servidor ativo ou solicitado.
   - **Proibição estrita (`MCP09`):** agentes **nunca** criam, editam ou removem automaticamente arquivos de configuração MCP (como `mcp_config.json`, `.agents/mcp_config.json`, `.mcp.json` ou arquivos de usuário do cliente), e `cli.py init` jamais grava configurações MCP; qualquer habilitação em disco é ato manual opt-in exclusivo do humano.
2. **Simular a instalação (`cli.py init --dry-run`):**
   ```bash
   python <ai-harness>/scripts/harness/cli.py init --target <repo> --agent antigravity|claude|all|auto --packs <lista> --dry-run
   ai-harness init --target <repo> --agent all --profile <1|2|3> --packs <lista> --skills <lista> --dry-run
   python <ai-harness>/tools/install.py --target <repo> --agent <antigravity|claude|all|auto> --dry-run
   ```
   - `<lista>` em `--packs` é separada por vírgulas entre os `13` packs disponíveis (por exemplo `python,web-bff`); omita `--packs` e `--skills` se nenhum item adicional se aplicar. Em repositórios existentes com `.harness/config.toml` (ou `harness.toml` legado, migrado automaticamente para `.harness/config.toml`), omitir `--profile`, `--packs` ou `--skills` preserva o arquivo existente; use `--sync-config` apenas para atualizar `.harness/config.toml` mantendo comentários.
   - Quando o **Sinal de harness próprio** estiver presente, execute o roteiro de [adocao.md](../resources/adocao.md) antes do `init` sem `--dry-run`, nas fases **Inventário**, **Decisões**, **Aplicação** e **Verificação**.
3. **Instalar o kit local standalone:** rode sem `--dry-run` para projetar `.harness/` (runtime sem `init.py`/`catalog.py`, `.harness/core.toml`, `.harness/baseline.json`, `.harness/catalog.toml` e `.harness/packs/<pack>/` sem `rules/`), Core Bundle, skills do perfil e itens dos packs e `--skills` habilitados (com resolução transitiva de `requires_skills`). Use `--force` apenas com autorização explícita do humano para atualizar arquivos `kit-owned`.
4. **Preencher a Camada Quente (`Core Memory`):** substitua todo "A definir" em `.harness/project/{product,tech,structure}.md` (`<= 80` linhas cada; no Perfil 1 mantenha `product.md` em 1 parágrafo). No `AGENTS.md`, preencha `## Projeto`, `## Stack`, `## Comandos` e `## Mapa de Conhecimento` (`<= 150` linhas, máximo `200`, sem catálogos inline).
5. **Configurar a Camada Morna (`Scoped / Recall Memory`):** mantenha `.harness/project/anti-patterns.md` (`trigger: model_decision`). No Perfil 3 (e subdomínios isolados no Perfil 2), crie regras por escopo em `.agents/rules/<camada>.md` com `trigger: glob` e `globs` estrito via Template 1 de [context-templates.md](../resources/context-templates.md). Valores de frontmatter com `: ` devem vir entre aspas duplas e cada arquivo deve permanecer `< 24000` bytes.
6. **Estruturar a Camada Fria e Contratos:** apenas no Perfil 3, instancie somente os arquivos necessários em `docs/context/` (`pipeline-summary.md`, `data-catalog.md`, `integrations.md`) a partir dos Templates 2–4 de [context-templates.md](../resources/context-templates.md) e indexe cada arquivo em `## Mapa de Conhecimento` do `AGENTS.md` dizendo exatamente **quando** lê-lo. Isole schemas, ontologias e contratos de produção em `contracts/` ou `schemas/`.
7. **Migrar contexto legado (quando aplicável):** em pastas ad-hoc (`memory/`, `context/`, `knowledge/` ou pastas de outros agentes), aplique a **Tabela de Mapeamento para Migração** de [context-templates.md](../resources/context-templates.md) e remova duplicatas obsoletas após confirmar com o humano.
8. **Avaliar subagente especialista local (Perfil 3):** avalie com o humano criar na pasta de agentes do provedor ativo seguindo [create-specialist](../../create-specialist/SKILL.md).
9. **Configurar `.harness/config.toml`, revisar hooks e registrar ADR:**
   - Ajuste `[project].name`, `[packs].enabled`, `[secrets].extra_patterns` (sem valores reais) e gates da stack em `.harness/config.toml` (lista `argv`, `fast = true` apenas nos rápidos), sem enfraquecer `.harness/core.toml`.
   - No Google Antigravity, revise `.agents/hooks.json`: comandos `python ../.harness/runtime/cli.py hook <evento> --agent antigravity` sem aspas duplas (`python3` em Unix se `python` não for Python 3). No Claude Code, revise `.claude/settings.json`. No OpenAI Codex, confira `.codex/hooks.json` e use `/hooks` para revisar a confiança. Nunca edite hooks sem aprovação explícita do humano.
   - Registre perfil, packs ativos e convenções em `docs/adr/` (nos Perfis 2 e 3).
10. **Validar nos sensores:** no repositório alvo, execute `python .harness/runtime/doctor.py`, `python .harness/runtime/check_structure.py` e `python .harness/runtime/verify.py` (todos com código `0`) e apresente a saída real.
