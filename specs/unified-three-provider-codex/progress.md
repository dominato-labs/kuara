# Progresso: Arquitetura Multi-Provedor Unificada e Provedor OpenAI Codex

- **Feature:** `unified-three-provider-codex` em `specs/unified-three-provider-codex/`
- **Fase atual:** Done, baseline selada
- **Última atualização:** 2027-01-01

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** Multi-Provider vNext (Antigravity + Claude Code + OpenAI Codex)
- **Concluído:** Três ondas implementadas, revisões independentes com PASS e Tarefa 5.1 concluída com a selagem autorizada pelo dono. Os quatro gates da spec passaram.
- **Em andamento:** nenhuma tarefa da spec.
- **Bloqueios e anti-loop:** nenhum.
- **Próximo passo:** Entrega local disponível na worktree.

## Gates

- [x] Gate 1 (Specify): sensor=`SPEC VALID` | aprovação=`sessão principal, 2027-01-01`
- [x] Gate 2 (Design): sensor=`SPEC VALID` | aprovação=`sessão principal, 2027-01-01`
- [x] Gate 3 (Tasks): sensor=`SPEC VALID` | aprovação=`sessão principal, 2027-01-01`
- [x] Gate 4 (Implement): sensor=`ALL GATES PASSED` (17 gates, código 0) | revisão=`VEREDITO: PASS` (código e segurança) | selagem autorizada pelo dono

## Evidência do Bootstrap

- `uv run python scripts/harness/validate_spec.py specs/unified-three-provider-codex` (0): `SPEC VALID: specs/unified-three-provider-codex`.
- `uv run python scripts/harness/validate_spec.py --all`: 21 specs com `SPEC VALID`.
- Estrutura, segredos e conteúdo não confiável: `STRUCTURE VALID`, `SECRET SCAN PASSED` e `UNTRUSTED CONTENT SCAN PASSED`.
- Integridade antes de editar código: `CONTROLS INTACT (6 gate(s), 10 guard(s))` e `TAMPER CHECK PASSED (31 file(s) verified)`.
- Catálogo público: `PUBLIC CATALOG CHECK PASSED`. Dependências do verificador do spec-board instaladas com `npm ci` na árvore de trabalho.
- Gate completo sobre a base de código `55c707b`, com o bootstrap da spec: `ALL GATES PASSED` (17 gates, código 0). Após os ajustes de design, validação de todas as specs, estrutura, segredos, conteúdo não confiável e higiene OSS saíram com 0.

## Parecer do Gate 2

- APROVADO COM AJUSTES. O desenho documenta a separação entre bloqueio do hook de PR e confirmação nativa, inclui proteção dos diretórios pai e normalização de `CODEX_HOME` e restringe as respostas do Codex aos campos de saída documentados.
- O bloco TOML usa chaves pontuadas antes do conteúdo manual. Uma prova com `tomllib` confirmou a preservação das chaves raiz e mostrou que acrescentá-las no fim de um arquivo que já tem tabelas muda seu escopo.
- Validação após os ajustes: `SPEC VALID: specs/unified-three-provider-codex` (0).

## Evidência da Implementação

- Tarefa 1.1. Red: 11 falhas esperadas de registro, capacidades e compilação. Green: testes focados de dialeto, configuração, init e lifecycle saíram com 0. A verificação do lifecycle usa um projeto de teste temporário e mantém a checagem real por projeto.
- Tarefa 1.1. Ruff lint/formato, Pyright, validação das 21 specs, estrutura, segredos, conteúdo não confiável, riscos de código, catálogo, higiene OSS, determinismo e integridade dos testes saíram com 0.
- Tarefa 1.1. Pytest completo: 7045 passaram, 2 falharam (código 1). As falhas nos testes de controles e baseline da raiz confirmam a mesma divergência que bloqueou verify --fast em controls: modified protected harness file em scripts/harness/config.py e scripts/harness/dialect.py. A primeira tentativa com módulo independente acrescentava um arquivo monitorado; a compilação ficou em dialect.py e a divergência extra foi removida.

- Tarefa 1.2. Red: 24 falhas esperadas de payload e wire do hook e teste adicional da raiz com symlink. Green: testes focados de payload, hook e lifecycle com código 0.
- Tarefa 1.2. Ruff lint/formato, Pyright, todas as specs, estrutura, segredos, conteúdo não confiável, riscos de código, catálogo, higiene OSS, determinismo e integridade dos testes saíram com 0. Pytest completo: 7070 passaram e 2 falharam (código 1). Controles, teste da baseline e verify --fast continuam bloqueados somente pela selagem de config.py, dialect.py, hook.py, payload.py e src/kuara/cli.py.

