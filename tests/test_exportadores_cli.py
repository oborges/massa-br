import csv
import json
import sqlite3
from datetime import date

from massa_br.cenarios import gerar
from massa_br.cli import main
from massa_br.exportadores import para_jsonl, para_sql, para_tabelas, salvar_csv

HOJE = date(2026, 12, 17)


def _registros():
    return gerar("pj-socio-cpf-irregular", quantidade=3, seed=1, data_referencia=HOJE) + gerar(
        "pf-conta-bloqueada-suspeita-fraude", quantidade=2, seed=2, data_referencia=HOJE
    )


def test_tabelas_relacionais():
    t = para_tabelas(_registros())
    assert len(t["casos_teste"]) == 5 and len(t["clientes"]) == 5
    assert len(t["socios"]) == 6 and len(t["eventos"]) == 4
    ids_clientes = {c["id"] for c in t["clientes"]}
    assert {s["empresa_id"] for s in t["socios"]} <= ids_clientes
    assert {c["cliente_id"] for c in t["contas"]} <= ids_clientes
    assert "endereco_cidade" in t["clientes"][0]


def test_sql_carrega_no_sqlite():
    con = sqlite3.connect(":memory:")
    con.executescript(para_sql(_registros()))
    total = con.execute(
        "SELECT COUNT(*) FROM casos_teste ct JOIN clientes c ON c.id = ct.cliente_id "
        "WHERE ct.decisao_esperada = 'PENDENTE'"
    ).fetchone()[0]
    assert total == 3


def test_sql_escapa_aspas():
    r = gerar("pf-abertura-conta-sucesso", seed=1, data_referencia=HOJE)
    r[0]["cliente"]["nome"] = "Joana D'Arc"
    con = sqlite3.connect(":memory:")
    con.executescript(para_sql(r))
    assert con.execute("SELECT nome FROM clientes").fetchone()[0] == "Joana D'Arc"


def test_csv(tmp_path):
    arquivos = salvar_csv(_registros(), tmp_path)
    assert {a.name for a in arquivos} >= {"casos_teste.csv", "clientes.csv", "socios.csv", "contas.csv"}
    with (tmp_path / "casos_teste.csv").open(encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 5


def test_jsonl():
    linhas = para_jsonl(_registros()).splitlines()
    assert len(linhas) == 5 and json.loads(linhas[0])["_sintetico"] is True


def test_cli_gerar_json(capsys):
    assert main(["gerar", "pf-pep", "-n", "2", "--seed", "1", "--data-referencia", "2026-12-17"]) == 0
    dados = json.loads(capsys.readouterr().out)
    assert len(dados) == 2 and dados[0]["cliente"]["pep"] is True


def test_cli_gerar_tag_sql(tmp_path):
    saida = tmp_path / "massa.sql"
    assert main(["gerar", "--tag", "cnpj-alfanumerico", "-f", "sql", "-o", str(saida), "--seed", "1"]) == 0
    con = sqlite3.connect(":memory:")
    con.executescript(saida.read_text(encoding="utf-8"))
    assert con.execute("SELECT COUNT(DISTINCT cenario) FROM casos_teste").fetchone()[0] >= 5


def test_cli_csv(tmp_path):
    assert main(["gerar", "--todos", "-f", "csv", "-o", str(tmp_path / "out"), "--seed", "1"]) == 0
    assert (tmp_path / "out" / "clientes.csv").exists()


def test_cli_documentos(capsys):
    assert main(["cnpj", "-n", "3", "--seed", "1", "--formatado"]) == 0
    saida = capsys.readouterr().out.split()
    assert len(saida) == 3 and all("/" in s for s in saida)
    assert main(["checar", "12.ABC.345/01DE-35", "529.982.247-25"]) == 0
    assert main(["checar", "12.ABC.345/01DE-36"]) == 1


def test_cli_listar_e_validar(capsys, tmp_path):
    assert main(["listar", "--tag", "pj"]) == 0
    assert "pj-cnpj-alfanumerico-sucesso" in capsys.readouterr().out
    ruim = tmp_path / "ruim.yaml"
    ruim.write_text("id: ruim\ncliente: {tipo: XX}\n", encoding="utf-8")
    assert main(["validar", str(ruim)]) == 1


def test_cli_cenario_inexistente(capsys):
    assert main(["gerar", "nao-existe"]) == 2
    assert "não encontrado" in capsys.readouterr().err
