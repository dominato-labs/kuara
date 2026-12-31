# Design: Sidecar JSON Opt-in para Transições de `tasks.md` (`spec-state.v1`)

## 1. Arquitetura e Fluxo

O sidecar JSON `specs/<feature>/spec-state.sidecar.json` estende o ecossistema existente de `spec-state.v1` diretamente em `scripts/harness/validate_spec.py` (`stdlib-only`), sem introduzir um segundo contrato paralelo nem alterar a legibilidade de `tasks.md`.

```mermaid
flowchart LR
    T["tasks.md"] --> P["parse_tasks()"]
    P --> H["compute_task_hash(task)"]
    S["spec-state.sidecar.json (opt-in)"] --> R["Leitura segura (symlink, 64 KiB, UTF-8, segredos, JSON estrito)"]
    H --> V["validate_spec_sidecar()"]
    R --> V
    V --> D["validate_spec_dir()"]
    D --> J["build_spec_state() -> spec-state.v1 (+ campo sidecar)"]
    J --> M["packages/spec-board-mcp (retrocompatível)"]
```

### Máquina de Estados de Tarefa

```mermaid
stateDiagram-v2
    [*] --> todo
    todo --> in_progress : início legítimo
    in_progress --> done : conclusão com verificação
    in_progress --> todo : rollback explícito antes de concluir
```

Transições proibidas:
- `todo -> done` (salto silencioso sem passagem por `in_progress`).
- `done -> todo` e `done -> in_progress` (regressão silenciosa após conclusão).
- Auto-transição consecutiva em `transitions` (ex.: `["todo", "todo"]`).

## 2. Componentes e Contratos Públicos

### 2.1. Arquivo Sidecar (`specs/<feature>/spec-state.sidecar.json`)

Esquema fechado (`additionalProperties: false` na raiz e em cada tarefa):

```json
{
  "schemaVersion": 1,
  "kind": "spec-state-sidecar.v1",
  "feature": "spec-state-sidecar",
  "tasks": {
    "1.1": {
      "status": "in_progress",
      "taskHash": "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
      "transitions": ["todo", "in_progress"]
    }
  }
}
```

Regras de esquema:
- **Raiz:** exatamente as chaves `{"schemaVersion", "kind", "feature", "tasks"}`.
  - `schemaVersion`: inteiro exato `1` (rejeita `bool` explicitamente).
  - `kind`: string exata `"spec-state-sidecar.v1"`.
  - `feature`: string kebab-case (`KEBAB_RE`) igual a `spec_dir.resolve().name`.
  - `tasks`: objeto JSON (`dict[str, object]`) cujas chaves são IDs de tarefa em `tasks.md`.
- **Entrada `tasks[task_id]`:** exatamente as chaves `{"status", "taskHash", "transitions"}`.
  - `status`: string em `{"todo", "in_progress", "done"}`.
  - `taskHash`: string casando `^sha256:[0-9a-f]{64}$`.
  - `transitions`: lista de strings com `1 <= len(transitions) <= 32`, iniciada em `"todo"`, terminada em `status`, onde cada par consecutivo `(a, b)` pertence a `{("todo", "in_progress"), ("in_progress", "done"), ("in_progress", "todo")}`.
- **Limites de leitura e proteção anti-TOCTOU:** `MAX_SIDECAR_BYTES = 65536` (`64 KiB`). A leitura utiliza `os.open` com `O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)`, verifica `stat.S_ISREG(st.st_mode)` e `st.st_size <= MAX_SIDECAR_BYTES` via `os.fstat(fd)` antes de ler até `MAX_SIDECAR_BYTES + 1` bytes, rejeita symlinks no arquivo ou em diretórios ancestrais dentro da raiz (`_has_symlink_between`), rejeita escape da raiz do repositório, exige UTF-8 estrito, aplica `load_json_strict` (sem chaves duplicadas, sem `NaN`/`Infinity`) e executa `_scan_secrets`.

