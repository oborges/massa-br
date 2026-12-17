# Cenários em linguagem natural (IA opcional)

Descreva o cenário em português e o massa-br cria o YAML para você:

```console
$ massa-br criar "3 empresas com CNPJ alfanumérico em situação inapta; a abertura deve ser recusada" -o inapta.yaml
```

**Funciona sem IA.** Sem configuração nenhuma, regras leem os fatos da descrição; é
instantâneo, offline e sem dependências. Com um modelo configurado (local com Ollama, ou por
API), paráfrases que as regras não preveem passam a ser entendidas:

| | Campos corretos* | Tempo por cenário | O que precisa |
|---|---|---|---|
| Só regras (padrão) | ~84% | instantâneo | nada |
| Regras + `ibm/granite4:micro` | ~89% | ~3 s | Ollama + 2,1 GB |
| **Regras + `ibm/granite4:tiny-h`** | **~93%** | ~3,6 s | Ollama + 4,2 GB |

\*Média nos 32 casos de validação, medida num MacBook com Apple Silicon. Detalhes em
[Avaliando um modelo](#avaliando-um-modelo).

> A IA é **opcional**: não há dependências extras, as chamadas usam só a biblioteca padrão do
> Python e só acontecem quando um provedor está configurado.

## Como funciona

A geração é **híbrida**: regras para o que está escrito literalmente, modelo para o que exige
interpretação.

```
descrição ─┬─► regras: fatos literais ("inapta", "alfanumérico", "MEI", "dígito errado"...) ──┐
           │                                                                                 ├─► plano ─► valida ─► YAML
           └─► modelo: JSON com todos os campos obrigatórios (schema PF ou PJ) ──────────────┘
```

1. **Tipo de cliente.** PF ou PJ é decidido pelas palavras da descrição ("empresa", "MEI",
   "CPF", "40 anos"...). Quando nenhuma palavra deixa claro ("padaria", "startup"), o modelo
   decide numa chamada curta. Depois, o modelo recebe um schema só com os campos daquele tipo.
2. **Pistas literais.** Regras extraem do texto os fatos escritos com todas as letras:
   situação cadastral, formato do CNPJ, porte, idades, quantidade, produtos e decisão.
3. **Modelo.** Ele preenche **todos** os campos, com o valor `nao_informado` disponível, e os
   fatos vêm antes da decisão. O schema vai para o provedor, que restringe a geração a ele:
   no Ollama pelo campo `format`, na Anthropic por *tool use* e nas APIs compatíveis com OpenAI
   por `response_format`.
4. **Combinação.** Para os fatos vale a pista do texto, depois o modelo e depois o padrão.
   Para a decisão vale o que o texto diz, depois a convenção do catálogo para aqueles fatos
   (CPF de titular falecido é `RECUSADO`, DV inválido é `ERRO_VALIDACAO`...), depois o modelo.
   Uma exceção protege contra fatos inventados: se um fato que **só o modelo** viu leva a uma
   decisão diferente da que o próprio modelo deu, o fato é descartado (com aviso) e vale a
   decisão do modelo.
5. **Validação.** O cenário passa pelo mesmo validador do catálogo. Se o modelo devolver algo
   ilegível, o massa-br pede de novo (até 3 tentativas).

Princípios:

- **O modelo escreve só a especificação, nunca os dados.** CPFs, CNPJs, nomes e valores
  continuam vindo do gerador: sintéticos, com DV correto e reproduzíveis por semente.
- **Por que híbrido?** Na primeira avaliação com o Granite 4 Micro, o modelo entendia a
  descrição (o `id` e o `motivo` que ele escrevia estavam certos), mas pulava os campos
  opcionais: só 56% dos campos certos. As regras cobrem o literal, e o modelo cuida das
  paráfrases que nenhuma regra prevê.
- **Sempre revise.** O cenário gerado é um rascunho: confira o `resultado_esperado` antes de
  versionar. O arquivo sai com um comentário dizendo que foi gerado por IA e a tag `gerado-por-ia`.

## Configuração

Tudo por variáveis de ambiente (ou pelas opções `--provedor`, `--modelo` e `--url` do `massa-br criar`):

| Variável | Para quê | Padrão |
|---|---|---|
| `MASSA_BR_IA_PROVEDOR` | `regras` (sem IA), `ollama`, `anthropic` ou `openai` | `regras` |
| `MASSA_BR_IA_MODELO` | nome do modelo | `ibm/granite4:tiny-h` (Ollama), `claude-haiku-5-5` (Anthropic) |
| `MASSA_BR_IA_URL` | endereço da API | `http://localhost:11434` (Ollama), `https://api.anthropic.com`, `https://api.openai.com/v1` |
| `MASSA_BR_IA_CHAVE` | chave de API (tem prioridade) | `ANTHROPIC_API_KEY` ou `OPENAI_API_KEY` |
| `MASSA_BR_IA_TIMEOUT` | tempo máximo por chamada, em segundos | `180` |

Confira a configuração sem gastar nada: `massa-br criar --status`.

### Local, com Ollama (gratuito)

Nada sai da sua máquina.

```bash
# 1. Instale o Ollama: https://ollama.com (Windows, macOS e Linux)
# 2. Baixe um modelo
ollama pull ibm/granite4:tiny-h
# 3. Use (tiny-h é o modelo padrão do provedor ollama)
export MASSA_BR_IA_PROVEDOR=ollama
massa-br criar "cliente PF de 17 anos tentando abrir conta, deve ser recusado"
```

| Modelo | Tamanho | Resultado medido |
|---|---|---|
| `ibm/granite4:tiny-h` | 7B no total, 1B ativo (MoE) · 4,2 GB | **Padrão.** ~93% dos campos; quase não inventa decisões |
| `ibm/granite4:micro` | 3B · 2,1 GB | Opção mais leve (`MASSA_BR_IA_MODELO=ibm/granite4:micro`). ~89%: acerta paráfrases, mas às vezes inventa decisões |
| qualquer outro do Ollama | | `MASSA_BR_IA_MODELO=qwen3:4b`, por exemplo; meça com o script de avaliação |

A família Granite 4 é da IBM, tem licença Apache 2.0 e foi treinada com foco em seguir
instruções e chamar ferramentas, o que combina com a tarefa de preencher um plano estruturado.

### API da Anthropic

```bash
export MASSA_BR_IA_PROVEDOR=anthropic
export ANTHROPIC_API_KEY=...            # https://console.anthropic.com
# opcional: export MASSA_BR_IA_MODELO=claude-sonnet-5-5
massa-br criar "empresa com sócio administrador de CPF cancelado; abertura pendente"
```

### Qualquer API compatível com OpenAI

Serve para OpenAI, Azure OpenAI, OpenRouter, Groq, vLLM, LM Studio, o próprio Ollama em `/v1`
e outros:

```bash
export MASSA_BR_IA_PROVEDOR=openai
export MASSA_BR_IA_URL=http://localhost:1234/v1   # LM Studio, por exemplo
export MASSA_BR_IA_MODELO=qwen3-4b
export OPENAI_API_KEY=...                         # se o servidor exigir
```

Se o servidor não aceitar `response_format` com `json_schema`, o massa-br tenta de novo
automaticamente com o modo JSON simples.

No Windows (PowerShell), use `$env:MASSA_BR_IA_PROVEDOR = "anthropic"` no lugar de `export`.

## No Studio

Configure as variáveis antes de iniciar o Studio. Na aba **Editor de cenários**, o campo
**Descrever em português** mostra o provedor ativo; o cenário gerado vai para o editor, onde
você valida e testa contra a API de exemplo. Sem IA configurada, o campo explica como ativar e
todo o resto do Studio funciona igual.

## Na biblioteca

```python
from massa_br import ia

resultado = ia.criar_cenario(
    "MEI com CNPJ alfanumérico e empréstimo em atraso pedindo novo crédito",
    ia.ConfigIA(provedor="ollama"),  # modelo padrão: ibm/granite4:tiny-h
)
print(resultado.yaml)  # cenário pronto para salvar
print(resultado.avisos)  # campos ignorados, se houver
```

## Avaliando um modelo

`scripts/avaliar_ia.py` mede quantos cenários saem válidos e quantos campos foram acertados,
em dois conjuntos de casos:

| Conjunto | Arquivo | Uso |
|---|---|---|
| desenvolvimento | `scripts/avaliacao_ia.yaml` (30 casos) | ajustar prompt e regras |
| **validação** | `scripts/avaliacao_ia_validacao.yaml` (16 casos) | **só medir**: frases novas, nunca usadas para ajustar |

```bash
python scripts/avaliar_ia.py --sem-modelo                      # linha de base: só as regras
python scripts/avaliar_ia.py                                   # regras + Ollama/Granite 4 Micro
python scripts/avaliar_ia.py --modelo ibm/granite4:1b --json resultado.json
python scripts/avaliar_ia.py --provedor anthropic
```

A pergunta que importa é **quanto o modelo acrescenta às regras no conjunto de validação**.

### Histórico de medições (campos corretos)

| Data | Versão | Conjunto | Só regras | Regras + `granite4:micro` |
|---|---|---|---|---|
| 17/12/2026 | 1ª, só modelo | desenvolvimento | — | 56% (modelo sozinho) |
| 17/12/2026 | híbrida | validação v1 (16) | 82% | **92%** · mediana 3,0 s |
| 17/12/2026 | híbrida + tipo pelo modelo + fatos só do modelo | validação v2 (16) | 85% | 85% · mediana 3,1 s |

| Data | Modelo | Validação v2 | Validação v1 (histórico) |
|---|---|---|---|
| 17/12/2026 | `ibm/granite4:tiny-h` | **91%** (12/16 perfeitos) · 3,6 s | 95% (14/16) |

**Leitura:** com o `granite4:micro` (3B), o ganho sobre as regras é pequeno (somando v1 e v2,
cerca de 84% só com regras e 89% com o modelo, numa amostra em que 1 caso vale cerca de 4
pontos): ele acerta paráfrases que as regras não cobrem ("o DV não confere"), mas também
inventa decisões ("aposentados com CPF regular" → RECUSADO). O `granite4:tiny-h` chega a
cerca de 93% e parou de inventar essas decisões; seus erros restantes vêm da escolha entre
pessoa e empresa quando o texto não deixa claro ("político (PEP)" virou PJ).

A validação v1 revelou dois problemas de arquitetura (tipo de cliente sem chance de correção
e fato inventado pelo modelo virando decisão). Depois da correção ela deixou de ser neutra, e
por isso a v2 foi escrita **antes** das correções (veja o histórico do git).

Achou uma descrição que erra? Adicione o caso em `scripts/avaliacao_ia.yaml` (desenvolvimento)
e abra um pull request. Para manter a validação honesta, escreva casos novos de validação sem
olhar as regras e não ajuste nada a partir deles.

## Privacidade

- Com o Ollama, nada sai da sua máquina.
- Com uma API, só a **descrição** e as instruções vão para o provedor. Nunca coloque dados
  reais (CPF, nomes, contas) na descrição: ela deve falar da situação, não de pessoas.
- Nenhuma chave de API é gravada pelo massa-br.
