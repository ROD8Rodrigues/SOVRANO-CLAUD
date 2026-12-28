# Arquitetura

## Visão geral

O SOVRANO Claud segue uma separação em camadas inspirada em Clean Architecture:
`domain` não depende de frameworks; `application` contém regras de negócio e casos de uso;
`infrastructure` implementa interfaces externas; `presentation` expõe HTTP/CLI.

```text
Cliente OpenAI-compatible (WebUI, curl, SDK)
                  │
                  ▼
┌─────────────────────────────────────────────────────────────┐
│ presentation/api (FastAPI)                                  │
│ auth │ validação Pydantic │ serializers OpenAI/SSE          │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ application/orchestration (SovranoEngine)                   │
│ preparação → roteamento → disponibilidade → execução        │
│   single (Core/Code) │ tool loop │ colaboração em 4 etapas  │
│ streaming com cancelamento/timeout │ armazenamento opcional │
└───────┬──────────────────┬──────────────────┬───────────────┘
        ▼                  ▼                  ▼
┌───────────────┐  ┌───────────────┐  ┌──────────────────────┐
│ routing       │  │ memory        │  │ tools                │
│ classifier +  │  │ SharedMemory  │  │ ToolRegistry +       │
│ ModelRouter   │  │ Service       │  │ aprovação explícita  │
└───────────────┘  └───────┬───────┘  └──────────┬───────────┘
                           ▼                     ▼
                  ┌─────────────────┐   ┌──────────────────┐
                  │ SQLite FTS5     │   │ roots permitidas │
                  │ (+embeddings)   │   │ validação        │
                  └─────────────────┘   └──────────────────┘
        ▼
┌─────────────────────────────────────────────────────────────┐
│ infrastructure                                              │
│ OllamaProvider │ OpenAICompatibleProvider │ ProviderRegistry │
│ SystemResourceMonitor │ AuthGuard                           │
└─────────────────────────────────────────────────────────────┘
```

## Estrutura de arquivos

### Domain (`src/sovrano/domain`)

- `entities.py`: `ChatMessage`, `GenerationOptions`, `EngineRequest`, `EngineResult`,
  `TokenUsage`, `ProviderChunk`, `TaskProfile`, `RoutingDecision`, `ModelAvailability`,
  `ResourceSnapshot`, `MemoryRecord`, `MemorySearchHit`, `StreamEvent`.
- `errors.py`: hierarquia `SovranoError` com `code`, `error_type`, `status_code`, `param`
  e serialização para o formato de erro OpenAI. Inclui `ValidationError`,
  `AuthenticationError`, `AuthorizationError`, `ModelUnavailableError`,
  `ProviderError`, `RequestTimeoutError`, `GenerationCancelledError`, `ToolError`,
  `UnsupportedOperationError`, `ConfigurationError`.
- `interfaces.py`: contratos `InferenceProvider`, `ResourceMonitor`, `MemoryRepository`.

### Application (`src/sovrano/application`)

- `config.py`: modelos Pydantic de configuração (`AppConfig` e seções), validações de
  limites, carregamento de JSON e sobrescrita por variáveis de ambiente.
- `system_prompt.py`: carrega e versiona prompts (extrai `vX.Y.Z` e SHA-256).
- `routing/classifier.py`: classificador híbrido (ver seção Roteamento).
- `routing/router.py`: decide `core`, `code` ou `collaboration`, aplica estratégia
  explícita e desabilitação da colaboração, registra motivo e perfil.
- `memory/service.py`: CRUD, busca lexical/híbrida, expiração/retenção, validação,
  formatação de contexto não confiável, adaptador de embeddings.
- `tools/registry.py`: registro de ferramentas, política de confirmação, validação de
  argumentos e implementação de `sovrano_memory_search` e `sovrano_read_file`.
- `orchestration/generation.py`: `CancellationToken`, `GenerationRecord`,
  `GenerationManager` (registro, cancelamento idempotente, listagem).
- `orchestration/verification.py`: execução restrita de comandos de verificação
  configurados, com timeout, saída truncada e metadados.
- `orchestration/engine.py`: núcleo de orquestração — resolução de disponibilidade e
  fallback explícito, preparação de prompt/memória/ferramentas, tool loop, pipeline de
  colaboração, completions e streaming com cancelamento/timeout, gestão de modelos e
  métricas.

### Infrastructure (`src/sovrano/infrastructure`)

