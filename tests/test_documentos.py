import random

import pytest

from massa_br import documentos as doc


class TestCnpj:
    @pytest.mark.parametrize(
        "cnpj",
        [
            "12.ABC.345/01DE-35",  # exemplo oficial da Receita Federal
            "12ABC34501DE35",
            "12.abc.345/01de-35",  # minúsculas são aceitas na validação
            "11.222.333/0001-81",  # numérico tradicional
            "11222333000181",
        ],
    )
    def test_validos(self, cnpj):
        assert doc.validar_cnpj(cnpj)

    @pytest.mark.parametrize(
        "cnpj",
        [
            "12.ABC.345/01DE-36",  # DV errado
            "12.ABC.345/01DE-3A",  # DV não pode ter letra
            "11.111.111/1111-11",  # repetido
            "00000000000000",
            "12ABC34501DE",  # curto
            "12ABC34501DE355",  # longo
            "12.AB*.345/01DE-35",  # caractere inválido
            "",
        ],
    )
    def test_invalidos(self, cnpj):
        assert not doc.validar_cnpj(cnpj)

    def test_dv_oficial(self):
        assert doc.calcular_dv_cnpj("12ABC34501DE") == "35"

    def test_formatar(self):
        assert doc.formatar_cnpj("12abc34501de35") == "12.ABC.345/01DE-35"

    @pytest.mark.parametrize("alfanumerico", [True, False])
    def test_gerados_sao_validos(self, alfanumerico):
        rng = random.Random(0)
        for _ in range(2000):
            cnpj = doc.gerar_cnpj(rng, alfanumerico=alfanumerico)
            assert doc.validar_cnpj(cnpj)
            assert doc.cnpj_e_alfanumerico(cnpj) is alfanumerico
            assert cnpj[8:12] == "0001"

    def test_gerado_invalido(self):
        rng = random.Random(0)
        assert not any(doc.validar_cnpj(doc.gerar_cnpj(rng, valido=False)) for _ in range(500))

    def test_filial(self):
        rng = random.Random(0)
        for _ in range(200):
            cnpj = doc.gerar_cnpj(rng, ordem=None)
            assert cnpj[8:12] not in ("0000", "0001") and doc.validar_cnpj(cnpj)

    def test_reproduzivel(self):
        assert doc.gerar_cnpj(random.Random(42)) == doc.gerar_cnpj(random.Random(42))

    def test_ordem_invalida(self):
        with pytest.raises(ValueError):
            doc.gerar_cnpj(ordem="00*1")


class TestCpf:
    @pytest.mark.parametrize("cpf", ["529.982.247-25", "52998224725"])
    def test_validos(self, cpf):
        assert doc.validar_cpf(cpf)

    @pytest.mark.parametrize("cpf", ["529.982.247-26", "111.111.111-11", "1234567890", "5299822472A", ""])
    def test_invalidos(self, cpf):
        assert not doc.validar_cpf(cpf)

    def test_gerados(self):
        rng = random.Random(1)
        assert all(doc.validar_cpf(doc.gerar_cpf(rng)) for _ in range(2000))
        assert not any(doc.validar_cpf(doc.gerar_cpf(rng, valido=False)) for _ in range(500))

    def test_formatar(self):
        assert doc.formatar_cpf("52998224725") == "529.982.247-25"
