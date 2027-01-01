---
name: harness-setup
license: MIT
compatibility: "Requer Python >= 3.11 (stdlib) para cli.py init, doctor.py, check_structure.py e verify.py."
description: "Diagnostica o porte do repositório (Perfis 1-3), instala o harness via cli.py init com packs e organiza as camadas Quente, Morna e Fria. Use ao inicializar, especializar ou migrar o harness. Não use para criar subagentes locais nem conduzir specs Tier 2."
---

# Configuração do Harness e Arquitetura de Contexto (`harness-setup`)

O código do harness permanece genérico; o projeto é especializado editando dados (`AGENTS.md`, `.harness/config.toml`, `.harness/project/`, `docs/context/`). Entreviste o humano se houver ambiguidade.

- [Perfis, Camadas e Packs](references/perfis-e-camadas.md) — 3 camadas (`Core`, `Scoped/Recall`, `Archival`), árvore dos 3 perfis e tabela dos `13` packs + políticas opt-in.
- [Fluxo Standalone e Diagnóstico](references/fluxo-e-diagnostico.md) — `--agent antigravity|claude|all|auto`, Core Bundle, MCPs (`recommended_mcps`, `trifecta_audit`) e comandos.
- Apoio: [resources/adocao.md](resources/adocao.md) e [resources/context-templates.md](resources/context-templates.md).

## Quando NÃO usar

- Para criar um subagente especialista local na pasta de agentes do provedor ativo -> use [create-specialist](../create-specialist/SKILL.md).
- Para conduzir o ciclo de uma feature ou mudança arquitetural -> use [spec-driven](../spec-driven/SKILL.md) ou `spec-fast-track`.
- Para auditar servidores MCP isoladamente -> use [mcp-governance](../mcp-governance/SKILL.md).

## Passos

1. **Diagnosticar e revisar MCPs (opt-in):** rode `python <ai-harness>/scripts/harness/cli.py init --recommend --target <repo> --json` e confirme Perfil (`1`, `2` ou `3`), packs (`13` disponíveis) e `--skills` (`ecosystem-audit-triage`/`ecosystem-delivery-orchestrator` se multi-repo). Revise `recommended_mcps` com [mcp-governance](../mcp-governance/SKILL.md); agentes **nunca** editam arquivos MCP (`MCP09`).
2. **Simular a instalação (`cli.py init --dry-run`):** rode `cli.py init --target <repo> --agent antigravity|claude|all|auto --packs <lista> --dry-run` (ou `ai-harness init` / `tools/install.py`) e mostre o plano ao humano. Quando o Sinal de harness próprio está presente, execute [resources/adocao.md](resources/adocao.md) antes do `init` sem `--dry-run`, nas fases Inventário, Decisões, Aplicação e Verificação.
3. **Instalar o kit standalone:** rode sem `--dry-run` (`--sync-config` para atualizar `.harness/config.toml`; `--force` só com autorização explícita).
4. **Camada Quente (`Core Memory`):** preencha `.harness/project/{product,tech,structure}.md` (`<= 80` linhas cada; Perfil 1 com 1 parágrafo em `product.md`) e `AGENTS.md` (`<= 150` linhas, máx. `200`).
5. **Camada Morna (`Scoped / Recall`):** mantenha `anti-patterns.md` e, no Perfil 3 (ou subdomínios Perfil 2), crie `.agents/rules/<camada>.md` (`trigger: glob`, Template 1 de `context-templates.md`, `< 24000` bytes).
6. **Camada Fria e Contratos:** apenas no Perfil 3, crie os arquivos necessários em `docs/context/` (Templates 2–4), indexe em `## Mapa de Conhecimento` e isole contratos em `contracts/` ou `schemas/`.
7. **Migrar contexto legado:** aplique a Tabela de Mapeamento de `context-templates.md` em pastas ad-hoc e remova duplicatas após confirmação.
8. **Avaliar especialista local (Perfil 3):** avalie na pasta de agentes do provedor ativo via [create-specialist](../create-specialist/SKILL.md).
9. **Ajustar `.harness/config.toml`, hooks e ADR:** configure `[project]`, `[packs]`, `[secrets].extra_patterns` e gates sem enfraquecer `.harness/core.toml`; confira o arquivo de hooks do provedor e o estado de confiança do projeto (sem editar hooks sem aprovação) e registre ADR nos Perfis 2 e 3.
10. **Validar nos sensores:** execute `doctor.py`, `check_structure.py` e `verify.py` em `.harness/runtime/` com código `0` e cole a saída real.

## Contrato de Saída

- Perfil selecionado (**Perfil 1**, **Perfil 2** ou **Perfil 3**) justificado pelos 4 critérios.
- Arquivos gravados pelo `init` e packs ativos em `.harness/config.toml`.
- Camadas Quente, Morna e Fria (Perfil 3) preenchidas dentro do orçamento e indexadas no `AGENTS.md`.
- ADR em `docs/adr/` e saída real verde de `doctor.py`, `check_structure.py` e `verify.py`.