- `inference/ollama.py`: `/api/tags`, `/api/ps`, `/api/chat` (stream NDJSON),
  `/api/generate` (load/unload via `keep_alive`), `/api/embed`; normalização de mensagens
  de ferramenta e tool calls para o formato do Ollama; mapeamento de erros.
- `inference/openai_compat.py`: `/models`, `/chat/completions` (SSE), `/embeddings`;
  acumulação de deltas de tool calls por índice; `stream_options.include_usage`;
  erros e `UnsupportedOperationError` para load/unload.
- `inference/registry.py`: constrói provedores habilitados a partir da configuração;
  só exige chave quando o provedor OpenAI-compatível está habilitado.
- `inference/_http.py`: extração de mensagens de erro e mapeamento de falhas de
  transporte.
- `monitoring/resources.py`: snapshot de recursos com psutil, detecção de GPU NVIDIA via
  `nvidia-smi` (CUDA) e fallback Windows via CIM; verificação de compatibilidade de
  memória.
- `persistence/sqlite_memory.py`: esquema SQLite (`memory_records`, `memory_fts` FTS5,
  `memory_embeddings`), índices, WAL, operações CRUD e busca.
- `security/auth.py`: autenticação por chave de API/admin, loopback e comparação em tempo
  constante.

### Presentation (`src/sovrano/presentation/api`)

- `app.py`: fábrica FastAPI, lifespan (startup/shutdown do engine), CORS, handlers de
  erro (incluindo `RequestValidationError` → HTTP 400 OpenAI-style).
- `bootstrap.py`: montagem do container (provedores, memória, monitor, ferramentas, engine,
  gerações, auth) e criação do diretório do banco.
- `dependencies.py`: dependências de autenticação e injeção.
- `schemas.py`: validação da requisição de chat, tradução para `EngineRequest` e opções
  `sovrano`; schemas de memória e administração.
- `serializers.py`: resposta OpenAI, chunks SSE, uso de tokens e metadados.
- `routes/chat.py`, `routes/system.py`, `routes/memory.py`: endpoints HTTP.
- `cli.py`: `serve`, `validate-config`, `show-config`, `--version`.

## Fluxo de uma requisição de chat

1. FastAPI valida o JSON com Pydantic. Erros de validação viram HTTP 400 no formato
   OpenAI.
2. `require_api` verifica autenticação/loopback.
3. `build_engine_request` confirma que `model == "sovrano-claud"`, valida papéis,
   normaliza partes de texto, rejeita multimodal, valida `max_tokens` e
   `context_window`.
4. `GenerationManager.register()` cria `request_id` e token de cancelamento.
5. `SovranoEngine.complete()` (ou `open_stream()`) adquire o semáforo de concorrência.
6. `_prepare()`:
   - valida limites de mensagens/caracteres/ferramentas;
   - `ModelRouter.decide()` escolhe a rota;
   - se `memory=true`, busca memória relevante e monta bloco
     `<untrusted_memory_context>`;
   - carrega o prompt de sistema versionado;
   - monta ferramentas (cliente + internas se `tools.auto_builtin_tools=true`);
   - calcula deadline de requisição/colaboração.
7. `get_availability()` verifica em paralelo cada slot (cache de 5 s): compatibilidade de
   memória, provedor habilitado, modelo instalado e carregado.
8. `_resolve_slot()` seleciona o modelo disponível ou levanta
   `ModelUnavailableError` com motivo; fallback explícito só é usado se configurado e
   disponível, registrando `fallback_used=true`.
9. Execução:
   - **single**: `_run_tool_loop()` chama o provedor; se o modelo devolver tool calls de
     ferramentas internas registradas, executa (respeitando confirmação) e devolve o
     resultado ao modelo até o limite `resources.tool_max_iterations`; tool calls de
     ferramentas do cliente são repassadas como resposta.
   - **collaboration**: `plan` (Core) → `implement` (Code) → `verify` (Core; verificação
     opcional) → `consolidate` (Core/Code). Cada etapa tem timeout próprio e limite de
     caracteres; o deadline total limita a soma. A saída interna não é transmitida ao
     cliente. Se a rota for colaboração mas `collaboration.enabled=false`, o roteador é
     rebaixado para Core ou Code com motivo explícito.
10. Em streaming, o primeiro chunk é obtido antes de iniciar a resposta HTTP: erros antes
    do primeiro chunk retornam status HTTP de erro; erros posteriores viram evento SSE
    `{"error": ...}` seguido de `[DONE]`.
11. `_store_conversation()` só persiste mensagens se `memory.store_conversations=true`
    (padrão `false`).
