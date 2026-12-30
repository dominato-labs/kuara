---
name: powerbi-pbip-tmdl
license: MIT
description: "Boas práticas locais para projetos Power BI PBIP/PBIR/TMDL: indentação por tab, Star Schema, DAX com VAR/RETURN e DIVIDE(), Power Query seguro, Modo Estático, Power BI Modeling MCP e limpeza de PII em filtros JSON. Use quando editar .pbip, .tmdl e .pbir locais. Não use para operações remotas no Power BI Service ou Microsoft Fabric."
---

# Power BI como Código (PBIP, PBIR e TMDL)

Guia para editar, revisar e versionar projetos Power BI em formato textual (`.pbip`, `.pbir` e `.tmdl`) com segurança e manutenibilidade em escopo **estritamente local**.

Consulte detalhes de **Modo Estático** (Linux/container), separação `ASI03`, pinagem `MCP09`, consultas DMV (`INFO.*()`), `lineageTag`, `byPath`, `FitToPage` `1280x720`, exclusão de `.pbi/localSettings.json`/`.pbi/cache.abf` e canais oficiais em [Power BI Modeling MCP e Modo Estático](references/local-modeling-and-static-mode.md).

## Quando NÃO usar

- Para operações remotas no **Power BI Service** ou **Microsoft Fabric** -> fora do escopo local desta skill.
- Para identidade OIDC Entra/Fabric via Terraform -> use [entra-fabric-oidc](../entra-fabric-oidc/SKILL.md).
- Para acessibilidade e contraste de visualizações em geral -> combine com [dataviz-accessibility-darkmode](../dataviz-accessibility-darkmode/SKILL.md).

## Estrutura TMDL, Modelagem e DAX

- **Indentação estrita por tab:** toda linha indentada em `.tmdl` começa com tab (nunca espaço; espaço após tabs é válido para alinhar DAX/M). Prefira `.pbip`/`.pbir`/TMDL em vez de `.pbix` binário ou `model.bim`.
- **Star Schema:** fatos ao centro com dimensões `1:*` e filtro unidirecional (evite bidirecional e M:N sem ponte justificada).
- **DAX e Power Query M seguros:** use blocos `VAR`/`RETURN`, `DIVIDE(num, den, 0)` no lugar de `/`, prefira medidas a colunas calculadas, proíba segredos/constantes mágicas em DAX/M e aplique filtros parametrizados após `Value.NativeQuery` / `[Query = ...]` (nunca concatene parâmetro no texto SQL).

## Segurança e LGPD em Relatórios (`report.json`, `page.json`, `visual.json`, `bookmarks.json`)

- Filtros salvos e *bookmarks* ficam em texto puro no JSON. **Proibido** versionar PII literal (e-mails, CPFs, telefones, nomes reais) em blocos `"filter"`/`"filters"`. Limpe seleções antes de salvar e rode `pbip-sanity` (`bi-pbip`).

## Grounding MCP Local (`MCP09`) e Controle de Versão

- **`powerbi-modeling-mcp` local:** opera apenas na **camada semântica** (`.SemanticModel` / TMDL / DAX / M); **não lê nem edita** `.Report`/PBIR (`report.json`, `page.json`, `visual.json`). Sem o executável Windows (`${USERPROFILE}\.vscode\extensions\...` com versão exata e `["--start", "--read-only"]` sem `@latest`/`npx -y`), atue em **Modo Estático** sobre os arquivos em disco.
- **Versões de schema:** preserve `compatibilityLevel` em `database.tmdl` e a URL `$schema` em cada JSON PBIR (nunca faça upgrade silencioso).
