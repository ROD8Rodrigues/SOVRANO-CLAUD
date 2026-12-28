# Análise técnica e decisões de projeto

Data da análise: 2026-12-28. Este documento registra o que foi avaliado, comparado e
decidido, separando fatos verificados de recomendações e pendências.

## 1. O que existe no ambiente

- Máquina Windows 11 com Intel Core i5-1334U (10C/12T), 8 GB de RAM (7,71 GB reportados),
  GPU integrada Intel UHD, ~81 GB livres em C:. Sem GPU NVIDIA/CUDA.
- Python não estava instalado globalmente; foi instalado `uv 0.14.0` verificado por SHA-256
  em `.tools/uv` e Python 3.12.16 gerenciado em `.tools/python`, criando `.venv`.
- Ollama não está instalado; Docker CLI existe mas o daemon não estava em execução.
- Referências Qwen clonadas superficialmente em `references/` (ignoradas pelo Git) para
  consulta de documentação, arquitetura e licenças — não copiadas para o código.

## 2. Identidade e arquitetura escolhidas

- Identidade pública única `sovrano-claud` exposta em `/v1/models` e respostas de chat.
- Dois slots internos (`core` e `code`) com provedores e modelos configuráveis
  independentemente.
- Camadas Clean Architecture em Python 3.11+ (validado em 3.12): domínio puro, aplicação
  com regras, infraestrutura com adaptadores, apresentação FastAPI/CLI.
- Motivo: permite trocar provedor (Ollama ↔ OpenAI-compatible), memória (SQLite ↔
  PostgreSQL/pgvector) e ferramentas sem acoplar regras ao framework, além de testes com
  dublês de provedor sem simular respostas em produção.

## 3. Roteamento inteligente

Requisito: não depender apenas de palavras-chave. Decisão implementada:

- **Classificador estatístico local**: vetorização lexical simples (tokens
  normalizados, removendo acentos), centroides e protótipos rotulados para conversação
  geral/planejamento versus código; similaridade de cosseno combinando centroide (0.45)
  e máximo de protótipos (0.55), sem chamadas externas e sem custo de modelo.
- **Sinais estruturais ponderados** (`structure_weight=0.45`), detectando código por
  estrutura, não só vocabulário: blocos cercados por crases, stack traces
  (`Exception`, `Traceback`, `at ...`), comandos SQL, sintaxe de linguagem, extensões de
  arquivo, verbos de construção (criar/implementar/refatorar/corrigir) acompanhados de
  substantivos técnicos, termos de erro com verbos de correção, léxico técnico.
- **Herança de contexto**: em mensagens curtas/follow-up, considera o histórico recente
  (inclusive blocos de código do assistente) quando `inherit_context=true`.
- **Colaboração**: exige sinais combinados de planejamento/arquitetura e implementação,
  com `code_score >= 0.28` ou sinal estrutural forte; evitando acionar pipeline caro em
  conversas gerais.
- **Estratégias explícitas**: `core`, `code`, `collaboration` forçam a rota para
  atendimento a requisitos de substituição controlada; `auto` usa o classificador.
- **Threshold de código**: ajustado de 0.50 para 0.45 em `config.py` e
  `config/sovrano.json` após amostras manuais, reduzindo falsos negativos em pedidos
  técnicos diretos sem transformar conversas gerais em código.
- **Limitação**: classificador lexical/estrutural não compreende semântica profunda;
  casos ambíguos podem exigir a estratégia explícita ou ajuste de thresholds. O motivo e
  o perfil ficam visíveis em `sovrano.routing` para auditoria.

### Pipeline de colaboração

- 4 etapas fixas: plan (Core) → implement (Code) → verify (Core) → consolidate
  (Core/Code configurável).
- Limites: timeout por etapa, timeout total, truncamento de saídas intermediárias
  (14.000 caracteres), limite de saída de verificação (8.000), saída vazia é erro.
- Sem recursão, sem repetição automática e sem retransmitir etapas internas ao cliente;
  em streaming somente a consolidação é transmitida, evitando duplicação e loops.
- Verificação de comandos é opt-in triplo (config habilitada + `authorize_checks=true` +
  raiz permitida) e usa `shell=False`.

## 4. Memória compartilhada: SQLite vs PostgreSQL/pgvector

### Comparação

