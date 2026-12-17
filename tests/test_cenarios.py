from datetime import date

import pytest

import massa_br
from massa_br import documentos as doc
from massa_br.cenarios import CenarioInvalido, carregar, catalogo, gerar, validar_spec

HOJE = date(2026, 12, 17)
IDS = [c.id for c in catalogo()]


def test_catalogo_tem_cenarios():
    assert len(IDS) >= 15
    assert len(IDS) == len(set(IDS))


@pytest.mark.parametrize("cenario_id", IDS)
def test_todo_cenario_gera(cenario_id):
    registros = gerar(cenario_id, quantidade=5, seed=3, data_referencia=HOJE)
    assert len(registros) == 5
    for r in registros:
        assert r["_sintetico"] is True
        assert r["cenario"] == cenario_id
        assert r["resultado_esperado"]["decisao"]
        assert r["cliente"]["tipo"] in ("PF", "PJ")


def test_reproduzivel_com_seed():
    a = gerar("pj-socio-cpf-irregular", quantidade=3, seed=99, data_referencia=HOJE)
    b = gerar("pj-socio-cpf-irregular", quantidade=3, seed=99, data_referencia=HOJE)
    assert a == b
    c = gerar("pj-socio-cpf-irregular", quantidade=3, seed=100, data_referencia=HOJE)
    assert a != c


def test_pj_alfanumerico():
    for r in gerar("pj-cnpj-alfanumerico-sucesso", quantidade=50, seed=1, data_referencia=HOJE):
        pj = r["cliente"]
        assert doc.validar_cnpj(pj["cnpj"]) and pj["cnpj_alfanumerico"]
        assert pj["data_abertura"] >= "2026-07-01"
        assert sum(s["participacao_percentual"] for s in pj["socios"]) == pytest.approx(100)
        assert all(doc.validar_cpf(s["cpf"]) for s in pj["socios"])
        assert r["conta"]["cliente_id"] == pj["id"]
        assert r["produtos"][0]["chave"] == pj["cnpj"]


def test_pj_numerico_regressao():
    for r in gerar("pj-cnpj-numerico-regressao", quantidade=30, seed=1, data_referencia=HOJE):
        assert r["cliente"]["cnpj"].isdigit() and doc.validar_cnpj(r["cliente"]["cnpj"])


def test_dv_invalido():
    for r in gerar("pj-cnpj-alfanumerico-dv-invalido", quantidade=30, seed=1, data_referencia=HOJE):
        assert not doc.validar_cnpj(r["cliente"]["cnpj"])
        assert r["conta"] is None
    for r in gerar("pf-cpf-dv-invalido", quantidade=30, seed=1, data_referencia=HOJE):
        assert not doc.validar_cpf(r["cliente"]["cpf"])


def test_filial():
    for r in gerar("pj-cnpj-alfanumerico-filial", quantidade=20, seed=1, data_referencia=HOJE):
        assert not r["cliente"]["matriz"]


def test_menor_de_idade_e_limite_18():
    for r in gerar("pf-menor-de-idade", quantidade=30, seed=1, data_referencia=HOJE):
        assert r["cliente"]["idade"] < 18
        nascimento = date.fromisoformat(r["cliente"]["data_nascimento"])
        assert nascimento.replace(year=nascimento.year + 18) > HOJE
    for r in gerar("pf-idade-limite-18", quantidade=30, seed=1, data_referencia=HOJE):
        nascimento = date.fromisoformat(r["cliente"]["data_nascimento"])
        assert nascimento.replace(year=nascimento.year + 18) <= HOJE < nascimento.replace(year=nascimento.year + 19)


def test_limite_excedido():
    for r in gerar("pf-limite-cartao-excedido", quantidade=30, seed=1, data_referencia=HOJE):
        cartao = r["produtos"][0]
        assert cartao["limite_excedido"] and cartao["utilizado"] > cartao["limite"]


def test_socio_irregular():
    r = gerar("pj-socio-cpf-irregular", seed=1, data_referencia=HOJE)[0]
    admin = [s for s in r["cliente"]["socios"] if s["administrador"]]
    assert len(admin) == 1 and admin[0]["situacao_cpf"] == "SUSPENSA"


def test_heranca_mescla_e_substitui():
    pep = carregar("pf-pep")
    assert pep.spec["cliente"]["tipo"] == "PF"  # herdado
    assert pep.spec["cliente"]["pep"] is True  # sobrescrito
    assert pep.spec["conta"]["tipo"] == "corrente"  # mapeamento mesclado
    assert pep.spec["conta"]["status"] == "PENDENTE_ANALISE"


def test_cenario_de_arquivo_com_heranca(tmp_path):
    arq = tmp_path / "meu.yaml"
    arq.write_text(
        "id: meu\nherda: pj-cnpj-alfanumerico-sucesso\ncliente:\n  porte: MEI\n  segmento: VAREJO\n"
        "resultado_esperado:\n  decisao: PENDENTE\n",
        encoding="utf-8",
    )
    r = massa_br.gerar(arq, seed=1, data_referencia=HOJE)[0]
    assert r["cliente"]["porte"] == "MEI" and r["cliente"]["segmento"] == "VAREJO"
    assert r["resultado_esperado"]["decisao"] == "PENDENTE"


def test_sem_marcacao():
    r = gerar("pf-abertura-conta-sucesso", seed=1, marcar_sintetico=False, data_referencia=HOJE)[0]
    assert "_sintetico" not in r


def test_emails_reservados():
    r = gerar("pj-cnpj-alfanumerico-sucesso", seed=1, data_referencia=HOJE)[0]
    assert r["cliente"]["email"].endswith(".test")
    assert all(s["email"].endswith(".test") for s in r["cliente"]["socios"])


@pytest.mark.parametrize(
    "spec, trecho",
    [
        ({"cliente": {"tipo": "PF"}}, "'id'"),
        ({"id": "x"}, "'cliente'"),
        ({"id": "x", "cliente": {"tipo": "XX"}}, "PF ou PJ"),
        ({"id": "x", "cliente": {"tipo": "PF"}, "produtos": [{}]}, "'tipo'"),
        ({"id": "x", "cliente": {"tipo": "PF"}, "quantidade": 0}, "quantidade"),
        ({"id": "x", "cliente": {"tipo": "PF"}, "resultado_esperado": {"decisao": "TALVEZ"}}, "decisao"),
        ({"id": "x", "cliente": {"tipo": "PF"}, "inexistente": 1}, "desconhecidas"),
    ],
)
def test_validacao(spec, trecho):
    assert any(trecho in e for e in validar_spec(spec))


def test_heranca_circular(tmp_path):
    (tmp_path / "a.yaml").write_text("id: a\nherda: b\ncliente: {tipo: PF}\n", encoding="utf-8")
    (tmp_path / "b.yaml").write_text("id: b\nherda: a\ncliente: {tipo: PF}\n", encoding="utf-8")
    with pytest.raises(CenarioInvalido, match="circular"):
        carregar("a", diretorios_extras=[tmp_path])


def test_cenario_inexistente():
    with pytest.raises(CenarioInvalido, match="não encontrado"):
        carregar("nao-existe")
