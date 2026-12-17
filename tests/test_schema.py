import glob
import json
from pathlib import Path

import pytest
import yaml

from massa_br.cli import main
from massa_br.schema import gerar_schema, schema_json

jsonschema = pytest.importorskip("jsonschema")
RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO = RAIZ / "schema" / "cenario.schema.json"


def test_arquivo_publicado_esta_em_dia():
    """schema/cenario.schema.json precisa ser regenerado quando o schema mudar: massa-br schema -o ..."""
    assert ARQUIVO.read_text(encoding="utf-8") == schema_json()


def test_schema_e_valido():
    jsonschema.Draft202012Validator.check_schema(gerar_schema())


@pytest.mark.parametrize(
    "arquivo", sorted(glob.glob(str(RAIZ / "src/massa_br/catalogo/*.yaml")) + glob.glob(str(RAIZ / "exemplos/*.yaml")))
)
def test_catalogo_e_exemplos_seguem_o_schema(arquivo):
    validador = jsonschema.Draft202012Validator(gerar_schema())
    erros = [e.message for e in validador.iter_errors(yaml.safe_load(Path(arquivo).read_text(encoding="utf-8")))]
    assert not erros, erros


@pytest.mark.parametrize(
    "cenario",
    [
        {"id": "Com Espaco", "cliente": {"tipo": "PF"}},
        {"id": "x", "cliente": {"tipo": "PF", "situacao_cpf": "INVENTADA"}},
        {"id": "x", "cliente": {"tipo": "PJ", "porte": "GIGANTE"}},
        {"id": "x", "chave_desconhecida": 1},
        {"id": "x", "resultado_esperado": {"decisao": "TALVEZ"}},
    ],
)
def test_schema_rejeita_erros_comuns(cenario):
    assert list(jsonschema.Draft202012Validator(gerar_schema()).iter_errors(cenario))


def test_cli_schema(capsys):
    assert main(["schema"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "Cenário massa-br"
