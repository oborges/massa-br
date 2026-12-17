# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/);
versionamento [SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

### Adicionado
- **Cenários em linguagem natural:** `massa-br criar "descrição"` e campo "Descrever em
  português" no Studio. Sem configuração, usa só regras (offline, sem dependências). IA
  opcional com Ollama (recomendado `ibm/granite4:tiny-h`), Anthropic e APIs compatíveis com
  OpenAI, sem dependências extras. O modelo preenche um schema; o massa-br combina com as
  regras, valida e pede correção quando necessário.
- Geração híbrida: regras extraem fatos literais da descrição, o modelo preenche um schema
  por tipo de cliente com todos os campos obrigatórios, e a decisão segue o texto ou as
  convenções do catálogo.
- `scripts/avaliar_ia.py` com conjuntos de desenvolvimento (30 casos) e validação (16 casos)
  e o modo `--sem-modelo` como linha de base.
- JSON Schema dos cenários (`schema/cenario.schema.json` e `massa-br schema`) para
  autocomplete e validação em editores.
- Roteiro guiado do Studio: caso 9, cenário em linguagem natural.

### Alterado
- O CI cancela execuções antigas da mesma branch.

## [0.1.0] - 2026-12-17

### Adicionado
- Geração e validação de CPF e CNPJ, incluindo o CNPJ alfanumérico (IN RFB nº 2.229/2024).
- Geradores de pessoa física, pessoa jurídica com quadro societário, conta, cartão de
  crédito, empréstimo, investimento, chave Pix e eventos.
- Cenários declarativos em YAML com herança, sorteio e faixas de valores.
- Catálogo com 18 cenários de abertura de conta PF e PJ.
- Exportação para JSON, JSON Lines, CSV e SQL.
- CLI `massa-br` e GitHub Action composta.
- `carregar_yaml()` para carregar cenários a partir de texto.
- massa-br Studio (`studio/`): app web local com roteiro guiado, editor de cenários,
  explicação do DV do CNPJ e execução do catálogo contra uma API de exemplo ou própria.
  Launcher multiplataforma (Windows, macOS e Linux) e imagem Docker.
