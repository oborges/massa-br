"""massa-br Studio: app web local para explorar e testar o massa-br.

Para iniciar, veja studio/README.md. Em resumo, a partir da raiz do repositório:

    python studio/iniciar.py                 # cria o ambiente, instala e abre o navegador
    uvicorn studio.app:app --port 8765       # se o ambiente já estiver pronto
"""

from __future__ import annotations

import hashlib
import io
import json
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import massa_br
from massa_br import documentos as doc
from massa_br.cenarios import Cenario, CenarioInvalido, carregar, carregar_yaml, catalogo, gerar
from massa_br.exportadores import para_json, para_sql, salvar_csv

try:  # funciona com `uvicorn studio.app:app` e rodando de dentro de studio/
    from .sistema_exemplo import MODOS, avaliar
except ImportError:  # pragma: no cover
    from sistema_exemplo import MODOS, avaliar

ESTATICOS = Path(__file__).parent / "static"

app = FastAPI(
    title="massa-br Studio",
    version=massa_br.__version__,
    description="Gere massa de teste sintética e teste uma API de abertura de conta com ela.",
)
app.mount("/static", StaticFiles(directory=ESTATICOS), name="static")


# ------------------------------------------------------------------- modelos


class PedidoGeracao(BaseModel):
    cenarios: list[str] = Field(default_factory=list, description="ids do catálogo")
    yaml: str | None = Field(None, description="cenário próprio em YAML (opcional)")
    quantidade: int = Field(3, ge=1, le=500)
    seed: int | None = 42
    data_referencia: date | None = None


class PedidoExportacao(PedidoGeracao):
    formato: Literal["json", "sql", "csv"] = "json"


class PedidoTestes(PedidoGeracao):
    todos: bool = False
    modo: str = "correto"
    url_alvo: str | None = Field(None, description="URL de uma API própria (POST com o registro em JSON)")


class PedidoYaml(BaseModel):
    yaml: str


class PedidoChecagem(BaseModel):
    documentos: list[str]


class PedidoIA(BaseModel):
    descricao: str = Field(..., min_length=3, max_length=2000)
    modelo: str | None = Field(None, description="sobrescreve MASSA_BR_IA_MODELO")


# ------------------------------------------------------------------ helpers


def _resumo(c: Cenario) -> dict:
    esperado = c.spec.get("resultado_esperado") or {}
    return {
        "id": c.id,
        "nome": c.nome,
        "descricao": c.descricao,
        "tags": c.tags,
        "tipo": c.spec["cliente"]["tipo"],
        "decisao": esperado.get("decisao"),
        "motivo": esperado.get("motivo"),
    }


def _cenarios_do_pedido(p: PedidoGeracao, todos: bool = False) -> list[Cenario]:
    try:
        lista = catalogo() if todos else [carregar(c) for c in dict.fromkeys(p.cenarios)]
        if p.yaml and p.yaml.strip():
            lista.append(carregar_yaml(p.yaml, origem="editor"))
    except CenarioInvalido as exc:
        raise HTTPException(422, str(exc)) from exc
    if not lista:
        raise HTTPException(422, "Escolha ao menos um cenário.")
    return lista


def _gerar(p: PedidoGeracao, todos: bool = False) -> list[dict]:
    registros = []
    for i, cenario in enumerate(_cenarios_do_pedido(p, todos)):
        registros += gerar(
            cenario,
            quantidade=p.quantidade,
            seed=None if p.seed is None else p.seed + i,
            data_referencia=p.data_referencia or date.today(),
        )
    return registros