### 2.2. Hash Determinístico de Tarefa (`compute_task_hash`)

```python
def compute_task_hash(task: Task) -> str:
    payload = {
        "id": task.task_id,
        "title": " ".join(task.title.split()),
        "optional": task.optional,
        "executor": task.executor,
        "requirements": [ref.target for ref in task.requirements],
        "dependsOn": [ref.target for ref in task.depends_on],
        "demo": " ".join(task.demo.split()) if task.demo is not None else None,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"
```

- O hash exclui intencionalmente `task.state` e `task.done`, de modo que marcar `[ ] -> [-] -> [x]` em `tasks.md` preserva o mesmo `taskHash`, enquanto qualquer alteração no escopo da tarefa (título, opcionalidade, executor, requisitos, dependências ou demo) invalida o hash até ressincronização explícita.

### 2.3. Validação Integrada (`validate_spec_sidecar` e `validate_spec_dir`)

- Quando `spec-state.sidecar.json` **não existe** (e não é symlink quebrado): retorna `([], None)` sem afetar specs legadas.
- Quando existe mas `tasks.md` está ausente: falha informando que `spec-state.sidecar.json` requer `tasks.md`.
- Quando ambos existem:
  1. Valida segurança de arquivo e esquema fechado.
  2. Valida paridade `1:1` entre `set(tasks_by_id)` e `set(sidecar_tasks)`.
  3. Valida `taskHash == compute_task_hash(task)` para cada tarefa.
  4. Valida `status` e cadeia `transitions`.
  5. Valida paridade entre `sidecar.tasks[id].status` e o marcador atual em `tasks.md` (`[ ]` -> `todo`, `[-]`/`[~]` -> `in_progress`, `[x]`/`[X]` -> `done`). Em caso de divergência, emite erro acionável (indicando explicitamente se a diferença caracteriza salto inválido `todo -> done` ou regressão a partir de `done`).

### 2.4. Extensão Retrocompatível em `spec-state.v1`

Em `build_spec_state(...)`, adiciona-se o bloco:

```json
"sidecar": {
  "present": false,
  "valid": true,
  "path": "specs/<feature>/spec-state.sidecar.json"
}
```

- `build_spec_state(...)` incorpora os problemas retornados por `validate_spec_sidecar(...)` em `problems` (mantendo `validatorPassed` e `validationErrors` 100% consistentes entre modo texto e `--json`) e emite o bloco `"sidecar"` inclusive no retorno antecipado `if not dir_exists:`.
- `packages/spec-board-mcp/src/types.ts` valida `SpecStateV1Schema` com `z.object(...)` sem `.strict()`, preservando `100%` de retrocompatibilidade sem quebra de parsing nem alteração obrigatória na UI.
- Conforme `ADR-0005` (`check_structure.py`), `plugin/scripts/validate_spec.py` não é duplicado no repositório fonte e continua sendo materializado automaticamente no pacote de build a partir de `scripts/harness/validate_spec.py`.

### 2.5. Modos CLI Determinísticos

Adicionados em `scripts/harness/validate_spec.py`:
- `--init-sidecar <spec-dir> [--write] [--repo-root DIR]`
  - Valida `tasks.md` com `validate_tasks_text` antes de gerar; recusa geração (`exit 1`) se houver erros estruturais em `tasks.md` (como IDs duplicados ou ciclos).
  - Gera o JSON canônico a partir de `tasks.md` (mapeando `todo -> ["todo"]`, `in_progress -> ["todo", "in_progress"]`, `done -> ["todo", "in_progress", "done"]`).
  - Sem `--write`: imprime em `stdout` (dry-run).
  - Com `--write`: verifica `is_symlink()`/`os.path.islink()`, `_has_symlink_between` e `exists()` (impedindo sobrescrita tanto de arquivo existente quanto de symlink quebrado, retornando `exit 1`); caso contrário grava atomicamente via arquivo temporário no mesmo diretório com `flush()` + `os.fsync()` + `os.replace` e limpeza do temporário em caso de exceção.
