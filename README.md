# SOVRANO Claud

**Unified Artificial Intelligence Engine**  
Organização **SOVRANO** · Desenvolvedor **Christopher Chanquet** · 2026  
Slogan: *Intelligenza senza compromessi.*  
Slogan técnico: **One Identity. Multiple Intelligence Engines.**

Modelo público unificado: **`sovrano-claud`**

> Copyright © 2026 Christopher Chanquet — SOVRANO.

SOVRANO Claud — A unified, local-first AI engine combining Qwen3 and Qwen3-Coder for intelligent reasoning, software engineering, adaptive model routing, and personal assistance through a single API.

O SOVRANO Claud é um motor de inteligência artificial local-first que combina dois papéis
internos — **SOVRANO Core** (baseado em Qwen3) e **SOVRANO Code** (baseado em
Qwen3-Coder) — atrás de uma única identidade pública, com API compatível com OpenAI,
roteamento inteligente, pipeline de colaboração, memória compartilhada independente de
modelo, gestão de recursos, ferramentas com permissão explícita e integração mínima com a
WebUI SOVRANO.

O projeto **não inclui pesos de modelos**. Os modelos Qwen continuam sendo obras de seus
respectivos autores sob suas próprias licenças (consulte [LICENSE](LICENSE),
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) e [docs/LICENSING.md](docs/LICENSING.md)).

## Estado desta entrega

