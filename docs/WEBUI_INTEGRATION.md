# Integração com a WebUI SOVRANO

## Princípio

A integração é **mínima e não invasiva**: a WebUI SOVRANO existente (`UIUX/libre-webui`)
continua com seu design, seu frontend e seus provedores Ollama/OpenAI intactos. O SOVRANO
Claud é adicionado como mais um provedor OpenAI-compatible por meio de um arquivo de
plugin JSON.

Foram feitas duas alterações locais na WebUI, fora do repositório `SOVRANO-Claud`:

1. Criação de `plugins/sovrano-claud.json`:
   `C:\Users\Rede Krill\Desktop\UIUX\libre-webui\plugins\sovrano-claud.json`.
2. Registro da âncora de confiança (fingerprint SHA-256) do novo manifest em
   `backend/src/utils/pluginDefinitionTrust.ts`, no mapa
   `BUNDLED_PLUGIN_DEFINITION_FINGERPRINTS`: o carregador da WebUI só considera uma
   definição empacotada confiável quando o hash canônico do JSON corresponde a uma âncora
   compilada. O valor registrado é
   `34da6ffff1dde743fd4c279bd1ec9418b1346c4b17d2233a434d461c13156339`.

O backend da WebUI foi recompilado localmente (`npm run build:backend`). Nenhuma dessas
alterações foi commitada ou publicada sem autorização explícita; o design e os plugins
existentes não foram modificados.

## Plugin criado

```json
{
  "id": "sovrano-claud",
  "name": "SOVRANO Claud",
  "type": "completion",
  "endpoint": "http://localhost:8000/v1/chat/completions",
  "api_mode": "chat_completions",
  "base_url": "http://localhost:8000/v1",
  "auth": {
    "header": "Authorization",
    "prefix": "Bearer ",
    "key_env": "SOVRANO_API_KEY"
  },
  "model_map": ["sovrano-claud"],
  "variables": [
    {"name": "base_url", "type": "string", "label": "Base URL", "default": "http://localhost:8000/v1"},
    {"name": "api_path", "type": "string", "label": "API Path"},
    {"name": "endpoint", "type": "string", "label": "Legacy Full Endpoint"},
    {"name": "temperature", "type": "number", "label": "Temperature", "default": 0.6, "min": 0, "max": 2},
    {"name": "max_tokens", "type": "number", "label": "Max Tokens", "default": 2048, "min": 1, "max": 8192},
    {"name": "top_p", "type": "number", "label": "Top P", "default": 0.95, "min": 0, "max": 1},
    {"name": "top_k", "type": "number", "label": "Top K", "default": 20, "min": 0, "max": 1000},
    {"name": "frequency_penalty", "type": "number", "label": "Frequency Penalty", "default": 0, "min": -2, "max": 2},
    {"name": "presence_penalty", "type": "number", "label": "Presence Penalty", "default": 0, "min": -2, "max": 2},
    {"name": "stream", "type": "boolean", "label": "Stream Response", "default": true}
  ]
}
```

Cada variável do arquivo real também possui `description` (omitida aqui por brevidade).

### Por que esses campos

- `id: sovrano-claud` e `model_map: ["sovrano-claud"]`: a WebUI negocia somente a
  identidade pública unificada; SOVRANO Core/Code permanecem internos.
- `api_mode: "chat_completions"` e `base_url: ".../v1"`: o formato de plugin da WebUI
  (conforme `llama-cpp.json` e `openai.json` existentes) acrescenta `/chat/completions`
  ao `base_url`; o `endpoint` completo também é informado para compatibilidade.
- `auth`: usa `Authorization: Bearer` com a chave lida de `SOVRANO_API_KEY` no ambiente
  da WebUI. Em loopback sem chaves configuradas no SOVRANO Claud, a autenticação é
  opcional; para exposição em rede, configure as chaves nos dois lados.
- `max_tokens` máximo 8192 espelha o limite do backend (`limits.max_tokens_limit`), e
  `temperature`/`top_p`/`top_k`/penalidades respeitam as faixas validadas pela API,
  aplicando no formulário a mesma regra do backend.
- `stream: true` usa o suporte SSE já implementado na API; respostas em streaming seguem
  o formato OpenAI com chunk final de metadados `sovrano`.

## Como usar

1. Instale e inicie o SOVRANO Claud localmente (`.\start.ps1` ou `./start.sh`). O padrão
   é `http://localhost:8000`.
2. Se usar autenticação, defina `SOVRANO_API_KEY` no ambiente em que a WebUI roda (a
   WebUI resolve `key_env`).
3. Abra a WebUI SOVRANO, selecione o provedor "SOVRANO Claud" e o modelo
   `sovrano-claud`.
4. Certifique-se de que haja um modelo interno disponível no provedor configurado
   (Ollama ou OpenAI-compatible). Sem runtime/pesos, a WebUI receberá o erro real 503
   `model_unavailable` com a mensagem do backend — nunca uma resposta inventada.
5. Se a WebUI for aberta em uma origem diferente de `http://localhost:3000` ou
   `http://localhost:5173` (por exemplo outra porta), adicione essa origem em
   `server.cors_origins` de `config/sovrano.json` ou use o proxy do servidor da WebUI.

## Compatibilidade preservada

- Endpoints OpenAI-compatible: `/v1/models` e `/v1/chat/completions` (streaming e não
  streaming).
- Histórico de conversa: a WebUI envia `messages` no formato OpenAI; o backend aceita
  system/user/assistant/tool e valida os limites.
- Instruções de sistema enviadas pela WebUI são incorporadas ao prompt do sistema sem
  substituir a identidade SOVRANO Claud.
- Erros retornam o objeto `error` OpenAI com a mensagem real do backend para exibição.
- Ollama/OpenAI e demais plugins existentes não foram alterados.

## Validação realizada e pendências

- JSON do plugin validado por parse e Prettier (`prettier --check` no arquivo alterado e
  em `pluginDefinitionTrust.ts`: aprovado).
- Backend da WebUI recompilado com sucesso: `npm run build:backend`.
- `node --test scripts/test-plugin-model-context.mjs`: **13 aprovados**, incluindo o teste
  que exige que todo plugin empacotado tenha ID de modelo válido e fingerprint igual à
  âncora confiável.
- `node --test scripts/test-plugin-endpoint-routing.mjs`: **47 aprovados**.
- A API SOVRANO Claud foi exercitada por smoke test HTTP real com `GET /v1/models`
  (identidade única) e chamada de chat retornando 503 claro na ausência de modelos, além
  do formato de respostas/streaming coberto pelos testes automatizados.
- **Pendente**: abrir a WebUI em execução e confirmar visualmente o provedor e o streaming
  com um modelo real instalado; e autorizar commit/publicação das alterações locais no
  repositório da WebUI (não feito sem autorização explícita).
