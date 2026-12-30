---
trigger: glob
globs: "tests/**, **/test_*.*, **/*_test.*, **/*.test.*, **/*.spec.*"
description: "Convenções de testes automatizados: determinismo sem rede, relógio ou sleep, tmp_path, parametrize, fixtures anonimizadas, proibição de noqa/skip sem justificativa e teste de regressão obrigatório."
---

# Convenções de Testes

## Troféu de Testes (*Testing Trophy*) e Estrutura

- Priorize análise estática (tipos + lint) e integração determinística na fronteira real (banco em memória ou `tmp_path`) em vez de mocks frágeis da própria lógica.
- Nomeie como `test_<comportamento>_<condição>` (ou equivalente), com um comportamento por teste, Arrange/Act/Assert visível, sem condicionais/laços nas asserções e sem dependência de ordem ou estado.
- Use `pytest.mark.parametrize` (ou `test.each`/`it.each`) em vez de copiar testes.

## Determinismo e Isolamento

- Testes unitários nunca usam rede real, relógio real ou `sleep` real; injete dependências (HTTP, relógio, processos) com fakes/`monkeypatch` e fixe semente e fuso horário quando aplicável.
- Isole declarativamente por marker ou diretório excluído as suítes de rede externa (`live`), serviços containerizados (`integration_db`) e navegador (`e2e/`), mantendo o `verify` local 100% offline sem `skip` silencioso.

## Arquivos e Fixtures

- Escreva apenas em `tmp_path`, nunca no repositório.
- Fixtures são sintéticas e anonimizadas (sem PII, URLs de perfis, cookies ou tokens); segredos fictícios são montados por concatenação em execução.
- Cada novo cliente ou parser de API externa exige ao menos 1 fixture bruto real anonimizado preservando envelope de plataforma, tipos JSON peculiares e limites oficiais.

## Disciplina com Falhas e Regressão

- Teste falhando é sinal: corrija o código; nunca afrouxe asserção, apague teste ou reduza cobertura para ficar verde.
- `# noqa`, `# type: ignore`, `skip`, `skipif` e `xfail` exigem justificativa escrita na mesma linha ou anterior com motivo concreto e referência a issue ou ADR.
- Asserções estáveis: sem contagem absoluta crescente, horário corrente ou ordem não garantida.
- Correção de bug exige teste de regressão que falhe antes e passe depois (veja todo teste novo falhar ao menos uma vez).
- `tests/harness/` protege o próprio harness e exige aprovação explícita do humano para alterações.