- Tarefa 1.3. Red: 16 falhas na proteção, roteamento e classificação de risco e 3 na confirmação de merge via Codex. Green: 1234 testes focados passaram. A fachada de guardas também precisou encaminhar eventos MCP do Codex ao controle de confirmação.
- Tarefa 1.3. Ruff lint/formato, Pyright, 21 specs, estrutura, segredos, conteúdo não confiável, riscos de código, catálogo, higiene OSS, determinismo e integridade dos testes saíram com 0. Pytest completo: 7097 passaram, 2 falharam por selagem. Controles, anti-tamper e verify --fast confirmaram as nove divergências previstas: os cinco módulos da tarefa anterior, mais scripts/harness/_guards_integrity.py, _guards_workflow.py, guards.py e validate_spec.py.

- Tarefa 2.1. Red: 10 falhas esperadas de projeção, merge, destinos globais e caminhos legítimos. Green inicial: 471 testes focados passaram. O pytest completo revelou duas falhas adicionais do doctor, que montava o caminho de skills Codex como .codex/skills. O caminho do diagnóstico passa a vir do adaptador, preservando a pasta compartilhada .agents/skills. Também corrige o diagnóstico dos agentes TOML e instruções de packs.
- Tarefa 2.1. Segundo Green: 2 testes focados de doctor/instalação via wheel passaram. Pytest completo: 7106 passaram, 2 falharam pela selagem. Ruff lint/formato, Pyright, 21 specs, estrutura, segredos, conteúdo não confiável, riscos de código, catálogo, higiene OSS, determinismo e integridade dos testes saíram com 0. Controles, anti-tamper e verify --fast confirmaram apenas as 13 divergências previstas, acrescentando check_structure.py, check_tamper.py, init.py e doctor.py à lista anterior.

- Tarefa 2.2. Red: 3 falhas esperadas para estrutura de consumidor Codex, orçamento cumulativo e contrato portátil. Anti-loop: duas rodadas de correção dos testes focados deixaram asserções legadas em suítes fora da seleção (issue 35 e QA de vídeo). A suíte integral registrou 7103 aprovações e 8 falhas, incluindo 2 de selagem. A correção passou a conferir todas as referências textuais na árvore de testes e a preservar explicitamente as invariantes de destino exato da resposta e inspeção visual. A publicação mantém o ID histórico agents com a nova origem global-contract.md.

- Tarefa 2.2. Green: 69 testes focados passaram. Pytest completo: 7109 passaram, 2 falharam pela selagem. Ruff lint/formato, Pyright, 21 specs, estrutura, segredos, conteúdo não confiável, riscos de código, catálogo, higiene OSS, determinismo e integridade dos testes saíram com 0. Controles, anti-tamper e verify --fast mantiveram as mesmas 13 divergências protegidas da Tarefa 2.1. AGENTS.md raiz tem 102 linhas e 8998 bytes LF.

- Tarefa 3.1. Red: 3 falhas esperadas de snippets Codex, auditoria TOML e diagnóstico de ambiente. Green: os testes focados de catálogo MCP, doctor e auditoria passaram. O catálogo possui 14 snippets nativos. A inspeção da configuração é passiva, sem chamadas de rede e sem gravação. Pytest completo: 7112 passaram e 2 falharam pela selagem. Ruff lint/formato, Pyright, 21 specs, estrutura, segredos, conteúdo não confiável, riscos de código, catálogo, higiene OSS, determinismo e integridade dos testes saíram com 0. Controles, anti-tamper e verify --fast acrescentaram somente o digest de scripts/harness/mcp_catalog.py, com 14 divergências no total.

- Tarefa 3.2. Red: 2 falhas esperadas de ausência de manifestos e divergência SemVer não detectada no manifesto aninhado. Green: 295 testes focados de estrutura, versão, release e smoke passaram, incluindo wheel e sdist. O marketplace local aponta para ./plugin e deriva a versão do manifesto aninhado. Ambos os manifestos declaram 0.18.1. O gate independente de sincronia de versão retornou CHANGELOG SANITY PASSED (0). Pytest completo: 7114 passaram e 2 falharam pela selagem. Ruff lint/formato, Pyright, 21 specs, estrutura, segredos, conteúdo não confiável, riscos de código, catálogo, higiene OSS, determinismo e integridade dos testes saíram com 0. Controles, anti-tamper e verify --fast permaneceram com 14 divergências de digest.

- Tarefa 4.1. Red: 2 falhas esperadas pela skill ausente e pela contagem antiga. Green: 219 testes de skill evals e do pack ai-agents passaram. A suíte inicial encontrou também formatação diferente no exemplo projetado para um projeto consumidor. O trecho foi encurtado para ser estável nas duas configurações Ruff. O teste de verificação thin-repo passou e o catálogo público foi regenerado. O smoke CLI projetou os três provedores, preservou o TOML manual e bloqueou a edição protegida do Codex com saída 2 e motivo em stderr.
- Tarefa 4.1. Pytest completo: 7119 passaram e 2 falharam pela selagem. Ruff lint/formato, Pyright, 21 specs, estrutura, segredos, conteúdo não confiável, riscos de código, catálogo, higiene OSS, determinismo e integridade dos testes saíram com 0. Controles, anti-tamper e verify --fast identificaram as mesmas 14 divergências. A skill principal tem 3821 bytes LF.