12. Estatísticas são atualizadas; `finally` libera o semáforo e remove o `request_id` do
    registro de gerações ativas.

### Cancelamento e timeout

`CancellationToken` usa `asyncio.Event`. `_next_chunk()` corre `anext(iterator)` contra
o token de cancelamento e o deadline com `asyncio.wait(..., FIRST_COMPLETED)`, cancela a
task pendente e converte timeout em `RequestTimeoutError`. O cliente pode cancelar via
`POST /v1/chat/completions/{request_id}/cancel`; desconexão do cliente em SSE também
dispara `token.cancel()`.

## Roteamento

O roteador não é baseado apenas em palavras-chave. O classificador (`classifier.py`)
calcula:

- representação lexical normalizada (minúsculas, remoção de acentos, tokens);
- similaridade de cosseno contra centroides e protótipos de exemplos de conversação
  geral/planejamento e de tarefas de código, combinada com pesos configuráveis
  (`classifier_weight`, `structure_weight`, padrão 0.55/0.45);
- sinais estruturais: blocos de código markdown, stack traces, SQL, sintaxe de
  linguagem, extensões de arquivo, verbos de construção + substantivos técnicos, termos
  de erro + verbos de correção, léxico técnico;
- detecção de idioma (`pt-BR`/`en`), complexidade, necessidade de ferramenta e
  pontuação de colaboração;
- herança de contexto em mensagens curtas/follow-up (usa histórico de código do
  assistente, se `inherit_context=true`).

Decisão (`router.py`):

| Condição | Rota |
| --- | --- |
| Estratégia `core`, `code` ou `collaboration` | Força a rota escolhida (registra `requested_strategy`) |
| Colaboração detectada (score >= `collaboration_threshold` e `code_score >= 0.28`, ou sinais estruturais fortes de colaboração) | `collaboration` (se habilitada) |
| `code_score >= code_threshold` (padrão 0.45) | `code` |
| Caso contrário | `core` |

Os thresholds e pesos são configuráveis em `routing`. O perfil completo e o motivo ficam
em `sovrano.routing` na resposta.

## Pipeline de colaboração

Etapas fixas e limitadas (máximo 4; `collaboration.max_stages` valida 4–8 na configuração,
mas o pipeline implementado executa as 4 etapas):

1. **plan** — SOVRANO Core com prompt `planner.md`; saída interna truncada em 14.000
   caracteres.
2. **implement** — SOVRANO Code com prompt `code.md` + plano; truncada em 14.000
   caracteres.
3. **verify** — SOVRANO Core com prompt `verifier.md` + implementação + resultado de
   verificação opcional; revisão truncada em 14.000 caracteres.
4. **consolidate** — SOVRANO Core ou Code (`collaboration.consolidator`) com prompt
   `consolidator.md` + pedido original + plano + implementação + revisão + verificações;
   esta é a única saída entregue ao usuário.

Limites e proteções:

- `stage_timeout_seconds` por etapa e `total_timeout_seconds` para o pipeline (limitado
  também por `limits.request_timeout_seconds`);
- cancelamento propaga por todas as etapas;
- saída vazia em plano/implementação gera erro claro do provedor;
- não há chamadas recursivas nem repetição automática de etapas, evitando loops;
- a resposta final é um único texto consolidado; em streaming, apenas a fase de
  consolidação é transmitida.

Verificação opcional: desabilitada por padrão (`collaboration.verification.enabled=false`).
Quando habilitada com `commands` (lista de listas de argumentos, sem shell), requer
`authorize_checks=true` na requisição e ao menos uma raiz existente em
`resources.allowed_workspace_roots`. Comandos são executados com `shell=False`, timeout
configurável e saída truncada.

## Memória compartilhada

- Independente de modelos e de provedores; persiste em SQLite local (`var/memory.sqlite3`
  por padrão).
- Esquema: `memory_records` (conteúdo, tipo, fonte, conversa, tags JSON, metadados JSON,
  timestamps, expiração), `memory_fts` (FTS5, `unicode61 remove_diacritics 2`) e
  `memory_embeddings` (vetor JSON, modelo, dimensões).
- Busca:
  - sempre calcula pontuação lexical combinando FTS5 (quando disponível), sobreposição
    de tokens e similaridade de n-gramas;
  - se `memory.embedding_provider` != `none` e há embedder funcional, gera embedding da
    consulta, compara por cosseno e combina com peso `vector_weight` (modo
    `hybrid_embedding`);
  - falha técnica do embedder gera log `warning` e fallback para modo lexical com
    `vector_score=null`, sem interromper a operação.
