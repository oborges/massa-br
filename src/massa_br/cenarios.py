"""Cenários de teste declarativos em YAML.

Um cenário descreve *o que* precisa existir (cliente, conta, produtos, eventos) e *o que se
espera* do sistema sob teste. O motor transforma o cenário em registros sintéticos.

Exemplo mínimo::

    id: pj-cnpj-alfanumerico-sucesso
    nome: Empresa com CNPJ alfanumérico abre conta corrente
    tags: [pj, cnpj-alfanumerico, abertura-conta, sucesso]
    cliente:
      tipo: PJ
      cnpj: alfanumerico
    conta:
      tipo: corrente
    resultado_esperado:
      decisao: APROVADO

Um cenário pode herdar de outro com ``herda: <id>`` e sobrescrever apenas o que muda.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from .geradores import Contexto, gerar_conta, gerar_eventos, gerar_pf, gerar_pj, gerar_produtos

__all__ = ["Cenario", "CenarioInvalido", "carregar", "carregar_yaml", "catalogo", "gerar", "validar_spec"]

_CHAVES_TOPO = {
    "id", "nome", "descricao", "tags", "herda", "quantidade", "cliente", "conta", "produtos", "eventos",
    "resultado_esperado",
}  # fmt: skip
_DECISOES = {"APROVADO", "RECUSADO", "PENDENTE", "EM_ANALISE", "ERRO_VALIDACAO"}


class CenarioInvalido(ValueError):
    """Cenário com estrutura inválida."""


@dataclass
class Cenario:
    id: str
    nome: str
    spec: dict[str, Any]
    descricao: str = ""
    tags: list[str] = field(default_factory=list)
    origem: str = ""

    @property
    def quantidade(self) -> int:
        return int(self.spec.get("quantidade", 1))


# ------------------------------------------------------------------- catálogo


def _diretorio_catalogo():
    return resources.files("massa_br") / "catalogo"


def _ler_yaml(texto: str, origem: str) -> dict:
    try:
        dados = yaml.safe_load(texto)
    except yaml.YAMLError as exc:
        raise CenarioInvalido(f"{origem}: YAML inválido: {exc}") from exc
    if not isinstance(dados, dict):
        raise CenarioInvalido(f"{origem}: o cenário deve ser um mapeamento YAML.")
    return dados


def _specs_catalogo() -> dict[str, tuple[dict, str]]:
    specs = {}
    for arquivo in sorted(_diretorio_catalogo().iterdir(), key=lambda a: a.name):
        if arquivo.name.endswith((".yaml", ".yml")):
            dados = _ler_yaml(arquivo.read_text(encoding="utf-8"), arquivo.name)
            specs[dados.get("id", arquivo.name.rsplit(".", 1)[0])] = (dados, f"catalogo/{arquivo.name}")
    return specs


def catalogo(tag: str | None = None) -> list[Cenario]:
    """Lista os cenários embutidos, opcionalmente filtrando por tag."""
    cenarios = [carregar(id_) for id_ in _specs_catalogo()]
    return [c for c in cenarios if tag is None or tag in c.tags]


def carregar(referencia: str | Path, *, diretorios_extras: list[Path] | None = None) -> Cenario:
    """Carrega um cenário pelo id do catálogo ou pelo caminho de um arquivo YAML."""
    caminho = Path(referencia)
    locais = _locais(diretorios_extras)

    if caminho.suffix in (".yaml", ".yml") and caminho.exists():
        dados, origem = _ler_yaml(caminho.read_text(encoding="utf-8"), str(caminho)), str(caminho)
    elif str(referencia) in locais:
        dados, origem = locais[str(referencia)]
    else:
        raise CenarioInvalido(f"Cenário não encontrado: {referencia!r}. Use `massa-br listar` para ver o catálogo.")

    return _montar(dados, origem, locais, nome_padrao=caminho.stem)


def carregar_yaml(texto: str, *, origem: str = "<texto>", diretorios_extras: list[Path] | None = None) -> Cenario:
    """Carrega um cenário a partir de um texto YAML (pode herdar do catálogo com ``herda``)."""
    return _montar(_ler_yaml(texto, origem), origem, _locais(diretorios_extras), nome_padrao="cenario")


def _locais(diretorios_extras: list[Path] | None) -> dict[str, tuple[dict, str]]:
    locais = dict(_specs_catalogo())
    for diretorio in diretorios_extras or []:
        for arq in sorted(Path(diretorio).glob("*.y*ml")):
            dados = _ler_yaml(arq.read_text(encoding="utf-8"), str(arq))
            locais[dados.get("id", arq.stem)] = (dados, str(arq))
    return locais


def _montar(dados: dict, origem: str, locais: dict, nome_padrao: str) -> Cenario:
    spec = _resolver_heranca(copy.deepcopy(dados), locais, cadeia=[])
    erros = validar_spec(spec)
    if erros:
        raise CenarioInvalido(f"{origem}:\n  - " + "\n  - ".join(erros))
    return Cenario(
        id=spec.get("id") or nome_padrao,
        nome=spec.get("nome", spec.get("id", "")),
        descricao=(spec.get("descricao") or "").strip(),
        tags=list(spec.get("tags", [])),
        spec=spec,
        origem=origem,
    )


def _resolver_heranca(spec: dict, locais: dict, cadeia: list[str]) -> dict:
    pai_id = spec.pop("herda", None)
    if not pai_id:
        return spec
    if pai_id in cadeia:
        raise CenarioInvalido(f"Herança circular: {' -> '.join([*cadeia, pai_id])}")
    if pai_id not in locais:
        raise CenarioInvalido(f"Cenário pai não encontrado: {pai_id!r}")
    pai = _resolver_heranca(copy.deepcopy(locais[pai_id][0]), locais, [*cadeia, pai_id])
    for chave in ("id", "nome", "descricao", "tags"):
        pai.pop(chave, None)
    return _mesclar(pai, spec)


def _mesclar(base: dict, sobrescrita: dict) -> dict:
    """Merge profundo de dicionários; listas e escalares são substituídos."""
    resultado = dict(base)
    for chave, valor in sobrescrita.items():
        if isinstance(valor, dict) and isinstance(resultado.get(chave), dict):
            resultado[chave] = _mesclar(resultado[chave], valor)
        else:
            resultado[chave] = valor
    return resultado


# ----------------------------------------------------------------- validação


def validar_spec(spec: dict) -> list[str]:
    """Retorna a lista de problemas estruturais do cenário (vazia se estiver ok)."""
    erros = []
    desconhecidas = set(spec) - _CHAVES_TOPO
    if desconhecidas:
        erros.append(f"chaves desconhecidas no topo: {sorted(desconhecidas)}")
    if not spec.get("id"):
        erros.append("'id' é obrigatório")
    cliente = spec.get("cliente")
    if not isinstance(cliente, dict):
        erros.append("'cliente' é obrigatório e deve ser um mapeamento")
    elif cliente.get("tipo") not in ("PF", "PJ"):
        erros.append("'cliente.tipo' deve ser PF ou PJ")
    conta = spec.get("conta")
    if conta not in (None, False) and not isinstance(conta, dict):
        erros.append("'conta' deve ser um mapeamento, vazio ou false")
    for chave in ("produtos", "eventos"):
        itens = spec.get(chave)
        if itens is not None and (not isinstance(itens, list) or not all(isinstance(i, dict) for i in itens)):
            erros.append(f"'{chave}' deve ser uma lista de mapeamentos")
    for i, produto in enumerate(spec.get("produtos") or []):
        if isinstance(produto, dict) and not produto.get("tipo"):
            erros.append(f"produtos[{i}] precisa de 'tipo'")
    for i, evento in enumerate(spec.get("eventos") or []):
        if isinstance(evento, dict) and not evento.get("tipo"):
            erros.append(f"eventos[{i}] precisa de 'tipo'")
    quantidade = spec.get("quantidade", 1)
    if not isinstance(quantidade, int) or quantidade < 1:
        erros.append("'quantidade' deve ser um inteiro >= 1")
    esperado = spec.get("resultado_esperado")
    if esperado is not None:
        if not isinstance(esperado, dict):
            erros.append("'resultado_esperado' deve ser um mapeamento")
        elif esperado.get("decisao") and esperado["decisao"] not in _DECISOES:
            erros.append(f"'resultado_esperado.decisao' deve ser um de {sorted(_DECISOES)}")
    return erros


# -------------------------------------------------------------------- geração


def gerar(
    cenario: Cenario | str | Path,
    *,
    quantidade: int | None = None,
    seed: int | None = None,
    data_referencia: date | None = None,
    marcar_sintetico: bool = True,
) -> list[dict]:
    """Gera os registros de um cenário.

    Cada registro contém ``cliente``, ``conta``, ``produtos``, ``eventos`` e
    ``resultado_esperado``. Com a mesma ``seed`` e ``data_referencia`` o resultado é idêntico.
    """
    if not isinstance(cenario, Cenario):
        cenario = carregar(cenario)
    ctx = Contexto(seed=seed, data_referencia=data_referencia or date.today())
    spec = cenario.spec
    total = quantidade if quantidade is not None else cenario.quantidade

    registros = []
    for _ in range(total):
        cliente_spec = spec["cliente"]
        cliente = gerar_pj(ctx, cliente_spec) if cliente_spec["tipo"] == "PJ" else gerar_pf(ctx, cliente_spec)
        conta = gerar_conta(ctx, spec.get("conta", {}), cliente)
        registro: dict[str, Any] = {}
        if marcar_sintetico:
            registro["_sintetico"] = True
        registro.update(
            {
                "id": ctx.novo_id(),
                "cenario": cenario.id,
                "cliente": cliente,
                "conta": conta,
                "produtos": gerar_produtos(ctx, spec.get("produtos"), cliente, conta),
                "eventos": gerar_eventos(ctx, spec.get("eventos"), cliente, conta),
                "resultado_esperado": copy.deepcopy(spec.get("resultado_esperado")),
            }
        )
        registros.append(registro)
    return registros