- Tarefa 4.2. A primeira verificação integral confirmou 7119 testes aprovados e as 2 falhas de selagem. Verify completo e rápido retornaram 1 em controls, com os mesmos 14 digests de check_controls.py e check_tamper.py. Pyright, Ruff, 21 specs e sensores independentes passaram. Os sensores de sincronia SemVer e release-version-bump saíram com 0 na branch ainda sem commits. Spec-board MCP saiu com 0, com 70 testes e os smokes do servidor.
- Tarefa 4.2. Os primeiros pareceres independentes foram FAIL. Confirmaram o runtime vendored do Codex, alias codex_hooks, limpeza de órfãos, diagnóstico de baseline, proteção lexical de CODEX_HOME, retorno seguro de Stop e compactação, forma do payload MCP e cobertura do gate de estrutura. Os achados foram reproduzidos em testes focados ou nas evidências temporárias dos revisores.
- Tarefa 4.2. A revisão corretiva implementou os testes e as correções nessas superfícies. A limpeza usa inventário de caminhos e digests dos arquivos projetados, executa após a projeção dos provedores ativos e preserva a skill inteira quando detecta edição manual. O launcher vendorizado tem teste de execução a partir de subdiretório.

- Tarefa 4.2. A segunda rodada de revisão observou que a raiz Git podia ficar fora do subprojeto e que um inventário isolado podia atribuir incorretamente arquivos manuais ao init. O launcher passou a usar os critérios de descoberta de projeto do runtime. A limpeza exige que o inventário e o conteúdo da projeção canônica coincidam e preserva a skill inteira quando há arquivos adicionais. Seis testes focados finais passaram, cobrindo também a recusa de hooks assíncronos pelo doctor e o diagnóstico de baseline para regras Codex.
- Tarefa 4.2. Pytest integral: 7136 passaram, 2 falharam (1). `test_repository_controls_are_intact` falhou pelos mesmos 14 digests reportados por controles e anti-tamper. `test_canonical_baseline_monitors_kuara_cli_and_verifies_clean` falhou ao comparar o digest de `src/kuara/cli.py` com o valor ainda selado.
- Tarefa 4.2. Ruff lint e formato, Pyright, validação das 21 specs, estrutura, segredos, conteúdo não confiável, riscos de código, catálogo público, higiene OSS, determinismo e integridade dos testes saíram com 0. Spec-board MCP passou com 70 testes e todos os smokes. Sincronia de versão e release-version-bump saíram com 0 na branch sem commits, ainda na v0.18.1.
- Tarefa 4.2. Controles e anti-tamper retornaram 1 com os mesmos 14 digests. Verify completo e rápido retornaram 1 em controls. O Gate 4 aguarda a selagem na Tarefa 5.1. O smoke executou o hook gerado pelo Kûara em projeto consumidor. A execução pelo cliente Codex nativo ficou sem verificação.

### Revisões independentes pré-selagem

- code-reviewer — VEREDITO: PASS. Revalidou seis testes focados, as 21 specs e os sensores de estrutura, segredos e catálogo. Executou o hook vendorizado em um subprojeto de monorepo e verificou a proteção de caminhos com symlink e a rejeição de overrides Windows pelo doctor.
- security-auditor — VEREDITO: PASS. Revalidou 93 testes focados, os sensores de estrutura e riscos de código e a lista de 14 digests. Confirmou a proteção lexical de CODEX_HOME, a preservação de skills manuais com inventário adulterado e a rejeição de hooks assíncronos.

## Selagem da Baseline

- Tarefa 5.1. O dono delegou expressamente a execução da selagem ao agente. `TAMPER BASELINE UPDATED` saiu com 0. A comparação com a base confirmou a atualização dos 14 digests revisados e a mesma lista de 31 arquivos monitorados. A verificação retornou `TAMPER CHECK PASSED (31 file(s) verified)` e `CONTROLS INTACT (6 gate(s), 10 guard(s))`, ambas com código 0.

- Pós-selagem. A verificação rápida passou nos 13 gates (0). Os dois testes antes bloqueados passaram isoladamente. A verificação completa retornou `ALL GATES PASSED` nos 17 gates (0), incluindo pytest, Pyright, release-version-bump e spec-board MCP. O resultado de release-version-bump se refere à branch ainda sem commits, na versão v0.18.1.

## Recall (Decisões Recentes)

- 2027-01-01 - Confirmado em `developers.openai.com/codex/hooks` que `permissionDecision: "ask"` falha aberto no Codex; adotada dupla camada `exit 2` + `.codex/rules/kuara.rules` (`decision = "prompt"`).
- 2027-01-01 - Confirmado que `apply_patch` envia o patch completo em `tool_input.command`; prototipado parser *fail-closed* `stdlib-only`.
- 2027-01-01 - Confirmada aposentadoria de `gpt-5.4`/`5.5`/`5.6` e `o3`/`o4-mini`; adotados `gpt-6-luna` (`fast`, todos os planos) e `gpt-6.2-sol` (`balanced`, Plus+/API).
