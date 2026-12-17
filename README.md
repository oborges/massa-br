# massa-br

[![CI](https://github.com/oborges/massa-br/actions/workflows/ci.yml/badge.svg)](https://github.com/oborges/massa-br/actions/workflows/ci.yml)
[![Licença: MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)

**Massa de teste sintética para o domínio bancário brasileiro.** Descreva o cenário em YAML
("empresa com CNPJ alfanumérico e sócio com CPF suspenso") e receba clientes, contas,
produtos e eventos coerentes entre si, com o resultado esperado do teste, em JSON, CSV ou SQL.

*[English version](README.en.md)*

```console
$ massa-br gerar pj-cnpj-alfanumerico-sucesso -n 3 --seed 42 -f sql -o massa.sql
gravado massa.sql (3 registros)
```

## Por que

Copiar a base de produção para testar é lento, arriscado (LGPD) e raramente cobre os casos
que importam: CPF de titular falecido, sócio irregular, conta bloqueada por fraude, limite
estourado. E tem cenário que nem existe em produção ainda: até julho de 2026 não havia
nenhum CNPJ com letras para testar.

O `massa-br` segue a estratégia **Synthetic First**:

1. **Dados sintéticos** por padrão: nada real, gerado sob demanda.
2. **Dados mascarados** quando for preciso a representatividade da produção (no roadmap).
3. **Dados de produção** só em situações justificadas, e fora daqui.

E trata a massa de teste como ativo: cenários versionados no Git, revisados em pull request,
reproduzíveis por semente e gerados no próprio pipeline.

## Experimente no navegador: massa-br Studio

A pasta [`studio/`](studio/) traz um app web local para explorar o projeto sem escrever
código. Com ele você:

- gera massa e a inspeciona registro a registro;
- escreve e valida cenários num editor;
- vê o cálculo do CNPJ alfanumérico passo a passo;
- roda o catálogo inteiro contra uma **API de abertura de conta de exemplo**, que tem
  versões com defeitos de propósito, ou contra **a sua própria API**.

Um **roteiro guiado** com 9 casos de uso conduz a exploração.

| Sistema | Como iniciar |
|---|---|
| Windows | duplo clique em `studio\iniciar.bat` |
| macOS | duplo clique em `studio/iniciar.command`, ou `./studio/iniciar.sh` |
| Linux | `./studio/iniciar.sh` |
| Docker | `docker build -f studio/Dockerfile -t massa-br-studio . && docker run --rm -p 8765:8765 massa-br-studio` |

Só é preciso ter Python 3.10+; o resto é instalado automaticamente na primeira vez. Depois
é só abrir <http://127.0.0.1:8765>. **Guia completo: [studio/README.md](studio/README.md).**

## Instalação

```bash
pip install git+https://github.com/oborges/massa-br
# ou, para desenvolver:
git clone https://github.com/oborges/massa-br && cd massa-br && pip install -e ".[dev]"
```

Requer Python 3.10+. Dependências: `faker` e `pyyaml`.

## Uso rápido

```bash
massa-br listar                                  # catálogo de cenários
massa-br listar --tag cnpj-alfanumerico          # filtra por tag
massa-br mostrar pj-socio-cpf-irregular          # vê o cenário com a herança resolvida

massa-br gerar pf-pep -n 5 --seed 7              # JSON na saída padrão
massa-br gerar --tag pj -f csv -o massa/         # um CSV por tabela
massa-br gerar --todos -f sql -o massa.sql       # todo o catálogo em SQL

massa-br cnpj -n 3 --formatado                   # CNPJs alfanuméricos avulsos
massa-br cnpj --numerico --filial                # numérico, de filial
massa-br cpf --invalido                          # CPF com DV errado (teste negativo)
massa-br checar 12.ABC.345/01DE-35 529.982.247-25

# opcional: descreva em português e um modelo de IA cria o cenário
massa-br criar "3 empresas com CNPJ alfanumérico em situação inapta, recusadas" -o inapta.yaml
```

Use `--seed` e `--data-referencia AAAA-MM-DD` para gerar **exatamente** a mesma massa em
qualquer máquina. Isso torna testes com datas (idade, tempo de empresa) determinísticos.

## Catálogo

| Cenário | Decisão esperada | O que testa |
|---|---|---|
| `pf-abertura-conta-sucesso` | APROVADO | Caminho feliz PF |
| `pf-idade-limite-18` | APROVADO | Borda: completou 18 anos |
| `pf-menor-de-idade` | RECUSADO | Menor sem responsável |
| `pf-cpf-dv-invalido` | ERRO_VALIDACAO | DV do CPF inválido |
| `pf-cpf-situacao-irregular` | RECUSADO | CPF suspenso, cancelado, nulo… |
| `pf-titular-falecido` | RECUSADO | CPF de titular falecido |
| `pf-pep` | EM_ANALISE | Pessoa exposta politicamente |
| `pf-conta-bloqueada-suspeita-fraude` | RECUSADO | Conta bloqueada + eventos de fraude |
| `pf-limite-cartao-excedido` | RECUSADO | Cartão acima do limite |
| `pf-emprestimo-em-atraso` | RECUSADO | Inadimplência |
| `pj-cnpj-alfanumerico-sucesso` | APROVADO | Caminho feliz PJ com CNPJ alfanumérico |
| `pj-cnpj-numerico-regressao` | APROVADO | O formato antigo continua funcionando |
| `pj-cnpj-alfanumerico-dv-invalido` | ERRO_VALIDACAO | DV do CNPJ alfanumérico inválido |
| `pj-cnpj-alfanumerico-filial` | APROVADO | Ordem de estabelecimento com letras |
| `pj-mei-conta-pagamento` | APROVADO | MEI com conta de pagamento |
| `pj-situacao-inapta` | RECUSADO | CNPJ inapto, suspenso ou baixado |
| `pj-socio-cpf-irregular` | PENDENTE | Sócio administrador com CPF suspenso |
| `pj-empresa-recem-aberta` | EM_ANALISE | Crédito para empresa sem histórico |

> As decisões esperadas são **exemplos ilustrativos**, não regras regulatórias. Ajuste
> `resultado_esperado` à política do seu produto (herdando o cenário, veja abaixo).

## Escrevendo cenários

```yaml
id: pj-alfanumerico-cartao-excedido
nome: Empresa com CNPJ alfanumérico e cartão corporativo acima do limite
tags: [pj, cnpj-alfanumerico, cartao, excecao]
herda: pj-cnpj-alfanumerico-sucesso   # reaproveita tudo e sobrescreve só o que muda
cliente:
  porte: EPP
  segmento: EMPRESAS                  # campos extras vão para o registro como estão
produtos:
  - tipo: cartao_credito
    limite: 20000
    utilizado: {min: 20500, max: 26000}
resultado_esperado:
  decisao: RECUSADO
  motivo: LIMITE_EXCEDIDO
```

```bash
massa-br validar meus-cenarios/*.yaml
massa-br gerar meus-cenarios/pj-alfanumerico-cartao-excedido.yaml -n 10
massa-br gerar pj-alfanumerico-cartao-excedido -d meus-cenarios/   # pelo id
```

**Valores** podem ser fixos (`porte: EPP`), sorteados de uma lista (`porte: [ME, EPP]`) ou
uma faixa (`limite: {min: 1000, max: 5000}`, com `casas: 2` para decimais).

**Herança:** `herda` faz merge profundo; mapeamentos são mesclados, listas são substituídas.

**Autocomplete e validação no editor:** o formato tem um [JSON Schema](schema/cenario.schema.json).
No VS Code, com a extensão YAML da Red Hat, coloque na primeira linha do cenário:

```yaml
# yaml-language-server: $schema=https://raw.githubusercontent.com/oborges/massa-br/main/schema/cenario.schema.json
```

<details>
<summary><b>Referência de campos</b></summary>

| Bloco | Campos |
|---|---|
| `cliente` (PF) | `tipo: PF`, `nome`, `idade`, `cpf` (`valido`/`invalido`), `situacao_cpf` (REGULAR, SUSPENSA, PENDENTE_REGULARIZACAO, CANCELADA, NULA, TITULAR_FALECIDO), `renda_mensal`, `pep`, `estado_civil`, `profissao` |
| `cliente` (PJ) | `tipo: PJ`, `cnpj` (`alfanumerico`/`numerico`/`qualquer` ou `{formato, valido, filial, ordem}`), `porte` (MEI, ME, EPP, DEMAIS), `situacao_cadastral` (ATIVA, SUSPENSA, INAPTA, BAIXADA, NULA), `idade_empresa_anos`, `capital_social`, `faturamento_anual`, `cnae`, `socios` (número ou lista de especificações de PF, com `administrador` e `participacao_percentual`) |
| `conta` | `tipo` (corrente, poupanca, pagamento), `status`, `motivo_bloqueio`, `saldo`, `limite_cheque_especial`, `agencia`. Omitida = conta corrente padrão; `conta: false` = sem conta |
| `produtos[]` | `cartao_credito` (`limite`, `utilizado`, `bandeira`, `status`), `emprestimo` (`modalidade`, `valor_contratado`, `parcelas`, `parcelas_pagas`, `parcelas_em_atraso`, `taxa_mensal_percentual`), `investimento` (`ativo`, `valor_aplicado`), `chave_pix` (`tipo_chave`). Outros tipos são aceitos com campos livres |
| `eventos[]` | `tipo` obrigatório, `dias_atras` e quaisquer campos livres (canal, valor…) |
| `resultado_esperado` | `decisao` (APROVADO, RECUSADO, PENDENTE, EM_ANALISE, ERRO_VALIDACAO), `motivo` e campos livres |

</details>

## Cenários em linguagem natural (IA opcional)

Em vez de escrever o YAML, descreva a situação em português:

```bash
massa-br criar "MEI com CNPJ alfanumérico e empréstimo em atraso pedindo novo crédito" -o mei-atraso.yaml
```

Um modelo de linguagem preenche um plano simples e o massa-br converte e valida o cenário.
**O modelo escreve só a especificação, nunca os dados.** Funciona com:

- **Ollama, local e gratuito** (padrão): o modelo é `ibm/granite4:micro`, com cerca de 2 GB, e nada sai da sua máquina;
- **API da Anthropic**;
- **qualquer API compatível com OpenAI**, como OpenAI, Azure, vLLM, LM Studio e OpenRouter.

É **totalmente opcional**: não adiciona dependências, e sem configuração todo o resto funciona
igual. Configuração, modelos recomendados e avaliação: **[docs/ia.md](docs/ia.md)**.

## Formatos de saída

| Formato | Uso |
|---|---|
| `json` / `jsonl` | Registros aninhados: ideal para testes de API e fixtures |
| `csv` | Uma tabela por arquivo: `casos_teste`, `clientes`, `socios`, `contas`, `produtos`, `eventos` |
| `sql` | `CREATE TABLE IF NOT EXISTS` + `INSERT` (PostgreSQL e SQLite) |

A tabela `casos_teste` liga cada registro ao cenário e à decisão esperada, para você
escrever asserções direto contra ela.

## Como biblioteca

```python
from datetime import date
import massa_br

registros = massa_br.gerar("pj-socio-cpf-irregular", quantidade=10, seed=42, data_referencia=date(2026, 12, 17))

for r in registros:
    resposta = minha_api.abrir_conta(r["cliente"])
    assert resposta.decisao == r["resultado_esperado"]["decisao"]

massa_br.validar_cnpj("12.ABC.345/01DE-35")  # True
massa_br.gerar_cnpj(alfanumerico=True)  # ex.: '84G7VSUO000128'
```

Exemplo com pytest, um caso de teste por cenário:

```python
import pytest, massa_br


@pytest.mark.parametrize("cenario", [c.id for c in massa_br.catalogo(tag="abertura-conta")])
def test_abertura_de_conta(cenario):
    for r in massa_br.gerar(cenario, quantidade=5, seed=1):
        assert minha_api.abrir_conta(r["cliente"]).decisao == r["resultado_esperado"]["decisao"]
```

## No pipeline (GitHub Actions)

```yaml
- uses: oborges/massa-br@v0.1.0
  with:
    tag: cnpj-alfanumerico        # ou: cenarios: "pf-pep pj-situacao-inapta"
    diretorio: testes/cenarios    # cenários próprios do seu repositório (opcional)
    quantidade: "20"
    formato: sql
    saida: massa/massa.sql
- run: psql "$DATABASE_URL" -f massa/massa.sql
```

## CNPJ alfanumérico

Desde julho de 2026 (IN RFB nº 2.229/2024), as 12 primeiras posições do CNPJ aceitam
letras maiúsculas A–Z; os 2 dígitos verificadores continuam numéricos. O cálculo segue o
módulo 11, com cada caractere valendo seu código ASCII menos 48 (`'0'`→0 … `'9'`→9,
`'A'`→17 … `'Z'`→42). Pesos do 1º DV: `5 4 3 2 9 8 7 6 5 4 3 2`; do 2º DV:
`6 5 4 3 2 9 8 7 6 5 4 3 2`; resto < 2 → DV 0, senão 11 − resto.

O exemplo oficial da Receita (`12.ABC.345/01DE-35`) faz parte dos testes. CNPJs
alfanuméricos gerados recebem data de abertura a partir de 01/07/2026.

## Avisos importantes

- **Colisão com dados reais.** Um CPF ou CNPJ com DV válido gerado ao acaso *pode* pertencer
  a uma pessoa ou empresa real. Por isso todo registro sai com `"_sintetico": true`,
  e-mails usam o domínio reservado `.test` e cartões têm só os 4 últimos dígitos.
  **Nunca use esta massa fora de ambientes de teste.**
- **Regras de negócio são ilustrativas.** Decisões e motivos do catálogo não representam a
  política de nenhuma instituição.
- O dígito da conta usa um módulo 11 genérico; cada banco tem a sua regra.

## Roadmap

- [x] **Cenário em linguagem natural** (opcional): Ollama local, Anthropic ou API compatível com OpenAI
- [ ] **Mascaramento LGPD** de extrações de produção, preservando formato, DV e consistência
  entre tabelas
- [ ] Provider para o Faker (`fake.cnpj_alfanumerico()`)
- [ ] Mais domínios: seguros, cartões (transações), Open Finance
- [ ] Publicação no PyPI

## Contribuindo

Contribuições são bem-vindas, principalmente **novos cenários**. Veja o
[CONTRIBUTING.md](CONTRIBUTING.md).

## Licença

[MIT](LICENSE). Este é um projeto pessoal e independente, sem vínculo com nenhuma
instituição financeira ou empregador.
