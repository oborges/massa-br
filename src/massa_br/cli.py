"""Interface de linha de comando: ``massa-br``."""

from __future__ import annotations

import argparse
import random
import sys
from datetime import date
from pathlib import Path

import yaml

from . import __version__
from . import documentos as doc
from .cenarios import CenarioInvalido, carregar, catalogo, gerar
from .exportadores import FORMATOS, para_json, para_jsonl, para_sql, salvar_csv


def _cmd_listar(args: argparse.Namespace) -> int:
    cenarios = catalogo(tag=args.tag)
    if args.diretorio:
        extras = [carregar(p, diretorios_extras=[args.diretorio]) for p in sorted(Path(args.diretorio).glob("*.y*ml"))]
        cenarios += [c for c in extras if args.tag is None or args.tag in c.tags]
    if not cenarios:
        print("Nenhum cenário encontrado.", file=sys.stderr)
        return 1
    largura = max(len(c.id) for c in cenarios)
    for c in cenarios:
        esperado = (c.spec.get("resultado_esperado") or {}).get("decisao", "-")
        print(f"{c.id:<{largura}}  {esperado:<14}  {c.nome}")
        if args.detalhes:
            print(f"{'':<{largura}}  tags: {', '.join(c.tags)}")
    return 0


def _cmd_mostrar(args: argparse.Namespace) -> int:
    cenario = carregar(args.cenario, diretorios_extras=_extras(args))
    print(f"# origem: {cenario.origem} (herança já resolvida)")
    print(yaml.safe_dump(cenario.spec, allow_unicode=True, sort_keys=False), end="")
    return 0


def _cmd_validar(args: argparse.Namespace) -> int:
    falhas = 0
    for arquivo in args.arquivos:
        try:
            carregar(arquivo, diretorios_extras=_extras(args))
            print(f"ok     {arquivo}")
        except CenarioInvalido as exc:
            falhas += 1
            print(f"ERRO   {exc}", file=sys.stderr)
    return 1 if falhas else 0


def _cmd_gerar(args: argparse.Namespace) -> int:
    extras = _extras(args)
    referencias = list(args.cenarios)
    if args.tag:
        referencias += [c.id for c in catalogo(tag=args.tag)]
    if args.todos:
        referencias += [c.id for c in catalogo()]
    if not referencias:
        print("Informe ao menos um cenário, --tag ou --todos.", file=sys.stderr)
        return 2

    data_ref = date.fromisoformat(args.data_referencia) if args.data_referencia else date.today()
    registros = []
    for i, ref in enumerate(dict.fromkeys(referencias)):
        seed = None if args.seed is None else args.seed + i
        registros += gerar(
            carregar(ref, diretorios_extras=extras),
            quantidade=args.quantidade,
            seed=seed,
            data_referencia=data_ref,
            marcar_sintetico=not args.sem_marcacao,
        )

    if args.formato == "csv":
        destino = Path(args.saida or "massa-csv")
        for caminho in salvar_csv(registros, destino):
            print(f"gravado {caminho}", file=sys.stderr)
        return 0

    texto = {"json": para_json, "jsonl": para_jsonl, "sql": para_sql}[args.formato](registros)
    if args.saida:
        Path(args.saida).parent.mkdir(parents=True, exist_ok=True)
        Path(args.saida).write_text(texto, encoding="utf-8")
        print(f"gravado {args.saida} ({len(registros)} registros)", file=sys.stderr)
    else:
        sys.stdout.write(texto)
    return 0


def _cmd_cpf(args: argparse.Namespace) -> int:
    rng = random.Random(args.seed)
    for _ in range(args.quantidade):
        cpf = doc.gerar_cpf(rng, valido=not args.invalido)
        print(doc.formatar_cpf(cpf) if args.formatado else cpf)
    return 0


def _cmd_cnpj(args: argparse.Namespace) -> int:
    rng = random.Random(args.seed)
    for _ in range(args.quantidade):
        cnpj = doc.gerar_cnpj(
            rng, alfanumerico=not args.numerico, ordem=None if args.filial else "0001", valido=not args.invalido
        )
        print(doc.formatar_cnpj(cnpj) if args.formatado else cnpj)
    return 0