def _impressao_digital(registros: list[dict]) -> str:
    return hashlib.sha256(json.dumps(registros, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _documento(cliente: dict) -> str:
    return cliente.get("cnpj_formatado") or cliente.get("cpf_formatado") or ""


# ---------------------------------------------------------------------- UI


@app.get("/", include_in_schema=False)
def inicio() -> FileResponse:
    return FileResponse(ESTATICOS / "index.html")


@app.get("/api/info", tags=["massa-br"])
def info() -> dict:
    return {"versao": massa_br.__version__, "cenarios": len(catalogo()), "modos": MODOS, "hoje": date.today()}


# ---------------------------------------------------------------- cenários


@app.get("/api/cenarios", tags=["massa-br"])
def listar_cenarios(tag: str | None = None) -> list[dict]:
    return [_resumo(c) for c in catalogo(tag=tag)]


@app.get("/api/cenarios/{cenario_id}", tags=["massa-br"], response_class=PlainTextResponse)
def mostrar_cenario(cenario_id: str) -> str:
    try:
        c = carregar(cenario_id)
    except CenarioInvalido as exc:
        raise HTTPException(404, str(exc)) from exc
    return yaml.safe_dump(c.spec, allow_unicode=True, sort_keys=False)


@app.post("/api/cenarios/validar", tags=["massa-br"])
def validar_cenario(p: PedidoYaml) -> dict:
    try:
        c = carregar_yaml(p.yaml, origem="editor")
    except CenarioInvalido as exc:
        return {"ok": False, "erros": str(exc).split("\n  - ")[1:] or [str(exc)]}
    return {
        "ok": True,
        "cenario": _resumo(c),
        "resolvido": yaml.safe_dump(c.spec, allow_unicode=True, sort_keys=False),
    }


# ------------------------------------------------------------------ geração


@app.post("/api/gerar", tags=["massa-br"])
def gerar_massa(p: PedidoGeracao) -> dict:
    registros = _gerar(p)
    return {"total": len(registros), "impressao_digital": _impressao_digital(registros), "registros": registros}


@app.post("/api/exportar", tags=["massa-br"])
def exportar(p: PedidoExportacao) -> Response:
    registros = _gerar(p)
    if p.formato == "json":
        return Response(
            para_json(registros),
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=massa.json"},
        )
    if p.formato == "sql":
        return Response(
            para_sql(registros),
            media_type="application/sql",
            headers={"Content-Disposition": "attachment; filename=massa.sql"},
        )
    import tempfile

    buffer = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for caminho in salvar_csv(registros, tmp):
            zf.write(caminho, caminho.name)
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=massa-csv.zip"},
    )


# --------------------------------------------------------------- documentos


@app.get("/api/documentos/gerar", tags=["documentos"])
def gerar_documentos(
    tipo: Literal["cnpj", "cpf"] = "cnpj",
    quantidade: int = Query(5, ge=1, le=100),
    numerico: bool = False,
    filial: bool = False,
    invalido: bool = False,
    seed: int | None = None,
) -> list[dict]:
    import random

    rng = random.Random(seed)
    saida = []
    for _ in range(quantidade):
        if tipo == "cpf":
            valor = doc.gerar_cpf(rng, valido=not invalido)
            saida.append({"valor": valor, "formatado": doc.formatar_cpf(valor), "valido": doc.validar_cpf(valor)})
        else:
            valor = doc.gerar_cnpj(
                rng, alfanumerico=not numerico, ordem=None if filial else "0001", valido=not invalido
            )
            saida.append({"valor": valor, "formatado": doc.formatar_cnpj(valor), "valido": doc.validar_cnpj(valor)})
    return saida


@app.post("/api/documentos/checar", tags=["documentos"])
def checar_documentos(p: PedidoChecagem) -> list[dict]:
    saida = []
    for original in p.documentos:
        limpo = doc.limpar(original)
        if not limpo:
            continue
        if len(limpo) == 11 and limpo.isdigit():
            tipo, ok = "CPF", doc.validar_cpf(limpo)
        elif len(limpo) == 14:
            tipo = "CNPJ alfanumérico" if doc.cnpj_e_alfanumerico(limpo) else "CNPJ numérico"
            ok = doc.validar_cnpj(limpo)
        else:
            tipo, ok = "formato desconhecido", False
        saida.append({"documento": original, "tipo": tipo, "valido": ok})
    return saida


@app.get("/api/documentos/explicar-cnpj", tags=["documentos"])
def explicar_cnpj(cnpj: str) -> dict:
    """Mostra o cálculo do dígito verificador posição por posição."""
    limpo = doc.limpar(cnpj)
    base = limpo[:12]
    if len(base) != 12 or not all(c.isdigit() or "A" <= c <= "Z" for c in base):
        raise HTTPException(422, "Informe ao menos as 12 primeiras posições (0-9, A-Z).")
    etapas = []
    valores = [ord(c) - 48 for c in base]
    caracteres = list(base)
    for n, pesos in ((1, (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)), (2, (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2))):
        linhas = [
            {"caractere": c, "valor": v, "peso": p, "produto": v * p} for c, v, p in zip(caracteres, valores, pesos)
        ]
        soma = sum(linha["produto"] for linha in linhas)
        resto = soma % 11
        dv = 0 if resto < 2 else 11 - resto
        etapas.append({"dv": n, "linhas": linhas, "soma": soma, "resto": resto, "resultado": dv})
        valores.append(dv)
        caracteres.append(str(dv))
    calculado = f"{etapas[0]['resultado']}{etapas[1]['resultado']}"
    informado = limpo[12:14] if len(limpo) >= 14 else None
    return {
        "base": base,
        "dv_calculado": calculado,
        "dv_informado": informado,
        "valido": informado == calculado if informado else None,
        "formatado": doc.formatar_cnpj(base + calculado),
        "etapas": etapas,
    }


# ---------------------------------------------------------- IA (opcional)


@app.get("/api/ia/status", tags=["IA (opcional)"])
def ia_status() -> dict:
    """Mostra o provedor configurado (variáveis MASSA_BR_IA_*) e se ele está pronto."""
    from massa_br import ia

    return ia.status()


@app.post("/api/ia/criar", tags=["IA (opcional)"])
def ia_criar(p: PedidoIA) -> dict:
    """Cria um cenário YAML a partir de uma descrição em português."""
    from massa_br import ia

    try:
        r = ia.criar_cenario(p.descricao, ia.config_do_ambiente(modelo=p.modelo))
    except ia.ErroIA as exc:
        raise HTTPException(422, str(exc)) from exc
    origem = "regras do massa-br" if r.tentativas == 0 else "IA"
    return {
        "yaml": f"# Gerado por {origem} a partir da descrição. Revise antes de versionar.\n" + r.yaml,
        "avisos": r.avisos,
        "tentativas": r.tentativas,
        "segundos": r.segundos,
        "config": r.config,
        "plano": r.plano,
    }


# ------------------------------------------------- sistema de exemplo (SUT)


@app.post("/sut/abrir-conta", tags=["sistema de exemplo"])
def sut_abrir_conta(registro: dict[str, Any], modo: str = "correto", data_referencia: date | None = None) -> dict:
    """API de abertura de conta fictícia. Recebe um registro do massa-br e devolve a decisão."""
    try:
        return avaliar(registro, modo=modo, hoje=data_referencia)
    except (KeyError, ValueError) as exc:
        raise HTTPException(422, f"Registro inválido: {exc}") from exc


def _chamar_externa(url: str, registro: dict) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(registro).encode(), headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return {"decisao": f"HTTP_{exc.code}", "motivo": exc.read().decode(errors="replace")[:200]}
    except Exception as exc:  # noqa: BLE001
        return {"decisao": "ERRO_CHAMADA", "motivo": str(exc)[:200]}


@app.post("/api/testes/executar", tags=["testes"])
def executar_testes(p: PedidoTestes) -> dict:
    """Gera a massa e envia cada registro ao sistema sob teste, comparando com o resultado esperado."""
    if p.modo not in MODOS and not p.url_alvo:
        raise HTTPException(422, f"Modo desconhecido: {p.modo}")
    hoje = p.data_referencia or date.today()
    registros = _gerar(p, todos=p.todos)
    resultados = []
    inicio = time.perf_counter()
    for r in registros:
        t0 = time.perf_counter()
        obtido = _chamar_externa(p.url_alvo, r) if p.url_alvo else avaliar(r, modo=p.modo, hoje=hoje)
        ms = round((time.perf_counter() - t0) * 1000, 2)
        esperado = r.get("resultado_esperado") or {}
        ok_decisao = obtido.get("decisao") == esperado.get("decisao")
        ok_motivo = not esperado.get("motivo") or obtido.get("motivo") == esperado.get("motivo")
        resultados.append(
            {
                "cenario": r["cenario"],
                "tipo": r["cliente"]["tipo"],
                "documento": _documento(r["cliente"]),
                "esperado": esperado,
                "obtido": {"decisao": obtido.get("decisao"), "motivo": obtido.get("motivo")},
                "passou": ok_decisao and ok_motivo,
                "ms": ms,
                "registro": r,
            }
        )
    passou = sum(x["passou"] for x in resultados)
    return {
        "alvo": p.url_alvo or f"API de exemplo · {MODOS[p.modo]}",
        "total": len(resultados),
        "passou": passou,
        "falhou": len(resultados) - passou,
        "duracao_ms": round((time.perf_counter() - inicio) * 1000, 1),
        "resultados": resultados,
    }