| Item | Situação |
| --- | --- |
| Código-fonte, API, roteador, memória, ferramentas, segurança e testes | Implementado e validado localmente |
| Testes automatizados | **81 aprovados** (dublês de provedor e transporte HTTP simulado) |
| Smoke test HTTP real | Executado em servidor local; `/health`, `/v1/models`, memória e erros validados |
| Inferência real com Qwen3/Qwen3-Coder | **Não validada**: Ollama e pesos não estão instalados; download exige autorização explícita |
| Modelo `qwen3-coder:30b` em 8 GB de RAM | **Incompatível** com o orçamento de memória; nenhuma substituição silenciosa é feita |
| Plugin da WebUI SOVRANO | Criado localmente em `UIUX/libre-webui/plugins/sovrano-claud.json`; não publicado |
| Código do motor | [Repositório oficial SOVRANO-CLAUD](https://github.com/ROD8Rodrigues/SOVRANO-CLAUD) |

## Requisitos

- Python 3.11+ (validado com Python 3.12.16)
- Windows 10/11, Linux ou macOS
- Runtime de inferência e modelo instalados à parte:
  - recomendado: [Ollama](https://ollama.com/) local; ou
  - servidor OpenAI-compatible (llama.cpp, vLLM ou serviço externo configurado).

O pacote usa FastAPI, Uvicorn, HTTPX, Pydantic, python-dotenv e psutil. SQLite com FTS5
é usado para a memória compartilhada.

## Instalação

Scripts na raiz do projeto:

```powershell
# Windows (PowerShell)
.\install.ps1
```

```bash
# Linux / macOS
./install.sh
```

Os scripts usam `uv` (inclusive `.tools\uv\uv.exe` ou `.tools/uv/uv` se existirem no
projeto), com fallback para `venv`/`pip`. O ambiente virtual é criado em `.venv`.

> Em Windows com política de execução restritiva, use
> `powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1` (e o mesmo para
> `start.ps1`/`download-models.ps1`), ou execute diretamente
> `.\.venv\Scripts\python.exe -m sovrano.cli ...` com `PYTHONPATH=src`.

Neste workspace o ambiente já foi preparado com `uv 0.14.0` e Python 3.12.16 gerenciados em
`.tools/`, com as dependências instaladas em `.venv/`.

## Configuração

1. Copie `.env.example` para `.env` e ajuste apenas o necessário. **Nunca versione o
   `.env` real.**
2. Edite `config/sovrano.json` para os slots `models.core` e `models.code`, provedores,
   roteamento, memória, recursos, ferramentas e segurança.

Principais variáveis de ambiente (detalhes em `.env.example`):

| Variável | Efeito |
| --- | --- |
| `SOVRANO_CONFIG_PATH` | Caminho do JSON de configuração (padrão `config/sovrano.json`) |
| `SOVRANO_HOST` / `SOVRANO_PORT` | Endereço do servidor (padrão `127.0.0.1:8000`) |
| `SOVRANO_STRATEGY` | `auto`, `core`, `code` ou `collaboration` |
| `SOVRANO_CORE_MODEL` / `SOVRANO_CODE_MODEL` | Modelos internos dos slots |
| `SOVRANO_OLLAMA_ENABLED` / `SOVRANO_OLLAMA_BASE_URL` | Provedor Ollama local |
| `SOVRANO_OPENAI_ENABLED` / `SOVRANO_OPENAI_BASE_URL` | Provedor OpenAI-compatible |
| `SOVRANO_MEMORY_DB` | Caminho do SQLite da memória |
| `SOVRANO_STORE_CONVERSATIONS` | Persistir conversas automaticamente (padrão `false`) |
| `SOVRANO_API_KEY` / `SOVRANO_ADMIN_API_KEY` | Autenticação da API e da API administrativa |
| `SOVRANO_ALLOW_LOOPBACK_WITHOUT_AUTH` | Liberar loopback sem chave (padrão `true`) |

Validação sem iniciar o servidor:

```powershell
.\start.ps1 --help
.\.venv\Scripts\python.exe -m sovrano.cli validate-config
.\.venv\Scripts\python.exe -m sovrano.cli show-config
```

`show-config` mascara as chaves.

## Download de modelos (requer autorização explícita)

O download de modelos é uma ação pesada e separada da instalação:

```powershell
# Sem -Approve apenas mostra o que seria feito e sai sem baixar nada
.\download-models.ps1
# Com autorização explícita do usuário:
.\download-models.ps1 -Approve
# Modelo de código alternativo aprovado explicitamente:
.\download-models.ps1 -Approve -CodeModel "qwen2.5-coder:1.5b"
```

```bash
./download-models.sh --approve
./download-models.sh --approve --code-model qwen2.5-coder:1.5b
```

O padrão baixa apenas o Core (`qwen3:1.7b`). O perfil padrão do Code
(`qwen3-coder:30b`, ~18,5 GB) é mantido como incompatível neste computador de 8 GB de RAM e
não é baixado nem substituído sem decisão explícita do usuário. Se o runtime ou os pesos
não existirem, a API responde com erro claro de modelo indisponível (HTTP 503) e **não
inventa respostas**.

## Início rápido

```powershell
.\start.ps1
```

O padrão é `http://127.0.0.1:8000`. Exemplos:

```bash
curl -s http://127.0.0.1:8000/health

curl -s http://127.0.0.1:8000/v1/models \
  -H "Authorization: Bearer $SOVRANO_API_KEY"

curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $SOVRANO_API_KEY" \
  -d '{
    "model": "sovrano-claud",
    "messages": [{"role": "user", "content": "Olá, qual seu nome?"}]
  }'
```

Com streaming:

```bash
curl -N -s http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "sovrano-claud",
    "messages": [{"role": "user", "content": "Explique o que é uma API REST."}],
    "stream": true,
    "stream_options": {"include_usage": true}
  }'
```

Em loopback (`127.0.0.1`/`localhost`/`::1`) a autenticação é opcional por padrão. Se o
servidor for exposto além do loopback, configure `SOVRANO_API_KEY` e
`SOVRANO_ADMIN_API_KEY` **antes** de expor o serviço. Detalhes em
[docs/API.md](docs/API.md) e [docs/SECURITY.md](docs/SECURITY.md).

## Endpoints

| Método | Caminho | Autenticação | Função |
| --- | --- | --- | --- |
| GET | `/health` | pública | Identidade, status e disponibilidade dos motores |
| GET | `/v1/models` | API | Expõe somente `sovrano-claud` |
| POST | `/v1/chat/completions` | API | Chat compatível com OpenAI, com streaming, ferramentas e metadados `sovrano` |
| POST | `/v1/chat/completions/{request_id}/cancel` | API | Cancela uma geração ativa |
| GET | `/api/system/status` | Admin | Status, estatísticas e configuração sanitizada |
| GET | `/api/system/resources` | Admin | Hardware real, orçamento de memória e limites |
| GET | `/api/models/status` | Admin | Disponibilidade, compatibilidade e motivo por slot |
| POST | `/api/models/load` | Admin | Carrega modelo no provedor (ex.: Ollama) se compatível |
| POST | `/api/models/unload` | Admin | Descarrega modelo do provedor |
| GET | `/api/generations` | Admin | Gerações ativas |
| POST | `/api/generations/{request_id}/cancel` | API | Cancela geração ativa (alias administrativo) |
| GET | `/api/memory` | API | Lista/filtra memória compartilhada |
| POST | `/api/memory` | Admin | Cria registro de memória |
| POST | `/api/memory/search` | API | Busca híbrida/lexical (SQLite FTS5 + fallback n-gramas) |
| POST | `/api/memory/clear` | Admin | Limpa memória somente com `confirm: true` |
| GET | `/api/memory/{id}` | API | Consulta registro |
| PATCH | `/api/memory/{id}` | Admin | Edita registro |
| DELETE | `/api/memory/{id}` | Admin | Remove registro |

A documentação OpenAPI interativa fica em `/docs` quando `server.docs_enabled=true`.

## Principais recursos

- **Identidade unificada**: `/v1/models` e as respostas públicas expõem apenas
  `sovrano-claud`; a escolha entre SOVRANO Core e SOVRANO Code é interna e aparece em
  metadados de diagnóstico `sovrano`, sem expor os modelos Qwen como identidades públicas
  concorrentes.
- **Roteamento híbrido**: combina classificador estatístico de protótipos (similaridade de
  cosseno ponderada com centroides e protótipos máximos), sinais estruturais de código
  (blocos markdown, stack traces, SQL, sintaxe, extensões de arquivo, verbos técnicos) e
  herança de contexto em follow-ups. Estratégias configuráveis: `auto`, `core`, `code`,
  `collaboration`.
- **Pipeline de colaboração em 4 etapas**: `plan` (Core) → `implement` (Code) →
  `verify` (Core; verificação opcional de comandos configurados e autorizados) →
  `consolidate` (Core ou Code, configurável). Saídas internas são truncadas e apenas a
  resposta consolidada chega ao usuário; sem duplicação ou loop.
- **Streaming SSE compatível com OpenAI**, com metadados finais, uso de tokens opcional
  (`stream_options.include_usage`), cancelamento e erros no meio do stream.
- **Memória compartilhada independente de modelos**: SQLite local com FTS5, CRUD,
  busca lexical com fallback por sobreposição de tokens/n-gramas, busca híbrida com
  embeddings quando provedor é configurado, expiração/retenção, `confirm=true` para
  limpeza e contexto envolvido em `<untrusted_memory_context>`.
- **Ferramentas extensíveis com permissão explícita**: `sovrano_memory_search` e
  `sovrano_read_file` (restrito a raízes permitidas e aprovação explícita por requisição);
  ferramentas do cliente seguem o formato OpenAI e são repassadas ao provedor. Não há
  terminal, filesystem ou banco irrestrito por padrão.
- **Gestão de recursos**: detecção de SO/CPU/RAM/GPU/CUDA/disco, orçamento de memória
  configurável (padrão 70% da RAM), limite de concorrência, descarregamento automático de
  modelos ociosos e fallback explícito opcional. Nunca há substituição silenciosa de modelo.
- **Segurança**: validação de entrada, autenticação configurável por chave de API e chave
  administrativa, proteção contra prompt injection em memória/ferramentas, logs sem
  segredos, sem telemetria e sem serviços pagos obrigatórios.

## Testes e benchmarks

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD"
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests
```

Cobertura da suíte (81 testes):

- `tests/test_routing.py`: conversação, código, colaboração, follow-up, estrutura e
  limites de pontuação.
- `tests/test_memory.py`: CRUD, persistência, busca lexical/híbrida, fallback, expiração,
  validação, formatação contra prompt injection e caracteres especiais no FTS5.
- `tests/test_chat_api.py`: identidade, `/health`, `/v1/models`, chat Core/Code,
  colaboração, indisponibilidade, fallback explícito, streaming, erros, cancelamento,
  tool calling, ferramentas internas, validação, autenticação, endpoints administrativos,
  memória via API, continuidade e retenção padrão.
- `tests/test_providers.py`: streaming e opções Ollama/OpenAI-compatible, tool calls,
  erros, gerenciamento de modelos, embeddings e registro de provedores.
- `tests/test_tools.py`: política de confirmação, busca de memória e leitura de arquivo
  restrita a raízes permitidas.
- `tests/test_resources_security.py`: snapshot real, compatibilidade de memória, regras de
  configuração, variáveis de ambiente, autenticação e mascaramento de segredos no CLI.
- `tests/test_performance.py`: teto de overhead médio do roteador.

Smoke test e benchmark reais contra um servidor local:

```powershell
# Com o servidor rodando em http://127.0.0.1:8000
.\.venv\Scripts\python.exe scripts\smoke_test.py --base-url http://127.0.0.1:8000 --chat
.\.venv\Scripts\python.exe scripts\benchmark.py --base-url http://127.0.0.1:8000
```

Resultados medidos nesta máquina estão em [docs/BENCHMARKS.md](docs/BENCHMARKS.md) e
`docs/benchmarks/local-overhead.json`. Benchmarks de geração dos modelos Qwen estão
**pendentes** de runtime e pesos autorizados. Nunca são inventados.

## Integração com a WebUI SOVRANO

A [SOVRANO WebUI](https://github.com/ROD8Rodrigues/SOVRANO) é mantida em um
repositório independente.

Plugin mínimo criado localmente em
`UIUX/libre-webui/plugins/sovrano-claud.json` (fora deste repositório), com o fingerprint
do manifest registrado no mapa de âncoras confiáveis
(`backend/src/utils/pluginDefinitionTrust.ts`) e backend da WebUI recompilado localmente,
sem alterar o design nem os provedores Ollama/OpenAI existentes. O plugin usa
`api_mode: "chat_completions"`, `base_url: "http://localhost:8000/v1"` e
`model_map: ["sovrano-claud"]`. Alterações locais ainda não commitadas/publicadas. Veja
[docs/WEBUI_INTEGRATION.md](docs/WEBUI_INTEGRATION.md).

## Estrutura do projeto

```text
SOVRANO-Claud/
├── config/sovrano.json          # Configuração padrão
├── prompts/                     # Prompt de sistema e prompts de papéis
├── src/sovrano/
│   ├── domain/                  # Entidades, erros e interfaces
│   ├── application/             # Configuração, roteador, memória, ferramentas, orquestração
│   ├── infrastructure/          # Provedores, SQLite, monitoramento, autenticação
│   ├── presentation/api/        # FastAPI, rotas, schemas, serializers, bootstrap
│   ├── cli.py                   # CLI serve/validate-config/show-config/--version
│   └── version.py
├── scripts/                     # benchmark.py e smoke_test.py
├── tests/                       # Suíte pytest
├── docs/                        # Arquitetura, análise, segurança, hardware, relatório
├── training/                    # Documentação e exemplo de configuração LoRA/QLoRA
├── install.ps1 / install.sh
├── start.ps1 / start.sh
├── download-models.ps1 / .sh
├── Dockerfile / docker-compose.yml
├── LICENSE / NOTICE / THIRD_PARTY_LICENSES.md / MODEL_CARD.md
└── pyproject.toml / .env.example / .gitignore
```

## Documentação

- [docs/API.md](docs/API.md) — guia dos endpoints, opções e erros
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — arquitetura e fluxos
- [docs/ANALYSIS.md](docs/ANALYSIS.md) — análise técnica, memória (SQLite vs PostgreSQL/pgvector), runtimes e roteamento
- [docs/FUSION_ASSESSMENT.md](docs/FUSION_ASSESSMENT.md) — avaliação de viabilidade de fusão neural
- [docs/HARDWARE.md](docs/HARDWARE.md) — hardware detectado, orçamento e recomendações
- [docs/SECURITY.md](docs/SECURITY.md) — modelo de segurança e privacidade
- [docs/PERFORMANCE.md](docs/PERFORMANCE.md) — desempenho, métricas e metodologia
- [docs/BENCHMARKS.md](docs/BENCHMARKS.md) — resultados reais medidos e pendências
- [docs/TRAINING.md](docs/TRAINING.md) — preparação futura de treinamento (LoRA/QLoRA)
- [docs/LICENSING.md](docs/LICENSING.md) — licenciamento e procedência
- [docs/WEBUI_INTEGRATION.md](docs/WEBUI_INTEGRATION.md) — integração mínima com a WebUI
- [docs/REPORT.md](docs/REPORT.md) — relatório final da entrega
- [MODEL_CARD.md](MODEL_CARD.md) — cartão do modelo/identidade

## Roadmap

- Validar a inferência e medir latência com Qwen3 em Ollama.
- Validar Qwen3-Coder e o fluxo colaborativo em hardware compatível.
- Avaliar PostgreSQL/pgvector quando o volume de memória justificar um servidor dedicado.

## Licença

Código original deste projeto: Apache License 2.0 — veja [LICENSE](LICENSE) e
[NOTICE](NOTICE). Modelos e projetos Qwen mantêm suas próprias licenças e copyrights;
consulte [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
