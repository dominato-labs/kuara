---
name: create-specialist
license: MIT
compatibility: "Requer Python >= 3.11 (stdlib) para check_structure.py e verify.py."
description: "Cria e padroniza subagentes especialistas consultivos somente leitura em .agents/agents/<dominio>-architect.md após triagem objetiva, com grounding híbrido em skills, MCP, docs oficiais e release notes. Use ao criar especialista local em repositório com MCP exclusivo, bulk_data, paralelismo read-only ou verificação non-author. Não use para criar subagentes globais nem quando Skills e regras de pack bastarem."
---

# Criação de Subagentes Especialistas Locais (`<dominio>-architect`)

Padroniza a criação de subagentes especialistas locais **consultivos somente leitura** (`tools: [read_file, search_web]`) em `.agents/agents/<dominio>-architect.md`, voltados à higiene de contexto (*Prefix Caching* & *Observation Masking*).

Consulte os arquivos de referência e recursos:
- [Triagem, Grounding Híbrido e Arquétipos](references/triagem-e-grounding.md) — 4 critérios objetivos pré-criação, 4 eixos detalhados, regras de frontmatter e tabela por arquétipo.
- Exemplar e molde estrutural: [specialist-example.md](resources/specialist-example.md) (`billing-ledger-architect`) e [specialist-template.md](resources/specialist-template.md).

## Quando NÃO usar

- Para criar subagentes no catálogo global do plugin (restrito aos `5` subagentes estruturais core).
- Quando nenhum dos `4` critérios de triagem (MCP exclusivo, `bulk_data`, paralelismo *read-only*, verificação *non-author*) se aplicar — prefira uma Skill + regra de pack + `researcher`.
- Para configurar o harness inteiro do repositório -> use [harness-setup](../harness-setup/SKILL.md).

## Roteiro Resumido (4 Passos)

1. **Triagem pré-criação:** comprove pelo menos `1` dos `4` critérios (MCP exclusivo, isolamento `bulk_data`, paralelismo *read-only*, verificação *non-author*); caso contrário, não crie o agente.
2. **Mapear os 4 Eixos:** (1) Base de engenharia (skills + regras locais), (2) Grounding híbrido (MCP + `contracts/`/`docs/context/`), (3) Docs oficiais (`domain=...`) + ao menos 1 URL de Release Notes, (4) 4–6 invariantes verificáveis.
3. **Instanciar template:** leia [specialist-template.md](resources/specialist-template.md) e [specialist-example.md](resources/specialist-example.md); salve exclusivamente em `.agents/agents/<dominio>-architect.md` com `name` igual ao arquivo, `description` entre aspas duplas (`30..1024` chars), `subagent: true`, `mainAgent: false`, `tools: [read_file, search_web]`, sem nomes reservados ou chaves duplas, preservando **Grounding Híbrido**, **OWASP (`LLM01`/`ASI01`/`MCP03`/`LLM02`)** e **`send_message`** (`VEREDITO: PASS` | `VEREDITO: FAIL`).
4. **Validar nos sensores:** execute `python scripts/harness/check_structure.py` (`STRUCTURE VALID`) e `python scripts/harness/verify.py --fast` com código `0`.
