# Hardware, otimização e limitações locais

## Snapshot real observado

Coletado com `SystemResourceMonitor` / `GET /api/system/resources` em 2026-12-28:

| Recurso | Valor observado |
| --- | --- |
| Sistema | Windows 11 (`10.0.26300`), AMD64 |
| CPU | Intel Core i5-1334U, 10 núcleos físicos / 12 threads |
| RAM total | 7,71 GB (reportada pelo SO; classe 8 GB) |
| RAM disponível | 0,76 GB no instante do snapshot (varia com os processos em execução; já foram observados ~4,4 GB livres) |
| Orçamento de memória do SOVRANO (70%) | 5,40 GB (`memory_total_gb × 0.70`) |
| GPU | Intel(R) UHD Graphics — detectada, sem CUDA dedicado |
| Disco | `C:\` com 81,57 GB livres de 237,30 GB no snapshot |
| Python | 3.12.16 (ambiente virtual local) |
| Ollama | ausente no momento da entrega |
| Docker | CLI instalada; daemon em execução não estava disponível |

Os valores variam a cada medição; o orçamento é recalculado a cada snapshot de
disponibilidade. `nvidia-smi` é usado quando existe GPU NVIDIA; no Windows o monitor
também detecta adaptadores via `Get-CimInstance Win32_VideoController`. Nesta máquina só
foi detectada a GPU integrada Intel, sem VRAM CUDA dedicada.

## Avaliação dos modelos para este hardware

| Modelo | Arquitetura / licença | Memória estimada (Q4) | Situação neste computador |
| --- | --- | --- | --- |
| Qwen3 1.7B (perfil Core padrão `qwen3:1.7b`) | Qwen3, Apache 2.0 | ~1,4 GB em Q4 (estimativa configurada) | **Compatível** com o orçamento de 5,4 GB; requer instalação autorizada |
| Qwen3 4B Instruct | Qwen3, Apache 2.0 | ~2,7–3,0 GB em Q4 (estimativa) | Provavelmente compatível, mas mais lento em CPU/GPU integrada |
| Qwen3-Coder-30B-A3B-Instruct (`qwen3-coder:30b`) | Qwen3 MoE (`Qwen3MoeForCausalLM`), Apache 2.0 | ~18,5 GB em Q4 (estimativa configurada; pesos BF16 ~61 GB) | **Incompatível**: excede o orçamento de 5,4 GB e a RAM total |
| Qwen3-Coder-Next (79,67B, 512 experts/10 ativos) | `Qwen3NextForCausalLM`, Apache 2.0 | Muito acima de 8 GB | Incompatível |
| Qwen3-Coder-480B-A35B | `Qwen3MoeForCausalLM`, Apache 2.0 | Muito acima de 8 GB | Incompatível |

O SOVRANO Claud **não substitui** `qwen3-coder:30b` por outro modelo silenciosamente. O
slot `code` permanece com status `compatible=false` e motivo explícito até que o usuário
aprove e configure uma alternativa menor em `config/sovrano.json` (por exemplo
`Qwen2.5-Coder-1.5B-Instruct` ou `Qwen3-1.7B`, conforme sugestão retornada pela API).
Ao configurar a alternativa, ajuste `provider_model`, `context_window` e
`estimated_memory_gb` de acordo com o modelo escolhido e baixe-o explicitamente.

## Avaliação de runtimes de inferência

| Runtime | Prós | Contras | Encaixe neste projeto |
| --- | --- | --- | --- |
| **Ollama** | Instalação simples, API local estável, gerenciamento de modelos via tags, load/unload com `keep_alive`, bom suporte a GGUF quantizado em CPU/GPU | Overhead do servidor, controle fino limitado, download de modelos grande | **Padrão recomendado**: já implementado como provedor principal |
| **llama.cpp** | Excelente desempenho em CPU/GPU integrada com GGUF, controle de quantização/contexto/threads, binary leve | Requer servidor compatível OpenAI; gerenciamento de load/unload externo | Suportado via provedor `openai_compat`; alternativa viável após aprovação |
| **Transformers** | Flexibilidade total para pesquisa, LoRA/QLoRA, scripts customizados | Alto uso de RAM/VRAM em Python, carregamento lento, menos adequado para servir modelos grandes em 8 GB | Útil para experimentos/treinamento futuro, não recomendado como servidor principal neste hardware |
| **vLLM** | Alto throughput em GPU, batching avançado, suporte a OpenAI API | Feito para GPUs dedicadas com VRAM; PagedAttention não traz benefício prático em iGPU/8 GB | Não recomendado para esta máquina; suportado apenas como provedor OpenAI-compatible em hardware adequado |

## Estratégias de otimização implementadas/configuradas

- **Quantização GGUF**: modelos Ollama/llama.cpp são servidos em GGUF quantizado; o
  SOVRANO não baixa nem converte pesos automaticamente. Estimativas de memória em GB por
  slot são configuráveis e usadas no orçamento.
- **Orçamento de memória**: `resources.enforce_memory_budget=true` e
  `resources.memory_budget_fraction=0.7` (5,4 GB aqui). Pode ser desativado por decisão
  consciente, mas recomenda-se manter.
- **Carregamento sob demanda e descarregamento ocioso**: modelos são usados quando
  necessários; `resources.idle_unload_seconds=900` e
  `resources.idle_check_interval_seconds=30` descarregam modelos sem uso via provedor.
  `/api/models/load` e `/api/models/unload` permitem controle administrativo explícito.
- **Controle de contexto**: `context_window` por slot (padrão 8192) e `num_ctx`
  configurável por requisição via `sovrano.context_window` (máx. contexto dos slots).
  Contexto menor reduz memória e tempo de prompt.
- **Concorrência limitada**: `resources.max_concurrent_requests=2` evita paralelizar mais
  gerações do que a máquina suporta; ajustável conforme hardware.
- **Colaboração com limites**: só é usada quando detectada ou solicitada; etapas têm
  timeouts e truncamento de saída para não multiplicar indefinidamente custo em hardware
  modesto. Para máxima velocidade em 8 GB, pode-se definir `routing.strategy` como `core`
  ou `code` ou desabilitar colaboração.
- **Fallback explícito**: configure `models.code.fallback` com um modelo menor aprovado
  (ex.: `qwen2.5-coder:1.5b` em Ollama, com `estimated_memory_gb` condizente) para que o
  slot Code use esse modelo quando o primário estiver indisponível; a resposta informa
  `fallback_used=true`.
- **CPU/GPU**: em iGPU Intel sem CUDA, a inferência tende a ocorrer em CPU/RAM; feche
  aplicativos pesados para liberar RAM (o snapshot mostrou apenas 0,76 GB livres em um
  momento de uso alto). O monitoramento não altera prioridades do sistema.

## Limitações

- Nenhum modelo foi executado nesta máquina durante a entrega; os tempos de geração e a
  qualidade das respostas Qwen permanecem não medidos.
- A detecção de GPU integrada não implica suporte CUDA; Ollama pode usar backend
  alternativo conforme sua própria instalação.
- Se o provedor estiver inacessível, o health check emite erro de tempo limite de conexão
  (connect timeout de 2 s por chamada, executado em paralelo entre slots), retornando
  status `degraded` sem travar o servidor.
