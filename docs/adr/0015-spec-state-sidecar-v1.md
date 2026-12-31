# ADR-0015: Evolução de `spec-state.v1` com Sidecar JSON Opt-in (`spec-state-sidecar.v1`)

- Date: 2026-12-31
- Status: Accepted

## Context

- As especificações Tier 2 usam `tasks.md` como fonte legível para humanos e o payload `spec-state.v1` emitido por `scripts/harness/validate_spec.py --json` (consumido por `packages/spec-board-mcp/`).
- Apenas com checkboxes Markdown em `tasks.md`, era possível pular tarefas diretamente de `todo` para `done`, regredir tarefas já concluídas ou editar silenciosamente a definição de uma tarefa em andamento sem detecção determinística pelo validador.
- Criar um formato paralelo concorrente (como `feature_list.json`) fragmentaria o contrato de specs, duplicaria descrições e quebraria a retrocompatibilidade com especificações existentes e consumidores de `spec-state.v1`.
- `scripts/harness/validate_spec.py` integra o perímetro anti-tamper (`harness/baseline.json`), portanto qualquer evolução nesse validador exige registro formal em ADR (`ASI03`) e selagem humana posterior da baseline.

## Decision

Estender o contrato `spec-state.v1` diretamente em `scripts/harness/validate_spec.py` (`stdlib-only`) com um sidecar JSON opcional (*opt-in*) em `specs/<feature>/spec-state.sidecar.json`, mantendo `tasks.md` como artefato primário legível por humanos e preservando `100%` de retrocompatibilidade para specs sem sidecar.

1. **Contrato fechado (`spec-state-sidecar.v1`):** quando `specs/<feature>/spec-state.sidecar.json` existir, exigir exatamente:
   - Raiz: `schemaVersion` (inteiro exato `1`, rejeitando `bool`), `kind` (`"spec-state-sidecar.v1"`), `feature` (kebab-case igual ao nome da pasta `specs/<feature>/`) e `tasks` (objeto indexado por ID de tarefa).
   - Por tarefa (`tasks[id]`): `status` (`"todo"`, `"in_progress"` ou `"done"`), `taskHash` (`sha256:<64-hex>`) e `transitions` (lista não vazia com até `32` estados, iniciada em `"todo"` e terminada em `status`).
   - Nenhuma chave adicional, comentário embutido ou campo de texto livre é permitido (`LLM01`).
2. **`taskHash` determinístico e máquina de estados:**
   - `compute_task_hash(task)` calcula `sha256:<64-hex>` sobre a representação canônica da definição da tarefa em `tasks.md` (ID, título normalizado, opcionalidade, executor, requisitos, dependências e demo normalizado), excluindo `state` e `done` para que avanços de checkbox preservem o hash enquanto edições de escopo o invalidem.
   - Transições consecutivas em `transitions` ficam restritas a `{("todo", "in_progress"), ("in_progress", "done"), ("in_progress", "todo")}`, rejeitando saltos diretos `todo -> done`, regressões saindo de `done` e estados consecutivos repetidos.
   - Exigir paridade `1:1` de IDs e de `status` entre o sidecar e `tasks.md`.
3. **Proteção anti-TOCTOU, entrada não confiável e limites (`LLM01`/`LLM02`/`LLM05`/`LLM10`):**
   - Leitura segura via `os.open` com `O_NOFOLLOW` (quando suportado), validação de arquivo regular e teto `MAX_SIDECAR_BYTES = 65536` via `os.fstat(fd)`, bloqueio de symlinks no arquivo e em diretórios ancestrais (`_has_symlink_between`), contenção na raiz do repositório, UTF-8 estrito, `load_json_strict` (sem chaves duplicadas nem `NaN`/`Infinity`) e varredura `_scan_secrets`.
   - Limite explícito de `MAX_SIDECAR_TRANSITIONS = 32` por tarefa.
   - Escrita atômica via arquivo temporário no mesmo diretório com `flush()`, `os.fsync()` e `os.replace`, recusando sobrescrita de symlinks ou arquivos existentes em `--init-sidecar --write`.
4. **Modos CLI determinísticos:** adicionar em `scripts/harness/validate_spec.py`:
   - `--init-sidecar <spec-dir> [--write] [--repo-root DIR]` (dry-run por padrão; valida `tasks.md` antes de gerar).
   - `--transition <spec-dir> <task-id> <status> [--write] [--repo-root DIR]` (valida esquema, `taskHash`, paridade e transição; recusa saltos inválidos com código `1` sem gravar).
5. **Retrocompatibilidade com `spec-state.v1` e `packages/spec-board-mcp/`:**
   - `build_spec_state(...)` mantém todos os campos existentes de `spec-state.v1` e `TaskStatusSchema`, adicionando apenas `sidecar: {present, valid, path}` e incorporando erros do sidecar em `problems` e `validationErrors`.
   - Conforme `ADR-0005`, `plugin/scripts/validate_spec.py` não é duplicado no repositório fonte.
   - `packages/spec-board-mcp/` permanece inalterado e retrocompatível (validado por `node packages/spec-board-mcp/scripts/verify.mjs`).
6. **Governança do perímetro protegido (`ASI03`):** a alteração em `scripts/harness/validate_spec.py` é formalmente justificada por este ADR; `harness/baseline.json` não é editado por agentes e deve ser selado exclusivamente por ação humana via `python scripts/harness/check_tamper.py --update`.

## Consequences

- Specs que optarem pelo sidecar ganham detecção determinística de saltos `todo -> done`, regressões pós-conclusão e alterações silenciosas na definição das tarefas em `tasks.md`.
- Specs legadas sem `spec-state.sidecar.json`, tarefas Tier 0/1 e `packages/spec-board-mcp/` permanecem `100%` compatíveis sem migração obrigatória.
- O validador permanece `stdlib-only` em Python `>= 3.11`, com testes unitários determinísticos e offline em `tests/harness/test_validate_spec_sidecar.py`.
- A atualização de `scripts/harness/validate_spec.py` exige uma selagem humana de `harness/baseline.json` antes do gate completo `verify.py` ficar verde.

### Alternativas descartadas

- **Criar um formato paralelo `feature_list.json`:** duplicaria fonte de verdade com `tasks.md` e `spec-state.v1`, exigiria manter dois validadores e aumentaria a superfície de divergência.
- **Tornar o sidecar obrigatório para todas as specs:** quebraria especificações existentes e adicionaria atrito desnecessário em features que não precisam de trava de transição.
- **Incluir campos livres (`notes`, `summary`) no sidecar:** ampliaria a superfície de injeção de prompt (`LLM01`) e vazamento de dados (`LLM02`) sem ganho para validação determinística.
- **Hashear a linha bruta do Markdown:** invalidaria o `taskHash` a cada troca de checkbox (`[ ] -> [-] -> [x]`) ou ajuste trivial de espaçamento.
