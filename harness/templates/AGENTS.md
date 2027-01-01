# AGENTS.md

Contrato operacional autossuficiente e neutro para agentes de engenharia (Google Antigravity, Claude Code e OpenAI Codex, inclusive times mistos via `--agent all`) neste repositório. Em consumidores Claude Code, `CLAUDE.md` importa diretamente este arquivo via `@AGENTS.md`.
Este arquivo é um mapa enxuto (até 150 linhas, limite de 200). Consulte o Core Bundle, os packs e as skills do provedor ativo.

## Projeto

Ainda não preenchido. Antes de iniciar trabalho de feature, registre propósito, usuários e escopo em `.harness/project/product.md` (ou acione a skill `harness-setup` a partir do repositório fonte `ai-harness`).

## Stack

Ainda não definida. Execute `harness-setup` para configurar `.harness/config.toml` e ativar os packs aplicáveis entre os 13 disponíveis (`python`, `node`, `web-ui`, `web-bff`, `terraform`, `data-engineering`, `data-contracts`, `api-contracts`, `ai-agents`, `github`, `azure-cloud`, `databricks`, `bi-pbip`) e políticas opcionais em `[policies.*]` (`research`, `release`). O runtime de hooks e gates usa apenas biblioteca padrão Python (`>= 3.11`).

## Comandos

Em sistemas Unix onde `python` apontar para Python 2 ou não existir, utilize `python3` nos comandos abaixo.

| Objetivo | Comando |
| :--- | :--- |
| Gate completo (antes de concluir entrega) | `python .harness/runtime/verify.py` |
| Gate parcial entre tarefas (`--fast`) | `python .harness/runtime/verify.py --fast` |
| Diagnóstico do ambiente | `python .harness/runtime/doctor.py` |
| Varredura de segredos | `python .harness/runtime/check_secrets.py` |
| Varredura de conteúdo não confiável | `python .harness/runtime/check_untrusted.py` |
| Auditoria de baseline de controles | `python .harness/runtime/check_controls.py` |
| Varredura estática de riscos de código | `python .harness/runtime/check_code_risks.py` |
| Validação de especificações | `python .harness/runtime/validate_spec.py --all` |
| Verificação estrutural do harness | `python .harness/runtime/check_structure.py` |

## Topologia do Repositório

- `.harness/project/`: propósito, stack, estrutura e registro de erros mantidos pelo projeto.
- Core Bundle do provedor ativo: quatro instruções (`security.md`, `ai-security.md`, `behavior.md`, `testing.md`), 5 subagentes core, especialistas locais declarados por provedor e seis skills de workflow.
- OpenAI Codex: consulte primeiro `.codex/instructions/core/` e depois as instruções aplicáveis em `.codex/instructions/packs/` e `.codex/instructions/policies/`. Skills de projeto ficam no diretório .agents/skills, compartilhadas com Antigravity.
- Claude Code: `CLAUDE.md` importa este contrato. Antigravity e Codex leem `AGENTS.md`.
- `specs/<feature>/`: especificações `spec-driven` (`requirements.md`, `design.md`, `tasks.md`, `progress.md`).
- `.harness/runtime/`: runtime `stdlib-only` de hooks, guardas e sensores determinísticos.
- `.harness/core.toml` e `.harness/config.toml`: baseline de controles e configuração local do projeto.
- `docs/context/<arquivo>.md`: contexto topológico sob demanda em repositórios de domínio rico (Perfil 3: catálogos, pipelines, integrações).
- `contracts/<dominio>.*` ou `schemas/<dominio>.*`: contratos consumidos em produção (fora dos diretórios de configuração de agentes).
- `docs/adr/`: registros de decisões arquiteturais.

## Convenções Críticas

- **Zero credenciais hardcoded:** use variáveis de ambiente, vaults ou ADC/OIDC; nunca imprima segredos nem dados pessoais (PII) em logs ou prompts.
- **Evidência ou zero:** nunca declare conclusão, correção ou aprovação sem saída real de comando executado após a última edição ou referência exata `arquivo:linha`.
- **Integridade de sensores:** nunca afrouxe asserções, marque `skip` ou edite guardas/testes apenas para forçar passagem verde.
- **Segurança de código:** proibido `eval`/`exec`, desserialização com `pickle`, `shell=True` e TLS com `verify=False`.
- **Git e PR:** trabalhe sempre em branch de feature, nunca em `main`/`master`; a worktree dedicada (`../wt-<repo>-<slug>`) é opcional; commit após tarefa com `verify --fast` verde e push em branch de feature são livres; abrir PR exige permissão explícita no fim da demanda.

## Comportamento do Agente

- Leia os arquivos relevantes antes de editar; declare premissas e pergunte objetivamente se houver ambiguidade de contrato.
- Faça mudanças cirúrgicas no escopo exato pedido; preserve comentários e docstrings alheios à mudança.
- **Ciclo anti-loop:** após 2 falhas consecutivas na mesma abordagem, pare imediatamente, analise a causa raiz e mude a estratégia ou consulte o usuário.
- Em tarefas não triviais ou de contexto longo, releia explicitamente o diff antes de finalizar (`git diff --stat` e inspeção das alterações).

## Fluxo de Trabalho

1. **Tier 0 (Micro — 1–2 arquivos triviais):** edição direta + `python .harness/runtime/verify.py --fast` + inspeção do diff.
2. **Tier 1 (Fast-Track — até 3–5 arquivos sem contrato/segurança):** plano curto inline (`spec-fast-track`, sem criar pasta de spec), delegação ao `researcher` no tier `fast` e ao `implementer` no tier `balanced` (escala para `inherit` após 1 falha de gate), `python .harness/runtime/verify.py --fast` e `git diff --stat`.
3. **Tier 2 (`spec-driven` completo):** feature, contrato, arquitetura, segurança ou `>5` arquivos seguem `specs/<feature>/` (`Specify -> Design -> Tasks -> Implement`), `python .harness/runtime/verify.py`, `git diff --stat` e auditoria (`review` / `code-reviewer`, mais `security-auditor` se sensível).
4. **Bug:** skill `fix-bug`; o teste de regressão automatizado é escrito antes da correção e precisa reproduzir a falha; o bug não trivial vira entrada no Registro de erros.

## Critério de Pronto

- Requisitos e critérios de aceite aplicáveis cobertos por testes determinísticos (sem rede real, relógio real ou `sleep` longo).
- `python .harness/runtime/verify.py` retornando código `0` após a edição final.
- `git diff --stat` auditado sem arquivos fora do escopo ou segredos residuais.

## Mapa de Conhecimento

- **Camada Quente:** `AGENTS.md`, instruções de segurança do provedor e regras do projeto em `.harness/project/`.
- **Camada Morna:** regras de comportamento e testes, packs ativos e skills.
- **Camada Fria (sob demanda):** subagentes, `docs/context/<arquivo>.md` (Perfil 3) e decisões arquiteturais em `docs/adr/`.
- **Registro de erros (sob demanda):** `.harness/project/anti-patterns.md`; projeto com registro próprio troca este caminho.
- **Baseline de controles:** `.harness/core.toml` e `.harness/config.toml`.
