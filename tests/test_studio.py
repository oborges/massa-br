"""Testes do massa-br Studio (app em studio/)."""

from datetime import date

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from massa_br import gerar  # noqa: E402
from studio.app import app  # noqa: E402
from studio.sistema_exemplo import avaliar  # noqa: E402

cliente = TestClient(app)
HOJE = date(2026, 12, 17)


def _executar(modo, **extra):
    corpo = {"todos": True, "quantidade": 5, "seed": 42, "modo": modo, "data_referencia": "2026-12-17", **extra}
    r = cliente.post("/api/testes/executar", json=corpo)
    assert r.status_code == 200, r.text
    return r.json()


def test_pagina_e_info():
    assert "massa-br" in cliente.get("/").text
    assert cliente.get("/api/info").json()["cenarios"] >= 18


def test_versao_correta_passa_em_tudo():
    r = _executar("correto")
    assert r["falhou"] == 0 and r["total"] == 5 * len(cliente.get("/api/cenarios").json())


def test_legado_falha_so_em_cnpj_alfanumerico():
    r = _executar("legado_cnpj")
    falhas = {x["cenario"] for x in r["resultados"] if not x["passou"]}
    assert "pj-cnpj-alfanumerico-sucesso" in falhas
    assert "pj-cnpj-numerico-regressao" not in falhas
    assert not any(f.startswith("pf-") for f in falhas)
    assert all(
        not x["passou"] for x in r["resultados"] if x["tipo"] == "PJ" and any(c.isalpha() for c in x["documento"])
    )


def test_bug_maioridade_pega_so_a_borda():
    r = _executar("bug_maioridade")
    assert {x["cenario"] for x in r["resultados"] if not x["passou"]} == {"pf-idade-limite-18"}


def test_cenario_do_editor_revela_gap():
    yaml = (
        "id: gap\nherda: pf-abertura-conta-sucesso\ncliente:\n  renda_mensal: 0\n"
        "resultado_esperado:\n  decisao: RECUSADO\n  motivo: SEM_RENDA_COMPROVADA\n"
    )
    r = cliente.post("/api/testes/executar", json={"yaml": yaml, "quantidade": 2, "seed": 1}).json()
    assert r["falhou"] == 2 and r["resultados"][0]["obtido"]["decisao"] == "APROVADO"


def test_validar_yaml():
    assert cliente.post("/api/cenarios/validar", json={"yaml": "id: x\nherda: pf-pep\n"}).json()["ok"]
    ruim = cliente.post("/api/cenarios/validar", json={"yaml": "id: x\ncliente: {tipo: ZZ}\n"}).json()
    assert not ruim["ok"] and ruim["erros"]


def test_gerar_reproduzivel():
    corpo = {"cenarios": ["pj-socio-cpf-irregular"], "quantidade": 3, "seed": 42, "data_referencia": "2026-12-17"}
    a, b = cliente.post("/api/gerar", json=corpo).json(), cliente.post("/api/gerar", json=corpo).json()
    assert a["impressao_digital"] == b["impressao_digital"] and a["total"] == 3
    assert cliente.post("/api/gerar", json={**corpo, "seed": 43}).json()["impressao_digital"] != a["impressao_digital"]


@pytest.mark.parametrize("formato, tipo", [("json", "json"), ("sql", "sql"), ("csv", "zip")])
def test_exportar(formato, tipo):
    r = cliente.post("/api/exportar", json={"cenarios": ["pf-pep"], "quantidade": 2, "formato": formato})
    assert r.status_code == 200 and tipo in r.headers["content-type"]


def test_documentos():
    gerados = cliente.get("/api/documentos/gerar", params={"tipo": "cnpj", "quantidade": 3}).json()
    assert all(d["valido"] and any(c.isalpha() for c in d["valor"]) for d in gerados)
    calc = cliente.get("/api/documentos/explicar-cnpj", params={"cnpj": "12.ABC.345/01DE-35"}).json()
    assert calc["valido"] and calc["etapas"][0]["linhas"][2] == {
        "caractere": "A",
        "valor": 17,
        "peso": 3,
        "produto": 51,
    }
    checados = cliente.post("/api/documentos/checar", json={"documentos": ["12.ABC.345/01DE-36", "529.982.247-25"]})
    assert [d["valido"] for d in checados.json()] == [False, True]


def test_sut_http():
    registro = gerar("pf-pep", seed=1, data_referencia=HOJE)[0]
    r = cliente.post("/sut/abrir-conta", json=registro, params={"data_referencia": "2026-12-17"}).json()
    assert r["decisao"] == "EM_ANALISE" == avaliar(registro, hoje=HOJE)["decisao"]


def test_cenario_inexistente():
    assert cliente.post("/api/gerar", json={"cenarios": ["nao-existe"]}).status_code == 422
