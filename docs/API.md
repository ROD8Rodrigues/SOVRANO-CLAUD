# API do SOVRANO Claud

Base padrão: `http://127.0.0.1:8000`. Documentação OpenAPI em `/docs` e `/redoc` quando
`server.docs_enabled=true`.

## Autenticação

- **API**: header `Authorization: Bearer <chave>` ou `X-API-Key: <chave>`.
  Aceita `security.api_key` e, quando configurada, também `security.admin_api_key`.
- **Admin**: exige `security.admin_api_key` (ou loopback sem autenticação quando
  `security.allow_loopback_without_auth=true` e nenhuma chave está configurada).
- Em loopback (`127.0.0.1`, `localhost`, `::1`) com `allow_loopback_without_auth=true`,
  ou quando não há chaves configuradas, o acesso local é liberado.
- Fora do loopback sem chaves configuradas, o acesso é negado (HTTP 403).
- Chaves são comparadas em tempo constante (`hmac.compare_digest`).

Erros seguem o formato OpenAI:

```json
{
  "error": {
    "message": "Mensagem clara em pt-BR.",
    "type": "invalid_request_error",
    "code": "validation_error",
    "param": null
  }
}
```

## Identidade e saúde

### `GET /health`

Pública. Retorna:

```json
{
  "status": "ok",
  "name": "SOVRANO Claud",
  "organization": "SOVRANO",
  "developer": "Christopher Chanquet",
  "year": 2026,
  "category": "Unified Artificial Intelligence Engine",
  "slogan": "Intelligenza senza compromessi.",
  "language": "pt-BR",
  "public_model_id": "sovrano-claud",
  "copyright": "© 2026 Christopher Chanquet — SOVRANO.",
  "engine": "SOVRANO Intelligence Engine",
  "version": "0.1.0",
  "prompt_version": "1.0.0",
  "models_available": true,
  "engines": {
    "core": {"display_name": "SOVRANO Core", "available": true},
    "code": {"display_name": "SOVRANO Code", "available": true}
  },
  "checks": {"api": "ok", "models_available": true}
}
```

`status` é `"degraded"` quando nenhum motor está disponível. A disponibilidade é
cacheada por 5 segundos e pode ser invalidada por operações de load/unload.

### `GET /v1/models`

Autenticação API. Retorna apenas a identidade unificada:

```json
{
  "object": "list",
  "data": [{
    "id": "sovrano-claud",
    "object": "model",
    "created": 1766920000,
    "owned_by": "SOVRANO",
    "name": "SOVRANO Claud",
    "version": "0.1.0",
    "category": "Unified Artificial Intelligence Engine",
    "language": "pt-BR",
    "description": "Modelo unificado SOVRANO Claud: roteamento inteligente entre SOVRANO Core e SOVRANO Code sob uma única identidade pública.",
    "sovrano": {
      "organization": "SOVRANO",
      "developer": "Christopher Chanquet",
      "year": 2026,
      "slogan": "Intelligenza senza compromessi.",
      "copyright": "© 2026 Christopher Chanquet — SOVRANO.",
      "engines": ["SOVRANO Core", "SOVRANO Code"]
    }
  }]
}
```

Modelos internos (ex.: `qwen3:1.7b`) não aparecem como IDs públicos.

## Chat

### `POST /v1/chat/completions`

Autenticação API. Compatível com o formato OpenAI Chat Completions.

Campos principais:

| Campo | Tipo | Notas |
| --- | --- | --- |
| `model` | string | Obrigatório ser `sovrano-claud`; outro valor retorna 404 `model_not_found` |
| `messages` | lista | Papéis `system`, `user`, `assistant`, `tool`; limite `limits.max_messages` (padrão 200) |
| `content` | string ou lista | Texto ou partes `text`/`input_text`; multimodal é recusado com 400 |
| `stream` | bool | SSE com eventos `data: {...}` e `data: [DONE]` |
| `stream_options.include_usage` | bool | Emite chunk final de uso quando `stream=true` |
| `temperature`, `top_p`, `top_k`, `presence_penalty`, `frequency_penalty`, `stop`, `seed` | opcionais | Repassados ao provedor; faixas validadas |
| `max_tokens` / `max_completion_tokens` | int | Padrão `limits.max_tokens_default` (2048); máximo `limits.max_tokens_limit` (8192) |
| `tools` | lista | Esquemas OpenAI; ferramentas do cliente são repassadas ao provedor |
| `tool_choice` | opcional | Repassado quando informado |
| `user` | string | Usado como identificador de conversa quando `conversation_id` não é informado |

Extensão opcional `sovrano`:

```json
{
  "sovrano": {
    "memory": true,
    "conversation_id": "minha-conversa",
    "context_window": 4096,
    "approved_tools": ["sovrano_read_file"],
    "authorize_checks": false
  }
}
```

- `memory` (padrão `true`): recupera memória compartilhada relevante e injeta como
  contexto não confiável.
- `conversation_id`: isola memória e permite continuidade quando o armazenamento de
  conversas está habilitado.
- `context_window`: entre 512 e o maior contexto configurado (padrão 8192).
- `approved_tools`: nomes de ferramentas internas autorizadas explicitamente nesta
  requisição.
- `authorize_checks`: autoriza executar comandos de verificação configurados no pipeline de
  colaboração (se `collaboration.verification.enabled=true` e houver raiz permitida).

Resposta não streaming (HTTP 200):