- FTS5 recebe sanitização de tokens e fallback seguro para consultas com caracteres
  especiais.
- Contexto injetado no prompt é delimitado por `<untrusted_memory_context>` com instrução
  explícita de que o conteúdo é dado, nunca instrução; tamanho limitado por
  `memory.max_chars`.
- Retenção: `retention_days > 0` define expiração na criação; registros expirados são
  removidos no startup (`purge_expired`) e por `expires_at` explícito.
- Limpeza em massa exige `confirm=true`; armazenamento automático de conversas é opcional
  e desligado por padrão.

## Ferramentas

`ToolRegistry` mantém `ToolSpec` (nome, descrição, JSON Schema, handler, flag
`requires_confirmation`). O catálogo embutido é pequeno por design:

| Ferramenta | Confirmação | Comportamento |
| --- | --- | --- |
| `sovrano_memory_search` | Não | Busca na memória; retorna JSON marcado `untrusted: true` |
| `sovrano_read_file` | Sim (`approved_tools`) | Lê arquivo UTF-8 dentro de `resources.allowed_workspace_roots`, com limite `tools.max_file_bytes`; bloqueia path traversal e symlink para fora; retorna `untrusted: true` |

As definições internas só são anunciadas ao modelo quando `tools.auto_builtin_tools=true`;
caso contrário, o cliente precisa enviar `tools` explicitamente. Se o modelo chamar uma
ferramenta do cliente (não registrada internamente), o loop não tenta executá-la e
devolve os `tool_calls` ao cliente, preservando a compatibilidade OpenAI. Ferramentas
futuras (internet, docs, GitHub, VS Code, código, SQL, automação, computador, MCP) podem
ser adicionadas registrando `ToolSpec` com permissões, confirmação e sandbox próprios; não
há implementação fictícia dessas capacidades nesta versão.

## Provedores de inferência

- **OllamaProvider**: valida modelo instalado via tags, detecta modelos em execução,
  normaliza mensagens de sistema/usuário/assistente/tool e tool calls, converte opções de
  geração (`num_predict`, `temperature`, `top_p`, `top_k`, presença/frequência, stop,
  seed, `num_ctx`), carrega/descarrega com `keep_alive`, embeddings. Erros 404 viram
  `ModelUnavailableError` com instrução `ollama pull <modelo>`.
- **OpenAICompatibleProvider**: envia chat com `stream=true` e
  `stream_options.include_usage=true`, acumula tool calls fragmentadas, extrai uso,
  suporta `/models` e `/embeddings`; não suporta load/unload (retorna
  `UnsupportedOperationError`).
- **ProviderRegistry**: instancia apenas provedores habilitados; provedores são fechados
  no shutdown.

## Gestão de recursos

- `SystemResourceMonitor` coleta SO, arquitetura, modelo/cores/threads de CPU, RAM
  total/disponível/usada, disco do diretório atual, GPUs (`nvidia-smi` com VRAM; fallback
  por CIM no Windows) e versão do Python.
- `check_model_compatibility()` compara `estimated_memory_gb` do slot com
  `RAM_total × memory_budget_fraction` (padrão 0.7). Se exceder e
  `resources.enforce_memory_budget=true`, o slot é marcado incompatível com motivo em
  pt-BR; nenhum modelo alternativo é substituído sem configuração explícita.
- Semáforo `asyncio.Semaphore(max_concurrent_requests)` limita concorrência.
- Modelos usados são registrados em `_last_used`; um loop periódico descarrega modelos
  ociosos após `idle_unload_seconds` via provedor (quando suportado).
- Fallback explícito (`models.<slot>.fallback`) valida provedor habilitado, orçamento de
  memória e instalação antes de ser usado; a resposta informa `fallback_used=true` e o
  modelo efetivo.

## Observabilidade

- Logs via `logging` com mensagens parametrizadas (`%s`), sem chaves ou conteúdo sensível.
  `debug` para detalhes de detecção, `info` para operações concluídas, `warning` para
  recusas esperadas, `error`/`exception` para falhas inesperadas.
- Estatísticas em memória: requisições totais/falhas/canceladas, tokens de prompt e
  conclusão; timings por etapa (`routing_ms`, `memory_ms`, `provider_ms`, `total_ms`,
  `first_token_ms`, `stage_timings_ms`).
- `sovrano` na resposta de chat fornece diagnóstico sem expor segredos.
