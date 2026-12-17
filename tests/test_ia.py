"""Testes do módulo de IA com um servidor HTTP simulado (nenhuma chamada real é feita)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

from massa_br import carregar_yaml, gerar, ia
from massa_br.cli import main

DESCRICAO_PJ = "duas empresas com CNPJ de letras e cartão corporativo estourado"
# resposta plana, no formato que o modelo devolve (schema_resposta("PJ"))
PLANO_OK = {
    "nome": "Empresa com CNPJ alfanumérico e cartão acima do limite",
    "quantidade": 2,
    "cnpj_formato": "alfanumerico",
    "cnpj_com_digito_errado": False,
    "filial": False,
    "porte": "EPP",
    "situacao_cadastral": "nao_informado",
    "empresa_idade_anos": None,
    "num_socios": None,
    "socio_admin_situacao_cpf": "nao_informado",
    "conta": "nao_informado",
    "status_conta": "nao_informado",
    "cartao_acima_do_limite": True,
    "emprestimo_em_atraso": False,
    "pede_credito": False,
    "tem_investimento": False,
    "tem_chave_pix": False,
    "suspeita_fraude": False,
    "decisao_esperada": "RECUSADO",
    "motivo_esperado": "LIMITE_EXCEDIDO",
}


class Simulador:
    """Servidor que imita Ollama, Anthropic e APIs compatíveis com OpenAI."""

    def __init__(self) -> None:
        self.respostas: list = []  # planos (dict), texto cru (str) ou (codigo, corpo)
        self.pedidos: list[dict] = []
        self.modelos = ["ibm/granite4:tiny-h"]
        sim = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # silencia o log
                pass

            def _responder(self, codigo: int, corpo: dict | str) -> None:
                dados = (corpo if isinstance(corpo, str) else json.dumps(corpo)).encode()
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

            def do_GET(self):
                if self.path == "/api/tags":
                    self._responder(200, {"models": [{"name": m} for m in sim.modelos]})
                else:
                    self._responder(404, {"error": "not found"})

            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                sim.pedidos.append(
                    {"path": self.path, "corpo": corpo, "headers": {k.lower(): v for k, v in self.headers.items()}}
                )
                resposta = sim.respostas.pop(0)
                if isinstance(resposta, tuple):
                    return self._responder(*resposta)
                texto = resposta if isinstance(resposta, str) else json.dumps(resposta)
                if self.path == "/api/chat":
                    self._responder(200, {"message": {"role": "assistant", "content": texto}})
                elif self.path == "/v1/messages":
                    entrada = json.loads(texto) if not isinstance(resposta, str) else {}
                    self._responder(200, {"content": [{"type": "tool_use", "name": "definir_plano", "input": entrada}]})
                elif self.path.endswith("/chat/completions"):
                    self._responder(200, {"choices": [{"message": {"content": texto}}]})
                else:
                    self._responder(404, {"error": "rota desconhecida"})

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.servidor.server_address[1]}"
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()

    def fechar(self) -> None:
        self.servidor.shutdown()


@pytest.fixture
def sim():
    s = Simulador()
    yield s
    s.fechar()


def _config(sim, provedor="ollama", **extra):
    url = sim.url + ("/v1" if provedor == "openai" else "")
    return ia.ConfigIA(provedor=provedor, url=url, **extra)


def test_ollama_envia_schema_e_gera_cenario_valido(sim):
    sim.respostas = [PLANO_OK]
    r = ia.criar_cenario(DESCRICAO_PJ, _config(sim))
    pedido = sim.pedidos[0]
    assert pedido["path"] == "/api/chat"
    assert pedido["corpo"]["model"] == "ibm/granite4:tiny-h"
    assert pedido["corpo"]["format"] == ia.schema_resposta("PJ")  # saída restrita ao schema do tipo
    assert pedido["corpo"]["options"]["temperature"] == 0
    assert r.tentativas == 1 and r.spec["id"] == "pj-empresa-com-cnpj-alfanumerico-e-cartao-acima-do-limite"
    registros = gerar(carregar_yaml(r.yaml), seed=1)
    assert len(registros) == 2
    cartao = registros[0]["produtos"][0]
    assert cartao["limite_excedido"] and registros[0]["cliente"]["cnpj_alfanumerico"]
    assert registros[0]["resultado_esperado"] == {"decisao": "RECUSADO", "motivo": "LIMITE_EXCEDIDO"}


def test_anthropic_usa_ferramenta_com_schema(sim):
    sim.respostas = [PLANO_OK]
    r = ia.criar_cenario(DESCRICAO_PJ, _config(sim, "anthropic", chave="sk-teste", modelo="claude-teste"))
    pedido = sim.pedidos[0]
    assert pedido["path"] == "/v1/messages"
    assert pedido["headers"]["x-api-key"] == "sk-teste"
    assert pedido["corpo"]["tool_choice"] == {"type": "tool", "name": "definir_plano"}
    assert pedido["corpo"]["tools"][0]["input_schema"] == ia.schema_resposta("PJ")
    assert r.spec["cliente"]["tipo"] == "PJ"


def test_anthropic_sem_chave():
    with pytest.raises(ia.ErroIA, match="ANTHROPIC_API_KEY"):
        ia.criar_cenario("x", ia.ConfigIA(provedor="anthropic", chave=""))


def test_openai_compativel_com_json_schema(sim):
    sim.respostas = ["```json\n" + json.dumps(PLANO_OK) + "\n```"]  # tolera cercas de código
    r = ia.criar_cenario(DESCRICAO_PJ, _config(sim, "openai", modelo="qualquer", chave="k"))
    pedido = sim.pedidos[0]
    assert pedido["path"] == "/v1/chat/completions"
    assert pedido["headers"]["authorization"] == "Bearer k"
    assert pedido["corpo"]["response_format"]["type"] == "json_schema"
    assert r.spec["resultado_esperado"]["motivo"] == "LIMITE_EXCEDIDO"


def test_openai_cai_para_json_object_quando_nao_suporta_schema(sim):
    sim.respostas = [(400, {"error": "response_format json_schema is not supported"}), PLANO_OK]
    r = ia.criar_cenario(DESCRICAO_PJ, _config(sim, "openai", modelo="m"))
    assert [p["corpo"]["response_format"]["type"] for p in sim.pedidos] == ["json_schema", "json_object"]
    assert r.tentativas == 1


def test_openai_exige_modelo():
    with pytest.raises(ia.ErroIA, match="MASSA_BR_IA_MODELO"):
        ia.criar_cenario("x", ia.ConfigIA(provedor="openai"))


def test_pede_de_novo_quando_a_resposta_nao_e_json(sim):
    sim.respostas = ["isto não é json", "nem isto", PLANO_OK]
    r = ia.criar_cenario(DESCRICAO_PJ, _config(sim))
    assert r.tentativas == 3
    assert "Responda só com o JSON" in json.dumps(sim.pedidos[-1]["corpo"]["messages"], ensure_ascii=False)


def test_desiste_depois_das_tentativas(sim):
    sim.respostas = ["sem json", "sem json", "sem json"]
    with pytest.raises(ia.ErroIA, match="3 tentativas"):
        ia.criar_cenario(DESCRICAO_PJ, _config(sim))


def test_erros_acionaveis_do_ollama(sim):
    sim.respostas = [(404, {"error": "model 'ibm/granite4:tiny-h' not found"})]
    with pytest.raises(ia.ErroIA, match="ollama pull"):
        ia.criar_cenario("x", _config(sim))
    with pytest.raises(ia.ErroIA, match="Não consegui falar com o Ollama"):
        ia.criar_cenario("x", ia.ConfigIA(provedor="ollama", url="http://127.0.0.1:9"))


def test_status(sim):
    assert ia.status(_config(sim))["disponivel"] is True
    sim.modelos = ["llama3.2:3b"]
    assert "ollama pull" in ia.status(_config(sim))["mensagem"]
    assert ia.status(ia.ConfigIA(provedor="ollama", url="http://127.0.0.1:9"))["disponivel"] is False


def test_config_do_ambiente(monkeypatch):
    monkeypatch.setenv("MASSA_BR_IA_PROVEDOR", "openai")
    monkeypatch.setenv("MASSA_BR_IA_URL", "http://localhost:1234/v1/")
    monkeypatch.setenv("MASSA_BR_IA_MODELO", "qwen")
    monkeypatch.setenv("OPENAI_API_KEY", "abc")
    c = ia.config_do_ambiente()
    assert (c.provedor, c.url, c.modelo, c.chave) == ("openai", "http://localhost:1234/v1", "qwen", "abc")
    assert "abc" not in repr(c)  # a chave não aparece em logs
    monkeypatch.delenv("MASSA_BR_IA_MODELO")
    monkeypatch.delenv("MASSA_BR_IA_URL")
    ollama = ia.config_do_ambiente(provedor="ollama")
    assert (ollama.modelo, ollama.url) == ("ibm/granite4:tiny-h", "http://localhost:11434")
    with pytest.raises(ia.ErroIA, match="Provedor desconhecido"):
        ia.ConfigIA(provedor="xyz")


@pytest.mark.parametrize("descricao, plano", ia.EXEMPLOS)
def test_exemplos_do_prompt_viram_cenarios_validos(descricao, plano):
    spec, avisos = ia.plano_para_spec(plano, descricao)
    assert not avisos
    gerar(carregar_yaml(ia.spec_para_yaml(spec)), seed=1)


def test_plano_tolera_confusoes_de_modelo_pequeno():
    spec, avisos = ia.plano_para_spec(
        {
            "id": "Cartão Estourado!!",
            "nome": "x",
            "tipo_cliente": "PF",
            "quantidade": 999,
            "porte": "MEI",
            "produtos": [{"tipo": "foo"}],
            "decisao_esperada": "RECUSADO",
            "motivo_esperado": "limite excedido",
        }
    )
    assert spec["id"] == "pf-cartao-estourado" and spec["quantidade"] == 100
    assert spec["conta"]["tipo"] == "corrente"
    assert spec["resultado_esperado"]["motivo"] == "LIMITE_EXCEDIDO"
    assert any("porte" in a for a in avisos) and any("foo" in a for a in avisos)


def test_cli_criar(sim, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MASSA_BR_IA_PROVEDOR", "ollama")
    monkeypatch.setenv("MASSA_BR_IA_URL", sim.url)
    sim.respostas = [PLANO_OK]
    saida = tmp_path / "c.yaml"
    assert main(["criar", "empresas", "com", "cartão", "estourado", "-o", str(saida)]) == 0
    texto = saida.read_text(encoding="utf-8")
    assert texto.startswith("# Gerado por IA") and "descricao: empresas com cartão estourado" in texto
    assert "LIMITE_EXCEDIDO" in texto
    assert main(["validar", str(saida)]) == 0
    assert main(["criar", "--status"]) == 0
    monkeypatch.setenv("MASSA_BR_IA_URL", "http://127.0.0.1:9")
    assert main(["criar", "algo"]) == 1
    assert "ollama pull" in capsys.readouterr().err


def test_nucleo_nao_importa_ia():
    """Garantia de que a IA é opcional: importar o massa-br não carrega o módulo de IA."""
    import subprocess
    import sys

    codigo = "import sys, massa_br, massa_br.cli; print('massa_br.ia' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True).stdout.strip() == "False"


def test_studio_rotas_de_ia(sim, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from studio.app import app

    monkeypatch.setenv("MASSA_BR_IA_PROVEDOR", "ollama")
    monkeypatch.setenv("MASSA_BR_IA_URL", sim.url)
    cliente = TestClient(app)
    assert cliente.get("/api/ia/status").json()["disponivel"] is True
    sim.respostas = [PLANO_OK]
    r = cliente.post("/api/ia/criar", json={"descricao": DESCRICAO_PJ})
    assert r.status_code == 200 and "LIMITE_EXCEDIDO" in r.json()["yaml"]
    teste = cliente.post("/api/testes/executar", json={"yaml": r.json()["yaml"], "quantidade": 2, "seed": 1}).json()
    assert teste["falhou"] == 0  # a API de exemplo concorda com o cenário gerado
    monkeypatch.setenv("MASSA_BR_IA_URL", "http://127.0.0.1:9")
    erro = cliente.post("/api/ia/criar", json={"descricao": "qualquer coisa"})
    assert erro.status_code == 422 and "ollama pull" in erro.json()["detail"]


# ------------------------------------------------------- regras e combinação

CASOS_DESENVOLVIMENTO = yaml.safe_load(
    (Path(__file__).resolve().parent.parent / "scripts" / "avaliacao_ia.yaml").read_text(encoding="utf-8")
)


def _campo(plano, caminho):
    atual = plano
    for parte in caminho.split("."):
        if isinstance(atual, list):
            atual = atual[int(parte)] if parte.isdigit() and int(parte) < len(atual) else None
        elif isinstance(atual, dict):
            atual = atual.get(parte)
    return atual


@pytest.mark.parametrize("caso", CASOS_DESENVOLVIMENTO, ids=lambda c: c["descricao"][:50])
def test_regras_no_conjunto_de_desenvolvimento(caso):
    """Regressão: as regras sozinhas resolvem o conjunto de desenvolvimento (não o de validação)."""
    r = ia.criar_cenario(caso["descricao"], usar_modelo=False)
    erros = {k: _campo(r.plano, k) for k, v in caso["esperado"].items() if _campo(r.plano, k) != v}
    assert not erros


@pytest.mark.parametrize(
    "descricao, tipo",
    [
        ("5 clientes com CPF suspenso", "PF"),
        ("pessoa física sócia de uma empresa", "PF"),
        ("MEI abrindo conta", "PJ"),
        ("20 empresas ME com chave Pix", "PJ"),
        ("filial com CNPJ alfanumérico", "PJ"),
    ],
)
def test_inferir_tipo(descricao, tipo):
    assert ia.inferir_tipo(descricao) == tipo


def test_pistas_nao_inventam():
    assert ia.extrair_pistas("um cliente qualquer") == {"tipo_cliente": "PF"}


def test_texto_prevalece_sobre_convencao_e_convencao_sobre_modelo():
    modelo = {"tipo_cliente": "PF", "decisao_esperada": "PENDENTE", "motivo_esperado": "QUALQUER"}
    # convenção do catálogo vence o modelo quando o texto não diz a decisão
    p = ia.combinar(ia.extrair_pistas("CPF de titular falecido"), modelo)
    assert (p["decisao_esperada"], p["motivo_esperado"]) == ("RECUSADO", "TITULAR_FALECIDO")
    # o que o texto diz vence a convenção
    p = ia.combinar(ia.extrair_pistas("CPF de titular falecido; deve ficar pendente"), modelo)
    assert p["decisao_esperada"] == "PENDENTE"
    # sem texto nem convenção, vale o modelo
    p = ia.combinar(ia.extrair_pistas("cliente de alto padrão"), {**modelo, "decisao_esperada": "EM_ANALISE"})
    assert p["decisao_esperada"] == "EM_ANALISE"


def test_modelo_completa_o_que_as_regras_nao_pegam():
    # paráfrase que nenhuma regra cobre: o fato vem do modelo
    resposta = {"cpf_com_digito_errado": True, "decisao_esperada": "nao_informado", "motivo_esperado": ""}
    p = ia.combinar(ia.extrair_pistas("CPF com o último dígito trocado"), ia.resposta_para_plano(resposta, "PF"))
    assert p["cpf_valido"] is False and p["decisao_esperada"] == "ERRO_VALIDACAO"


def test_sentinela_vira_ausencia():
    p = ia.resposta_para_plano({"situacao_cpf": "nao_informado", "idade_min": None, "pep": False}, "PF")
    assert p == {"tipo_cliente": "PF"}


def test_schema_exige_todos_os_campos():
    for tipo in ("PF", "PJ"):
        schema = ia.schema_resposta(tipo)
        assert set(schema["required"]) == set(schema["properties"])
        assert list(schema["properties"])[-2:] == ["decisao_esperada", "motivo_esperado"]  # fatos antes da decisão


def test_modelo_decide_o_tipo_quando_o_texto_nao_deixa_claro(sim):
    sim.respostas = [{"tipo_cliente": "PJ"}, PLANO_OK]
    r = ia.criar_cenario("padaria do bairro abrindo conta", _config(sim))
    assert sim.pedidos[0]["corpo"]["format"] == ia._SCHEMA_TIPO
    assert sim.pedidos[1]["corpo"]["format"] == ia.schema_resposta("PJ")
    assert r.spec["cliente"]["tipo"] == "PJ"


def test_tipo_claro_nao_gasta_chamada_extra(sim):
    sim.respostas = [PLANO_OK]
    ia.criar_cenario(DESCRICAO_PJ, _config(sim))
    assert len(sim.pedidos) == 1


@pytest.mark.parametrize(
    "descricao, esperado",
    [
        ("duas lojas (pessoa jurídica)", ("PJ", True)),
        ("cliente de 40 anos", ("PF", True)),
        ("cliente com CPF suspenso", ("PF", True)),
        ("cliente com cartão estourado", ("PF", False)),
    ],
)
def test_certeza_do_tipo(descricao, esperado):
    assert ia.inferir_tipo_com_certeza(descricao) == esperado


def test_fato_so_do_modelo_nao_derruba_a_decisao_do_modelo():
    modelo = {"tipo_cliente": "PJ", "situacao_cadastral": "NULA", "decisao_esperada": "APROVADO"}
    p = ia.combinar({"tipo_cliente": "PJ"}, modelo)
    assert p["decisao_esperada"] == "APROVADO" and "situacao_cadastral" not in p
    assert any("situacao_cadastral" in a for a in p["_avisos"])


def test_fato_do_texto_continua_valendo_contra_o_modelo():
    modelo = {"tipo_cliente": "PJ", "decisao_esperada": "APROVADO"}
    p = ia.combinar(ia.extrair_pistas("empresa inapta"), modelo)
    assert (p["decisao_esperada"], p["situacao_cadastral"]) == ("RECUSADO", "INAPTA")


def test_fato_do_modelo_coerente_com_a_decisao_e_mantido():
    resposta = {"cpf_com_digito_errado": True, "decisao_esperada": "ERRO_VALIDACAO"}
    p = ia.combinar({"tipo_cliente": "PF"}, ia.resposta_para_plano(resposta, "PF"))
    assert p["cpf_valido"] is False and p["decisao_esperada"] == "ERRO_VALIDACAO"


def test_sem_configuracao_usa_so_regras_e_funciona_offline(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("MASSA_BR_IA_PROVEDOR", raising=False)
    config = ia.config_do_ambiente()
    assert config.provedor == "regras" and not config.usa_modelo
    assert ia.status(config)["disponivel"] is True
    r = ia.criar_cenario("3 empresas com CNPJ alfanumérico em situação inapta", config)
    assert r.tentativas == 0 and r.resposta_modelo is None
    assert r.spec["cliente"]["situacao_cadastral"] == "INAPTA"
    saida = tmp_path / "r.yaml"
    assert main(["criar", "MEI com CNPJ alfanumérico", "-o", str(saida)]) == 0
    assert saida.read_text(encoding="utf-8").startswith("# Gerado por regras do massa-br")
    assert main(["criar", "--status"]) == 0
    assert "regras (sem IA)" in capsys.readouterr().out