def _cmd_checar(args: argparse.Namespace) -> int:
    falhas = 0
    for documento in args.documentos:
        limpo = doc.limpar(documento)
        if len(limpo) == 11 and limpo.isdigit():
            tipo, ok = "CPF", doc.validar_cpf(limpo)
        elif len(limpo) == 14:
            tipo = "CNPJ alfanumérico" if doc.cnpj_e_alfanumerico(limpo) else "CNPJ numérico"
            ok = doc.validar_cnpj(limpo)
        else:
            tipo, ok = "desconhecido", False
        falhas += not ok
        print(f"{'válido  ' if ok else 'INVÁLIDO'}  {tipo:<18}  {documento}")
    return 1 if falhas else 0


def _cmd_schema(args: argparse.Namespace) -> int:
    from .schema import schema_json

    texto = schema_json()
    if args.saida:
        Path(args.saida).write_text(texto, encoding="utf-8")
        print(f"gravado {args.saida}", file=sys.stderr)
    else:
        sys.stdout.write(texto)
    return 0


def _cmd_criar(args: argparse.Namespace) -> int:
    from . import ia

    config = ia.config_do_ambiente(provedor=args.provedor, modelo=args.modelo, url=args.url)
    if args.status:
        s = ia.status(config)
        alvo = (
            "regras (sem IA)" if s.get("provedor") == "regras" else f"{s.get('provedor', '-')} · {s.get('modelo', '-')}"
        )
        print(f"{'pronto' if s['disponivel'] else 'indisponível'}: {alvo}")
        print(s["mensagem"])
        return 0 if s["disponivel"] else 1
    descricao = " ".join(args.descricao).strip()
    if not descricao:
        print('Descreva o cenário entre aspas. Ex.: massa-br criar "3 MEIs com CNPJ alfanumérico"', file=sys.stderr)
        return 2
    print(f"• Gerando com {config.descricao()}…", file=sys.stderr)
    try:
        r = ia.criar_cenario(descricao, config)
    except ia.ErroIA as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    for aviso in r.avisos:
        print(f"aviso: {aviso}", file=sys.stderr)
    if config.usa_modelo:
        print(
            f"• Cenário válido em {r.segundos}s ({r.tentativas} tentativa(s)). Revise antes de usar.", file=sys.stderr
        )
    else:
        print(
            "• Cenário criado só com regras. Revise antes de usar; com um modelo configurado a leitura", file=sys.stderr
        )
        print("  de paráfrases melhora (veja docs/ia.md).", file=sys.stderr)
    origem = "IA" if config.usa_modelo else "regras do massa-br"
    texto = f"# Gerado por {origem} a partir da descrição abaixo. Revise antes de versionar.\n" + r.yaml
    if args.saida:
        Path(args.saida).parent.mkdir(parents=True, exist_ok=True)
        Path(args.saida).write_text(texto, encoding="utf-8")
        print(f"gravado {args.saida}", file=sys.stderr)
    else:
        sys.stdout.write(texto)
    return 0


def _extras(args: argparse.Namespace) -> list[Path]:
    return [Path(args.diretorio)] if getattr(args, "diretorio", None) else []


