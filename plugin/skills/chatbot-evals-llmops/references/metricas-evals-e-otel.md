# Métricas `pass^k`, OpenTelemetry GenAI e Playbook de 5 Marcos

Referência detalhada para avaliação em 4 camadas de *tool calling*, higiene de *eval harness*, convenções semânticas **OpenTelemetry GenAI** e adoção progressiva de LLMOps em chatbots.

## 1. Consistência (`pass^k`) e Avaliação em 4 Camadas

- **Métrica `pass^k` vs. `pass@k`:** em atendimento ao usuário, todas as $k$ tentativas consecutivas precisam ter sucesso. Calcule `pass^k` **tarefa a tarefa** (com estimador não enviesado sobre $n \ge k$ execuções por caso) antes da média global — elevar a média de `pass^1` à potência $k$ distorce tarefas heterogéneas.
- **Outcome antes do texto:** avaliadores determinísticos de estado no ambiente (ex.: banco de dados) lideram; use trajetória apenas para diagnóstico e restrições obrigatórias (ex.: validar identidade antes de reembolsar) sem punir caminhos válidos alternativos.
- **Tool Calling em 4 camadas:**
  1. **Seleção de ferramenta:** inclua *irrelevance bucket* para testar quando o modelo **não** deve chamar nenhuma ferramenta.
  2. **Correção de argumentos:** validação sintática (JSON Schema) e semântica.
  3. **Groundedness:** uso fiel do retorno da ferramenta na resposta final (sem inventar campos).
  4. **Recuperação de erro:** comportamento perante `4xx`/`5xx` e *timeouts*.
- **Higiene do *Eval Harness* e *LLM-as-a-Judge*:**
  - Isole cada *trial* em ambiente limpo com versões e recursos fixados.
  - Inspecione manualmente casos com 0% de aprovação (frequentemente é teste mal especificado).
  - Em *LLM-as-a-judge*, faça uma chamada por dimensão da rubrica, alterne a ordem em comparações emparelhadas e calibre periodicamente contra avaliadores humanos.
  - Use *benchmarks* públicos (BFCL v4, τ²-bench com suporte a Português) apenas como filtro inicial; construa o gate de CI sobre casos reais difíceis do próprio tráfego.

## 2. Observabilidade OpenTelemetry GenAI e Ferramentas

Instrumente desde o dia 1 usando **OpenTelemetry Semantic Conventions for GenAI**:

- **Hierarquia de *spans*:**
  - Raiz `invoke_agent` (`gen_ai.agent.name`, `gen_ai.agent.id`, `gen_ai.agent.invocation.root`, `gen_ai.conversation.id`).
  - Filhos `plan`, `chat` (`gen_ai.provider.name`, modelo, tokens de entrada/saída/cache, `finish_reasons`) e `execute_tool` (propagando W3C Trace Context em `params._meta` nas chamadas MCP).
- **Monitoramento LLMOps contínuo:** acompanhe custo por token, taxa de acerto de *KV-Cache* e *Semantic Caching*, *Time to First Token* (TTFT) e degradação de fidelidade; conecte *traces* OTel a avaliadores *online* (HTTP `200` não garante qualidade/segurança).
- **Ferramentas de apoio:**
  - *Tracing + Evals self-hosted:* **Langfuse** (MIT) ou **Arize Phoenix** (Elastic 2.0, nativo OTel/OpenInference).
  - *Evals em CI/CD:* **DeepEval** (Apache 2.0, `pytest` + *red teaming* OWASP ASI 2026), **RAGAS** (recuperação/fidelidade) e **promptfoo** (matriz entre provedores e *red teaming* de *prompt injection*).

## 3. Playbook de Adoção Progressiva (5 Marcos)

Avance apenas quando métricas reais justificarem:

1. **Agente único observado e limitado:** *Adaptive Thinking*, prefixo estável (KV-Cache), 3–8 ferramentas MCP *stateless*, limites determinísticos (`max_turns`, `maxCost`, detector de *doom loop*, teto na chave de API) e telemetria OTel.
2. **Conhecimento ancorado em métricas e ACL:** *Long Context* + *Prompt Caching* abaixo de ~20K tokens sem ACLs; acima disso ou com permissões por usuário, **Hybrid Search (Dense + BM25 + RRF) + Contextual Retrieval + Reranking** com *permission trimming* pré-`top-K`, adicionando *CRAG* ou grafos leves (*LazyGraphRAG*/*LightRAG*) só onde falhas de recuperação forem medidas.
3. **Otimizar ferramentas e memória antes de multi-agente:** *Tool Search*, `input_examples` e *Code Mode* em microVM ao passar de ~10–15 ferramentas; memória em camadas (Mem0 ou Zep/Graphiti) + *Dreaming* controlado antes de dividir em subagentes.
4. **Blindar escritas:** chaves de idempotência determinísticas, *intent ledger* com reconciliação em leitura, HITL graduado (iniciando em *Recommend* até >95% de aprovação limpa) e separação controle vs. dados estilo CaMeL.
5. **Escala e CI Gates em `pass^k`:** AG-UI 1.0 (+ A2UI se necessário), *Model/Cascade Routing* quando o volume justificar e conversão de cada incidente de produção em teste permanente no gate de CI.
