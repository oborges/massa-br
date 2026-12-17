#!/usr/bin/env python3
"""Avalia a criação de cenários em linguagem natural do massa-br.

Usa dois conjuntos de casos:

- desenvolvimento (scripts/avaliacao_ia.yaml): usado para ajustar prompt e regras;
- validação (scripts/avaliacao_ia_validacao.yaml, v2): frases novas, NUNCA usadas para ajustar.
  É o número que vale para comparar modelos. A v1 (validacao-v1) fica como histórico.

Exemplos:

    python scripts/avaliar_ia.py                                    # Ollama + ibm/granite4:tiny-h
    python scripts/avaliar_ia.py --sem-modelo                       # só as regras (linha de base)
    python scripts/avaliar_ia.py --modelo ibm/granite4:1b
    python scripts/avaliar_ia.py --provedor anthropic
    python scripts/avaliar_ia.py --provedor openai --url http://localhost:1234/v1 --modelo qwen3-4b
    python scripts/avaliar_ia.py --conjunto validacao --json resultado.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from massa_br import ia  # noqa: E402

CONJUNTOS = {
    "desenvolvimento": RAIZ / "scripts" / "avaliacao_ia.yaml",
    "validacao": RAIZ / "scripts" / "avaliacao_ia_validacao.yaml",
    "validacao-v1": RAIZ / "scripts" / "avaliacao_ia_validacao_v1.yaml",  # histórico, não neutro
}
PADRAO = ["desenvolvimento", "validacao"]


def _valor(plano: dict, caminho: str):
    atual = plano
    for parte in caminho.split("."):
        if isinstance(atual, list):
            atual = atual[int(parte)] if parte.isdigit() and int(parte) < len(atual) else None
        elif isinstance(atual, dict):
            atual = atual.get(parte)
        else:
            return None
    return atual


def avaliar(nome: str, casos: list[dict], config: ia.ConfigIA | None, usar_modelo: bool) -> dict:
    print(f"\n── {nome} ({len(casos)} casos)", flush=True)
    resultados, tempos, acertos, total = [], [], 0, 0
    for i, caso in enumerate(casos, 1):
        esperado = caso["esperado"]
        total += len(esperado)
        try:
            r = ia.criar_cenario(caso["descricao"], config, usar_modelo=usar_modelo)
        except ia.ErroIA as exc:
            print(f"{i:2}. ✗ INVÁLIDO  {caso['descricao']}\n      {str(exc).splitlines()[0][:150]}", flush=True)
            resultados.append({"descricao": caso["descricao"], "valido": False, "erro": str(exc)})
            continue
        erros = {}
        for campo, valor in esperado.items():
            obtido = _valor(r.plano, campo)
            if obtido != valor:
                erros[campo] = {"esperado": valor, "obtido": obtido}
        acertos += len(esperado) - len(erros)
        tempos.append(r.segundos)
        print(f"{i:2}. {'✓' if not erros else '~'} {r.segundos:5.1f}s  {caso['descricao']}", flush=True)
        for campo, e in erros.items():
            print(f"      {campo}: esperado {e['esperado']!r}, obtido {e['obtido']!r}")
        resultados.append(
            {
                "descricao": caso["descricao"],
                "valido": True,
                "erros": erros,
                "segundos": r.segundos,
                "pistas": r.pistas,
                "resposta_modelo": r.resposta_modelo,
                "plano": r.plano,
            }
        )
    validos = sum(x["valido"] for x in resultados)
    perfeitos = sum(x["valido"] and not x["erros"] for x in resultados)
    return {
        "conjunto": nome,
        "casos": len(casos),
        "validos": validos,
        "perfeitos": perfeitos,
        "campos_corretos": acertos,
        "campos_total": total,
        "mediana_s": statistics.median(tempos) if tempos else None,
        "resultados": resultados,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provedor", choices=ia.PROVEDORES)
    parser.add_argument("--modelo")
    parser.add_argument("--url")
    parser.add_argument("--sem-modelo", action="store_true", help="usa só as regras, sem chamar modelo nenhum")
    parser.add_argument("--conjunto", choices=[*CONJUNTOS, "todos"], default="todos")
    parser.add_argument("--json", help="grava o resultado detalhado neste arquivo")
    args = parser.parse_args()

    if args.sem_modelo:
        config, rotulo = None, "só regras (sem modelo)"
    else:
        config = ia.config_do_ambiente(provedor=args.provedor, modelo=args.modelo, url=args.url)
        rotulo = f"regras + {config.descricao()}"
    print(f"Avaliando com {rotulo}")
    nomes = PADRAO if args.conjunto == "todos" else [args.conjunto]
    resumos = []
    for nome in nomes:
        casos = yaml.safe_load(CONJUNTOS[nome].read_text(encoding="utf-8"))
        resumos.append(avaliar(nome, casos, config, not args.sem_modelo))

    print("\n" + "=" * 78)
    print(f"{rotulo}\n")
    print(f"{'conjunto':<17}{'válidos':>10}{'perfeitos':>12}{'campos corretos':>19}{'mediana':>10}")
    for r in resumos:
        pct = 100 * r["campos_corretos"] / max(r["campos_total"], 1)
        tempo = f"{r['mediana_s']:.1f}s" if r["mediana_s"] is not None else "-"
        print(
            f"{r['conjunto']:<17}{r['validos']:>5}/{r['casos']:<4}{r['perfeitos']:>7}/{r['casos']:<4}"
            f"{r['campos_corretos']:>9}/{r['campos_total']:<4}({pct:3.0f}%){tempo:>9}"
        )
    print("\nO conjunto de validação é o que vale: ele nunca é usado para ajustar regras ou prompt.")
    if args.json:
        Path(args.json).write_text(
            json.dumps({"config": rotulo, "conjuntos": resumos}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Detalhes em {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
