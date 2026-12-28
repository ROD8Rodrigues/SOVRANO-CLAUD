# Benchmarks e validações

## Resumo executivo

| Validação | Resultado real |
| --- | --- |
| Suíte pytest | **81 testes aprovados**, 0 falhas |
| Ruff (`src` e `tests`) | **All checks passed** |
| `compileall` (`src`) | Sem erros |
| Smoke test HTTP local | `/health` 200 (`degraded` por ausência de modelos), `/v1/models` 200 com identidade única, recursos 200, memória CRUD/busca 200, clear sem confirmação 400, modelo inválido 404, chat 503 com erro claro |
| Benchmark local de overhead | Ver abaixo e `docs/benchmarks/local-overhead.json` |
| Inferência real com Qwen3/Qwen3-Coder | **Não executada** — sem Ollama e sem pesos; download requer autorização explícita |
| Docker | Arquivos fornecidos; **não executados** (daemon indisponível) |

Data das medições: 2026-12-28. Ambiente: Windows-11-10.0.26300-SP0, Python 3.12.16,
Intel i5-1334U, RAM total 7,71 GB, sem CUDA.

## Testes automatizados

Comando executado (com `PYTHONPATH=src;tests` e `PYTHONIOENCODING=utf-8`):

```powershell
.\.venv\Scripts\python.exe -m pytest -q --disable-warnings
```

Resultado: `81 passed` (representado na saída como 72 + 9 pontos). Cobertura por arquivo:

- `test_routing.py` — 21 casos parametrizados/independentes (core, code, colaboração,
  estratégia explícita, herança de contexto, sinais estruturais, idioma, limites,
  validação de configuração, extração da última mensagem do usuário).
- `test_memory.py` — CRUD e reabertura, confirmação de limpeza, busca lexical, busca
  híbrida com embeddings, fallback em falha de embedder, expiração/retenção, validação,
  formatação não confiável e FTS5 com caracteres especiais/injection.
- `test_chat_api.py` — saúde/identidade, modelos públicos, rotas core/code, colaboração,
  colaboração desabilitada, modelo ausente/incompatível, fallback explícito, streaming
  core/colaboração/erro antes e durante stream, cancelamento, tool calling de cliente,
  loop de ferramenta interna, aprovação/raiz de arquivo, validação/auth, endpoints de
  sistema/modelos, CRUD de memória, continuidade e não persistência por padrão,
  cancelamento/timeout no engine.
- `test_providers.py` — Ollama (stream, opções, normalização de mensagens/tool calls,
  erros, tags/ps/generate/embed), OpenAI-compatible (stream, tool calls, uso, corpo da
  requisição, bearer, erros, load/unload não suportado, embeddings) e registro.
- `test_tools.py` — registro/schema/política, confirmação, busca de memória, leitura de
  arquivo com raízes permitidas, path traversal, binário, limite de tamanho, obrigatório,
  parse de argumentos.
- `test_resources_security.py` — snapshot real, orçamento de memória, config padrão
  incompatível em 8 GB, validações de config, arquivo ausente, env overrides, boolean
  inválido, AuthGuard, CLI sem segredos.
- `test_performance.py` — overhead médio do roteador < 25 ms.

Os testes de API usam `FakeProvider` e `FakeMonitor` como dublês de teste; isso valida o
comportamento do código, **não** substitui validação com modelos reais.

## Smoke test HTTP real

Executado com servidor local em `127.0.0.1:8765` e banco SQLite temporário:

```json
{
  "health": {"status_code": 200, "status": "degraded", "models_available": false, "public_model_id": "sovrano-claud"},
  "models": {"status_code": 200, "ids": ["sovrano-claud"], "single_unified_identity": true},
  "resources": {"status_code": 200, "memory_total_gb": 7.71, "memory_budget_gb": 5.4, "gpus": [{"name": "Intel(R) UHD Graphics", "backend": "detected"}]},
  "model_status": {
    "core": {"available": false, "compatible": true, "installed": false},
    "code": {"available": false, "compatible": false, "installed": false}
  },
  "unknown_model_rejected": {"status_code": 404, "code": "model_not_found"},
  "memory_create": {"status_code": 200, "record_id_present": true},
  "memory_search": {"status_code": 200, "mode": "lexical", "found": true},
  "memory_clear_requires_confirm": {"status_code": 400},
  "memory_delete_own_record": {"status_code": 200, "deleted": true},
  "chat": {"status_code": 503, "error": {"code": "model_unavailable"}}
}
```

O erro de chat informou que o provedor `ollama` estava indisponível por tempo limite de
conexão; nenhuma resposta foi simulada. O registro de smoke foi criado em conversa
isolada e removido pelo próprio teste (`DELETE` do registro criado).

## Benchmark local de overhead

Saída de `scripts/benchmark.py --base-url http://127.0.0.1:8765 --iterations 40 --router-iterations 200 --output docs/benchmarks/local-overhead.json`:

| Componente | Operação | Média | p50 | p95 | Máximo |
| --- | --- | --- | --- | --- | --- |
| Roteador | `decide()` (200 amostras) | 1,983 ms | 1,859 ms | 2,671 ms | 4,363 ms |
| Memória | `add` com FTS5 (320 amostras) | 0,999 ms | 0,885 ms | 1,816 ms | 3,911 ms |
| Memória | `search` top-5 lexical (40 amostras, 320 registros) | 14,574 ms | 14,273 ms | 17,883 ms | 21,190 ms |
| Memória | `get` (40 amostras) | 0,128 ms | 0,106 ms | 0,238 ms | 0,393 ms |
| HTTP | `GET /health` (cache aquecido) | 2,905 ms | 2,538 ms | 3,559 ms | 14,864 ms |
| HTTP | `GET /v1/models` | 3,115 ms | 3,134 ms | 4,457 ms | 4,823 ms |
| HTTP | `GET /api/system/resources` | 4,008 ms | 3,957 ms | 5,326 ms | 5,561 ms |
| HTTP | `POST /api/memory/search` | 4,736 ms | 4,335 ms | 6,992 ms | 10,045 ms |

Ressalvas de leitura:

- As latências HTTP de saúde foram medidas com o cache de disponibilidade aquecido pelo
  smoke test (TTL 5 s). Em consulta fria com Ollama ausente, o connect timeout de 2 s
  aparece na primeira resposta.
- O servidor não tinha modelos; portanto não há número de geração de tokens, TTFT de
  modelo ou qualidade de resposta.
- O benchmark de memória usa modo lexical (embeddings desligados). Busca híbrida
  depende de provedor de embeddings e não foi medida em modo real.

## Benchmark de inferência (pendente)

Quando houver autorização e runtime/pesos instalados:

```powershell
.\.venv\Scripts\python.exe scripts\benchmark.py `
  --base-url http://127.0.0.1:8000 `
  --iterations 20 `
  --inference-prompt "Explique em uma frase o que é uma API REST." `
  --output docs\benchmarks\inference-local.json
```

O bloco `http.inference` registrará status HTTP, latência total, `completion_tokens`,
`tokens_per_second`, rota e modelos internos efetivamente usados — ou a mensagem de erro
real, sem simulação. Nenhum resultado de benchmark de modelo é afirmado neste documento
antes dessa execução.
