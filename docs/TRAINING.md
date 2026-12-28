# Preparação para evolução futura (treinamento e fine-tuning)

## Regras obrigatórias

- **Nenhum treinamento pesado foi executado** nesta entrega. Esta pasta contém apenas
  documentação e exemplos de configuração, prontos para revisão e uso explícito.
- **Nenhum treinamento automático** com conversas pessoais, memória compartilhada ou logs
  é realizado pelo SOVRANO Claud. O armazenamento de conversas está desligado por padrão.
- Qualquer uso de dados para treinamento exige **consentimento explícito**, curadoria,
  anonimização e remoção de dados pessoais/sensíveis. Não use dados de terceiros sem
  permissão.
- Treinamento, destilação ou fine-tuning exigem autorização explícita do usuário e
  hardware adequado (GPU com VRAM própria). Este computador de referência tem 8 GB de RAM
  e GPU integrada Intel UHD sem CUDA, insuficiente para treinar os modelos Qwen padrão.
- Preserve licenças e avisos (Apache 2.0 dos modelos Qwen; ver
  [LICENSING.md](LICENSING.md)). Pesos derivados continuam obras derivadas dos modelos
  originais e não devem ser atribuídos autoralmente à SOVRANO.
- O SOVRANO Claud atual **não carrega adaptadores LoRA**; um modelo afinado deverá ser
  convertido para GGUF e servido por Ollama ou servidor OpenAI-compatible configurado em um
  dos slots internos, sem alterar a identidade pública `sovrano-claud`.

## Cenários possíveis e quando fazem sentido

| Cenário | Ferramenta | Quando avaliar | Pré-requisitos |
| --- | --- | --- | --- |
| Ajuste de estilo/instruções sobre um Qwen3 denso pequeno | LoRA/QLoRA com Unsloth, PEFT ou LLaMA-Factory | Depois de ter dataset aprovado e GPU | GPU com VRAM suficiente, dataset JSONL consentido, avaliação |
| Ajuste de código sobre um modelo de código autorizado | QLoRA (4-bit) | Quando houver GPU e modelo base escolhido | Dataset de código licenciado, licença do base preservada |
| Destilação de dois professores para um aluno menor | Transformers/PEFT ou framework customizado | Longo prazo, após avaliar custo/benefício | Dataset curado, orçamento de treino e avaliação |
| Fusão de pesos compatíveis | SLERP/TIES/DARE | Somente entre checkpoints da mesma arquitetura/base | Checkpoints compatíveis e benchmark rigoroso; **não** se aplica ao par denso 1.7B + MoE 30B-A3B (ver [FUSION_ASSESSMENT.md](FUSION_ASSESSMENT.md)) |

## Como o SOVRANO Claud se integraria a um modelo afinado

1. Baixar o modelo base escolhido (autorização explícita) e preparar o ambiente de treino
   em máquina com GPU, fora do SOVRANO Claud.
2. Preparar o dataset em JSONL no formato de conversa (ver `training/sample_dataset.jsonl`)
   com dados permitidos e revisados.
3. Executar QLoRA/LoRA com um dos exemplos de `training/` após revisar hiperparâmetros,
   licenças e orçamento. Salvar o adaptador separadamente.
4. Mesclar o adaptador ao base (se desejado) e converter/quantizar para GGUF (por exemplo
   `llama.cpp`), preservando `LICENSE`/`NOTICE` e a procedência do base.
5. Servir o modelo resultante no Ollama ou em um provedor OpenAI-compatible e configurar
   `models.core` ou `models.code` em `config/sovrano.json` (ou via `SOVRANO_*_MODEL`).
   A API pública e a identidade `sovrano-claud` permanecem inalteradas.
6. Avaliar com benchmark real (`scripts/benchmark.py`) e conjunto de testes reproduzível
   antes de adotar. Nenhum número deve ser alegado sem medição.

## Exemplos incluídos

- `training/sample_dataset.jsonl` — duas linhas de exemplo fictícias e mínimas no formato
  de chat para demonstrar o esquema. Não contém dados reais nem conversas de usuários.
- `training/llamafactory_qlora_example.yaml` — exemplo de configuração do LLaMA-Factory
  para QLoRA (não executado; ajuste caminhos/modelo/parâmetros).
- `training/unsloth_qlora_example.py` — modelo de script para QLoRA com Unsloth (não
  executado; revisar antes de rodar em GPU compatível).
- `training/peft_lora_example.py` — modelo de script com Transformers + PEFT (não
  executado; revisar versões/VRAM).

Esses arquivos são pontos de partida didáticos. As bibliotecas `torch`, `transformers`,
`datasets`, `peft`, `trl`, `bitsandbytes`, `unsloth` ou `llamafactory` **não** estão
instaladas neste projeto e não fazem parte das dependências da API. Instale-as apenas em
ambiente separado, com autorização e hardware adequado.

## Boas práticas de dataset e segurança

- Use apenas dados próprios, licenciados ou com consentimento explícito.
- Remova segredos, chaves, dados pessoais e conteúdo de terceiros.
- Registre a origem e a licença de cada lote; mantenha um arquivo de proveniência.
- Não misture conversas pessoais da memória compartilhada sem revisão e consentimento.
- Avalie riscos de viés, segurança, alucinação e vazamento de dados antes e depois do
  treino.
- Nunca versione o dataset real, checkpoints, adaptadores ou pesos no Git.