- `--transition <spec-dir> <task-id> <status> [--write] [--repo-root DIR]`
  - Lê e valida o sidecar existente (esquema fechado, paridade de IDs, `taskHash` e cadeia `transitions`) contra `tasks.md`. Para evitar deadlock de ordem de edição, aceita para o `<task-id>` alvo que o checkbox em `tasks.md` já esteja em `target_status` OU ainda em `current_status`, mantendo paridade estrita nas demais tarefas.
  - Valida se `(current_status, target_status)` pertence a `ALLOWED_TASK_TRANSITIONS` (se `target_status == current_status`, mantém idempotente sem duplicar entrada em `transitions`).
  - Rejeita transição inválida, `task_id` inexistente ou `taskHash` divergente com `exit 1` sem gravar.
  - Respeita `MAX_SIDECAR_TRANSITIONS = 32` também na transição.
  - Com `--write`: verifica segurança de symlink/raiz e grava atomicamente via arquivo temporário no mesmo diretório com `flush()` + `os.fsync()` + `os.replace` (removendo o temporário em caso de exceção).

## 3. Decisões Arquiteturais

| ID | Decisão | Data | Motivo | Alternativa Descartada |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Evoluir `spec-state.v1` com sidecar opt-in `spec-state.sidecar.json` | 2026-12-31 | Evita proliferar um segundo contrato paralelo e reaproveita `validate_spec.py` + `spec-state.v1`. | Criar `feature_list.json` paralelo concorrente a `tasks.md` e `spec-state.v1`. |
| D2 | Esquema fechado (`additionalProperties: false`) sem texto livre | 2026-12-31 | Reduz superfície de injeção de prompt (`LLM01`) e garante contrato mínimo auditável. | Permitir campos livres `notes`/`summary` ou descrição duplicada no JSON. |
| D3 | `taskHash` SHA-256 canônico excluindo checkbox de estado | 2026-12-31 | Detecta alteração silenciosa na definição da tarefa sem invalidar o hash ao avançar `[ ] -> [-] -> [x]`. | Hashear a linha bruta do Markdown (quebraria a cada mudança de checkbox ou espaço). |
| D4 | Manter `packages/spec-board-mcp` inalterado (retrocompatível via strip do Zod) | 2026-12-31 | Escopo enxuto da issue #34 exige zero regressão em `spec-board-mcp` sem abrir escopo de UI. | Alterar componentes de UI do `spec-board-mcp` nesta mesma entrega. |
| D5 | Registrar ADR `docs/adr/0014-spec-state-sidecar-v1.md` (renumerável no merge da fila se `0014` for ocupado) e isolar selagem de `harness/baseline.json` em tarefa humana | 2026-12-31 | `scripts/harness/validate_spec.py` está no perímetro protegido por `check_tamper.py` (`ASI03`). | Editar `harness/baseline.json` por agente (proibido pelo contrato do repositório). |

## 4. Segurança

Modelo de ameaças OWASP LLM / ASI / MCP aplicável a esta mudança (referência: regra `ai-security.md` e `docs/llm-threat-model.md`):