def criar_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="massa-br",
        description="Massa de teste sintética para o domínio bancário brasileiro (CPF, CNPJ alfanumérico, contas).",
    )
    p.add_argument("--version", action="version", version=f"massa-br {__version__}")
    sub = p.add_subparsers(dest="comando", required=True)

    def com_diretorio(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("-d", "--diretorio", help="diretório com cenários próprios (além do catálogo)")

    sp = sub.add_parser("listar", help="lista os cenários do catálogo")
    sp.add_argument("-t", "--tag", help="filtra por tag (ex.: cnpj-alfanumerico)")
    sp.add_argument("--detalhes", action="store_true", help="mostra as tags de cada cenário")
    com_diretorio(sp)
    sp.set_defaults(func=_cmd_listar)

    sp = sub.add_parser("mostrar", help="mostra um cenário com a herança resolvida")
    sp.add_argument("cenario", help="id do catálogo ou caminho de um .yaml")
    com_diretorio(sp)
    sp.set_defaults(func=_cmd_mostrar)

    sp = sub.add_parser("validar", help="valida arquivos de cenário")
    sp.add_argument("arquivos", nargs="+")
    com_diretorio(sp)
    sp.set_defaults(func=_cmd_validar)

    sp = sub.add_parser("gerar", help="gera a massa de um ou mais cenários")
    sp.add_argument("cenarios", nargs="*", help="ids do catálogo ou caminhos de .yaml")
    sp.add_argument("-t", "--tag", help="inclui todos os cenários do catálogo com esta tag")
    sp.add_argument("--todos", action="store_true", help="inclui todos os cenários do catálogo")
    sp.add_argument("-n", "--quantidade", type=int, help="registros por cenário (padrão: o do cenário)")
    sp.add_argument("-s", "--seed", type=int, help="semente para resultados reproduzíveis")
    sp.add_argument("--data-referencia", help="'hoje' da geração, AAAA-MM-DD (padrão: hoje)")
    sp.add_argument("-f", "--formato", choices=FORMATOS, default="json")
    sp.add_argument("-o", "--saida", help="arquivo de saída (ou diretório, para csv)")
    sp.add_argument("--sem-marcacao", action="store_true", help="não inclui o campo _sintetico")
    com_diretorio(sp)
    sp.set_defaults(func=_cmd_gerar)

    sp = sub.add_parser("cpf", help="gera CPFs avulsos")
    sp.add_argument("-n", "--quantidade", type=int, default=1)
    sp.add_argument("-s", "--seed", type=int)
    sp.add_argument("--formatado", action="store_true")
    sp.add_argument("--invalido", action="store_true", help="gera com dígito verificador errado")
    sp.set_defaults(func=_cmd_cpf)

    sp = sub.add_parser("cnpj", help="gera CNPJs avulsos (alfanuméricos por padrão)")
    sp.add_argument("-n", "--quantidade", type=int, default=1)
    sp.add_argument("-s", "--seed", type=int)
    sp.add_argument("--numerico", action="store_true", help="gera no formato numérico tradicional")
    sp.add_argument("--filial", action="store_true", help="ordem de estabelecimento diferente de 0001")
    sp.add_argument("--formatado", action="store_true")
    sp.add_argument("--invalido", action="store_true", help="gera com dígito verificador errado")
    sp.set_defaults(func=_cmd_cnpj)

    sp = sub.add_parser("schema", help="imprime o JSON Schema dos cenários (para editores)")
    sp.add_argument("-o", "--saida", help="arquivo de saída")
    sp.set_defaults(func=_cmd_schema)

    sp = sub.add_parser(
        "criar",
        help="cria um cenário a partir de uma descrição em português (IA opcional)",
        description="Cria um cenário YAML a partir de uma descrição. Sem configuração, usa só regras (sem IA). "
        "Para usar um modelo: MASSA_BR_IA_PROVEDOR (ollama, anthropic, openai), MASSA_BR_IA_MODELO, "
        "MASSA_BR_IA_URL e a chave de API, quando houver. Veja docs/ia.md.",
    )
    sp.add_argument("descricao", nargs="*", help="descrição do cenário, entre aspas")
    sp.add_argument("-o", "--saida", help="arquivo .yaml de saída (padrão: saída padrão)")
    sp.add_argument(
        "--provedor", choices=["regras", "ollama", "anthropic", "openai"], help="sobrescreve MASSA_BR_IA_PROVEDOR"
    )
    sp.add_argument("--modelo", help="sobrescreve MASSA_BR_IA_MODELO")
    sp.add_argument("--url", help="sobrescreve MASSA_BR_IA_URL")
    sp.add_argument("--status", action="store_true", help="só verifica se o provedor está pronto")
    sp.set_defaults(func=_cmd_criar)

    sp = sub.add_parser("checar", help="valida CPFs e CNPJs (numéricos ou alfanuméricos)")
    sp.add_argument("documentos", nargs="+")
    sp.set_defaults(func=_cmd_checar)
    return p


def main(argv: list[str] | None = None) -> int:
    args = criar_parser().parse_args(argv)
    try:
        return args.func(args)
    except (CenarioInvalido, ValueError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
