# Modelos de Issue e Taxonomia (`issue-craft`)

Referência sob demanda carregada por `issue-craft` para padronizar títulos, corpos em quatro seções, labels e GitHub Issue Types.

## Formato de Título

| Tipo de Issue | Padrão | Exemplo |
| :--- | :--- | :--- |
| Feature / melhoria / tarefa | `<tipo>(<escopo>): <descrição objetiva>` | `feat(auth): adicionar rotação de refresh token` |
| Bug (interno ou externo) | `fix(<escopo>): <resumo objetivo>` | `fix(parser): rejeitar caminho relativo fora da raiz` |
| Documentação / manutenção | `<tipo>(<escopo>): <descrição objetiva>` | `docs(catalog): atualizar contagem de skills` |

- Tipos recomendados (Conventional Commits): `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `perf`, `security`.
- **Sem prefixos/IDs manuais no título:** não adicione códigos manuais como `[KUA-UI-01]` ou `[APP-042]` no título; adote o `#N` nativo do tracker como único identificador. Quando houver agrupamento de épico/onda (ex.: `Onda P4`), registre no corpo (`## Planejamento de Onda`) ou em Labels/Milestones.
- Issues abertas por contribuidores externos fora desse padrão **não são rejeitadas** apenas pelo título: normalize o título durante a triagem humana mantendo o contexto original no corpo.

## Corpo Padrão em Quatro Seções

### 1. Feature / Proposta (Interna ou Planejada)

```markdown
## Contexto

- **Módulo/Camada:** <módulo ou camada afetada>
- **Versão/Onda:** <versão alvo ou onda>
- **Objetivo:** <problema concreto e resultado esperado>

## Evidência no Repositório

- **Referência:** `main @ <sha>`
- **Locais confirmados:**
  - `caminho/do/arquivo.py:42` — <evidência factual observada>

## Critérios de Aceite

- [ ] <critério objetivo, testável e determinístico offline>
- [ ] <cobertura de teste e validação esperada>

**Fora de Escopo**
- <o que explicitamente não faz parte desta issue>

## Encaixe no Roadmap

- **Agrupamento (Épico/Onda):** <ex.: `Onda P4` ou Milestone — opcional, nunca no título>
- **Fase/Dependências:** <fase e issues bloqueadoras ou dependentes>
- **Prioridade:** <P0 | P1 | P2 | P3>
- **Risco declarado:** <baixo | médio | alto — integrável à política de risco de release quando existir>

## Planejamento de Onda (opcional)

- **Dependências:** `Bloqueada por:` <`#NNN` ou `Nenhuma`> | `Desbloqueia:` <`#NNN` ou `Nenhuma`>
- **Superfície e arquivos-ímã estimados:** <caminhos principais e arquivos compartilhados propensos a conflito, ex.: `CHANGELOG.md`, baselines/hashes, configs centrais, schemas/contratos, migrações>
- **`critical_paths`:** <`Sim (<caminhos>)` | `Não` — recomenda-se no máximo `1 PR` em `critical_paths` por onda>
- **Elegibilidade para onda paralela:** <`Sim` | `Não`> — **Restrições:** <ex.: sem sobreposição de arquivos-ímã ou executar isolada>
```

### 2. Bug Interno (Agente ou Mantenedor)

```markdown
## Contexto

- **Módulo/Camada:** <módulo afetado>
- **Versão/Onda:** <versão onde o defeito ocorre>
- **Objetivo:** <comportamento correto esperado>

## Achados Confirmados no Código

- **Referência:** `main @ <sha>`
- **Locais confirmados:**
  - `caminho/do/arquivo.py:108` — <causa provável ou sintoma reproduzido>
- **Passos de reprodução:** <comando ou sequência mínima>
- **Atual vs. esperado:** <saída atual> vs. <saída esperada>
- **Versão/Ambiente:** <SO, runtime, versão do pacote>

## Critérios de Aceite

- [ ] Teste de regressão falha antes da correção e passa após a correção.
- [ ] Nenhuma asserção existente foi removida ou afrouxada.

**Fora de Escopo**
- <refatorações não relacionadas ao defeito>

## Encaixe no Roadmap

- **Fase/Dependências:** <opcional — sem ID manual no título>
- **Prioridade:** <P0 | P1 | P2 | P3>
- **Risco declarado:** <baixo | médio | alto>
```

### 3. Bug Externo OSS (Relator Externo)

Para relatos externos OSS, **não bloqueie** a triagem pela ausência de commit SHA ou linha de código. Exija:

- **Passos de reprodução** claros e mínimos.
- **Comportamento atual versus esperado**.
- **Versão/Ambiente** (SO, versão do runtime/pacote).
- **`main @ <sha>` e `arquivo:linha`** são **opcionais** no relato inicial e podem ser adicionados na triagem interna.

## Bloco Opcional: Planejamento de Onda

Bloco compacto e **opcional** (recomendado para backlogs paralelizáveis em times humanos, múltiplas worktrees ou execução coordenada de agentes), preservando total compatibilidade retroativa com o corpo em quatro seções:

- **Dependências (`Bloqueada por` / `Desbloqueia`):** explicita a ordem obrigatória entre issues antes de agendá-las na mesma onda.
- **Superfície e arquivos-ímã estimados:** lista diretórios/arquivos principais e sinaliza **arquivos-ímã** propensos a conflito de merge (`CHANGELOG.md`, baselines/hashes, configurações centrais, schemas/contratos, migrações e manifestos).
- **Sinalização de `critical_paths`:** indica se a entrega toca caminhos críticos definidos na política de release do repositório; recomenda-se **no máximo `1 PR` em `critical_paths` por onda**.
- **Elegibilidade para onda paralela (`Sim` / `Não` + restrições):** declara se a issue pode correr em paralelo com outras entregas disjuntas ou se exige execução isolada/sequencial.

## Taxonomia Baseline de Labels e GitHub Issue Types

| Label baseline | Uso | Observação |
| :--- | :--- | :--- |
| `bug` | Defeito ou regressão reproduzível | Título `fix(<escopo>): ...` sem IDs manuais |
| `enhancement` | Nova funcionalidade, melhoria ou tarefa planejada | Título `<tipo>(<escopo>): ...` sem IDs manuais |
| `triage` | Aguardando validação e aprovação humana inicial | Obrigatória para novas issues externas |
| `backlog` | Triada, aprovada e priorizada para execução futura | Transição somente após aprovação humana |

- **Extensões opcionais de domínio:** projetos podem adicionar labels de área, componente, severidade ou status (ex.: `ready`, `blocked`, `documentation`, `security`), mantendo as 4 labels baseline.
- **GitHub Issue Types (`type:`):** quando o repositório utilizar Issue Types nativos do GitHub, mapeie de forma compatível (`type:bug` <-> `bug`, `type:feature` <-> `enhancement`, `type:task` <-> tarefa técnica) sem perder a semântica das labels de fluxo (`triage`, `backlog`).
