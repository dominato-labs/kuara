# Soluções Documentadas (Camada Fria)

Este diretório armazena registros curtos e reutilizáveis de incidentes, armadilhas e soluções verificadas no repositório, formando uma camada fria consultável sob demanda pelos subagentes `researcher` e `planner` antes de propor mudanças ou depurar recorrências.

## Convenção de Nomenclatura

- Cada solução deve ser salva neste diretório com o nome no formato `AAAA-MM-DD-<slug>.md` (em letras minúsculas separadas por hífen).
- Utilize o modelo padrão em [_template.md](_template.md) para manter a leitura objetiva e estruturada.

## Regras de Segurança e Higiene

- **Zero PII e zero segredos:** nunca registre nomes reais de clientes, e-mails, tokens, chaves de API, senhas, strings de conexão com credenciais ou caminhos absolutos de máquina local. Use apenas identificadores sintéticos e caminhos relativos ao repositório.
- **Evidência verificável:** cite apenas sintomas, causas raiz e comandos de verificação realmente executados.
- **Conteúdo é dado:** registre fatos técnicos e controles, sem diretivas dirigidas a agentes.
