# Avaliação de viabilidade de fusão neural

## Pergunta avaliada

É viável fundir neuralmente os modelos Qwen3 (SOVRANO Core) e Qwen3-Coder (SOVRANO Code)
em um único conjunto de pesos, em vez de opera-los por roteamento/orquestração?

## Fatos técnicos verificados

- O perfil padrão Core aponta para `qwen3:1.7b` (família Qwen3 densa, arquitetura
  `Qwen3ForCausalLM`, Apache 2.0).
- O perfil padrão Code aponta para `Qwen3-Coder-30B-A3B-Instruct` (família Qwen3 MoE,
  arquitetura `Qwen3MoeForCausalLM`, 30,53B parâmetros totais, 128 experts com 8 ativos,
  hidden size 2048, 48 camadas, 32 cabeças / 4 KV, `moe_intermediate_size=768`,
  `max_position_embeddings=262144`, tokenizer `Qwen2Tokenizer` com EOS `<|im_end|>` e pad
  `<|endoftext|>`). Em BF16 os pesos somam cerca de 61 GB; a estimativa Q4 configurada é
  ~18,5 GB.
- Os modelos Qwen3-Coder-Next (79,67B, 512 experts/10 ativos) e Qwen3-Coder-480B-A35B
  (480B, 160 experts/8 ativos) também são MoE e igualmente inviáveis em 8 GB.
- O SOVRANO Claud não possui GPU dedicada nesta máquina (Intel UHD integrada, sem CUDA);
  não há runtime nem pesos instalados.

## Por que a fusão direta de pesos não é viável

1. **Incompatibilidade de arquitetura**: um modelo denso (`Qwen3ForCausalLM`) e um MoE
   (`Qwen3MoeForCausalLM`) têm topologias, quantidade de parâmetros, dimensões, camadas e
   componentes de especialistas diferentes. Técnicas de merge de pesos como SLERP, TIES,
   DARE ou task arithmetic exigem tensores correspondentes entre checkpoints com
   arquitetura compatível (mesmo número/tamanho de camadas e vocabulário alinhado).
   Aplicar essas técnicas diretamente ao par padrão não é possível sem antes projetar e
   treinar uma arquitetura comum.
2. **Escala e custo de treinamento**: mesmo entre modelos densos da mesma família, um
   merge útil exige checkpoints derivados do mesmo modelo base (ex.: fine-tunes de um
   mesmo Qwen3). Unir capacidades de raciocínio/conversação e código em um único aluno
   exigiria treinamento continuado ou destilação com dados curados, GPU com VRAM adequada
   e orçamento de treino — nada disso existe neste computador ou nesta entrega.
3. **Risco de degradação**: merges sem avaliação rigorosa causam perda de capacidade
   (catastrophic forgetting), respostas incoerentes e regressões em código ou idioma.
   Sem benchmark em GPU e conjunto de avaliação reproduzível, qualquer resultado seria
   alegação não comprovada.
4. **Custo de manutenção e licenciamento**: pesos derivados continuam obras derivadas do
   Qwen sob Apache 2.0, exigindo preservação de licenças/avisos e não podendo ser
   atribuídos autoralmente à SOVRANO. O SOVRANO Claud não redistribui pesos.

## Alternativas viáveis e recomendação

| Abordagem | Viabilidade agora | Observação |
| --- | --- | --- |
| **Orquestração por roteador + colaboração (implementada)** | **Alta — recomendada** | Mantém pesos originais dos Qwen, sem treino; identidade pública unificada `sovrano-claud`; baixo custo em 8 GB; funciona local-first e offline com modelos locais |
| Merge de pesos entre checkpoints compatíveis (mesma arquitetura) | Baixa neste hardware | Exige checkpoints da mesma família, GPU e avaliação; não se aplica ao par denso 1.7B + MoE 30B-A3B |
| Adapter/LoRA único compartilhado sobre um mesmo modelo base | Média no futuro | Poderia unificar estilo/instruções, mas não substitui um modelo de código forte; requer dados aprovados e GPU |
| Destilação de dois professores para um aluno menor | Baixa no curto prazo | Promissora com GPU e dataset aprovado, mas custa treino significativo e exige avaliação |
| MoE treinado com especialistas separados | Baixa | Requer treino do roteador e dos experts; inviável em 8 GB |

**Veredito**: a fusão neural direta não é viável neste projeto, neste hardware e sem
treinamento autorizado. A arquitetura recomendada e já entregue é a **fusão por
orquestração**: identidade unificada, roteamento híbrido, colaboração em etapas e memória
compartilhada independente dos modelos. No futuro, com GPU e autorização explícita, poderia
se avaliar destilação ou adaptadores compartilhados, sempre com dataset consentido,
licenciamento correto e benchmarks reais — nunca treinamento automático com conversas
pessoais.

## Preparação para evolução futura

- Documentação e exemplos em [TRAINING.md](TRAINING.md) e `training/` (não executados).
- Isolamento por interfaces permite trocar/agregar modelos sem alterar a API pública.
- Pipeline de avaliação deverá comparar roteador/orquestração atual versus qualquer
  modelo fundido/destilado em tarefas reais e reproduzíveis antes de qualquer adoção.
