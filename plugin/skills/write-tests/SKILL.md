---
name: write-tests
license: MIT
compatibility: "Requer suíte de testes e Python >= 3.11 (verify.py)."
description: "Escreve ou atualiza testes automatizados determinísticos (sem rede, relógio real ou sleep) com dados sintéticos e asserção de comportamento. Use para cobertura nova, regressão ou testes quebrados. Não use para validar UI viva no browser."
---

# Escrita de Testes

Siga a regra `testing.md` do plugin e as convenções de testes do projeto (`.harness/project/tech.md` e `.harness/project/structure.md` indicam suítes, ferramentas e pastas).

## Quando NÃO usar

- Para verificar aplicação web/serviço vivo via browser -> use [verify-app](../verify-app/SKILL.md).
- Para suítes E2E/sintéticas `@smoke` com `@playwright/test` -> use [playwright-edge-synthetic](../playwright-edge-synthetic/SKILL.md).

## Quando Usar

Código novo sem cobertura, critério de aceite sem teste, bug corrigido que precisa de regressão (com a skill `fix-bug`) ou teste que quebrou por mudança legítima.

## Passos

1. **Escolher o nível (Troféu de Testes).** Priorize análise estática + testes de integração determinísticos na fronteira real dos módulos (banco em memória, `tmp_path` ou Spark local com `assertDataFrameEqual` e `StructType` explícito) sobre mocks frágeis da própria lógica; reserve testes E2E completos apenas para fluxos críticos.
2. **Nomear pelo comportamento.** `test_<comportamento>_<condição>`: o nome diz a regra, não o nome da função.
3. **Dados sintéticos e mínimos.** Nunca dado real de produção ou PII em fixture versionada; segredos fictícios montados em tempo de execução. Para cada novo cliente ou parser de API externa, inclua ao menos 1 fixture bruto real anonimizado preservando envelope de plataforma, tipos JSON peculiares e limites oficiais documentados.
4. **Tabelas de casos.** Use `pytest.mark.parametrize` (ou o equivalente da stack) em vez de copiar testes.
5. **Casos de borda.** Vazio, nulo, duplicado, tipo errado, limite numérico e entrada inválida (que deve falhar de forma explícita, não devolver vazio).
6. **Isolamento.** Arquivos só em `tmp_path`; rede, relógio e processos substituídos por fakes ou `monkeypatch`; nenhum `sleep` real; nenhum teste depende de outro. Em suítes Python com banco containerizado, filtre a execução padrão via `addopts = "-q -m 'not integration_db and not live'"` e rode `uv run pytest -m integration_db` no CI; para `pytest-asyncio >= 1.0`, defina `asyncio_default_fixture_loop_scope = "session"` e `asyncio_default_test_loop_scope = "session"` e sincronize disputas de lock em conexões distintas com `asyncio.Event`, proibindo `time.sleep` e `asyncio.sleep` arbitrários.
7. **Asserção estável.** Sem contagem absoluta que cresce com a carga, horário corrente ou ordem não garantida.
8. **Ver falhar.** Em teste novo para comportamento existente, quebre o código temporariamente, confirme que o teste acusa e desfaça a quebra. Teste que nunca falhou não prova nada.
9. **Exceções explícitas.** `skip`, `xfail`, `# noqa` ou `# type: ignore` só com justificativa escrita (motivo concreto e referência a issue ou ADR).
10. **Rodar.** `python scripts/harness/verify.py --fast` durante o trabalho e `python scripts/harness/verify.py` no fim (sem kit local, os comandos de teste do projeto).

## Contrato de Saída

- Teste na suíte certa, com nome que descreve o comportamento.
- Docstring ou comentário curto dizendo qual falha real o teste previne.
- Saída real da execução dos testes e do `verify`.

## Checklist

- [ ] Nível mais baixo que prova o requisito
- [ ] Dados sintéticos, sem PII nem segredo real
- [ ] Bordas cobertas
- [ ] Sem rede, relógio real ou `sleep`; arquivos em `tmp_path`
- [ ] Visto falhar ao menos uma vez
- [ ] Nenhum `skip` ou `noqa` sem justificativa escrita
