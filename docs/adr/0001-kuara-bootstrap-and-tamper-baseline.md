# ADR-0001: Bootstrap do Kûara, Raiz de Recuperação e Baseline Anti-Tamper

- Date: 2026-12-29
- Status: Accepted

## Context

O **Kûara** (`kuara`) nasce como um repositório open source independente (licença MIT, versão inicial `0.1.0`, `https://github.com/MatheusR0drigues/kuara`), extraído seletivamente do núcleo limpo do `ai-harness v0.27.0` após a aposentadoria dos exportadores e workflows de espelho (Wave 2 / `ADR-0076`).

O repositório de origem acumulava `50` pastas históricas em `specs/` e `74` ADRs do ciclo anterior. Para iniciar o Kûara com histórico enxuto sem perder nenhuma garantia mecânica de segurança ou integridade, precisamos consolidar os controles invariantes herdando as decisões de raiz de recuperação (`ADR-0009`) e detecção de adulteração por SHA-256 (`ADR-0014`).

## Decision

1. **Extração seletiva limpa (`0.1.0`):** manter integralmente `scripts/harness/`, `plugin/` (`52` skills, `5` subagentes, `4` regras core + `AGENTS.md`, scripts compartilhados), `harness/` (`core.toml`, `catalog.toml`, `mcp-catalog.toml`, `baseline.json`, `templates/`, `16` packs), `packages/spec-board-mcp/`, `tools/` essenciais e a suíte determinística `tests/harness/`, omitindo `specs/` legadas e consolidando os ADRs fundacionais em `docs/adr/0001`..`0003`.
2. **Posicionamento de marca com atrito mínimo:** adotar `kuara` como nome do pacote Python, CLI (`src/kuara/`), manifesto do plugin (`plugin/plugin.json`) e projeto (`harness.toml`), mantendo os diretórios internos `.harness/` e `scripts/harness/` por clareza semântica e preservação comportamental dos hooks e guardas.
3. **Raiz de recuperação bloqueada (herda `ADR-0009`):** `scripts/harness/cli.py` é copiado byte a byte sem alteração e permanece editável apenas pelo mantenedor humano fora de sessões automatizadas.
4. **Baseline anti-tamper (herda `ADR-0014`):** `harness/baseline.json` continua protegendo por digest SHA-256 (LF) todos os `22` arquivos de controle (`scripts/harness/*.py`, `harness/core.toml` e `.agents/hooks.json`). Os únicos dois arquivos protegidos ajustados no bootstrap `0.1.0` são `scripts/harness/doctor.py` (`KIT_VERSION = "0.1.0"` e string `kuara 0.1.0 (standalone)`) e `scripts/harness/check_structure.py` (`PLUGIN_NAME = "kuara"`), com atualização explícita de `harness/baseline.json` via `check_tamper.py --update`.

## Consequences

- O repositório `kuara` parte de uma linha de base 100% determinística (`verify.py` e `pytest` verdes) livre de dívida histórica de `specs/` e exportadores legados.
- Toda evolução futura em `scripts/harness/`, `harness/core.toml` ou `.agents/hooks.json` continua exigindo ADR em `docs/adr/` e atualização humana explícita via `check_tamper.py --update`.
