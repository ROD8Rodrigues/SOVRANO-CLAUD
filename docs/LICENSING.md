# Licenciamento e procedência

## Resumo

- **Código original do SOVRANO Claud**: Apache License 2.0 (`LICENSE`), com aviso de
  copyright e atribuição em `NOTICE`: `Copyright © 2026 Christopher Chanquet — SOVRANO.`
- **Modelos Qwen**: obras de seus autores originais (Alibaba/Qwen Team), sob Apache 2.0
  conforme os cards dos modelos no Hugging Face. O SOVRANO Claud **não inclui pesos**,
  não os redistribui e não reivindica autoria sobre eles.
- **Código de referência Qwen**: nenhum arquivo de código dos repositórios de referência
  foi copiado para `src/sovrano`. As referências foram clonadas superficialmente em
  `references/` apenas para consulta local e estão ignoradas pelo Git.
- **Dependências Python e runtimes**: mantêm suas próprias licenças; catálogo em
  `THIRD_PARTY_LICENSES.md`.

## Projetos e pesos de referência

Os metadados foram verificados a partir dos repositórios clonados localmente e dos cards
dos modelos no Hugging Face. Datas em UTC conforme o commit.

| Projeto | Repositório | Commit analisado | Data do commit | Licença observada |
| --- | --- | --- | --- | --- |
| Qwen3 | `QwenLM/Qwen3` | `7a2f61ffc7a20d47efcd2bf97f6f2bf52729042e` | 2026-01-09 | Sem `LICENSE` na raiz; `README.md` declara Apache 2.0 para todos os modelos open-weight, com licenças nos repositórios do Hugging Face |
| Qwen3-Coder | `QwenLM/Qwen3-Coder` | `33bc6aabd7791ad7b32f7e92104f11f2359ba890` | 2026-03-24 | Sem `LICENSE` na raiz; cards HF com `license: apache-2.0`; subdiretórios de avaliação têm licenças próprias (por exemplo MIT em `qwencoder-eval/instruct/eval-dev-quality/LICENSE` e `livecode_bench/LICENSE`; verifique cada subdiretório ao reutilizar) |
| Qwen-Agent | `QwenLM/Qwen-Agent` | `31a4d36d123688581a9e9744427272b33ce940e0` | 2026-03-04 | Apache License 2.0 (`LICENSE` na raiz) |

### Arquiteturas e procedência dos pesos avaliados

Os cards do Hugging Face foram consultados para os modelos abaixo. Nenhum peso foi
baixado, convertido, quantizado ou redistribuído por este projeto.

| Modelo | Arquitetura (HF) | Licença declarada | Observação |
| --- | --- | --- | --- |
| `Qwen/Qwen3-0.6B`, `1.7B`, `4B-Instruct-2507`, `8B`, `14B`, `30B-A3B`, `235B-A22B` | `Qwen3ForCausalLM` (30B-A3B/235B-A22B são MoE) | `apache-2.0` | Tokenizer `Qwen2Tokenizer`, EOS `<|im_end|>`, pad `<|endoftext|>` |
| `Qwen/Qwen3-Coder-30B-A3B-Instruct` | `Qwen3MoeForCausalLM` — 30,53B parâmetros, 128 experts (8 ativos), hidden 2048, 48 camadas, 32 cabeças/4 KV, `moe_intermediate_size=768`, `max_position_embeddings=262144`, `rope_theta=10000000`, ~61 GB em BF16 | `apache-2.0` | Perfil padrão do slot `code`; ~18,5 GB em Q4 estimado |
| `Qwen/Qwen3-Coder-Next` | `Qwen3NextForCausalLM` — 79,67B, 512 experts (10 ativos) | `apache-2.0` | Inviável em 8 GB |
| `Qwen/Qwen3-Coder-480B-A35B-Instruct` | `Qwen3MoeForCausalLM` — 480,15B, 160 experts (8 ativos) | `apache-2.0` | Inviável em 8 GB |

Os pesos baixados pelo usuário via Ollama ou Hugging Face Continuam vinculados à licença
e aos termos do modelo escolhido. Ao redistribuir pesos derivados, o usuário deve
preservar a licença Apache 2.0, avisos de copyright e arquivos de atribuição aplicáveis.

## Direitos autorais e marcas

- "SOVRANO", "SOVRANO Claud", "SOVRANO Core" e "SOVRANO Code" identificam este software,
  sua identidade pública e seus papéis internos; não atribuem à SOVRANO a autoria dos
  modelos Qwen, de pesos ou de código de terceiros.
- "Qwen" e "Qwen3" pertencem aos seus respectivos titulares. A menção é descritiva e de
  procedência técnica.
- O prompt de sistema (`prompts/`) é original deste projeto e segue a licença do código.
- Nenhum arquivo de terceiros foi modificado neste repositório. Caso arquivos de
  referência locais (`references/`) sejam alterados pelo usuário, eles permanecem fora do
  controle de versão e devem receber avisos de modificação e licença originais em
  qualquer redistribuição separada.

## Avisos de arquivos modificados

Não há arquivos de terceiros rastreados neste repositório. As dependências Python são
instaladas separadamente e não são copiadas para `src/`; o Dockerfile as instala no
build, preservando seus pacotes e metadados de licença. Os arquivos `Dockerfile`,
`docker-compose.yml`, scripts de instalação/início/download, prompts e todo o código em
`src/`, `tests/`, `scripts/` e `docs/` são originais do SOVRANO Claud, exceto quando
citam ou referenciam projetos de terceiros.

## O que não deve ser publicado

Ao publicar este projeto no GitHub ou em outro meio:

- **Não** versionar `references/` (clones de terceiros), `.tools/`, `.venv/`, `var/`,
  bancos SQLite locais, `.env`, chaves, logs, pesos (`*.gguf`, `*.safetensors`, `*.bin`,
  `*.pt`, `*.pth`, `*.onnx`), datasets privados ou conversas pessoais.
- **Não** remover `LICENSE`, `NOTICE`, `THIRD_PARTY_LICENSES.md`, `MODEL_CARD.md` ou
  `docs/LICENSING.md`.
- Ao distribuir o pacote Docker ou o wheel, incluir os arquivos de licença e avisos
  aplicáveis às dependências conforme suas licenças (MIT, BSD-3-Clause, Apache-2.0,
  PSF-2.0, entre outras; ver `THIRD_PARTY_LICENSES.md`).

## Verificação local realizada

- `LICENSE` na raiz é o texto completo da Apache License 2.0 (202 linhas), copiado do
  arquivo `LICENSE` do projeto Qwen-Agent, que é o mesmo texto padrão Apache 2.0.
- Metadados das dependências instaladas foram lidos de
  `.venv/Lib/site-packages/*.dist-info/METADATA`.
- Repositórios de referência verificados nos commits indicados acima; nenhuma cópia de
  código-fonte desses repositórios foi encontrada em `src/sovrano` (revisão manual da
  estrutura e das importações).
- O `.gitignore` exclui `.env`, `.tools/`, `.venv/`, `references/`, `var/`, bancos e
  pesos.
