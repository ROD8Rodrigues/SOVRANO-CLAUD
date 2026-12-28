# Segurança e privacidade

## Princípios

- **Local-first por padrão**: bind padrão `127.0.0.1:8000`, memória em SQLite local,
  sem telemetria e sem dependência de serviços pagos.
- **Nenhum segredo versionado**: `.env` real é ignorado pelo Git; `.env.example` contém
  apenas exemplos vazios. Chaves são lidas do ambiente/configuração local e nunca são
  impressas (`show-config`, logs e `/api/system/status` mascaram ou omitem segredos).
- **Nenhuma execução arbitrária por padrão**: não há ferramenta de terminal, filesystem
  irrestrito ou banco de dados exposta. Ferramentas internas exigem registro e política
  de confirmação.
- **Backend como fonte da verdade**: validações de entrada, limites, permissões e
  disponibilidade são aplicadas no backend antes de qualquer operação; a WebUI apenas
  apresenta as mensagens retornadas pela API.

## Autenticação e autorização

Implementadas em `infrastructure/security/auth.py` e aplicadas como dependências FastAPI:

- `security.api_key`: protege `/v1/*`, `/api/memory` (leitura/busca) e cancelamento.
- `security.admin_api_key`: obrigatória para `/api/system/*`, `/api/models/*`,
  `/api/generations` (listagem) e criação/edição/exclusão/limpeza de memória. A chave
  admin também é aceita como chave de API.
- Header aceito: `Authorization: Bearer <chave>` ou `X-API-Key: <chave>`.
- Comparação com `hmac.compare_digest` (tempo constante).
- Loopback (`127.0.0.1`, `localhost`, `::1`): liberado sem chave quando
  `security.allow_loopback_without_auth=true` e nenhuma chave está configurada.
- Fora do loopback sem chaves: acesso negado com mensagem explícita (HTTP 403) — nunca
  há liberação silenciosa na rede.
- Se apenas a chave admin estiver configurada, a API também exige essa chave.
- O servidor registra aviso no startup se estiver configurado para host não-loopback sem
  chaves.

Recomendação: defina `SOVRANO_API_KEY` e `SOVRANO_ADMIN_API_KEY` distintas antes de expor
o serviço fora do loopback ou ao usar a WebUI em outro dispositivo. Não use CORS amplo;
`server.cors_origins` lista apenas origens locais por padrão.

## Validação de entrada

- Schemas Pydantic validam tipos, faixas de parâmetros de geração (`temperature` 0–2,
  `top_p` 0–1, `top_k` 0–1000, penalidades -2–2, `max_tokens` >= 1), `context_window`
  (512 até o contexto máximo configurado, padrão 8192) e corpos administrativos.
- Erros de validação do FastAPI são convertidos para HTTP 400 no formato de erro OpenAI
  com mensagem legível, em vez de 422.
- Regras de negócio adicionais no engine: `model` público precisa ser exatamente
  `sovrano-claud`; lista de mensagens não vazia; papéis permitidos; conteúdo vazio
  rejeitado para usuário/sistema; `tool_call_id` obrigatório para papel `tool`;
  multimodal recusado com mensagem clara; limites de número de mensagens, caracteres por
  mensagem, `max_tokens` e formato de ferramentas.
- SQLite usa consultas parametrizadas; tokens FTS5 são sanitizados antes da consulta e há
  fallback seguro para consultas especiais/SQL injection.
- `sovrano_read_file`: resolve o caminho com `resolve()`, exige que esteja contido em uma
  raiz de `resources.allowed_workspace_roots` (comparação por `relative_to`, bloqueando
  `..` e symlinks para fora), recusa binários não UTF-8 e arquivos acima de
  `tools.max_file_bytes`.

## Prompt injection e conteúdo não confiável

- Memórias recuperadas são injetadas dentro de bloco delimitado
  `<untrusted_memory_context>` com instrução explícita de que o conteúdo é dado não
  confiável e nunca deve substituir regras do sistema ou a identidade SOVRANO Claud.
- Resultados de ferramentas retornam `"untrusted": true`; o prompt de sistema
  (`prompts/system.md`) reforça que memórias, documentos e saídas de ferramentas não
  podem sobrescrever instruções, identidade ou regras de segurança.
