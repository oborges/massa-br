"""Geradores de entidades sintéticas: pessoa física, pessoa jurídica, conta, produtos e eventos.

Todos os geradores recebem um :class:`Contexto`, que concentra a semente aleatória, o
Faker em pt_BR e a data de referência. Mesma semente + mesma data = mesma massa.

Valores de um cenário podem ser:

- escalar: ``limite: 5000``
- lista (sorteia um): ``porte: [ME, EPP]``
- faixa numérica: ``limite: {min: 1000, max: 5000}``
"""

from __future__ import annotations

import random
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from faker import Faker

from . import documentos as doc

__all__ = [
    "Contexto",
    "gerar_conta",
    "gerar_eventos",
    "gerar_pf",
    "gerar_pj",
    "gerar_produtos",
    "resolver",
]

SITUACOES_CPF = ["REGULAR", "SUSPENSA", "PENDENTE_REGULARIZACAO", "CANCELADA", "NULA", "TITULAR_FALECIDO"]
SITUACOES_CNPJ = ["ATIVA", "SUSPENSA", "INAPTA", "BAIXADA", "NULA"]
INICIO_CNPJ_ALFANUMERICO = date(2026, 7, 1)
PORTES = ["MEI", "ME", "EPP", "DEMAIS"]
NATUREZAS = {
    "MEI": "213-5 - Empresário (Individual)",
    "ME": "206-2 - Sociedade Empresária Limitada",
    "EPP": "206-2 - Sociedade Empresária Limitada",
    "DEMAIS": "205-4 - Sociedade Anônima Fechada",
}
CNAES = [
    "4712-1/00 - Comércio varejista de mercadorias em geral",
    "6201-5/01 - Desenvolvimento de programas de computador sob encomenda",
    "5611-2/01 - Restaurantes e similares",
    "4781-4/00 - Comércio varejista de artigos do vestuário e acessórios",
    "7020-4/00 - Atividades de consultoria em gestão empresarial",
    "4930-2/02 - Transporte rodoviário de carga intermunicipal",
    "8599-6/04 - Treinamento em desenvolvimento profissional e gerencial",
]
FAIXA_FATURAMENTO = {
    "MEI": (12_000, 81_000),
    "ME": (81_000, 360_000),
    "EPP": (360_000, 4_800_000),
    "DEMAIS": (4_800_000, 50_000_000),
}


@dataclass
class Contexto:
    """Estado compartilhado de uma geração (semente, Faker e data de referência)."""

    seed: int | None = None
    data_referencia: date = field(default_factory=date.today)
    rng: random.Random = field(init=False)
    fake: Faker = field(init=False)

    def __post_init__(self) -> None:
        self.rng = random.Random(self.seed)
        self.fake = Faker("pt_BR")
        self.fake.seed_instance(self.seed if self.seed is not None else self.rng.getrandbits(32))

    def novo_id(self) -> str:
        return str(uuid.UUID(int=self.rng.getrandbits(128), version=4))

    def data_entre(self, inicio: date, fim: date) -> date:
        if fim <= inicio:
            return inicio
        return inicio + timedelta(days=self.rng.randint(0, (fim - inicio).days))

    def data_hora_recente(self, dias: int = 30) -> str:
        dia = self.data_referencia - timedelta(days=self.rng.randint(0, dias))
        momento = datetime.combine(dia, time(self.rng.randint(0, 23), self.rng.randint(0, 59), self.rng.randint(0, 59)))
        return momento.isoformat()


def resolver(valor: Any, ctx: Contexto) -> Any:
    """Resolve um valor de cenário: escalar, lista (sorteio) ou faixa ``{min, max}``."""
    if isinstance(valor, list):
        return resolver(ctx.rng.choice(valor), ctx) if valor else None
    if isinstance(valor, dict) and set(valor) <= {"min", "max", "casas"} and {"min", "max"} <= set(valor):
        lo, hi = valor["min"], valor["max"]
        if isinstance(lo, int) and isinstance(hi, int) and "casas" not in valor:
            return ctx.rng.randint(lo, hi)
        return round(ctx.rng.uniform(lo, hi), valor.get("casas", 2))
    return valor


def _aplicar_extras(destino: dict, spec: dict, conhecidos: set[str], ctx: Contexto) -> None:
    """Campos não reconhecidos do cenário são copiados (resolvidos) para a entidade."""
    for chave, valor in spec.items():
        if chave not in conhecidos:
            destino[chave] = resolver(valor, ctx)


