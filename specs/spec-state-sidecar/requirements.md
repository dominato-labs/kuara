# Requisitos: Sidecar JSON Opt-in para Transições de `tasks.md` (`spec-state.v1`)

## Introdução

Evoluir o contrato existente `spec-state.v1` emitido por `scripts/harness/validate_spec.py --json` com um sidecar JSON opcional (*opt-in*) em especificações Tier 2 (`specs/<feature>/spec-state.sidecar.json`). O sidecar vincula cada tarefa ao hash SHA-256 normalizado de sua definição em `tasks.md` e impõe transições determinísticas de estado (`todo -> in_progress -> done`), mantendo `tasks.md` legível para humanos e preservando `100%` de retrocompatibilidade com especificações sem sidecar e com `packages/spec-board-mcp/`.

## Glossário

- **Sidecar JSON (`spec-state.sidecar.json`)**: arquivo opcional localizado em `specs/<feature>/spec-state.sidecar.json` que registra o estado, o histórico de transições e o hash SHA-256 de cada tarefa definida em `tasks.md`.
- **Hash de tarefa (`taskHash`)**: digest `sha256:<64-hex>` calculado sobre a representação canônica da definição da tarefa em `tasks.md` (ID, título, opcionalidade, executor, requisitos, dependências e demo), independente do marcador de checkbox (`[ ]`, `[-]`, `[~]`, `[x]`, `[X]`).
- **Transição válida**: mudança de estado pertencente exclusivamente ao conjunto `todo -> in_progress`, `in_progress -> done` ou `in_progress -> todo`.
- **`spec-state.v1`**: payload JSON emitido por `scripts/harness/validate_spec.py <spec-dir> --json` e consumido por `packages/spec-board-mcp/`.

## Requisitos

### Requisito 1: Contrato Opt-in e Esquema Fechado do Sidecar

**História:** Como mantenedor de especificações Tier 2, quero ativar um sidecar JSON estrito apenas nas specs que escolherem adotá-lo, para reforçar integridade sem quebrar specs existentes nem aceitar campos arbitrários.

#### Critérios de Aceite

1. QUANDO uma pasta `specs/<feature>/` não possuir `spec-state.sidecar.json`, o sistema DEVE validar a spec com comportamento idêntico ao atual e retornar código de saída `0` para specs válidas.
2. QUANDO `specs/<feature>/spec-state.sidecar.json` existir, o sistema DEVE exigir `schemaVersion` igual a `1`, `kind` igual a `"spec-state-sidecar.v1"`, objeto `tasks` indexado por ID de tarefa e rejeitar qualquer chave desconhecida na raiz ou nas entradas de tarefa com código de saída `1`.
3. SE `spec-state.sidecar.json` for symlink, escapar da raiz do repositório, exceder `65536` bytes, não for UTF-8 válido, contiver JSON inválido ou chaves duplicadas, ou contiver padrão de segredo detectado pelo scanner interno, ENTÃO o sistema DEVE rejeitar a validação com código de saída `1` e mensagem indicando o arquivo e o motivo.
4. O sistema DEVE proibir campos de texto livre executável ou comentários embutidos no esquema do sidecar, aceitando apenas os campos tipados do contrato (`schemaVersion`, `kind`, `feature`, `tasks` e, por tarefa, `status`, `taskHash` e `transitions`).

### Requisito 2: Paridade de IDs e Integridade de Hash contra `tasks.md`

**História:** Como auditor de entrega, quero garantir que nenhuma tarefa concluída ou em andamento teve sua definição alterada silenciosamente em `tasks.md`, para assegurar rastreabilidade entre o plano aprovado e o progresso registrado.

#### Critérios de Aceite

1. QUANDO `spec-state.sidecar.json` existir, o sistema DEVE calcular o `taskHash` (`sha256:<64-hex>`) normalizado para cada tarefa em `tasks.md` de forma determinística e independente do marcador de checkbox (`[ ]`, `[-]`, `[~]`, `[x]`, `[X]`).
2. SE existir qualquer ID de tarefa em `tasks.md` ausente em `spec-state.sidecar.json`, ou qualquer ID em `spec-state.sidecar.json` ausente em `tasks.md`, ENTÃO o sistema DEVE falhar com código de saída `1` listando os IDs divergentes.
3. SE o `taskHash` registrado no sidecar para uma tarefa divergir do hash calculado a partir de `tasks.md`, ENTÃO o sistema DEVE falhar com código de saída `1` indicando o ID da tarefa e que a definição em `tasks.md` foi alterada sem ressincronização explícita.
4. SE o campo `feature` no sidecar divergir do nome da pasta `specs/<feature>/`, ENTÃO o sistema DEVE falhar com código de saída `1` informando o valor esperado e o encontrado.

### Requisito 3: Validação Determinística de Transições de Estado e CLI de Sincronização

**História:** Como coordenador de implementação, quero impedir saltos silenciosos de `todo` para `done` e regressões inválidas de tarefas já concluídas, para garantir disciplina real na execução das fatias de `tasks.md`.

#### Critérios de Aceite

