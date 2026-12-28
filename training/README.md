# Training (exemplos não executados)

Esta pasta contém apenas exemplos de preparação para evolução futura. Nenhum treinamento
foi executado e nenhuma biblioteca de treino foi instalada no projeto.

Leia primeiro [docs/TRAINING.md](../docs/TRAINING.md) para regras de consentimento,
licenciamento, privacidade, hardware e integração.

- `sample_dataset.jsonl`: duas conversas fictícias mínimas no formato de chat.
- `llamafactory_qlora_example.yaml`: exemplo de configuração QLoRA para LLaMA-Factory.
- `unsloth_qlora_example.py`: exemplo de script QLoRA com Unsloth/TRL/Transformers.
- `peft_lora_example.py`: exemplo de script com Transformers/PEFT/bitsandbytes.

Requisitos gerais: GPU dedicada com VRAM adequada, ambiente Python separado, autorização
explícita, dataset consentido e revisão das licenças dos modelos Qwen (Apache 2.0). Não
versione datasets reais, checkpoints, adaptadores ou pesos.