| Ameaça | Vetor nesta mudança | Controle aplicado | Verificação (gate ou teste) |
| :--- | :--- | :--- | :--- |
| `LLM01` / `ASI01` (Prompt Injection / Goal Hijack) | Inserção de instruções hostis em campos extras ou comentários do sidecar JSON | Esquema fechado (`additionalProperties: false`), proibição de campos de texto livre e validação estrita de tipos/enums | Testes unitários de chaves desconhecidas e `check_untrusted.py` |
| `LLM02` (Exposição de segredos / PII) | Gravação acidental de token ou credencial no sidecar JSON | Varredura `_scan_secrets` na leitura do sidecar antes do parsing de negócio + `check_secrets.py` no repositório | Teste unitário com token sintético no sidecar + gate `secrets` |
| `LLM05` (Saída de modelo como entrada não confiável) | Sidecar malformado, chaves duplicadas, `NaN`/`Infinity`, `bool` como `schemaVersion`, path traversal ou symlink apontando para fora do repo | `load_json_strict`, checagem de tipo exato (`type(v) is int`), `_has_symlink_between`, `relative_to(root.resolve())`, escrita atômica segura | Testes unitários de symlink, path escape, JSON duplicado e `bool` |
| `LLM10` (Consumo ilimitado / DoS) | Sidecar gigante ou lista `transitions` sem limite | Teto rígido `MAX_SIDECAR_BYTES = 65536` (`64 KiB`) verificado antes do parse e `MAX_SIDECAR_TRANSITIONS = 32` por tarefa | Testes unitários de arquivo > 64 KiB e > 32 transições |
| `ASI03` (Adulteração do próprio harness) | Alteração não governada de `scripts/harness/validate_spec.py` | ADR formal em `docs/adr/0014-spec-state-sidecar-v1.md` e selagem exclusiva por humano em `harness/baseline.json` (`check_tamper.py --update`) | Tarefa `- _Executor: humano_` + gate `controls` (`check_tamper.py`) |
| `MCP03` / `MCP10` (Quebra ou vazamento em `spec-board-mcp`) | Payload `spec-state.v1` incompatível com `SpecStateV1Schema` ou vazamento de dados no MCP | Preservação integral dos campos e `TaskStatusSchema` existentes; `sidecar` contém apenas `present`, `valid` e `path` relativo | Gate `spec-board-mcp` (`node packages/spec-board-mcp/scripts/verify.mjs`) |

Ameaças consideradas e não aplicáveis diretamente: `LLM08` (RAG/vetores, não há busca vetorial), `LLM03` (pesos/datasets de modelo, não há artefato de modelo), `MCP09` (Shadow MCP, não há adição ou alteração de configuração MCP).

## 5. Estratégia de Testes

Todos os testes serão determinísticos e offline em `tests/harness/test_validate_spec_sidecar.py` (usando `tmp_path`, zero rede, zero relógio real, zero `sleep`):

| Critério | Teste planejado |
| :--- | :--- |
| `1.1` | `test_spec_without_sidecar_is_backward_compatible` |
| `1.2`, `1.4` | `test_sidecar_rejects_unknown_keys_and_invalid_schema_version_or_kind` |
| `1.3` | `test_sidecar_rejects_symlink_oversize_duplicate_keys_and_secret` |
| `2.1` | `test_task_hash_is_deterministic_and_ignores_checkbox_state` |
| `2.2` | `test_sidecar_rejects_missing_and_extra_task_ids` |
| `2.3` | `test_sidecar_rejects_divergent_task_hash_after_task_edit` |
| `2.4` | `test_sidecar_rejects_mismatched_feature_name` |
| `3.1`, `3.2` | `test_sidecar_accepts_valid_transitions_and_rejects_invalid_jumps_or_regressions` |
| `3.3` | `test_sidecar_rejects_status_mismatch_with_tasks_markdown` |
| `3.4` | `test_cli_init_sidecar_and_transition_happy_path_and_invalid_jump` |
| `4.1` | `test_json_mode_includes_sidecar_block_and_preserves_spec_state_v1` |
| `4.2` | Execução real de `node packages/spec-board-mcp/scripts/verify.mjs` |
| `4.3` | Testes existentes `test_validate_spec_parity_and_platform_neutral` e AST `stdlib-only` |
| `5.1`, `5.2` | Gate `structure` (`SKILL.md <= 5000 B` LF) + presença de `docs/adr/0014-spec-state-sidecar-v1.md` |
| `5.3`, `5.4` | `uv run pytest`, `uv run ruff`, `uv run pyright`, `uv run python scripts/harness/verify.py --fast` |