1. QUANDO `spec-state.sidecar.json` existir, o sistema DEVE validar para cada tarefa que `status` pertence a `{"todo", "in_progress", "done"}`, que `transitions` é uma lista não vazia iniciada em `"todo"` cujo último elemento coincide com `status`, e que cada passo consecutivo pertence exclusivamente a `{("todo", "in_progress"), ("in_progress", "done"), ("in_progress", "todo")}`.
2. SE `transitions` contiver salto direto `todo -> done`, regressão saindo de `done` para `todo` ou `in_progress`, estado repetido consecutivamente ou valor fora do conjunto permitido, ENTÃO o sistema DEVE falhar com código de saída `1` informando o ID da tarefa e a transição inválida.
3. SE o `status` registrado no sidecar para uma tarefa divergir do marcador atual em `tasks.md` (`[ ]` -> `todo`, `[-]`/`[~]` -> `in_progress`, `[x]`/`[X]` -> `done`), ENTÃO o sistema DEVE falhar com código de saída `1` indicando o ID da tarefa, o estado no sidecar e o estado em `tasks.md`.
4. QUANDO `scripts/harness/validate_spec.py` for invocado com o modo CLI de sidecar (`--init-sidecar <spec-dir> [--write]` ou `--transition <spec-dir> <task-id> <status> [--write]`), o sistema DEVE gerar ou atualizar o sidecar de forma determinística respeitando as regras de transição e recusar transições inválidas com código de saída `1` sem gravar o arquivo.

### Requisito 4: Retrocompatibilidade com `spec-state.v1`, `spec-board-mcp` e Runtime `stdlib-only`

**História:** Como consumidor de `spec-state.v1` e mantenedor do kit local, quero que a evolução do contrato preserve compatibilidade total com `packages/spec-board-mcp/` e com a restrição `stdlib-only`, para não quebrar ferramentas existentes nem introduzir dependências externas.

#### Critérios de Aceite

1. QUANDO `scripts/harness/validate_spec.py <spec-dir> --json` for executado, o sistema DEVE continuar emitindo todos os campos existentes de `spec-state.v1` com `schemaVersion: 1` e `tasks[].status` restrito a `{"todo", "in_progress", "done"}`, adicionando um objeto `sidecar` com status estruturado (`present`, `valid`, `path`).
2. O servidor e os testes de `packages/spec-board-mcp/` DEVEM passar integralmente no comando `node packages/spec-board-mcp/scripts/verify.mjs` com código de saída `0` após as alterações.
3. O script `scripts/harness/validate_spec.py` DEVE utilizar exclusivamente a biblioteca padrão do Python `>= 3.11` (zero imports de terceiros) e manter neutralidade de plataforma nos testes existentes de paridade.

### Requisito 5: Documentação, ADR e Cobertura de Testes Determinísticos

**História:** Como usuário e mantenedor do Kûara, quero documentação enxuta na skill `spec-driven`, ADR formal e suíte de testes offline cobrindo todos os cenários, para operar e auditar o sidecar com confiança.

#### Critérios de Aceite

1. O sistema DEVE documentar o contrato e o uso do sidecar opt-in em `plugin/skills/spec-driven/` mantendo `plugin/skills/spec-driven/SKILL.md` com tamanho menor ou igual a `5000` bytes (LF) e preservando o orçamento de frontmatter do gate `structure`.
2. O conjunto de mudanças DEVE incluir um ADR em `docs/adr/` registrando a evolução do contrato `spec-state.v1` e a alteração no arquivo protegido `scripts/harness/validate_spec.py`.
3. A suíte `tests/harness/` DEVE conter testes determinísticos offline (`tmp_path`, sem rede real, sem relógio real, sem `sleep`) cobrindo: spec sem sidecar (retrocompatibilidade), happy path com sidecar válido, salto `todo -> done` rejeitado, regressão a partir de `done` rejeitada, hash divergente rejeitado, IDs faltantes/extras rejeitados, schema desconhecido/symlink/oversize/segredo rejeitados, divergência `tasks.md` vs sidecar rejeitada, CLI `--init-sidecar` e `--transition`, e saída `--json` com campo `sidecar`.
4. O comando `uv run python scripts/harness/verify.py --fast` DEVE concluir com código de saída `0` em todas as tarefas que não alterarem arquivos pendentes de selagem humana, e após a selagem humana de `harness/baseline.json` (e atualização de release na fila de PRs), `uv run python scripts/harness/verify.py` DEVE concluir com `ALL GATES PASSED` (`exit 0`).

## Fora de Escopo

- Criar um segundo contrato paralelo concorrente (como `feature_list.json`) fora de `spec-state.v1`.
- Substituir `tasks.md` como artefato legível por humanos ou mover descrições longas para o JSON.
- Tornar `spec-state.sidecar.json` obrigatório para specs já existentes em `specs/` ou para tarefas Tier 0/1.
- Alterar a interface visual de `packages/spec-board-mcp/` para renderizar gráficos de transição nesta entrega (apenas preservar `100%` de compatibilidade de contrato e gate verde).
- Selar `harness/baseline.json` por agente ou antecipar bump de versão/`CHANGELOG.md` antes do fechamento da fila de PRs.
