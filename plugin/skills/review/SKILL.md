---
name: review
license: MIT
compatibility: "Requer Git e Python >= 3.11 (stdlib) para verify.py, validate_spec.py e check_secrets.py."
description: "Auditoria independente baseada em evidências de mudança, PR ou spec concluída: executa sensores, inspeciona git diff, verifica escopo, testes, segurança e OWASP LLM/ASI/MCP e emite VEREDITO PASS ou FAIL. Use antes de concluir entrega, PR ou deploy. Não use para implementar código ou corrigir bugs."
---

# Revisão Independente (`review`)

Atue como avaliador independente, nunca como autor. Não edite arquivos, não formate código, não faça commit nem push.

**Evidência ou Zero:** todo `PASS` exige saída de comando executado por você ou referência exata `arquivo:linha`. Nada é aprovado por parecer razoável.

- **Checklist completo (escopo, testes, `security.md`, OWASP LLM/ASI/MCP, Registro de erros e template do relatório):** [Checklist de Auditoria e OWASP](references/checklist-auditoria-owasp.md)

## Quando NÃO usar

- Para implementar código, refatorar ou corrigir defeitos encontrados (emita `VEREDITO: FAIL` com achados concretos; correção é papel do `implementer` ou da skill [fix-bug](../fix-bug/SKILL.md)).
- Para conduzir o ciclo de planejamento de uma feature -> use [spec-driven](../spec-driven/SKILL.md) ou [spec-fast-track](../spec-fast-track/SKILL.md).

## Independência e Ordem Obrigatória

- O autor nunca avalia a própria mudança no mesmo contexto: delegue ao `code-reviewer` (contexto novo) ou peça nova sessão. Sem subagente/nova sessão, releia o diff do zero, rode os sensores novamente e registre a limitação em `Não verificado` (`behavior.md`, seção 8).
- Mudança em autenticação, rede, entrada externa, SQL, segredos, permissões, infraestrutura ou harness: acione também `security-auditor`.
- Rode sensores computacionais antes da análise semântica.

## Revisão Inferencial de UI (PASS / REVISE)

Quando o diff tocar `html`, `css`, `tsx`, `jsx`, `vue`, `svelte`, `astro` ou `*tokens*.json`, avalie cada item como `PASS / REVISE` com `arquivo:linha`; todo `REVISE` vira achado `major`:

- **Contrato Espacial em 2 passes:** mapa de zonas definido antes do código, `<= 3` painéis simultâneos e colapso declarado abaixo de `1200px`.
- **Orçamento de ações:** `<= 1` CTA `primary` por superfície.
- **Exclusividade de representação:** a mesma informação aparece numa única visão por vez (ex.: `Tabs` entre Canvas, Tabela e Código).
- **Reuso de `ui/`:** nenhum `<button>`, `<dialog>` ou `role="tablist"` paralelo aos primitivos existentes.
- **Camada primária limpa:** sem `ETag`, hashes ou nomes de variáveis de ambiente fora de `<details>`.
- **Ações destrutivas:** confirmação explícita ou Undo antes de excluir, revogar ou sobrescrever.

## Fluxo em 4 Passos

1. **Sensores Computacionais (pare se algum falhar):** execute você mesmo:
   - Gate completo: `python scripts/harness/verify.py` (ou suíte de testes, lint e tipagem do projeto).
   - Spec relacionada: `python scripts/harness/validate_spec.py specs/<feature>` (ou `../../scripts/validate_spec.py` sem kit local) -> `SPEC VALID`.
   - Segredos: `python scripts/harness/check_secrets.py` (ou `../../scripts/check_secrets.py` sem kit local) -> `SECRET SCAN PASSED`.
   - Qualquer falha resulta em `VEREDITO: FAIL` (`blocker`) e encerra antes do Passo 3.
2. **Perímetro:** inspecione `git status`, `git diff --stat` e `git diff` completo; arquivo fora do escopo é achado.
3. **Checklist Semântico:** valide todos os itens (escopo, requisitos -> testes, simplicidade, mudança cirúrgica, testes determinísticos, convenções, `security.md`, OWASP `LLM01`..`MCP10`, `PUBLIC_REPO_HYGIENE`, controles e conhecimento/ADR/`progress.md`) conforme [checklist-auditoria-owasp.md](references/checklist-auditoria-owasp.md). Pela **Regra do Escoteiro Local**, isolar lógica nova em submódulo ou helper coeso quando o arquivo-alvo tiver `> 500` LOC ou a função-alvo tiver `> 80` LOC ou `> 8` parâmetros não é extrapolação de escopo; rejeite protocolos privados duplicados e *lazy imports* camuflando ciclos.
4. **Veredito:** classifique achados em `blocker`, `major` ou `minor`; emita exatamente uma linha `VEREDITO: PASS` ou `VEREDITO: FAIL` (qualquer `blocker`/`major` ou `FAIL` de `code-reviewer`/`security-auditor` reprova o conjunto).
