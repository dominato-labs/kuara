# Instalação em 1 Prompt com Agente (`INSTALL_WITH_AGENT.md`)

Este guia permite configurar o `ai-harness` em qualquer repositório com **1 único prompt** ao seu agente de engenharia (**Antigravity**, **Claude Code**, **OpenAI Codex** ou times mistos com `--agent all`). O fluxo combina descoberta determinística (`--recommend`), confirmação humana explícita e projeção modular (`--agent`, `--profile`, `--packs`, `--skills`).

---

## Prompt Pronto para Copiar e Colar

> Substitua `<caminho-do-ai-harness>`, `<caminho-do-alvo>` e `<antigravity|claude|codex|all|auto>` antes de enviar ao agente.

```text
Instale e configure o ai-harness neste repositório a partir de <caminho-do-ai-harness> (provedor: <antigravity|claude|codex|all|auto>, alvo: <caminho-do-alvo>):
1. Rode `python <caminho-do-ai-harness>/scripts/harness/cli.py init --recommend --target <caminho-do-alvo> --json` para inspecionar sinais do projeto e recomendar `--profile`, `--packs` e `--skills`.
2. Mostre o resumo recomendado (perfil, packs, skills e motivos) e peça minha confirmação antes de gravar qualquer arquivo.
3. Após minha aprovação, simule com `--dry-run` e instale usando `python <caminho-do-ai-harness>/tools/install.py --agent <antigravity|claude|codex|all|auto> --vendored --target <caminho-do-alvo> --profile <1|2|3> --packs <lista> --skills <lista>` (ou `uvx kuara init --agent <antigravity|claude|codex|all|auto> --vendored ...` quando instalado via `uvx`).
4. Siga `<caminho-do-ai-harness>/plugin/skills/harness-setup/SKILL.md` para preencher as camadas Quente, Morna e Fria e finalize executando `python .harness/runtime/doctor.py` e `python .harness/runtime/verify.py` com saída real.
```

---

## Fluxo Determinístico Executado pelo Agente

### 1. Descobrir sinais e recomendar (`--recommend`)

```bash
python <ai-harness>/scripts/harness/cli.py init --recommend --target <repo> --json
```

O comando `catalog.py` inspeciona apenas nomes de diretórios e manifestos não-symlink (`<= 262144` bytes) em modo somente leitura, sugerindo:
- `--profile <1|2|3>` (`1` `essential`, `2` `standard`, `3` `platform`);
- `--packs <lista>` entre os `16` packs coesos de [docs/CATALOG.md](docs/CATALOG.md);
- `--skills <lista>` para skills `standalone` aplicáveis ao projeto (com resolução transitiva automática de `requires_skills`).

### 2. Confirmar seleção e simular (`--dry-run`)

Antes da escrita, o agente confirma com o humano o provedor, o perfil, os packs e as skills selecionadas e executa uma simulação `--dry-run`:

```bash
python <ai-harness>/tools/install.py --agent <antigravity|claude|codex|all|auto> --vendored --target <repo> --profile <1|2|3> --packs <lista> --skills <lista> --dry-run
```

Se o repositório já possuir `.harness/config.toml` (ou `harness.toml` legado, que é migrado automaticamente para `.harness/config.toml`) e o objetivo for atualizar `[project].providers`, `[project].profile`, `[packs].enabled` e `[skills].enabled`, acrescente `--sync-config` (comentários e gates customizados são preservados).

### 3. Projetar no provedor escolhido (`kuara init` ou `tools/install.py`)

```bash
# Google Antigravity (.agents/ + hooks.json)
python <ai-harness>/tools/install.py --agent antigravity --vendored --target <repo> --profile 2 --packs python,web-bff --skills verify-app

# Claude Code (CLAUDE.md + .claude/settings.json)
python <ai-harness>/tools/install.py --agent claude --vendored --target <repo> --profile 2 --packs python,web-bff --skills verify-app

# OpenAI Codex (.codex/hooks.json + .agents/skills/)
python <ai-harness>/tools/install.py --agent codex --vendored --target <repo> --profile 2 --packs python,web-bff --skills verify-app

# Times mistos (um único .harness/ + .agents/ + .claude/ + .codex/)
python <ai-harness>/tools/install.py --agent all --vendored --target <repo> --profile 2 --packs python,web-bff --skills verify-app

# Detecção automática a partir de [project].providers ou artefatos de provedores no projeto
uvx kuara init --agent auto --vendored --target <repo> --profile 2 --packs python,web-bff --skills verify-app
```

Para uso direto a partir da fonte canônica, `python <ai-harness>/scripts/harness/cli.py init --target <repo> --agent <antigravity|claude|codex|all|auto> --vendored ...` tem o mesmo efeito. A flag `--dialect` permanece aceita como alias retrocompatível de `--agent` em `tools/install.py`.

Os exemplos instalam o runtime no projeto com `--vendored`. Mantenha Python 3.11 ou superior disponível como `python` no `PATH` do cliente. Para usar o modo padrão, instale `kuara` de forma persistente no `PATH` do cliente e rode `kuara doctor` e `kuara verify` no repositório alvo.

### 4. Especializar contexto e validar sensores

Siga o roteiro de `<ai-harness>/plugin/skills/harness-setup/SKILL.md` para preencher a Camada Quente (`AGENTS.md`, `CLAUDE.md` com `@AGENTS.md` e regras `product.md`, `tech.md`, `structure.md`), ajustar a Camada Morna (`anti-patterns.md` / regras por `glob`) e organizar a Camada Fria (`docs/context/`, `docs/adr/`) quando Perfil `3`. Em times mistos (`--agent all`), mantenha sincronizadas as regras de contexto do projeto. Valide primeiro no repositório alvo:

```bash
python .harness/runtime/doctor.py
python .harness/runtime/verify.py
```

No Codex, revise a confiança dos hooks no comando `/hooks` do cliente depois da validação.

---

## Regras de Segurança no Onboarding

- O `tools/install.py` recusa `--target` inexistente, o próprio repositório fonte `ai-harness`, combinações divergentes de `--agent` e `--dialect` e os diretórios globais `~/.gemini`, `~/.claude`, `~/.codex` e destinos em `$CODEX_HOME`.
- Em upgrade (`--force`), omitir `--profile`, `--packs` ou `--skills` preserva automaticamente o que já está declarado em `.harness/config.toml` (ou `harness.toml` legado) no alvo.
- Para explorar todas as opções do catálogo sem instalar nada, execute `python <ai-harness>/scripts/harness/cli.py init --catalog`.
