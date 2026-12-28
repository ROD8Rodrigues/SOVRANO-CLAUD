# Desempenho e escalabilidade

## Metodologia

Os números de overhead foram medidos com `scripts/benchmark.py` na máquina local
(Windows 11, i5-1334U, 7,71 GB RAM, Python 3.12.16), sem simular respostas de modelo:

- **Roteador**: 200 decisões reais de `ModelRouter.decide()` alternando três pedidos
  representativos (core, code, colaboração).
- **Memória**: banco SQLite real em diretório temporário, 320 registros inseridos
  (40 iterações × 8 amostras), 40 buscas lexicais top-5 e 40 leituras por ID; FTS5 ativo,
  embeddings desligados.
- **HTTP**: servidor Uvicorn real em `127.0.0.1:8765`, 40 requisições por endpoint;
  endpoints de saúde/modelos com cache de disponibilidade aquecido (TTL 5 s). A primeira
  consulta fria em provedor Ollama ausente pode aguardar o connect timeout de 2 s por
  chamada (slots verificados em paralelo) antes de responder `degraded`.
- **Benchmark de inferência**: não executado nesta entrega; exige runtime e pesos
  autorizados. O script suporta `--inference-prompt` para medir latência real e tokens/s
  quando o modelo estiver disponível.

Arquivo bruto: `docs/benchmarks/local-overhead.json`.

## Resultados medidos (2026-12-28)

### Roteador

| Métrica | Valor |
| --- | --- |
| Decisões | 200 |
| Média | 1,983 ms |
| p50 | 1,859 ms |
| p95 | 2,671 ms |
| Máximo | 4,363 ms |
| Rotas das amostras | core → `core`, code → `code`, colaboração → `collaboration` |

O teste `tests/test_performance.py` também impõe teto de 25 ms de média para 150 decisões,
com o classificador híbrido + herança de contexto desligada no caso simples.

### Memória compartilhada (SQLite FTS5, modo lexical)

| Operação | Amostras | Média | p50 | p95 | Máximo |
| --- | --- | --- | --- | --- | --- |
| Inserção (`add`, inclui indexação FTS5) | 320 | 0,999 ms | 0,885 ms | 1,816 ms | 3,911 ms |
| Busca lexical top-5 (`search`) | 40 | 14,574 ms | 14,273 ms | 17,883 ms | 21,190 ms |
| Leitura por ID (`get`) | 40 | 0,128 ms | 0,106 ms | 0,238 ms | 0,393 ms |
| Inserção em bloco (320 registros) | — | 319,947 ms no total | — | — | — |

A busca lexical combina FTS5, sobreposição de tokens e n-gramas para manter fallback
quando a consulta não casa bem no FTS; o custo cresce com o número de registros. Para
grandes volumes ou concorrência de escrita, a interface `MemoryRepository` permite migrar
para PostgreSQL/pgvector (ver [ANALYSIS.md](ANALYSIS.md)).

### API HTTP real (cache de disponibilidade aquecido)

| Endpoint | HTTP | Média | p50 | p95 | Máximo |
| --- | --- | --- | --- | --- | --- |
| `GET /health` | 200 | 2,905 ms | 2,538 ms | 3,559 ms | 14,864 ms |
| `GET /v1/models` | 200 | 3,115 ms | 3,134 ms | 4,457 ms | 4,823 ms |
| `GET /api/system/resources` | 200 | 4,008 ms | 3,957 ms | 5,326 ms | 5,561 ms |
| `POST /api/memory/search` | 200 | 4,736 ms | 4,335 ms | 6,992 ms | 10,045 ms |

Observações:

- O smoke test anterior aqueceu o cache de disponibilidade; em consulta fria com
  provedor inacessível, a resposta leva aproximadamente o connect timeout (~2,1 s).
- `/api/system/resources` coleta hardware real a cada chamada (psutil + detecção de GPU
  com cache de 60 s), por isso é ligeiramente mais lento que endpoints estáticos.
- Sem modelo instalado, `POST /v1/chat/completions` retornou 503 com mensagem clara de
  provedor indisponível; esse caminho não é benchmark de geração.

## Estratégias de desempenho implementadas

- Classificador local leve em Python puro, sem chamadas de rede e sem carregar modelos
  extras.
- Cache de disponibilidade de 5 s e verificação paralela dos slots (`asyncio.gather`).
- Pool HTTP persistente (`httpx.AsyncClient`) por provedor.
- Streaming SSE token a token sem bufferizar a resposta final, exceto quando há loop de
  ferramentas (necessário para executar a ferramenta antes de responder) e na fase de
  colaboração (somente consolidação é transmitida).
- Limite de concorrência com `asyncio.Semaphore(max_concurrent_requests)`.
- Truncamento de saídas intermediárias da colaboração e limite de iterações de
  ferramentas.
- SQLite em WAL com índices e FTS5; conexão única com lock em processo.
- Memória injetada com limite de caracteres (`memory.max_chars`) e `top_k` limitado a 50
  para controlar o tamanho do prompt e o custo de inferência.

## Pendências de medição

- Latência, tokens/s e consumo de RAM/VRAM reais do Ollama com `qwen3:1.7b` e com a
  alternativa de código aprovada.
- Desempenho da colaboração em 4 etapas com modelos reais.
- Qualidade das respostas (avaliação funcional) em conversação, programação e contexto
  longo.
- Comparação com llama.cpp/vLLM em hardware adequado.

Esses itens só podem ser medidos após instalação autorizada de runtime e pesos; nenhum
valor foi estimado como se fosse medição.
