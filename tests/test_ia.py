"""Testes do módulo de IA com um servidor HTTP simulado (nenhuma chamada real é feita)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from massa_br import carregar_yaml, gerar, ia
from massa_br.cli import main

PLANO_OK = {
    "id": "pj-alfanumerico-cartao-estourado",
    "nome": "Empresa com CNPJ alfanumérico e cartão acima do limite",
    "tipo_cliente": "PJ",
    "quantidade": 2,
    "cnpj_formato": "alfanumerico",
    "porte": "EPP",
    "produtos": [{"tipo": "cartao_credito", "limite_excedido": True, "limite": 20000}],
    "decisao_esperada": "RECUSADO",
    "motivo_esperado": "LIMITE_EXCEDIDO",
}


class Simulador:
    """Servidor que imita Ollama, Anthropic e APIs compatíveis com OpenAI."""

    def __init__(self) -> None:
        self.respostas: list = []  # planos (dict), texto cru (str) ou (codigo, corpo)
        self.pedidos: list[dict] = []
        self.modelos = ["ibm/granite4:micro"]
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
    r = ia.criar_cenario("duas empresas com CNPJ de letras e cartão estourado", _config(sim))
    pedido = sim.pedidos[0]
    assert pedido["path"] == "/api/chat"
    assert pedido["corpo"]["model"] == "ibm/granite4:micro"
    assert pedido["corpo"]["format"] == ia.PLANO_SCHEMA  # saída restrita ao schema
    assert pedido["corpo"]["options"]["temperature"] == 0
    assert r.tentativas == 1 and r.spec["id"] == "pj-alfanumerico-cartao-estourado"
    registros = gerar(carregar_yaml(r.yaml), seed=1)
    assert len(registros) == 2
    cartao = registros[0]["produtos"][0]
    assert cartao["limite_excedido"] and registros[0]["cliente"]["cnpj_alfanumerico"]
    assert registros[0]["resultado_esperado"] == {"decisao": "RECUSADO", "motivo": "LIMITE_EXCEDIDO"}


def test_anthropic_usa_ferramenta_com_schema(sim):
    sim.respostas = [PLANO_OK]
    r = ia.criar_cenario("x", _config(sim, "anthropic", chave="sk-teste", modelo="claude-teste"))
    pedido = sim.pedidos[0]
    assert pedido["path"] == "/v1/messages"
    assert pedido["headers"]["x-api-key"] == "sk-teste"
    assert pedido["corpo"]["tool_choice"] == {"type": "tool", "name": "definir_plano"}
    assert pedido["corpo"]["tools"][0]["input_schema"] == ia.PLANO_SCHEMA
    assert r.spec["cliente"]["tipo"] == "PJ"


def test_anthropic_sem_chave():
    with pytest.raises(ia.ErroIA, match="ANTHROPIC_API_KEY"):
        ia.criar_cenario("x", ia.ConfigIA(provedor="anthropic", chave=""))


def test_openai_compativel_com_json_schema(sim):
    sim.respostas = ["```json\n" + json.dumps(PLANO_OK) + "\n```"]  # tolera cercas de código
    r = ia.criar_cenario("x", _config(sim, "openai", modelo="qualquer", chave="k"))
    pedido = sim.pedidos[0]
    assert pedido["path"] == "/v1/chat/completions"
    assert pedido["headers"]["authorization"] == "Bearer k"
    assert pedido["corpo"]["response_format"]["type"] == "json_schema"
    assert r.spec["resultado_esperado"]["motivo"] == "LIMITE_EXCEDIDO"


def test_openai_cai_para_json_object_quando_nao_suporta_schema(sim):
    sim.respostas = [(400, {"error": "response_format json_schema is not supported"}), PLANO_OK]
    r = ia.criar_cenario("x", _config(sim, "openai", modelo="m"))
    assert [p["corpo"]["response_format"]["type"] for p in sim.pedidos] == ["json_schema", "json_object"]
    assert r.tentativas == 1


def test_openai_exige_modelo():
    with pytest.raises(ia.ErroIA, match="MASSA_BR_IA_MODELO"):
        ia.criar_cenario("x", ia.ConfigIA(provedor="openai"))


def test_corrige_plano_invalido_com_a_mensagem_de_erro(sim):
    ruim = {**PLANO_OK, "tipo_cliente": "XX"}
    sim.respostas = [ruim, "isto não é json", PLANO_OK]
    r = ia.criar_cenario("x", _config(sim))
    assert r.tentativas == 3
    ultima = sim.pedidos[-1]["corpo"]["messages"]
    assert "Corrija" in json.dumps(ultima, ensure_ascii=False) or "Responda só" in json.dumps(
        ultima, ensure_ascii=False
    )


def test_desiste_depois_das_tentativas(sim):
    sim.respostas = ["{}", "{}", "{}"]
    with pytest.raises(ia.ErroIA, match="3 tentativas"):
        ia.criar_cenario("x", _config(sim))


def test_erros_acionaveis_do_ollama(sim):
    sim.respostas = [(404, {"error": "model 'ibm/granite4:micro' not found"})]
    with pytest.raises(ia.ErroIA, match="ollama pull"):
        ia.criar_cenario("x", _config(sim))
    with pytest.raises(ia.ErroIA, match="Não consegui falar com o Ollama"):
        ia.criar_cenario("x", ia.ConfigIA(url="http://127.0.0.1:9"))


def test_status(sim):
    assert ia.status(_config(sim))["disponivel"] is True
    sim.modelos = ["llama3.2:3b"]
    assert "ollama pull" in ia.status(_config(sim))["mensagem"]
    assert ia.status(ia.ConfigIA(url="http://127.0.0.1:9"))["disponivel"] is False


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
    assert (ollama.modelo, ollama.url) == ("ibm/granite4:micro", "http://localhost:11434")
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
    monkeypatch.setenv("MASSA_BR_IA_URL", sim.url)
    sim.respostas = [PLANO_OK]
    saida = tmp_path / "c.yaml"
    assert main(["criar", "empresas", "com", "cartão", "estourado", "-o", str(saida)]) == 0
    texto = saida.read_text(encoding="utf-8")
    assert texto.startswith("# Gerado por IA") and "descricao: empresas com cartão estourado" in texto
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

    monkeypatch.setenv("MASSA_BR_IA_URL", sim.url)
    cliente = TestClient(app)
    assert cliente.get("/api/ia/status").json()["disponivel"] is True
    sim.respostas = [PLANO_OK]
    r = cliente.post("/api/ia/criar", json={"descricao": "empresas com cartão estourado"})
    assert r.status_code == 200 and "pj-alfanumerico-cartao-estourado" in r.json()["yaml"]
    teste = cliente.post("/api/testes/executar", json={"yaml": r.json()["yaml"], "quantidade": 2, "seed": 1}).json()
    assert teste["falhou"] == 0  # a API de exemplo concorda com o cenário gerado
    monkeypatch.setenv("MASSA_BR_IA_URL", "http://127.0.0.1:9")
    erro = cliente.post("/api/ia/criar", json={"descricao": "qualquer coisa"})
    assert erro.status_code == 422 and "ollama pull" in erro.json()["detail"]
