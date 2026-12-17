# Cenários em linguagem natural (IA opcional)

Descreva o cenário em português e um modelo de linguagem cria o YAML para você:

```console
$ massa-br criar "3 empresas com CNPJ alfanumérico em situação inapta; a abertura deve ser recusada" -o inapta.yaml
• Gerando com ollama · ibm/granite4:micro · http://localhost:11434…
• Cenário válido em 4.2s (1 tentativa(s)). Revise antes de usar.
gravado inapta.yaml
```

> **É opcional.** Nada aqui é necessário para usar o massa-br. Não há dependências extras: as
> chamadas usam só a biblioteca padrão do Python e acontecem apenas quando você roda
> `massa-br criar` ou usa o campo "Descrever em português" no Studio.

## Como funciona

```
descrição ──► modelo preenche um PLANO ──► massa-br converte ──► valida ──► cenário YAML
   (você)        (JSON com listas            (código                  │
                  fechadas de valores)        determinístico)         └─ se houver erro, volta para o
                                                                         modelo corrigir (até 3 tentativas)
```

- **O modelo escreve só a especificação, nunca os dados.** CPFs, CNPJs, nomes e valores
  continuam vindo do gerador: sintéticos, com DV correto e reproduzíveis por semente.
- **Feito para modelos pequenos.** Em vez de pedir o YAML completo, o massa-br pede um plano
  raso, com valores restritos a listas fechadas (`situacao_cpf: SUSPENSA`, `cnpj_formato:
  alfanumerico`) e flags simples (`limite_excedido: true`). O schema do plano vai para o
  provedor, que restringe a geração a ele: no Ollama pelo campo `format`, na Anthropic por
  *tool use* e nas APIs compatíveis com OpenAI por `response_format`.
- **Sempre revise.** O cenário gerado é um rascunho: confira o `resultado_esperado` antes de
  versionar. O arquivo sai com um comentário dizendo que foi gerado por IA e a tag `gerado-por-ia`.

## Configuração

Tudo por variáveis de ambiente (ou pelas opções `--provedor`, `--modelo` e `--url` do `massa-br criar`):

| Variável | Para quê | Padrão |
|---|---|---|
| `MASSA_BR_IA_PROVEDOR` | `ollama`, `anthropic` ou `openai` | `ollama` |
| `MASSA_BR_IA_MODELO` | nome do modelo | `ibm/granite4:micro` (Ollama), `claude-haiku-5-5` (Anthropic) |
| `MASSA_BR_IA_URL` | endereço da API | `http://localhost:11434` (Ollama), `https://api.anthropic.com`, `https://api.openai.com/v1` |
| `MASSA_BR_IA_CHAVE` | chave de API (tem prioridade) | `ANTHROPIC_API_KEY` ou `OPENAI_API_KEY` |
| `MASSA_BR_IA_TIMEOUT` | tempo máximo por chamada, em segundos | `180` |

Confira a configuração sem gastar nada: `massa-br criar --status`.

### Local, com Ollama (padrão, gratuito)

Nada sai da sua máquina.

```bash
# 1. Instale o Ollama: https://ollama.com (Windows, macOS e Linux)
# 2. Baixe o modelo
ollama pull ibm/granite4:micro
# 3. Use
massa-br criar "cliente PF de 17 anos tentando abrir conta, deve ser recusado"
```

| Modelo | Tamanho | Quando usar |
|---|---|---|
| `ibm/granite4:micro` | 3B · cerca de 2 GB (Q4_K_M) | **Padrão.** Bom equilíbrio para notebooks comuns, mesmo sem GPU |
| `ibm/granite4:1b` | 1B | Máquinas modestas; espere mais tentativas de correção |
| `ibm/granite4:tiny-h` | 7B total, 1B ativo (MoE) | Se tiver memória sobrando e quiser mais qualidade |
| qualquer outro do Ollama | | `MASSA_BR_IA_MODELO=qwen3:4b`, por exemplo |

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
    ia.ConfigIA(provedor="ollama", modelo="ibm/granite4:micro"),
)
print(resultado.yaml)  # cenário pronto para salvar
print(resultado.avisos)  # campos ignorados, se houver
```

## Avaliando um modelo

`scripts/avaliar_ia.py` roda 30 descrições (`scripts/avaliacao_ia.yaml`) e mede quantos
cenários saem válidos e quantos campos o modelo acertou:

```bash
python scripts/avaliar_ia.py                                   # Ollama + Granite 4 Micro
python scripts/avaliar_ia.py --modelo ibm/granite4:1b
python scripts/avaliar_ia.py --provedor anthropic --casos 10
```

Achou uma descrição que o modelo erra? Adicione o caso em `scripts/avaliacao_ia.yaml` e abra
um pull request: é assim que o prompt melhora.

## Privacidade

- Com o Ollama, nada sai da sua máquina.
- Com uma API, só a **descrição** e as instruções vão para o provedor. Nunca coloque dados
  reais (CPF, nomes, contas) na descrição: ela deve falar da situação, não de pessoas.
- Nenhuma chave de API é gravada pelo massa-br.
