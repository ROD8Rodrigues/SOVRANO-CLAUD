# SOVRANO Claud — Model Card

## Identidade

- **Nome**: SOVRANO Claud
- **Organização**: SOVRANO
- **Desenvolvedor**: Christopher Chanquet
- **Ano**: 2026
- **Categoria**: Unified Artificial Intelligence Engine
- **Slogan**: Intelligenza senza compromessi.
- **Slogan técnico**: One Identity. Multiple Intelligence Engines.
- **Idioma principal**: pt-BR
- **ID público do modelo**: `sovrano-claud`
- **Aviso de copyright**: `© 2026 Christopher Chanquet — SOVRANO.`

## O que é

SOVRANO Claud é um motor de inteligência artificial unificado implementado como camada de
orquestração local-first. Ele expõe uma única identidade pública (`sovrano-claud`) e uma
API compatível com OpenAI, roteando internamente entre dois papéis:

| Papel | Identidade pública | Base técnica configurada | Responsabilidade |
| --- | --- | --- | --- |
| SOVRANO Core | `sovrano-claud` | Qwen3 via provedor configurado (padrão `qwen3:1.7b` no Ollama) | Conversação, raciocínio, planejamento, revisão e consolidação. |
| SOVRANO Code | `sovrano-claud` | Qwen3-Coder via provedor configurado (padrão `qwen3-coder:30b` no Ollama) | Código, SQL, depuração, testes e implementação técnica. |

O SOVRANO Claud **não treina, não faz fine-tuning e não altera pesos** dos modelos Qwen.
Ele compõe os modelos existentes com prompt de sistema próprio, roteamento híbrido,
pipeline de colaboração em etapas, memória compartilhada independente de modelo,
ferramentas com permissão explícita e limites de recursos.

## Proveniência e licença

- Qwen3 e Qwen3-Coder são projetos e modelos de terceiros; consulte
  `THIRD_PARTY_LICENSES.md` e `docs/LICENSING.md`.
- Nenhum peso de modelo está incluído neste repositório.
- O código do SOVRANO Claud está sob Apache License 2.0 (`LICENSE`).
- A identidade SOVRANO Claud não atribui a SOVRANO a autoria dos modelos Qwen.

## Uso pretendido

- Assistente pessoal e profissional local-first com privacidade por padrão.
- Atendimento de conversas gerais e tarefas de engenharia de software pela mesma API.
- Integração com interfaces compatíveis com OpenAI, como a WebUI do workspace SOVRANO.
- Consulta, edição e exclusão de memória compartilhada pelo usuário ou por ferramentas
  autorizadas.

## Fora de escopo / usos não recomendados

- Decisões críticas de saúde, jurídicas ou financeiras sem revisão humana.
- Execução autônoma irrestrita de comandos, terminal, filesystem ou banco de dados.
- Uso como fonte única de verdade sem validação das respostas.
- Coleta ou upload automático de dados pessoais ou treinamento automático com conversas.

## Limitações conhecidas

- **Inferência ao vivo não validada neste ambiente**: não havia Ollama nem pesos de modelo
  instalados durante a entrega inicial. Os testes automatizados usam dublês de provedor
  (`FakeProvider`) e transporte HTTP simulado para validar o código; resultados de qualidade
  ou velocidade de geração dos modelos Qwen não foram medidos aqui.
- **Hardware de referência**: Windows 11, Intel Core i5-1334U, 8 GB de RAM (cerca de
  7,7–8,0 GB reportados pelo sistema), Intel UHD Graphics sem CUDA. O perfil padrão
  `qwen3-coder:30b` requer aproximadamente 18,5 GB e é classificado como incompatível
  com o orçamento de memória; não há substituição automática. É necessária aprovação
  explícita para configurar uma alternativa menor no slot `code`.
- O roteador é estatístico e híbrido (similaridade de protótipos + sinais estruturais +
  contexto), não uma compreensão semântica garantida; pode errar casos limítrofes e é
  configurável por estratégia (`auto`, `core`, `code`, `collaboration`).
- A memória lexical usa SQLite FTS5 + sobreposição de tokens/ngramas; busca vetorial só
  ocorre com provedor de embeddings configurado e funcional, com fallback explícito para
  o modo lexical.
- A execução de comandos de verificação na colaboração é desabilitada por padrão e exige
  comando configurado, raiz de trabalho permitida e autorização por requisição.
- Conteúdo de memória e resultados de ferramentas são tratados como dados não confiáveis
  contra prompt injection; ainda assim, revisão humana é recomendada.

## Segurança e privacidade

- Sem telemetria e sem serviços pagos obrigatórios.
- Funciona offline após instalação do runtime e dos pesos (exceto recursos online
  explicitamente configurados, como um provedor OpenAI-compatible remoto).
- Chaves nunca são versionadas; logs não registram chaves nem conteúdo sensível por padrão.
- O armazenamento automático de conversas na memória compartilhada é desligado por padrão
  (`memory.store_conversations=false`).

## Avaliação

- Testes automatizados do código: ver `docs/REPORT.md` e `docs/BENCHMARKS.md`.
- Benchmarks de inferência dos modelos Qwen: **pendentes** até instalação autorizada de
  runtime e pesos. Nenhum número de benchmark de modelo é inventado neste repositório.
