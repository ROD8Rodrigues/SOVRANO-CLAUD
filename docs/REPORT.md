# Relatório final da entrega — SOVRANO Claud

## Revisão para publicação

- Revisão do código próprio em `src/`, `scripts/`, `tests/`, `training/` e dos
  arquivos de instalação, empacotamento e configuração. O motor, os provedores
  e a memória mantêm os contratos existentes; a WebUI tem repositório próprio.
- Sete separadores decorativos removidos da orquestração. As diretivas de
  tipo e lint foram preservadas. O comentário de segurança sobre os logs
  explica por que as mensagens de erro dos provedores não são registradas.
- O parser de argumentos de ferramentas foi consolidado em uma função. O
  carregamento de configuração passou a diagnosticar seções inválidas sem
  imprimir os valores recebidos. `python-dotenv`, já utilizado no código,
  passou a ser declarado diretamente; `pydantic-settings` não era importado.
- Baseline: 81 testes aprovados. Após a revisão: 83 aprovados, com o mesmo
  aviso de depreciação do `TestClient`. Ruff, compilação Python e sintaxe
  Bash/PowerShell aprovados. Não há verificador estático de tipos configurado.
- Smoke HTTP com Uvicorn e SQLite temporário: saúde, identidade única,
  status, recursos e operações de memória responderam conforme esperado.
  A geração retornou 503 `model_unavailable`; os contratos dos provedores
  foram testados com dublês, sem inferência real.
- `LICENSE` e `NOTICE` foram preservados. A revisão do índice e histórico
  não identificou credenciais reais, pesos, bancos ou dados privados.
  Esta revisão não equivale a uma varredura de CVEs ou teste de penetração.
- Verificação de comandos continua opcional e depende de configuração do
  operador. O diretório de trabalho não é um sandbox, e o timeout de um
  comando não garante encerrar todos os seus processos descendentes.

## Entrega inicial

Data: 2026-12-28

## 1. Identidade e objetivo

**SOVRANO Claud** — *Unified Artificial Intelligence Engine*  
Organização **SOVRANO** · Desenvolvedor **Christopher Chanquet** · 2026  
Slogan: *Intelligenza senza compromessi.* · Idioma principal: pt-BR  
Modelo público unificado: **`sovrano-claud`**  
Aviso: `© 2026 Christopher Chanquet — SOVRANO.`

O projeto foi criado como repositório independente em
`C:\Users\Rede Krill\Desktop\SOVRANO-Claud`, combinando dois papéis internos —
**SOVRANO Core** (base técnica Qwen3) e **SOVRANO Code** (base técnica Qwen3-Coder) —
atrás de uma única identidade pública e de uma API compatível com OpenAI. O projeto não
inclui pesos de modelos e não reivindica autoria sobre Qwen, Qwen3-Coder ou Qwen-Agent.

## 2. Entregue e funcional

### Código e arquitetura

- **Domínio e aplicação** em Python 3.11+ (validado em 3.12.16) com Clean Architecture:
  entidades, erros no formato OpenAI, interfaces, configuração validada por Pydantic,
  prompt de sistema versionado (`v1.0.0` com SHA-256) e prompts de papéis internos.
- **API FastAPI** (`src/sovrano/presentation/api`):
  - `GET /health`
  - `GET /v1/models` — expõe somente `sovrano-claud`
  - `POST /v1/chat/completions` — streaming SSE e não streaming, histórico, system prompt,
    parâmetros de geração, limites de contexto, tool calling, metadados de diagnóstico
  - `POST /v1/chat/completions/{request_id}/cancel` e
    `POST /api/generations/{request_id}/cancel`
  - `GET /api/system/status`, `GET /api/system/resources`, `GET /api/models/status`,
    `POST /api/models/load`, `POST /api/models/unload`, `GET /api/generations`
  - Memória compartilhada: `GET/POST /api/memory`, `POST /api/memory/search`,
    `POST /api/memory/clear` (exige `confirm=true`), `GET/PATCH/DELETE /api/memory/{id}`
  - Documentação OpenAPI em `/docs` e `/redoc` quando habilitada.