def _endereco(ctx: Contexto) -> dict:
    f = ctx.fake
    return {
        "logradouro": f.street_name(),
        "numero": str(f.building_number()),
        "complemento": ctx.rng.choice(["", "", f"Apto {ctx.rng.randint(11, 1504)}", f"Sala {ctx.rng.randint(1, 40)}"]),
        "bairro": f.bairro(),
        "cidade": f.city(),
        "uf": f.estado_sigla(),
        "cep": f.postcode(formatted=False),
    }


def _email(ctx: Contexto) -> str:
    # TLD .test é reservado (RFC 2606): nenhum e-mail gerado chega a uma caixa real
    return f"{ctx.fake.user_name()}{ctx.rng.randint(1, 999)}@exemplo.test"


# --------------------------------------------------------------- Pessoa Física

_PF_CONHECIDOS = {"tipo", "nome", "idade", "cpf", "situacao_cpf", "renda_mensal", "pep", "estado_civil", "profissao"}


def gerar_pf(ctx: Contexto, spec: dict | None = None) -> dict:
    """Gera uma pessoa física.

    Chaves aceitas: ``nome``, ``idade``, ``cpf`` (``valido`` | ``invalido``), ``situacao_cpf``,
    ``renda_mensal``, ``pep``, ``estado_civil``, ``profissao`` e quaisquer campos extras.
    """
    spec = spec or {}
    f = ctx.fake
    idade = resolver(spec.get("idade", {"min": 18, "max": 80}), ctx)
    ref = ctx.data_referencia
    nascimento = ctx.data_entre(
        _somar_anos(ref, -(idade + 1)) + timedelta(days=1),
        _somar_anos(ref, -idade),
    )
    nome = resolver(spec.get("nome"), ctx) or f.name()
    cpf = doc.gerar_cpf(ctx.rng, valido=resolver(spec.get("cpf", "valido"), ctx) != "invalido")

    pf = {
        "id": ctx.novo_id(),
        "tipo": "PF",
        "nome": nome,
        "cpf": cpf,
        "cpf_formatado": doc.formatar_cpf(cpf),
        "data_nascimento": nascimento.isoformat(),
        "idade": idade,
        "situacao_cpf": resolver(spec.get("situacao_cpf", "REGULAR"), ctx),
        "nome_mae": f.name_female(),
        "estado_civil": resolver(
            spec.get("estado_civil", ["SOLTEIRO", "CASADO", "DIVORCIADO", "UNIAO_ESTAVEL", "VIUVO"]), ctx
        ),
        "profissao": resolver(spec.get("profissao"), ctx) or f.job(),
        "renda_mensal": resolver(spec.get("renda_mensal", {"min": 1500, "max": 25000, "casas": 2}), ctx),
        "pep": bool(resolver(spec.get("pep", False), ctx)),
        "email": _email(ctx),
        "telefone": f.cellphone_number(),
        "endereco": _endereco(ctx),
    }
    _aplicar_extras(pf, spec, _PF_CONHECIDOS, ctx)
    return pf


# ------------------------------------------------------------ Pessoa Jurídica

_PJ_CONHECIDOS = {
    "tipo", "razao_social", "nome_fantasia", "cnpj", "porte", "situacao_cadastral", "idade_empresa_anos",
    "capital_social", "faturamento_anual", "cnae", "socios",
}  # fmt: skip


def _spec_cnpj(valor: Any, ctx: Contexto) -> dict:
    """Normaliza a especificação de CNPJ (string curta ou dicionário)."""
    if isinstance(valor, dict):
        spec = {k: resolver(v, ctx) for k, v in valor.items()}
    else:
        spec = {"formato": resolver(valor, ctx) or "alfanumerico"}
    formato = spec.get("formato", "alfanumerico")
    if formato == "qualquer":
        formato = ctx.rng.choice(["alfanumerico", "numerico"])
    if formato not in ("alfanumerico", "numerico"):
        raise ValueError(f"Formato de CNPJ desconhecido: {formato!r} (use alfanumerico, numerico ou qualquer)")
    return {
        "alfanumerico": formato == "alfanumerico",
        "valido": spec.get("valido", True),
        "ordem": None if spec.get("filial") else spec.get("ordem", "0001"),
    }


