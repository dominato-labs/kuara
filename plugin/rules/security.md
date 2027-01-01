---
trigger: always_on
description: "Baseline de segurança de código: segredos via ambiente ou cofre, pinning exato, TLS verify=True, proibição de eval, exec, pickle e shell=True, proteção de cookies/sessão/storage state, entrada externa validada e integridade do harness."
---

# Baseline de Segurança de Código

As instruções locais do provedor complementam esta baseline sem substituí-la. Riscos de IA vivem em `ai-security.md`.

## 1. Segredos

- Use variáveis de ambiente (`.env` ignorado no git) ou cofre; em CI/CD prefira OIDC / Workload Identity em vez de PATs ou chaves estáticas. Documente variáveis vazias em `.env.example`.
- Nunca grave segredo, token, senha, chave privada ou string de conexão em arquivo versionado (testes, fixtures, comentários, saídas de notebook ou commits).
- Nunca imprima ou logue segredos ou cabeçalhos `Authorization`; cite apenas o nome da variável. O agente lê `.env.example`, nunca `.env`.
- Se vazar segredo em arquivo, remova e avise o humano para rotacionar. Marcador de exceção do scanner vale só para falso positivo comprovado, na linha exata, com justificativa no diff.

## 2. Sessões, Cookies e Storage State

- `storage_state.json`, dumps de cookies, perfis de navegador e tokens de sessão são credenciais: ficam fora do git (`.gitignore`), nunca versionados, colados no chat ou usados em fixtures.
- Gere sessões fora do repositório (ou em temporário restrito) e apague ao terminar; testes usam cookies e sessões sintéticos montados em execução.

## 3. Dependências

- Versões exatas: `==` em Python e versão exata (sem `^` ou `~`) em Node, com lockfile versionado.
- Apenas pacotes conhecidos e mantidos (alerte possível *typosquat*); prefira a biblioteca padrão quando resolver em poucas linhas.
- Toda nova dependência deve ser avisada ao humano e auditada por gate quando ativo.

## 4. Entrada Externa

- Valide toda entrada externa (usuário, arquivo, rede, HTML, saída de LLM) na fronteira.
- SQL apenas com parâmetros vinculados (f-string/concatenação é bloqueante); caminhos derivados devem ser normalizados e confinados ao diretório esperado.
- **CSV / Excel Formula Injection:** neutralize valores externos iniciados por `=`, `+`, `-`, `@`, `\t` ou `\r`.

## 5. Execução de Código e Desserialização

- Proibido `eval` e `exec`, além de equivalentes dinâmicos (`compile` + execução, `new Function`).
- Proibido desserializar com `pickle` (`marshal`, `shelve`); use JSON/esquema e `yaml.safe_load`.
- Proibido `shell=True`; passe lista `argv` a subprocessos, sempre com timeout.

## 6. Rede e TLS

- TLS sempre com `verify=True` (nunca `verify=False`, contexto inseguro ou `NODE_TLS_REJECT_UNAUTHORIZED=0`); para CA corporativa/autoassinada, configure o bundle de CA confiável.
- Exija timeout em toda chamada de rede e declare novo host no design.

## 7. Erros, Logs e Harness

- Erros ao usuário não vazam stack trace, SQL, host, credencial ou esquema; PII não entra em log sem regra explícita.
- Gate desativado, hook removido, guarda afrouxada ou permissão ampliada sem ADR é achado de segurança (`check_controls.py` bloqueia até restauração ou ADR).
