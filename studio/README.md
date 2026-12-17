# massa-br Studio

App web local para explorar o **massa-br** sem escrever código: gerar massa de teste,
escrever cenários, entender o CNPJ alfanumérico e rodar o catálogo inteiro contra uma API.
Funciona em **Windows, macOS e Linux** e roda só na sua máquina, em `http://127.0.0.1:8765`.

- [Requisitos](#requisitos)
- [Como iniciar](#como-iniciar)
- [O que tem no Studio](#o-que-tem-no-studio)
- [Roteiro guiado](#roteiro-guiado)
- [Testando a sua própria API](#testando-a-sua-própria-api)
- [API do Studio](#api-do-studio)
- [Problemas comuns](#problemas-comuns)

## Requisitos

- **Python 3.10 ou mais novo**: é a única coisa a instalar. O launcher cria um ambiente
  virtual isolado (`.venv/` na raiz do repositório) e instala o resto sozinho.
- Internet **na primeira execução**, para baixar as dependências do PyPI
  (`faker`, `pyyaml`, `fastapi`, `uvicorn`).

| Sistema | Como instalar o Python |
|---|---|
| Windows | [python.org/downloads](https://www.python.org/downloads/) (marque **“Add python.exe to PATH”**) ou `winget install Python.Python.3.12` |
| macOS | `brew install python@3.12` ou [python.org/downloads](https://www.python.org/downloads/) |
| Linux | `sudo apt install python3 python3-venv` (Debian/Ubuntu) · `sudo dnf install python3` (Fedora) |

Prefere não instalar Python? Use o [Docker](#docker).

## Como iniciar

Clone o repositório (ou baixe o ZIP pelo GitHub) e escolha o jeito do seu sistema. Todos
fazem a mesma coisa: preparam o ambiente na primeira vez, sobem o servidor e abrem o navegador.

### Windows

Dê **duplo clique** em `studio\iniciar.bat`. Ou, no Prompt de Comando / PowerShell, na raiz do repositório:

```bat
studio\iniciar.bat
```

### macOS

Dê **duplo clique** em `studio/iniciar.command` no Finder. Ou, no Terminal, na raiz do repositório:

```bash
./studio/iniciar.sh
```

### Linux

No terminal, na raiz do repositório:

```bash
./studio/iniciar.sh
```

### Qualquer sistema (direto pelo Python)

Os atalhos acima só localizam o Python certo e chamam o mesmo script:

```bash
python studio/iniciar.py          # Windows: py studio\iniciar.py
```

### Docker

Na raiz do repositório:

```bash
docker build -f studio/Dockerfile -t massa-br-studio .
docker run --rm -p 8765:8765 massa-br-studio
```

Depois abra <http://127.0.0.1:8765>. Funciona igual com Podman (`podman build` / `podman run`).

### Opções

| Opção | Para quê |
|---|---|
| `--porta 9000` | Usa outra porta (também aceita a variável de ambiente `PORTA`) |
| `--sem-navegador` | Não abre o navegador automaticamente |
| `--reinstalar` | Reinstala as dependências (útil depois de atualizar o repositório) |
| `--verificar` | Instala, sobe, roda o catálogo e encerra: um teste rápido de que está tudo certo |

As opções valem para todos os atalhos, por exemplo `studio\iniciar.bat --porta 9000` ou
`./studio/iniciar.sh --sem-navegador`.

**Para parar:** `Ctrl+C` na janela do terminal. **Para remover tudo:** apague a pasta `.venv/`
na raiz do repositório.

## O que tem no Studio

| Aba | O que faz |
|---|---|
| **Roteiro guiado** | 9 casos de uso em sequência, cada um com um botão **Fazer agora** que abre a tela certa já preenchida. O progresso fica salvo no navegador |
| **Gerar massa** | Escolhe cenários do catálogo (com filtro por tag), gera e inspeciona cada registro em JSON. Mostra a *impressão digital* da massa e exporta para JSON, CSV (.zip) ou SQL |
| **Testar uma API** | Gera a massa, envia cada registro ao sistema sob teste e compara a resposta com o `resultado_esperado`. Mostra placar, cenários com falha e o registro de cada caso |
| **Editor de cenários** | Escreve um cenário em YAML (com `herda:`), valida, gera uma prévia e testa contra a API de exemplo. Traz três modelos prontos e, se houver IA configurada, cria o cenário a partir de uma descrição em português |
| **CPF e CNPJ** | Gera e valida documentos e mostra o cálculo do dígito verificador do CNPJ alfanumérico posição por posição |

### O sistema de exemplo

Para ter algo para testar, o Studio traz uma **API de abertura de conta fictícia**
([`sistema_exemplo.py`](sistema_exemplo.py)) em três versões:

| Versão | Comportamento | O que acontece no catálogo |
|---|---|---|
| Correta | Implementa as regras do catálogo | Tudo passa |
| Legado: só CNPJ numérico | Valida CNPJ com `^\d{14}$`, como um sistema não adaptado | Falham os cenários com CNPJ alfanumérico |
| Bug de maioridade | Usa `idade > 18` em vez de `idade >= 18` | Falha só `pf-idade-limite-18` |

As regras são ilustrativas e não representam a política de nenhuma instituição.

## Roteiro guiado

O roteiro está dentro do app (primeira aba). Um resumo do que cada caso ensina:

| # | Caso de uso | Onde | O que você aprende |
|---|---|---|---|
| 1 | Seu primeiro CNPJ alfanumérico | CPF e CNPJ | Letras valem ASCII − 48; o DV continua numérico e o algoritmo é o mesmo módulo 11 |
| 2 | Anatomia de uma massa | Gerar massa | Um registro é um caso de teste inteiro: cliente, sócios, conta, produtos e resultado esperado, todos coerentes |
| 3 | Mesma semente, mesma massa | Gerar massa | Semente + data de referência reproduzem a massa byte a byte; basta anotar no ticket do bug |
| 4 | O catálogo inteiro contra uma API | Testar uma API | Testar é comparar esperado × obtido; 90 casos em milissegundos |
| 5 | O sistema que não está pronto para o CNPJ alfanumérico | Testar uma API | A massa sintética acha o defeito antes de existir um cliente real com CNPJ de letras |
| 6 | O bug de borda que a produção esconde | Testar uma API | Casos de borda (18 anos recém-feitos) precisam ser fabricados; cópia de produção quase nunca os tem |
| 7 | Seu cenário revela uma regra que falta | Editor de cenários | Teste que falha pode ser um requisito que ninguém implementou, não um bug de código |
| 8 | Levar a massa para um banco de dados | Gerar massa | Exportar SQL e consultar `casos_teste`, `clientes`, `socios`… no SQLite ou PostgreSQL |
| 9 | Descreva o cenário em português | Editor de cenários | Regras (sem IA) ou um modelo opcional criam o cenário; você revisa e testa |

Para o caso 8, depois de baixar o `massa.sql`:

```bash
sqlite3 massa.db < massa.sql
sqlite3 massa.db "select cenario, decisao_esperada, count(*) from casos_teste group by 1, 2"
```

## Cenários em linguagem natural

O campo **Descrever em português**, no Editor, cria o cenário a partir de uma descrição. Sem
configuração, funciona só com regras. Para usar um modelo, configure antes de iniciar o Studio:

```bash
# local e gratuito
ollama pull ibm/granite4:tiny-h
MASSA_BR_IA_PROVEDOR=ollama ./studio/iniciar.sh     # usa o modelo padrão, ibm/granite4:tiny-h

# ou uma API
MASSA_BR_IA_PROVEDOR=anthropic ANTHROPIC_API_KEY=... ./studio/iniciar.sh
```

Todas as opções estão em [docs/ia.md](../docs/ia.md).

## Testando a sua própria API

Na aba **Testar uma API**, escolha **Minha própria API (URL)** e informe o endereço. Para
cada registro, o Studio faz:

```http
POST <sua URL>
Content-Type: application/json

{ "id": "...", "cenario": "pj-cnpj-alfanumerico-sucesso", "cliente": {...}, "conta": {...},
  "produtos": [...], "eventos": [...], "resultado_esperado": {...} }
```

e espera uma resposta JSON com a decisão:

```json
{ "decisao": "APROVADO", "motivo": null }
```

Decisões possíveis: `APROVADO`, `RECUSADO`, `PENDENTE`, `EM_ANALISE`, `ERRO_VALIDACAO`. O
caso passa quando a `decisao` é igual à esperada e, se o cenário define um `motivo`, o
motivo também é igual. As chamadas saem do servidor do Studio, então não há problema de CORS
com APIs locais.

Se a sua API tem outro formato, escreva um adaptador pequeno. Um exemplo mínimo em FastAPI:

```python
from fastapi import FastAPI

app = FastAPI()


@app.post("/avaliar")
def avaliar(registro: dict):
    cliente = registro["cliente"]
    resposta = meu_sistema.abrir_conta(documento=cliente.get("cnpj") or cliente["cpf"])  # sua chamada
    return {"decisao": resposta.status, "motivo": resposta.codigo_motivo}
```

## API do Studio

Tudo o que a interface faz está disponível como API REST, documentada em
<http://127.0.0.1:8765/docs> (Swagger).

| Método e rota | Para quê |
|---|---|
| `GET /api/cenarios` | Lista o catálogo (`?tag=pj` filtra) |
| `GET /api/cenarios/{id}` | Cenário em YAML, com a herança resolvida |
| `POST /api/cenarios/validar` | Valida um cenário em YAML |
| `POST /api/gerar` | Gera registros (`cenarios`, `yaml`, `quantidade`, `seed`, `data_referencia`) |
| `POST /api/exportar` | Mesmo pedido + `formato`: `json`, `sql` ou `csv` (.zip) |
| `POST /api/testes/executar` | Roda cenários contra a API de exemplo (`modo`) ou a sua (`url_alvo`) |
| `GET /api/documentos/gerar` | Gera CPF/CNPJ avulsos |
| `POST /api/documentos/checar` | Valida uma lista de CPF/CNPJ |
| `GET /api/documentos/explicar-cnpj` | Cálculo do DV posição por posição |
| `GET /api/ia/status` | Provedor de IA configurado e se está pronto |
| `POST /api/ia/criar` | Cria um cenário a partir de uma descrição (`descricao`) |
| `POST /sut/abrir-conta` | A API de exemplo (`?modo=correto`, `legado_cnpj` ou `bug_maioridade`) |

## Estrutura da pasta

```
studio/
├── README.md            este guia
├── iniciar.py           launcher multiplataforma (só biblioteca padrão)
├── iniciar.bat          atalho para Windows
├── iniciar.sh           atalho para macOS e Linux
├── iniciar.command      atalho de duplo clique para macOS
├── Dockerfile           imagem do Studio
├── app.py               servidor FastAPI
├── sistema_exemplo.py   API de abertura de conta fictícia (sistema sob teste)
└── static/index.html    interface (HTML + JS, sem build e sem CDN)
```

## Problemas comuns

**“É preciso Python 3.10 ou mais novo”.** Instale conforme a tabela de [requisitos](#requisitos).
No macOS, o `python3` que vem com o sistema costuma ser antigo; o atalho procura também
`python3.13`, `python3.12` etc. instalados pelo Homebrew.

**Windows: o `iniciar.bat` abre e fecha.** Rode-o pelo Prompt de Comando para ver a mensagem.
Se aparecer o aviso do SmartScreen, clique em *Mais informações → Executar assim mesmo*.
Se o `python` abrir a Microsoft Store, instale o Python pelo python.org ou pelo `winget`.

**macOS: “não é possível abrir porque é de um desenvolvedor não identificado”.** Clique no
`iniciar.command` com o botão direito, escolha **Abrir** e confirme. Ou use `./studio/iniciar.sh`
no Terminal. Se aparecer “permissão negada”, rode `chmod +x studio/iniciar.*`.

**Linux: erro ao criar o ambiente virtual.** No Debian/Ubuntu instale `python3-venv`.

**“A porta 8765 está ocupada”.** Use `--porta 9000`. Se for o próprio Studio já aberto,
o launcher detecta e só abre o navegador.

**Atualizei o repositório e algo quebrou.** Rode com `--reinstalar`, ou apague a pasta `.venv/`.

**Rede corporativa com proxy.** O `pip` respeita as variáveis `HTTPS_PROXY` e `PIP_INDEX_URL`;
configure-as antes da primeira execução.
