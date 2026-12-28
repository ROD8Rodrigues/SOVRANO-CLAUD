# Licenças de terceiros

Este documento registra as licenças e a procedência dos componentes de terceiros
relacionados ao SOVRANO Claud. O SOVRANO Claud não redistribui pesos de modelos neste
repositório e não se atribui a autoria de código ou modelos de terceiros.

## Projetos de referência (Qwen)

Fontes oficiais: [Qwen3](https://github.com/QwenLM/Qwen3) e
[Qwen3-Coder](https://github.com/QwenLM/Qwen3-Coder).

Os repositórios de referência foram clonados apenas para análise local e estão ignorados
pelo Git em `references/` (não fazem parte do pacote distribuído). Nenhum arquivo de código
desses repositórios foi copiado para `src/sovrano`.

| Projeto | Repositório | Commit analisado | Licença observada |
| --- | --- | --- | --- |
| Qwen3 | `QwenLM/Qwen3` | `7a2f61ffc7a20d47efcd2bf97f6f2bf52729042e` (2026-01-09) | Sem arquivo `LICENSE` na raiz do repositório; o `README.md` declara que todos os modelos open-weight são licenciados sob Apache 2.0, com arquivos de licença nos repositórios do Hugging Face. |
| Qwen3-Coder | `QwenLM/Qwen3-Coder` | `33bc6aabd7791ad7b32f7e92104f11f2359ba890` (2026-03-24) | Sem arquivo `LICENSE` na raiz do repositório; o card do modelo `Qwen/Qwen3-Coder-30B-A3B-Instruct` no Hugging Face declara `license: apache-2.0`. Subdiretórios de avaliação possuem licenças próprias (MIT em `qwencoder-eval/...`). |
| Qwen-Agent | `QwenLM/Qwen-Agent` | `31a4d36d123688581a9e9744427272b33ce940e0` (2026-03-04) | Apache License 2.0 (`LICENSE` na raiz). |

Observação: o `LICENSE` na raiz deste projeto é o texto padrão da Apache License 2.0.
Ele é usado como licença do código original do SOVRANO Claud e não altera a licença de
nenhum componente de terceiros.

### Cards de modelos Qwen consultados

Os metadados dos cards do Hugging Face indicaram `license: apache-2.0` para os modelos
Qwen3 e Qwen3-Coder analisados, incluindo `Qwen3-1.7B`, `Qwen3-4B-Instruct-2507`,
`Qwen3-8B`, `Qwen3-14B`, `Qwen3-30B-A3B`, `Qwen3-Coder-30B-A3B-Instruct`,
`Qwen3-Coder-Next` e `Qwen3-Coder-480B-A35B-Instruct`. Os pesos não são baixados,
armazenados nem redistribuídos por este projeto; ao baixar ou usar os pesos, o usuário
deve cumprir a licença e os termos aplicáveis do modelo escolhido.

## Dependências Python

As versões abaixo foram verificadas no ambiente virtual local de desenvolvimento. As
licenças foram lidas dos metadados `METADATA` dos pacotes instalados.

| Pacote | Versão instalada | Licença |
| --- | --- | --- |
| fastapi | 0.169.1 | MIT |
| uvicorn | 0.58.0 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-settings | 2.16.4 | MIT |
| psutil | 7.2.2 | BSD-3-Clause |
| python-dotenv | 1.2.5 | BSD-3-Clause |
| starlette | 1.11.2 | BSD-3-Clause |
| anyio | 4.16.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| h11 | 0.16.0 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| typing-extensions | 4.16.0 | PSF-2.0 |
| annotated-types | 0.9.0 | MIT |
| pytest (dev) | 9.2.0 | MIT |
| pytest-asyncio (dev) | 1.5.0 | Apache-2.0 |
| ruff (dev) | 0.17.8 | MIT |

As faixas mínimas/máximas declaradas em `pyproject.toml` são resolvidas no momento da
instalação; ao redistribuir o ambiente, preserve os textos de licença dos pacotes
instalados. Este repositório não copia código dessas dependências para dentro de `src/`.

## Runtimes de inferência

- **Ollama**: runtime externo opcional, não empacotado neste repositório. O SOVRANO Claud
  se comunica com ele pela API HTTP local (`/api/tags`, `/api/ps`, `/api/chat`,
  `/api/generate`, `/api/embed`). Consulte a licença da versão do Ollama instalada.
- **Servidores OpenAI-compatible** (llama.cpp, vLLM, Transformers, serviços externos):
  provedores externos opcionais configurados pelo usuário. Cada um mantém sua própria
  licença e termos de uso.

## Ausência de serviços pagos e telemetria

O SOVRANO Claud não inclui SDKs de telemetria, não exige serviços pagos e não envia dados
a terceiros por conta própria. Funcionalidades online futuras (ferramentas, integrações
ou provedores externos) só são acionadas quando configuradas e autorizadas pelo usuário.