| Critério | SQLite + FTS5 (implementado) | PostgreSQL + pgvector |
| --- | --- | --- |
| Implantação | Zero serviços, arquivo local, ideal local-first | Requer servidor PostgreSQL, backup/gerenciamento |
| Uso pessoal/single-user | Excelente; baixo consumo | Overkill operacional |
| Busca lexical | FTS5 nativo com remoção de acentos; verificado FTS5 3.55.0 | `tsvector`/full-text mais robusto em escala |
| Busca vetorial | Embeddings em JSON e similaridade de cosseno em memória; adequado até milhares de registros | `pgvector` com índices HNSW/IVFFlat; melhor para muitos vetores e consultas concorrentes |
| Concorrência | WAL + lock em processo; escrita serializada | MVCC e múltiplos escritores |
| Multiusuário/rede | Não indicado como servidor compartilhado | Indicado |
| Backup/portabilidade | Copiar arquivo | Dump/restauração gerenciados |
| Custo | Nenhum | Infraestrutura e operação |

### Decisão

- Adotar **SQLite + FTS5** como padrão por ser local-first, sem dependências externas,
  com WAL, índices por tipo/conversa/expiração e busca lexical com fallback por
  tokens/n-gramas. Embeddings opcionais via provedor configurado (Ollama/OpenAI-compat)
  habilitam modo híbrido com cosseno ponderado (`vector_weight=0.6`), com fallback
  lexical explícito em falha.
- A interface `MemoryRepository` desacopla o serviço de persistência, permitindo
  implementar PostgreSQL/pgvector no futuro se houver multiusuário, grande volume
  vetorial ou concorrência de escrita relevante — sem mudar o contrato de memória.
- RAG: a recuperação é feita no momento da requisição (top_k configurável, padrão 5) e
  injetada como contexto não confiável delimitado; não há fine-tuning automático.
- Privacidade: armazenamento automático de conversas é desligado por padrão; expiração e
  limpeza exigem parâmetros explícitos.

## 5. Hardware e runtimes

Detalhes em [HARDWARE.md](HARDWARE.md). Resumo:

- Ollama é o provedor padrão por simplicidade operacional e suporte a GGUF/quantização.
- llama.cpp é alternativa via provedor OpenAI-compatible, adequada a CPU/GPU integrada.
- Transformers é útil para pesquisa e treinamento futuro (LoRA/QLoRA), não para servir
  modelos grandes nesta RAM.
- vLLM é voltado a GPU dedicada; não faz sentido em 8 GB com iGPU.
- Orçamento de memória de 70% da RAM (5,4 GB) classifica `qwen3-coder:30b` (~18,5 GB)
  como incompatível. Nenhuma troca silenciosa: a API retorna motivo + sugestão e exige
  configuração explícita de alternativa aprovada.
- Carregamento sob demanda, descarregamento ocioso, limite de concorrência, controle de
  contexto e monitoramento contínuo foram implementados.

## 6. Ferramentas e agentes

- Arquitetura extensível por `ToolSpec` com JSON Schema, handler assíncrono e flag de
  confirmação; política de aprovação por requisição (`approved_tools`) e raízes de
  workspace permitidas.
- Catálogo real limitado a `sovrano_memory_search` e `sovrano_read_file`; nenhuma
  ferramenta fictícia de internet/docs/GitHub/VS Code/SQL/automação/computador/MCP.
- Tool calling OpenAI-compatible: ferramentas do cliente são repassadas ao provedor;
  chamadas a ferramentas registradas internamente entram em loop limitado; chamadas a
  ferramentas do cliente são devolvidas ao cliente.
- Extensões futuras devem seguir least privilege, confirmação, sandbox e auditoria.

## 7. Segurança e privacidade

- Validação de entrada em todas as camadas, autenticação API/admin configurável,
  comparação em tempo constante, bloqueio de acesso remoto sem chaves, CORS restrito,
  logs sem segredos, sem telemetria, `.env` ignorado.
- Prompt injection: memória em bloco não confiável, resultados de ferramentas marcados
  como não confiáveis, prompt de sistema com regras explícitas.
- Detalhes e limitações em [SECURITY.md](SECURITY.md).

## 8. Riscos e decisões pendentes

| Pendência | Impacto | Ação necessária |
| --- | --- | --- |
| Instalar Ollama e baixar `qwen3:1.7b` | Sem isso, chat real retorna 503 | Autorização explícita do usuário para instalação/download |
| Escolher alternativa menor para o slot Code | `qwen3-coder:30b` é incompatível com 8 GB | Aprovação explícita (ex.: Qwen2.5-Coder-1.5B-Instruct ou Qwen3-1.7B) |
| Executar benchmark de inferência real | Métricas de tokens/s e qualidade ainda ausentes | Runtime + pesos + `scripts/benchmark.py --inference-prompt` |
| Validar WebUI em execução | Plugin criado, não testado visualmente | Subir SOVRANO-Claud e abrir a WebUI localmente |
| Publicação no GitHub | Repositório independente criado localmente | Autorização explícita para `git push` |