- **Roteador inteligente híbrido** (`application/routing`): classificador estatístico
  local (centroide + protótipos via similaridade de cosseno, sem chamadas externas),
  sinais estruturais de código (blocos markdown, stack traces, SQL, sintaxe, extensões,
  verbos técnicos + substantivos), herança de contexto em follow-ups, detecção de idioma
  e colaboração, estratégias explícitas `auto`/`core`/`code`/`collaboration`, thresholds
  configuráveis. Não é baseado apenas em palavras-chave.
- **Pipeline de colaboração** em 4 etapas fixas: `plan` (Core) → `implement` (Code) →
  `verify` (Core) → `consolidate` (Core/Code configurável), com timeouts por etapa e
  total, truncamento de saídas internas, cancelamento propagado, sem recursão/loop e sem
  duplicar saída interna para o cliente. Verificação por comandos é opt-in triplo
  (config + `authorize_checks=true` + raiz permitida), com `shell=False`.
- **Memória compartilhada independente de modelos**: SQLite local com FTS5, CRUD,
  persistência entre reinícios, busca lexical com fallback de tokens/n-gramas, busca
  híbrida opcional com embeddings (Ollama ou OpenAI-compatible) e fallback explícito,
  expiração/retenção, limpeza com confirmação, contexto delimitado em
  `<untrusted_memory_context>`. Armazenamento automático de conversas desligado por
  padrão (`memory.store_conversations=false`).
- **Provedores de inferência**: `OllamaProvider` (tags/ps/chat NDJSON/generate/embed,
  normalização de tool calls, load/unload com `keep_alive`) e
  `OpenAICompatibleProvider` (chat SSE, tool calls acumuladas, uso, models, embeddings),
  com registro condicional por configuração.
- **Ferramentas extensíveis com permissão**: `sovrano_memory_search` (sem confirmação) e
  `sovrano_read_file` (exige `approved_tools` e raiz em
  `resources.allowed_workspace_roots`, bloqueia path traversal/symlink, limite de bytes,
  apenas UTF-8). Não há terminal, filesystem ou banco irrestrito por padrão nem
  ferramentas fictícias de internet/GitHub/VS Code/SQL/automação/computador/MCP.
- **Recursos e hardware**: snapshot real de SO/CPU/RAM/disco/GPU (psutil + detecção
  NVIDIA/CIM), orçamento de memória configurável (70% da RAM), compatibilidade por slot,
  semáforo de concorrência, descarregamento ocioso de modelos, fallback somente explícito
  e reportado, nunca substituição silenciosa.
- **Segurança**: autenticação configurável API/admin com comparação em tempo constante,
  bloqueio de acesso remoto sem chaves, CORS restrito, validação de entrada (erros de
  validação viram HTTP 400 no formato OpenAI), proteção contra prompt injection em
  memória/ferramentas, logs parametrizados sem segredos, sem telemetria e sem serviços
  pagos obrigatórios.
- **CLI** `sovrano`: `serve`, `validate-config`, `show-config` (chaves mascaradas),
  `--version`.
- **Scripts e implantação**: `install.ps1`/`install.sh`, `start.ps1`/`start.sh`,
  `download-models.ps1`/`.sh` (exigem autorização explícita; sem `-Approve`/`--approve`
  apenas mostram o que seria feito), `Dockerfile`, `docker-compose.yml`,
  `.dockerignore`, `scripts/smoke_test.py`, `scripts/benchmark.py`.
- **Documentação**: `README.md`, `MODEL_CARD.md`, `LICENSE` (Apache 2.0), `NOTICE`,
  `THIRD_PARTY_LICENSES.md`, `docs/API.md`, `ARCHITECTURE.md`, `ANALYSIS.md`,
  `FUSION_ASSESSMENT.md`, `HARDWARE.md`, `SECURITY.md`, `PERFORMANCE.md`,
  `BENCHMARKS.md`, `TRAINING.md`, `LICENSING.md`, `WEBUI_INTEGRATION.md` e este
  `REPORT.md`; exemplos não executados em `training/`.
- **Integração com a WebUI SOVRANO** (fora deste repositório, em
  `C:\Users\Rede Krill\Desktop\UIUX\libre-webui`):
  - criado `plugins/sovrano-claud.json` com identidade única `sovrano-claud`,
    `api_mode: chat_completions`, `base_url: http://localhost:8000/v1`, autenticação via
    `SOVRANO_API_KEY` e variáveis nas mesmas faixas validadas pelo backend;
  - registrado o fingerprint SHA-256 do manifest em
    `backend/src/utils/pluginDefinitionTrust.ts` (âncora de confiança compilada exigida
    pelo carregador de plugins empacotados);
  - backend da WebUI recompilado localmente; design, frontend e plugins existentes
    (Ollama, OpenAI etc.) não foram alterados. Alterações locais ainda não commitadas nem
    publicadas.

