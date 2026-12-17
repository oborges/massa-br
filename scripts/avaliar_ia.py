#!/usr/bin/env python3
"""Avalia um modelo de linguagem na criação de cenários do massa-br.

Roda cada descrição de scripts/avaliacao_ia.yaml, confere se o cenário gerado é válido e se
os campos esperados do plano foram acertados. Exemplos:

    python scripts/avaliar_ia.py                                    # Ollama + ibm/granite4:micro
    python scripts/avaliar_ia.py --modelo ibm/granite4:1b           # modelo menor
    python scripts/avaliar_ia.py --provedor anthropic               # usa ANTHROPIC_API_KEY
    python scripts/avaliar_ia.py --provedor openai --url http://localhost:1234/v1 --modelo qwen3-4b
    python scripts/avaliar_ia.py --casos 5 --json resultado.json    # só os 5 primeiros, salvando detalhes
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provedor", choices=ia.PROVEDORES)
    parser.add_argument("--modelo")
    parser.add_argument("--url")
    parser.add_argument("--casos", type=int, help="avalia só os N primeiros casos")
    parser.add_argument("--json", help="grava o resultado detalhado neste arquivo")
    args = parser.parse_args()

    config = ia.config_do_ambiente(provedor=args.provedor, modelo=args.modelo, url=args.url)
    casos = yaml.safe_load((RAIZ / "scripts" / "avaliacao_ia.yaml").read_text(encoding="utf-8"))[: args.casos]
    print(f"Avaliando {len(casos)} casos com {config.descricao()}\n", flush=True)

    resultados, tempos, acertos_campos, total_campos = [], [], 0, 0
    for i, caso in enumerate(casos, 1):
        esperado = caso["esperado"]
        try:
            r = ia.criar_cenario(caso["descricao"], config)
        except ia.ErroIA as exc:
            print(f"{i:2}. ✗ INVÁLIDO  {caso['descricao']}\n      {str(exc).splitlines()[0][:150]}", flush=True)
            resultados.append({"descricao": caso["descricao"], "valido": False, "erro": str(exc)})
            total_campos += len(esperado)
            continue
        erros = {
            k: {"esperado": v, "obtido": _valor(r.plano, k)} for k, v in esperado.items() if _valor(r.plano, k) != v
        }
        acertos_campos += len(esperado) - len(erros)
        total_campos += len(esperado)
        tempos.append(r.segundos)
        marca = "✓" if not erros else "~"
        print(f"{i:2}. {marca} {r.segundos:5.1f}s {r.tentativas}x  {caso['descricao']}", flush=True)
        for campo, e in erros.items():
            print(f"      {campo}: esperado {e['esperado']!r}, obtido {e['obtido']!r}")
        resultados.append(
            {"descricao": caso["descricao"], "valido": True, "erros": erros, "segundos": r.segundos, "plano": r.plano}
        )

    validos = sum(r["valido"] for r in resultados)
    perfeitos = sum(r["valido"] and not r["erros"] for r in resultados)
    print("\n" + "=" * 72)
    print(f"Modelo:              {config.descricao()}")
    print(f"Cenários válidos:    {validos}/{len(casos)} ({100 * validos / len(casos):.0f}%)")
    print(f"Cenários perfeitos:  {perfeitos}/{len(casos)} ({100 * perfeitos / len(casos):.0f}%)")
    print(f"Campos corretos:     {acertos_campos}/{total_campos} ({100 * acertos_campos / max(total_campos, 1):.0f}%)")
    if tempos:
        print(f"Tempo por cenário:   mediana {statistics.median(tempos):.1f}s · máximo {max(tempos):.1f}s")
    if args.json:
        Path(args.json).write_text(
            json.dumps({"config": config.descricao(), "resultados": resultados}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"Detalhes em {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
