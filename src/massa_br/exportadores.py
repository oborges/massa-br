"""Exporta registros gerados para JSON, JSON Lines, CSV (uma tabela por arquivo) ou SQL."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

__all__ = ["FORMATOS", "para_json", "para_jsonl", "para_sql", "para_tabelas", "salvar_csv"]

FORMATOS = ("json", "jsonl", "csv", "sql")
ORDEM_TABELAS = ("casos_teste", "clientes", "socios", "contas", "produtos", "eventos")


def para_json(registros: list[dict]) -> str:
    return json.dumps(registros, ensure_ascii=False, indent=2) + "\n"


def para_jsonl(registros: list[dict]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in registros)


def _achatar(dados: dict, prefixo: str = "") -> dict:
    plano: dict[str, Any] = {}
    for chave, valor in dados.items():
        nome = f"{prefixo}{chave}"
        if isinstance(valor, dict):
            plano.update(_achatar(valor, f"{nome}_"))
        elif isinstance(valor, list):
            plano[nome] = json.dumps(valor, ensure_ascii=False)
        else:
            plano[nome] = valor
    return plano


def para_tabelas(registros: list[dict]) -> dict[str, list[dict]]:
    """Normaliza os registros em tabelas relacionais ligadas por ids."""
    tabelas: dict[str, list[dict]] = {nome: [] for nome in ORDEM_TABELAS}
    for r in registros:
        cliente = dict(r["cliente"])
        socios = cliente.pop("socios", [])
        esperado = r.get("resultado_esperado") or {}
        tabelas["casos_teste"].append(
            {
                "id": r["id"],
                "cenario": r["cenario"],
                "cliente_id": cliente["id"],
                "decisao_esperada": esperado.get("decisao"),
                "motivo_esperado": esperado.get("motivo"),
                "sintetico": r.get("_sintetico", False),
            }
        )
        tabelas["clientes"].append(_achatar(cliente))
        for socio in socios:
            tabelas["socios"].append({"empresa_id": cliente["id"], **_achatar(socio)})
        if r.get("conta"):
            tabelas["contas"].append(_achatar(r["conta"]))
        tabelas["produtos"].extend(_achatar(p) for p in r.get("produtos", []))
        tabelas["eventos"].extend(_achatar(e) for e in r.get("eventos", []))
    return tabelas


def _colunas(linhas: list[dict]) -> list[str]:
    colunas: list[str] = []
    for linha in linhas:
        for chave in linha:
            if chave not in colunas:
                colunas.append(chave)
    return colunas


def salvar_csv(registros: list[dict], diretorio: str | Path) -> list[Path]:
    """Grava um CSV por tabela (apenas tabelas não vazias) e retorna os caminhos."""
    diretorio = Path(diretorio)
    diretorio.mkdir(parents=True, exist_ok=True)
    gravados = []
    for nome, linhas in para_tabelas(registros).items():
        if not linhas:
            continue
        caminho = diretorio / f"{nome}.csv"
        with caminho.open("w", newline="", encoding="utf-8") as arq:
            escritor = csv.DictWriter(arq, fieldnames=_colunas(linhas), extrasaction="ignore")
            escritor.writeheader()
            escritor.writerows(linhas)
        gravados.append(caminho)
    return gravados


def _sql_valor(valor: Any) -> str:
    if valor is None:
        return "NULL"
    if isinstance(valor, bool):
        return "TRUE" if valor else "FALSE"
    if isinstance(valor, (int, float)):
        return repr(valor)
    return "'" + str(valor).replace("'", "''") + "'"


def _sql_tipo(valores: list[Any]) -> str:
    presentes = [v for v in valores if v is not None]
    if presentes and all(isinstance(v, bool) for v in presentes):
        return "BOOLEAN"
    if presentes and all(isinstance(v, int) and not isinstance(v, bool) for v in presentes):
        return "BIGINT"
    if presentes and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in presentes):
        return "NUMERIC(18,2)"
    return "TEXT"


def para_sql(registros: list[dict], *, prefixo_tabela: str = "", criar_tabelas: bool = True) -> str:
    """Gera SQL ANSI (CREATE TABLE IF NOT EXISTS + INSERT) compatível com PostgreSQL e SQLite."""
    saida = io.StringIO()
    saida.write("-- Massa de teste SINTÉTICA gerada por massa-br. Não contém dados reais.\n")
    for nome, linhas in para_tabelas(registros).items():
        if not linhas:
            continue
        tabela = f"{prefixo_tabela}{nome}"
        colunas = _colunas(linhas)
        if criar_tabelas:
            definicoes = []
            for col in colunas:
                tipo = _sql_tipo([linha.get(col) for linha in linhas])
                definicoes.append(f"  {col} {tipo}{' PRIMARY KEY' if col == 'id' else ''}")
            saida.write(f"\nCREATE TABLE IF NOT EXISTS {tabela} (\n" + ",\n".join(definicoes) + "\n);\n")
        for linha in linhas:
            valores = ", ".join(_sql_valor(linha.get(c)) for c in colunas)
            saida.write(f"INSERT INTO {tabela} ({', '.join(colunas)}) VALUES ({valores});\n")
    return saida.getvalue()