## 3. Validações realmente executadas

| Validação | Comando/escopo | Resultado real |
| --- | --- | --- |
| Testes automatizados do SOVRANO Claud | `pytest tests` (PYTHONPATH=src;tests) | **81 passed**, 1 warning de depreciação de terceiros (`StarletteDeprecationWarning` sobre `httpx` no `TestClient`) |
| Lint | `ruff check src tests scripts` | **All checks passed!** |
| Compilação | `python -m compileall -q src` | Sem erros |
| CLI | `--version`, `validate-config`, `show-config` | Identidade/versão corretas; config válida; chaves mascaradas |
| Script PowerShell | `start.ps1 --help` e `download-models.ps1` sem aprovação (com ExecutionPolicy Bypass) | Ajuda exibida (exit 0); download não executado e prévia exibida sem baixar nada (exit 1 intencional) |
| Sintaxe PowerShell | `install.ps1`, `start.ps1`, `download-models.ps1` | 0 erros de parse |
| Smoke test HTTP real | servidor local em `127.0.0.1:8765`, banco temporário | `/health` 200 `degraded` (sem modelos), `/v1/models` 200 somente `sovrano-claud`, recursos 200 (RAM 7,71 GB, orçamento 5,4 GB, GPU Intel UHD), modelo inválido 404 `model_not_found`, memória criar/buscar/excluir 200 e busca lexical encontrada, clear sem confirmação 400, chat 503 `model_unavailable` com mensagem real de provedor indisponível |
| Benchmark real de overhead | `scripts/benchmark.py --base-url ... --iterations 40 --router-iterations 200` | Roteador média 1,983 ms (p95 2,671 ms); memória `add` 0,999 ms (320 amostras), busca lexical top-5 14,574 ms (40 amostras, 320 registros), `get` 0,128 ms; HTTP health/models/resources/memory_search 2,9–4,7 ms médios com cache aquecido. Arquivo bruto em `docs/benchmarks/local-overhead.json` |
| WebUI — build backend | `npm run build:backend` | Concluído com sucesso |
| WebUI — plugin | `node --test scripts/test-plugin-model-context.mjs` | **13 passed** (inclui verificação de fingerprint confiável de todos os plugins empacotados) |
| WebUI — roteamento de plugins | `node --test scripts/test-plugin-endpoint-routing.mjs` | **47 passed** |
| WebUI — formatação | `prettier --check` nos dois arquivos alterados | Aprovado |

Nenhum teste de API usa respostas simuladas de modelo em produção: os testes automatizados
usam dublês de teste (`FakeProvider`/`FakeMonitor`/transporte HTTP simulado) para validar
o código; o smoke test e o benchmark foram executados contra servidor real e, na ausência
de runtime/pesos, o chat retornou o erro real 503.

## 4. Não validado e limitações (transparência)

1. **Inferência real com modelos Qwen não executada.** Ollama não está instalado e não há
   pesos baixados. Portanto não há números de tokens/s, TTFT, qualidade de resposta,
   roteamento com LLM real, colaboração com modelos reais nem benchmark de inferência.
   O `scripts/benchmark.py` suporta `--inference-prompt` para medir quando houver runtime
   e pesos autorizados; nenhum número de modelo foi inventado.
2. **Hardware atual incompatível com o perfil padrão de Code.** Windows 11, Intel Core
   i5-1334U (10C/12T), 8 GB de RAM (7,71 GB reportados), Intel UHD Graphics sem CUDA.
   `qwen3-coder:30b` (~18,5 GB em Q4 estimado; `Qwen3MoeForCausalLM` com 30,53B
   parâmetros) excede o orçamento de 5,4 GB e não é compatível. Nenhuma substituição
   silenciosa foi feita; o slot `code` aparece como `compatible=false` com motivo e
   sugestão de alternativa menor, aguardando aprovação explícita do usuário.
