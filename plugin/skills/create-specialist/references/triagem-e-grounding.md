# Triagem, Grounding Híbrido e Arquétipos (`create-specialist`)

Referência completa para os 4 critérios pré-criação, os 4 eixos de grounding híbrido, validação do frontmatter e arquétipos de subagentes especialistas locais no diretório de agentes do provedor ativo.

## 1. Destino Único e Triagem Obrigatória Pré-Criação

- **Destino permitido:** diretório de agentes do provedor ativo, no repositório alvo (nunca crie especialistas no catálogo global do plugin, que preserva apenas os `5` subagentes estruturais core).
- **Regra de decisão (Triagem):** antes de criar um subagente local, comprove a presença de **pelo menos `1` dos `4` critérios objetivos** abaixo:
  1. **Ferramenta ou servidor MCP exclusivo** que o agente pai/coordenador não possui ou não deve manter carregado no contexto principal.
  2. **Isolamento dedicado de `bulk_data`** para absorver leitura pesada de schemas, catálogos, ontologias ou logs volumosos sem poluir o contexto principal.
  3. **Paralelismo somente leitura (*read-only*) independente** para investigar frentes técnicas separadas em janelas isoladas.
  4. **Verificação limpa por agente não-autor (*non-author*)** sobre domínio especializado, separada do contexto de quem implementou.
- **Quando nenhum dos `4` critérios se aplicar:** não crie subagente local; documente o conhecimento em **Skill** (`SKILL.md` + `references/`), adicione ponteiros em **Regra de Pack** (`glob` ou `model_decision`) e use o subagente core `researcher` para leituras de código.

## 2. Roteiro Detalhado: Os 4 Eixos do Especialista Local

Se houver ambiguidade sobre escopo, MCP ou regras locais, entreviste o humano antes de gerar o arquivo para fechar os 4 eixos:

1. **Eixo 1 — Base de Engenharia (`ai-harness` + Regras Locais):**
   - Liste as skills do harness (`../../<skill>/SKILL.md` ou `.agents/skills/<skill>/SKILL.md`) e as regras locais do projeto (`.harness/project/tech.md`, `.harness/project/structure.md` e regras de packs ativos) que regem o domínio.
2. **Eixo 2 — Grounding Híbrido (MCP + Contratos do Repositório):**
   - Defina os servidores MCP do domínio e os contratos locais (`contracts/`, `docs/context/`) aplicáveis.
   - Estruture o protocolo em **Modo Híbrido**: consulta direta ao MCP quando acessível no subagente, ou lista objetiva do que o coordenador deve confirmar no MCP antes de enviar ao `implementer`.
3. **Eixo 3 — Mapa de Documentação Oficial e Canal de Release / Patch Notes:**
   - Restrinja pesquisa web a domínios oficiais explícitos (`domain="<dominio-oficial>"`).
   - Mapeie explicitamente ao menos 1 URL de **Release Notes / Patch Notes / Changelog** para checar versões vigentes, recursos em Preview vs. GA, depreciações e breaking changes pós-corte de treinamento.
4. **Eixo 4 — Invariantes Inegociáveis e Guia para o `implementer`:**
   - Escreva 4 a 6 invariantes técnicas objetivas e verificáveis do domínio (sem prosa genérica) e defina como o especialista orienta o `implementer` em código modular e testes determinísticos.

## 3. Regras de Instanciação do Template

1. Leia [specialist-template.md](../resources/specialist-template.md) e o exemplar canônico interno [specialist-example.md](../resources/specialist-example.md) (`billing-ledger-architect`).
2. Use `<dominio>-architect` para o nome e selecione somente capacidades de leitura e pesquisa.
3. Use o destino e a configuração do provedor ativo:

   | Provedor | Caminho | Configuração |
   | :--- | :--- | :--- |
   | Google Antigravity | `.agents/agents/<dominio>-architect.md` | YAML com `subagent: true`, `mainAgent: false`, `commandExecutionPolicy: off` e `tools: [read_file, search_web]`. |
   | Claude Code | `.claude/agents/<dominio>-architect.md` | YAML com `name`, `description`, `model: haiku` e ferramentas `Read, WebSearch`. |
   | OpenAI Codex | `.codex/agents/<dominio>-architect.toml` | TOML com `name`, `description`, `developer_instructions`, `model = "gpt-6-luna"`, `features.shell_tool = false` e `features.request_permissions_tool = false`. |

4. Encaminhe ao coordenador a coleta de dados que exigir ferramentas indisponíveis ao especialista.

5. Garanta que o corpo preserve as seções de **Grounding Híbrido**, **Guardrails OWASP (`LLM01`/`ASI01`/`MCP03`/`LLM02`)** e **Entrega ao coordenador** com exatamente uma linha `VEREDITO: PASS` ou `VEREDITO: FAIL`.

## 4. Checklist Rápido dos 4 Eixos por Arquétipo Local

| Arquétipo Local | Base Local (Eixo 1) | Grounding Híbrido / MCP (Eixo 2) | Docs Oficiais e Release Notes (Eixo 3) | Invariantes-Chave (Eixo 4) |
| :--- | :--- | :--- | :--- | :--- |
| **Domínio Transacional / Ledger** (`billing-ledger-architect`) | `.harness/project/{tech,structure}.md`, `data-contracts-odcs`, `postgres-ci-integration`, `resilience-patterns` | Contratos em `contracts/` + MCP de catálogo/esquema interno | `www.postgresql.org`, `docs.pydantic.dev` + Release Notes PostgreSQL e Pydantic | Partidas dobradas (`débitos == créditos`), append-only sem `UPDATE`/`DELETE`, `idempotency_key` única, zero PII em logs |
| **Integração / Plataforma Interna** (`<sistema>-architect`) | `.harness/project/{tech,structure}.md`, skills de API/dados aplicáveis e regras de pack | MCP exclusivo do sistema interno + schemas OpenAPI/ODCS locais | Domínios oficiais dos fornecedores + canais de Release Notes vigentes | Contratos tipados na fronteira, timeout/backoff explícito, menor privilégio e testes determinísticos offline |
