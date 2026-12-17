# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/);
versionamento [SemVer](https://semver.org/lang/pt-BR/).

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