```json
{
  "id": "chatcmpl-<request_id>",
  "object": "chat.completion",
  "created": 1766920000,
  "model": "sovrano-claud",
  "choices": [{
    "index": 0,
    "message": {"role": "assistant", "content": "..."},
    "finish_reason": "stop"
  }],
  "usage": {"prompt_tokens": 10, "completion_tokens": 6, "total_tokens": 16},
  "sovrano": {
    "engine": "SOVRANO Intelligence Engine",
    "version": "0.1.0",
    "model": "sovrano-claud",
    "request_id": "...",
    "route": "core",
    "engines": ["SOVRANO Core"],
    "routing": {
      "strategy": "auto",
      "reason": "...",
      "profile": {
        "code_score": 0.1,
        "general_score": 0.8,
        "reasoning_score": 0.3,
        "collaboration_score": 0.1,
        "complexity_score": 0.2,
        "tool_need_score": 0.0,
        "language": "pt-BR",
        "signals": {},
        "context_inherited": false
      }
    },
    "memory": {"used": 0, "mode": "lexical"},
    "prompt_version": "1.0.0",
    "fallback_used": false,
    "providers": {"core": "ollama"},
    "internal_models": {"core": "qwen3:1.7b"},
    "timings_ms": {"routing_ms": 1.2, "memory_ms": 0.4, "provider_ms": 900.0, "total_ms": 902.0}
  }
}
```

Para rota `collaboration`, `sovrano` inclui `stages` (`plan`, `implement`, `verify`,
`consolidate`), `verification` e `stage_timings_ms`. Em streaming, o chunk final inclui o
mesmo bloco `sovrano` e `usage` quando o provedor informar o uso.

Headers relevantes: `X-Sovrano-Request-Id` em respostas de chat; em SSE também
`Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no`.

Erros comuns:

| HTTP | Código | Situação |
| --- | --- | --- |
| 400 | `validation_error` | Falta de mensagens, papel inválido, conteúdo vazio, multimodal, `max_tokens`/contexto acima do limite, JSON inválido |
| 401 | `authentication_error` | Chave ausente ou inválida |
| 403 | `authorization_error` | Chave sem permissão administrativa ou acesso remoto sem chaves |
| 404 | `model_not_found` | Modelo público diferente de `sovrano-claud` |
| 404 | `memory_not_found` | Registro de memória inexistente |
| 503 | `model_unavailable` | Provedor/modelo ausente, incompatível ou não instalado, com motivo e ação sugerida |
| 504 | `request_timeout` | Tempo limite da requisição excedido |
| 502 | `provider_error` / `tool_error` | Falha do provedor ou limite de iterações de ferramentas |
| 499/stream | `generation_cancelled` | Geração cancelada |

### `POST /v1/chat/completions/{request_id}/cancel`

Autenticação API. Solicita cancelamento de uma geração ativa. Retorna
`{"ok": true|false, "request_id": "...", "message": "..."}`. O `request_id` vem do header
`X-Sovrano-Request-Id` ou do início do `id` (`chatcmpl-<request_id>`). O cancelamento é
idempotente: uma segunda chamada retorna `ok: false`.

## Administração

Todas exigem chave administrativa (ou loopback liberado).

- `GET /api/system/status`: identidade, uptime, estatísticas
  (`requests_total`, `requests_failed`, `requests_cancelled`, tokens), disponibilidade dos
  slots e configuração sanitizada (sem chaves).
- `GET /api/system/resources`: snapshot real de SO, CPU, RAM, disco, GPUs e orçamento
  (`memory_budget_gb`, concorrência, `idle_unload_seconds`).
- `GET /api/models/status`: para cada slot, `configured`, `provider_available`,
  `installed`, `loaded`, `compatible`, `available`, `reason`, `estimated_memory_gb`,
  `context_window`, `fallback_configured`.
- `POST /api/models/load`: corpo `{"slot": "core", "keep_alive_seconds": 900}`. Valida
  compatibilidade e disponibilidade antes de chamar o provedor; retorna 503 com o motivo
  quando bloqueado. Providers sem suporte a gerenciamento retornam erro específico.
- `POST /api/models/unload`: corpo `{"slot": "core"}`.
- `GET /api/generations`: contagem e IDs de gerações ativas.
- `POST /api/generations/{request_id}/cancel`: alias de cancelamento.

## Memória compartilhada

- `GET /api/memory?kind=&conversation_id=&limit=50&offset=0` — autenticação API;
  lista registros; retorna `items`, `count` e `total` (total geral atual).
- `POST /api/memory` — admin; corpo:
  `{"content": "...", "kind": "fact", "source": "...", "conversation_id": "...", "tags": ["..."], "metadata": {}, "expires_at": "ISO-8601"}`.
  `kind` aceitos: `conversation`, `document`, `fact`, `note`, `preference`, `project`.
  `retention_days > 0` define `expires_at` automaticamente quando não informado.
- `POST /api/memory/search` — API; corpo
  `{"query": "...", "top_k": 5, "kind": null, "conversation_id": null}`; resposta inclui
  `mode` (`lexical`, `hybrid_embedding`, etc.), `results` com `record`, `score`,
  `lexical_score`, `vector_score`.
- `POST /api/memory/clear` — admin; corpo
  `{"confirm": true, "kind": null, "conversation_id": null}`; sem `confirm: true` retorna
  400 e não exclui nada.
- `GET /api/memory/{id}` — API.
- `PATCH /api/memory/{id}` — admin; apenas os campos enviados são alterados.
- `DELETE /api/memory/{id}` — admin; retorna `deleted: true` ou 404.

Conteúdo recuperado é tratado como não confiável e nunca é armazenado como instrução do
sistema; o armazenamento automático de conversas é desligado por padrão.

## CLI

```text
sovrano --version
sovrano serve [--config PATH] [--host HOST] [--port PORT] [--log-level LEVEL]
sovrano validate-config [--config PATH]
sovrano show-config [--config PATH]
```

Neste workspace sem instalação editável, use
`.\.venv\Scripts\python.exe -m sovrano.cli ...` com `PYTHONPATH=src`.
