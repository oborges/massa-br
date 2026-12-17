# Contribuindo com o massa-br

Obrigado pelo interesse! A forma mais útil de contribuir é **adicionar cenários** que você
já precisou testar e não encontrou no catálogo.

## Preparando o ambiente

```bash
git clone https://github.com/oborges/massa-br && cd massa-br
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Adicionando um cenário ao catálogo

1. Crie `src/massa_br/catalogo/<id>.yaml`. O nome do arquivo deve ser igual ao `id`.
2. Use o prefixo `pf-` ou `pj-` e prefira **herdar** de um cenário base
   (`pf-abertura-conta-sucesso` ou `pj-cnpj-alfanumerico-sucesso`), mudando só o necessário.
3. Preencha `nome`, `tags` e `resultado_esperado` (`decisao` e `motivo`). Se o cenário
   não for óbvio, explique em `descricao` o que ele testa.
4. Rode `massa-br validar src/massa_br/catalogo/<id>.yaml` e `pytest`. Todo cenário do
   catálogo é gerado automaticamente nos testes.
5. Adicione uma linha na tabela do catálogo no `README.md`.

**Tags usadas no catálogo:** `pf`, `pj`, `mei`, `abertura-conta`, `sucesso`, `excecao`,
`borda`, `validacao-entrada`, `regressao`, `cnpj-alfanumerico`, `cnpj-numerico`,
`receita-federal`, `fraude`, `compliance`, `pld`, `credito`, `inadimplencia`, `cartao`,
`limite`, `socios`, `filial`, `conta`.

## Regras do projeto

- **Nada de dados reais.** Nunca inclua CPF, CNPJ, nomes, contas ou qualquer dado de
  produção, nem "para exemplo". Pull requests com dados reais serão fechados.
- **Nada proprietário.** Não traga regras, nomes de sistemas, códigos ou documentos internos
  de empresas. Os cenários descrevem situações genéricas do mercado.
- Regras de negócio no `resultado_esperado` são ilustrativas. Quando citar uma norma
  (Receita Federal, Banco Central), coloque a referência na `descricao`.
- Código: `ruff check .` e `ruff format .` precisam passar. Novas funcionalidades vêm com
  testes.

## Commits e pull requests

Mensagens curtas no imperativo (`adiciona cenário pj-cnpj-baixado-com-conta-ativa`).
Um assunto por pull request.
