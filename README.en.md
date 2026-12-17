# massa-br

*[Versão em português](README.md)*

**Synthetic test data for Brazilian banking.** Describe a test scenario in YAML ("a company
with an alphanumeric CNPJ whose managing partner has a suspended CPF") and get customers,
accounts, products and events that are consistent with each other, plus the expected test
outcome, as JSON, CSV or SQL.

("Massa de teste" is the Brazilian Portuguese term for a test data set.)

```console
$ pip install git+https://github.com/oborges/massa-br
$ massa-br gerar pj-cnpj-alfanumerico-sucesso -n 3 --seed 42 -f sql -o massa.sql
```

## Why

Copying production databases into test environments is slow, risky under LGPD (Brazil's
data protection law) and rarely covers the cases that matter: deceased CPF holders,
irregular partners, accounts blocked for fraud, exceeded credit limits. Some cases don't
exist in production at all: before July 2026 there was no CNPJ with letters to test against.

`massa-br` follows a **Synthetic First** strategy (synthetic by default, masked production
data only when needed, raw production data only when justified) and treats test data as
an asset: scenarios are versioned in Git, reviewed in pull requests, reproducible by seed
and generated inside the pipeline.

## Features

- **CPF and CNPJ**, including the new **alphanumeric CNPJ** (Receita Federal normative
  instruction IN RFB 2.229/2024, in force since July 2026): generation, validation and
  formatting, tested against the official example `12.ABC.345/01DE-35`.
- **18 built-in scenarios** for account opening (PF/individuals and PJ/companies): happy
  paths, edge cases, irregular tax status, PEP, fraud, defaults, invalid check digits.
- **Declarative YAML scenarios** with inheritance (`herda:`), random choices and ranges.
- **Relational output**: `casos_teste` (test cases + expected outcome), `clientes`,
  `socios`, `contas`, `produtos`, `eventos`, linked by ids.
- **Deterministic**: same `--seed` + `--data-referencia` = identical data on any machine.
- **CLI, Python library and GitHub Action.**

## Quick start

```bash
massa-br listar                                  # list scenarios
massa-br gerar pf-pep -n 5 --seed 7              # JSON to stdout
massa-br gerar --tag pj -f csv -o massa/         # one CSV per table
massa-br cnpj -n 3 --formatado                   # standalone alphanumeric CNPJs
massa-br checar 12.ABC.345/01DE-35               # validate CPF/CNPJ
```

```python
import massa_br

for r in massa_br.gerar("pj-socio-cpf-irregular", quantidade=10, seed=42):
    assert my_api.open_account(r["cliente"]).decision == r["resultado_esperado"]["decisao"]
```

```yaml
# GitHub Actions
- uses: oborges/massa-br@v0.1.0
  with:
    tag: cnpj-alfanumerico
    formato: sql
    saida: massa/massa.sql
```

Field names, scenario ids and the CLI are in Portuguese because the domain (CPF, CNPJ,
Receita Federal rules) is Brazilian. See the [Portuguese README](README.md) for the full
scenario catalog and field reference.

## Try it in the browser: massa-br Studio

The [`studio/`](studio/) folder holds a local web app with a guided tour (8 use cases), a
scenario editor, a step-by-step alphanumeric CNPJ check-digit explainer and a test runner
that sends the whole catalog to a sample account-opening API (with deliberately buggy
versions) or to your own API. It runs on Windows (`studio\iniciar.bat`), macOS
(`studio/iniciar.command` or `./studio/iniciar.sh`), Linux (`./studio/iniciar.sh`) and
Docker, needing only Python 3.10+. See [studio/README.md](studio/README.md) (Portuguese).

## Important

- A randomly generated CPF/CNPJ with valid check digits **may belong to a real person or
  company**. Every record is flagged `"_sintetico": true`, e-mails use the reserved `.test`
  TLD and cards only carry their last 4 digits. **Use only in test environments.**
- Expected decisions in the catalog are **illustrative**, not regulatory rules.

## Natural-language scenarios (optional)

`massa-br criar "3 companies with alphanumeric CNPJ, inactive at Receita, must be rejected"` asks a
language model to fill a small, enum-constrained plan, which massa-br converts and validates
into a scenario. The model writes the spec, never the data. It runs locally with Ollama
(default `ibm/granite4:tiny-h`, 4.2 GB; `ibm/granite4:micro` is the lighter option), or with the Anthropic API or any OpenAI-compatible API.
Fully optional, with no extra dependencies. See [docs/ia.md](docs/ia.md) (Portuguese).

## Roadmap

LGPD-aware
masking of production extracts; a Faker provider; more domains (insurance, card
transactions, Open Finance); PyPI release.

## License

[MIT](LICENSE). Personal, independent project, not affiliated with any financial
institution or employer.