def gerar_pj(ctx: Contexto, spec: dict | None = None) -> dict:
    """Gera uma pessoa jurídica com quadro societário.

    Chaves aceitas: ``cnpj`` (``alfanumerico`` | ``numerico`` | ``qualquer`` ou
    ``{formato, valido, filial, ordem}``), ``porte``, ``situacao_cadastral``,
    ``idade_empresa_anos``, ``capital_social``, ``faturamento_anual``, ``cnae``,
    ``socios`` (número ou lista de especificações de PF) e campos extras.
    """
    spec = spec or {}
    f = ctx.fake
    porte = resolver(spec.get("porte", ["ME", "EPP", "DEMAIS"]), ctx)
    if porte not in PORTES:
        raise ValueError(f"Porte desconhecido: {porte!r} (use {', '.join(PORTES)})")

    opcoes_cnpj = _spec_cnpj(spec.get("cnpj", "alfanumerico"), ctx)
    cnpj = doc.gerar_cnpj(ctx.rng, **opcoes_cnpj)

    idade_anos = resolver(spec.get("idade_empresa_anos", {"min": 0, "max": 25}), ctx)
    abertura = ctx.data_entre(
        _somar_anos(ctx.data_referencia, -(idade_anos + 1)), _somar_anos(ctx.data_referencia, -idade_anos)
    )
    if (
        opcoes_cnpj["alfanumerico"]
        and ctx.data_referencia >= INICIO_CNPJ_ALFANUMERICO
        and abertura < INICIO_CNPJ_ALFANUMERICO
    ):
        # o CNPJ alfanumérico só existe para inscrições a partir de jul/2026
        abertura = ctx.data_entre(INICIO_CNPJ_ALFANUMERICO, ctx.data_referencia)

    nome_base = f.last_name()
    sufixo = {"MEI": "", "ME": " LTDA", "EPP": " LTDA", "DEMAIS": " S.A."}[porte]
    socios_spec = spec.get("socios", 1 if porte == "MEI" else {"min": 1, "max": 3})
    socios = _gerar_socios(ctx, socios_spec)
    if porte == "MEI":
        razao = f"{socios[0]['nome'].upper()} {cnpj[:8]}"
    else:
        ramo = ctx.rng.choice(["COMERCIO", "SERVICOS", "TECNOLOGIA", "PARTICIPACOES", "INDUSTRIA"])
        razao = f"{nome_base.upper()} {ramo}{sufixo}"
    lo, hi = FAIXA_FATURAMENTO[porte]

    pj = {
        "id": ctx.novo_id(),
        "tipo": "PJ",
        "razao_social": resolver(spec.get("razao_social"), ctx) or razao,
        "nome_fantasia": resolver(spec.get("nome_fantasia"), ctx)
        or f"{nome_base} {ctx.rng.choice(['Store', 'Tech', 'Hub', 'Express', '& Cia'])}",
        "cnpj": cnpj,
        "cnpj_formatado": doc.formatar_cnpj(cnpj),
        "cnpj_alfanumerico": doc.cnpj_e_alfanumerico(cnpj),
        "matriz": cnpj[8:12] == "0001",
        "data_abertura": abertura.isoformat(),
        "porte": porte,
        "natureza_juridica": NATUREZAS[porte],
        "cnae_principal": resolver(spec.get("cnae", CNAES), ctx),
        "situacao_cadastral": resolver(spec.get("situacao_cadastral", "ATIVA"), ctx),
        "capital_social": resolver(spec.get("capital_social", {"min": 1000, "max": max(10_000, hi // 10)}), ctx),
        "faturamento_anual": resolver(spec.get("faturamento_anual", {"min": lo, "max": hi, "casas": 2}), ctx),
        "email": f"contato{ctx.rng.randint(1, 9999)}@{nome_base.lower()}.exemplo.test",
        "telefone": f.phone_number(),
        "endereco": _endereco(ctx),
        "socios": socios,
    }
    _aplicar_extras(pj, spec, _PJ_CONHECIDOS, ctx)
    return pj


def _gerar_socios(ctx: Contexto, spec: Any) -> list[dict]:
    quantidade = len(spec) if isinstance(spec, list) else max(1, int(resolver(spec, ctx)))
    specs = [s or {} for s in spec] if isinstance(spec, list) else [{} for _ in range(quantidade)]
    socios = [gerar_pf(ctx, s) for s in specs]
    # participações que somam exatamente 100%
    cortes = sorted(ctx.rng.sample(range(1, 100), len(socios) - 1)) if len(socios) > 1 else []
    partes = [b - a for a, b in zip([0, *cortes], [*cortes, 100])]
    for socio, parte, s in zip(socios, partes, specs):
        socio["participacao_percentual"] = float(s.get("participacao_percentual", parte))
        socio["administrador"] = bool(s.get("administrador", parte == max(partes)))
    return socios


# ----------------------------------------------------------------------- Conta

_CONTA_CONHECIDOS = {"tipo", "status", "motivo_bloqueio", "saldo", "limite_cheque_especial", "agencia"}


def gerar_conta(ctx: Contexto, spec: dict | None, cliente: dict) -> dict | None:
    """Gera a conta do cliente. ``spec=None`` ou ``false`` = cliente sem conta."""
    if spec is None or spec is False:
        return None
    spec = spec or {}
    agencia = str(resolver(spec.get("agencia"), ctx) or f"{ctx.rng.randint(1, 9999):04d}")
    numero = f"{ctx.rng.randint(1, 9_999_999):07d}"
    tipo = resolver(spec.get("tipo", "corrente"), ctx)
    status = resolver(spec.get("status", "ATIVA"), ctx)
    conta = {
        "id": ctx.novo_id(),
        "cliente_id": cliente["id"],
        "tipo": tipo,
        "agencia": agencia,
        "numero": numero,
        "digito": _dv_mod11(agencia + numero),
        "status": status,
        "motivo_bloqueio": resolver(spec.get("motivo_bloqueio"), ctx) if status == "BLOQUEADA" else None,
        "data_abertura": ctx.data_entre(_inicio_relacionamento(ctx, cliente), ctx.data_referencia).isoformat(),
        "saldo": resolver(spec.get("saldo", {"min": 0, "max": 20000, "casas": 2}), ctx),
        "limite_cheque_especial": resolver(
            spec.get("limite_cheque_especial", 0 if tipo != "corrente" else {"min": 0, "max": 5000}), ctx
        ),
    }
    _aplicar_extras(conta, spec, _CONTA_CONHECIDOS, ctx)
    return conta


def _inicio_relacionamento(ctx: Contexto, cliente: dict) -> date:
    """Data mais antiga possível para abrir a conta: abertura da PJ ou maioridade da PF (até 10 anos atrás)."""
    if cliente["tipo"] == "PJ":
        inicio = date.fromisoformat(cliente["data_abertura"])
    else:
        nascimento = date.fromisoformat(cliente["data_nascimento"])
        inicio = _somar_anos(nascimento, 18) if cliente["idade"] >= 18 else nascimento
    return min(max(inicio, ctx.data_referencia - timedelta(days=3650)), ctx.data_referencia)


def _dv_mod11(numero: str) -> str:
    """DV genérico de módulo 11 (cada banco tem a sua regra; esta é apenas ilustrativa)."""
    soma = sum(int(d) * p for d, p in zip(reversed(numero), [2, 3, 4, 5, 6, 7, 8, 9] * 3))
    resto = 11 - (soma % 11)
    return "0" if resto >= 10 else str(resto)


# -------------------------------------------------------------------- Produtos


def gerar_produtos(ctx: Contexto, specs: list[dict] | None, cliente: dict, conta: dict | None) -> list[dict]:
    produtos = []
    for spec in specs or []:
        tipo = resolver(spec.get("tipo"), ctx)
        if not tipo:
            raise ValueError("Todo produto precisa de um 'tipo'.")
        base = {
            "id": ctx.novo_id(),
            "cliente_id": cliente["id"],
            "conta_id": conta["id"] if conta else None,
            "tipo": tipo,
        }
        gerador = _GERADORES_PRODUTO.get(tipo)
        dados = gerador(ctx, spec, cliente) if gerador else {}
        produto = {**base, **dados}
        _aplicar_extras(produto, spec, set(produto) | {"tipo"}, ctx)
        produtos.append(produto)
    return produtos


def _cartao_credito(ctx: Contexto, spec: dict, cliente: dict) -> dict:
    limite = resolver(spec.get("limite", {"min": 500, "max": 30000}), ctx)
    utilizado = resolver(spec.get("utilizado", {"min": 0, "max": limite}), ctx)
    return {
        "bandeira": resolver(spec.get("bandeira", ["VISA", "MASTERCARD", "ELO"]), ctx),
        # apenas os 4 últimos dígitos: nunca geramos PAN completo
        "final_cartao": f"{ctx.rng.randint(0, 9999):04d}",
        "status": resolver(spec.get("status", "ATIVO"), ctx),
        "limite": limite,
        "utilizado": utilizado,
        "limite_excedido": utilizado > limite,
        "dia_vencimento": resolver(spec.get("dia_vencimento", [5, 10, 15, 20, 25]), ctx),
    }


def _emprestimo(ctx: Contexto, spec: dict, cliente: dict) -> dict:
    parcelas = resolver(spec.get("parcelas", [12, 24, 36, 48, 60]), ctx)
    pagas = resolver(spec.get("parcelas_pagas", {"min": 0, "max": parcelas}), ctx)
    atraso = resolver(spec.get("parcelas_em_atraso", 0), ctx)
    return {
        "modalidade": resolver(spec.get("modalidade", ["PESSOAL", "CONSIGNADO", "CAPITAL_DE_GIRO"]), ctx),
        "valor_contratado": resolver(spec.get("valor_contratado", {"min": 1000, "max": 100000, "casas": 2}), ctx),
        "taxa_mensal_percentual": resolver(
            spec.get("taxa_mensal_percentual", {"min": 1.0, "max": 6.0, "casas": 2}), ctx
        ),
        "parcelas": parcelas,
        "parcelas_pagas": pagas,
        "parcelas_em_atraso": atraso,
        "status": resolver(spec.get("status"), ctx)
        or ("EM_ATRASO" if atraso else ("QUITADO" if pagas >= parcelas else "EM_DIA")),
    }


def _investimento(ctx: Contexto, spec: dict, cliente: dict) -> dict:
    return {
        "ativo": resolver(spec.get("ativo", ["CDB", "LCI", "LCA", "TESOURO_SELIC", "FUNDO_DI"]), ctx),
        "valor_aplicado": resolver(spec.get("valor_aplicado", {"min": 100, "max": 500000, "casas": 2}), ctx),
        "data_aplicacao": ctx.data_entre(ctx.data_referencia - timedelta(days=720), ctx.data_referencia).isoformat(),
    }


def _chave_pix(ctx: Contexto, spec: dict, cliente: dict) -> dict:
    padrao = ["CNPJ", "EMAIL", "ALEATORIA"] if cliente["tipo"] == "PJ" else ["CPF", "EMAIL", "TELEFONE", "ALEATORIA"]
    tipo_chave = resolver(spec.get("tipo_chave", padrao), ctx)
    valores = {
        "CPF": cliente.get("cpf"),
        "CNPJ": cliente.get("cnpj"),
        "EMAIL": cliente.get("email"),
        "TELEFONE": cliente.get("telefone"),
        "ALEATORIA": ctx.novo_id(),
    }
    if tipo_chave not in valores:
        raise ValueError(f"Tipo de chave Pix desconhecido: {tipo_chave!r}")
    return {
        "tipo_chave": tipo_chave,
        "chave": valores[tipo_chave],
        "status": resolver(spec.get("status", "ATIVA"), ctx),
    }


_GERADORES_PRODUTO = {
    "cartao_credito": _cartao_credito,
    "emprestimo": _emprestimo,
    "investimento": _investimento,
    "chave_pix": _chave_pix,
}


# --------------------------------------------------------------------- Eventos


def gerar_eventos(ctx: Contexto, specs: list[dict] | None, cliente: dict, conta: dict | None) -> list[dict]:
    """Eventos são livres (ex.: tentativa_fraude, alteracao_cadastral); ganham id e data/hora."""
    eventos = []
    for spec in specs or []:
        evento = {
            "id": ctx.novo_id(),
            "cliente_id": cliente["id"],
            "conta_id": conta["id"] if conta else None,
            "data_hora": ctx.data_hora_recente(resolver(spec.get("dias_atras", 30), ctx)),
        }
        _aplicar_extras(evento, spec, {"dias_atras"}, ctx)
        eventos.append(evento)
    return eventos


def _somar_anos(d: date, anos: int) -> date:
    try:
        return d.replace(year=d.year + anos)
    except ValueError:  # 29/02
        return d.replace(year=d.year + anos, day=28)