3. **Docker não executado.** Docker CLI existe, mas o daemon não estava disponível;
   `Dockerfile` e `docker-compose.yml` foram entregues e não validados em runtime.
4. **Scripts `.sh` não executados/sintaticamente verificados** neste ambiente (WSL sem
   `/bin/bash` funcional). Revisão manual realizada; recomenda-se rodar `bash -n` e teste
   em Linux/macOS antes de publicar.
5. **WebUI não testada visualmente com modelo real.** O backend foi compilado e os testes
   de plugin passaram, mas não foi aberta a interface para confirmar seleção do provedor
   e streaming visualmente; as alterações locais da WebUI não foram commitadas nem
   publicadas.
6. **Fusão neural não é viável no estado atual.** Detalhada em
   [FUSION_ASSESSMENT.md](FUSION_ASSESSMENT.md): arquiteturas incompatíveis (densa vs
   MoE), custo de treino, risco de degradação e hardware insuficiente. A alternativa
   aprovada e implementada é fusão por orquestração.
7. **Treinamento/fine-tuning não executado.** Exemplos e documentação fornecidos em
   `training/` e [TRAINING.md](TRAINING.md); exigem GPU, dataset consentido, bibliotecas
   adicionais e autorização explícita.
8. **Não houve teste de penetração formal**, rate limiting por usuário, OAuth ou auditoria
   persistente. Limitações descritas em [SECURITY.md](SECURITY.md).
9. **Memória híbrida com embeddings não medida em modo real** (sem provedor de embeddings
   ativo); fallback lexical e busca híbrida com embedder são cobertos por testes
   automatizados com dublês.

## 5. Licenciamento e procedência

- Código original do SOVRANO Claud: Apache License 2.0 (`LICENSE`), com `NOTICE` de
  copyright e atribuição. Dependências mapeadas em `THIRD_PARTY_LICENSES.md`.
- Qwen3, Qwen3-Coder e Qwen-Agent analisados em commits fixos; nenhum código desses
  repositórios foi copiado para `src/sovrano`; clones de referência ficam em
  `references/` ignorado pelo Git. Pesos não são incluídos nem redistribuídos.
- Cards do Hugging Face confirmaram `license: apache-2.0` para os modelos Qwen3,
  Qwen3-Coder-30B-A3B-Instruct, Qwen3-Coder-Next e Qwen3-Coder-480B-A35B-Instruct.
- `.gitignore` exclui `.env`, `.tools/`, `.venv/`, `references/`, `var/`, bancos e pesos.

## 6. Decisões e autorizações pendentes

| Pendência | Necessita |
| --- | --- |
| Instalar Ollama e baixar `qwen3:1.7b` (~1,4 GB estimado em Q4; download real varia) para validar conversação | Autorização explícita do usuário para instalação/download |
| Escolher e aprovar alternativa menor para o slot Code (ex.: `qwen2.5-coder:1.5b` ou `qwen3:1.7b` em Ollama), ajustando `config/sovrano.json` | Aprovação explícita do usuário (não substituir silenciosamente) |
| Rodar benchmark de inferência real (`scripts/benchmark.py --inference-prompt ...`) e smoke test com `--chat` exitoso | Runtime + pesos instalados + autorização |
| Validar WebUI em execução com o provedor SOVRANO Claud | SOVRANO Claud rodando + modelo real + revisão visual |
| Commitar/publicar alterações da WebUI (`plugins/sovrano-claud.json` e âncora em `pluginDefinitionTrust.ts`) e publicar `SOVRANO-Claud` no GitHub | Autorização explícita (nada foi enviado ao remoto) |
| Validar Docker e scripts `.sh` em ambiente compatível | Ambiente com daemon Docker e bash |

## 7. Conclusão

O SOVRANO Claud foi entregue como projeto independente, funcional e documentado, com API
compatível com OpenAI sob identidade única, roteamento híbrido, colaboração limitada,
memória compartilhada persistente, ferramentas com permissão, segurança/privacidade,
gestão de recursos, testes automatizados aprovados, smoke test e benchmark reais de
overhead registrados, e integração mínima preparada na WebUI SOVRANO. A validação com
inferência real e o benchmark de geração dependem exclusivamente de autorização explícita
para instalar runtime/pesos e escolher a alternativa de código compatível com este
hardware; até lá, a API responde com erro claro 503 e não simula respostas.