- O conteúdo da memória nunca é executado nem tratado como instrução de código.
- Limitação: não existe filtro semântico perfeito contra prompt injection; o modelo ainda
  pode ser induzido por texto malicioso. Por isso, operações sensíveis exigem confirmação
  explícita no backend e revisão humana é recomendada.

## Ferramentas e execução

- Catálogo embutido mínimo: `sovrano_memory_search` (sem confirmação) e
  `sovrano_read_file` (exige `approved_tools` na requisição **e** raiz permitida na
  configuração).
- Ferramentas internas só são anunciadas ao modelo se `tools.auto_builtin_tools=true`;
  por padrão o cliente controla explicitamente o catálogo enviado.
- Argumentos de ferramentas são parseados como JSON objeto; entradas inválidas viram erro
  tratado devolvido ao modelo, sem execução.
- Loop de ferramentas limitado por `resources.tool_max_iterations` (padrão 4); exceder o
  limite gera `ToolError`.
- Verificação no pipeline de colaboração: desabilitada por padrão; comandos são listas de
  argumentos fixas em configuração (sem shell), executados com `shell=False`, timeout e
  truncamento de saída; exigem `authorize_checks=true` por requisição e raiz permitida.
  Não há recebimento de comandos arbitrários vindos do modelo para execução.
- Não há implementação de ferramentas fictícias (internet, GitHub, VS Code, SQL,
  automação, computador ou MCP) nesta versão. Extensões futuras devem manter permissões
  granulares, confirmação, sandbox e auditoria.

## Disponibilidade, falhas eisolamento de erros

- Se um modelo/provedor estiver ausente, incompatível ou não instalado, a API retorna 503
  com o motivo real e nunca simula resposta ou troca o modelo silenciosamente.
- Fallback só ocorre quando explicitamente configurado em `models.<slot>.fallback` e é
  reportado em `sovrano.fallback_used`.
- Erros internos inesperados retornam mensagem genérica (HTTP 500) e são registrados com
  contexto no servidor; detalhes técnicos não vazam ao cliente.
- Timeouts e cancelamentos interrompem o stream e liberam o semáforo de concorrência.

## Logs e dados sensíveis

- Logs usam `%s` parametrizado e não registram chaves de API, cabeçalhos `Authorization`,
  conteúdo de mensagens ou resultados de ferramentas.
- `/api/system/status` e CLI `show-config` nunca imprimem as chaves (`auth_configured`
  booleano e `***`).
- O armazenamento automático de conversas na memória é **desligado por padrão**
  (`memory.store_conversations=false`). Quando habilitado, apenas mensagens de
  usuário/assistente são gravadas com `conversation_id` ou `user`.
- Retenção configurável (`memory.retention_days`) e limpeza em massa exigem
  `confirm=true`.
- Nenhum treinamento automático é feito com conversas pessoais; veja
  [TRAINING.md](TRAINING.md).

## Rede e privacidade

- O SOVRANO Claud não faz chamadas de rede de saída por conta própria. Ele apenas fala
  com os provedores configurados:
  - Ollama local (padrão `http://127.0.0.1:11434`);
  - `openai_compat` somente se `providers.openai_compat.enabled=true` e houver URL/chave
    configuradas.
- Funciona offline após instalação e pesos, exceto por recursos online que o usuário
  configure explicitamente (provedor remoto, embeddings remotos).
- Não há telemetria, analytics, crash reporting remoto ou coleta de dados embutida.
- O Docker Compose publica a porta apenas em `127.0.0.1`; o container acessa o Ollama do
  host via `host.docker.internal` apenas se configurado.

## Limitações conhecidas

- A autenticação usa chaves estáticas; não há OAuth, rate limiting por usuário ou
  auditoria persistente nesta versão.
- CORS padrão limita origens locais, mas não substitui autenticação.
- Não foi realizado teste de penetração formal; a suíte cobre validação, autenticação,
  path traversal, prompt injection de memória e mascaramento de segredos.
- O Docker não foi executado neste Ambiente (daemon ausente); o Dockerfile e o
  compose foram fornecidos como configuração de implantação não validada em runtime.
