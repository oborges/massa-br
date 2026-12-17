"""Cenários em linguagem natural (OPCIONAL).

Descreva um cenário em português e um modelo de linguagem preenche um *plano* simples
(campos rasos, valores de listas fechadas). Um código determinístico converte o plano em
cenário YAML, que é validado antes de ser devolvido. O modelo escreve só a especificação;
os dados continuam vindo do gerador, reproduzíveis por semente.

Nada aqui é necessário para usar o massa-br. Este módulo usa apenas a biblioteca padrão
(sem dependências extras) e só faz chamadas de rede quando ``criar_cenario`` é chamado.

Provedores (variável ``MASSA_BR_IA_PROVEDOR``):

- ``regras`` (padrão): sem modelo nenhum. Regras extraem os fatos literais da descrição; é
  instantâneo e funciona offline.
- ``ollama``: local, gratuito, nada sai da máquina. Modelo padrão ``ibm/granite4:tiny-h``
  (o ``ibm/granite4:micro`` é a opção mais leve).
- ``anthropic``: API da Anthropic (``ANTHROPIC_API_KEY``).
- ``openai``: qualquer API compatível com OpenAI (OpenAI, Azure, vLLM, LM Studio, OpenRouter...),
  com ``MASSA_BR_IA_URL`` e ``MASSA_BR_IA_MODELO``.
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

import yaml

from .cenarios import CenarioInvalido, carregar_yaml, validar_spec
from .geradores import PORTES, SITUACOES_CNPJ, SITUACOES_CPF
from .schema import DECISOES, STATUS_CONTA, TIPOS_CHAVE_PIX

__all__ = [
    "PLANO_SCHEMA",
    "combinar",
    "extrair_pistas",
    "inferir_tipo",
    "inferir_tipo_com_certeza",
    "resposta_para_plano",
    "schema_resposta",
    "PROVEDORES",
    "ConfigIA",
    "ErroIA",
    "ResultadoIA",
    "config_do_ambiente",
    "criar_cenario",
    "plano_para_spec",
    "status",
]

PROVEDORES = ("regras", "ollama", "anthropic", "openai")
PADROES = {
    "regras": {"modelo": "", "url": ""},
    "ollama": {"modelo": "ibm/granite4:tiny-h", "url": "http://localhost:11434"},
    "anthropic": {"modelo": "claude-haiku-5-5", "url": "https://api.anthropic.com"},
    "openai": {"modelo": "", "url": "https://api.openai.com/v1"},
}


class ErroIA(RuntimeError):
    """Falha ao gerar um cenário com IA (configuração, rede ou resposta inválida)."""


# --------------------------------------------------------------------- plano

_PRODUTO = {
    "type": "object",
    "properties": {
        "tipo": {"type": "string", "enum": ["cartao_credito", "emprestimo", "investimento", "chave_pix"]},
        "limite_excedido": {"type": "boolean", "description": "cartão com uso acima do limite"},
        "limite": {"type": "number"},
        "em_atraso": {"type": "boolean", "description": "empréstimo com parcelas em atraso"},
        "solicitado": {"type": "boolean", "description": "empréstimo pedido e ainda não concedido"},
        "tipo_chave": {"type": "string", "enum": TIPOS_CHAVE_PIX},
    },
    "required": ["tipo"],
}
_EVENTO = {
    "type": "object",
    "properties": {
        "tipo": {"type": "string", "description": "snake_case, ex.: tentativa_fraude"},
        "canal": {"type": "string"},
        "descricao": {"type": "string"},
        "dias_atras": {"type": "integer"},
    },
    "required": ["tipo"],
}

SCHEMA_PLANO: dict[str, Any] = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "description": "kebab-case começando com pf- ou pj-"},
        "nome": {"type": "string", "description": "frase curta descrevendo o cenário"},
        "tipo_cliente": {"type": "string", "enum": ["PF", "PJ"]},
        "quantidade": {"type": "integer"},
        # pessoa física
        "idade_min": {"type": "integer"},
        "idade_max": {"type": "integer"},
        "situacao_cpf": {"type": "string", "enum": SITUACOES_CPF},
        "cpf_valido": {"type": "boolean"},
        "pep": {"type": "boolean"},
        "renda_min": {"type": "number"},
        "renda_max": {"type": "number"},
        # pessoa jurídica
        "cnpj_formato": {"type": "string", "enum": ["alfanumerico", "numerico", "qualquer"]},
        "cnpj_valido": {"type": "boolean"},
        "filial": {"type": "boolean"},
        "porte": {"type": "string", "enum": PORTES},
        "situacao_cadastral": {"type": "string", "enum": SITUACOES_CNPJ},
        "empresa_idade_anos": {"type": "integer"},
        "num_socios": {"type": "integer"},
        "socio_admin_situacao_cpf": {"type": "string", "enum": SITUACOES_CPF},
        # conta e produtos
        "conta": {"type": "string", "enum": ["corrente", "poupanca", "pagamento", "sem_conta"]},
        "status_conta": {"type": "string", "enum": STATUS_CONTA},
        "motivo_bloqueio": {"type": "string"},
        "produtos": {"type": "array", "items": _PRODUTO},
        "eventos": {"type": "array", "items": _EVENTO},
        # resultado esperado
        "decisao_esperada": {"type": "string", "enum": DECISOES},
        "motivo_esperado": {"type": "string", "description": "MAIUSCULAS_COM_UNDERLINE"},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["id", "nome", "tipo_cliente", "quantidade", "decisao_esperada"],
}

_CAMPOS_PF = {"idade_min", "idade_max", "situacao_cpf", "cpf_valido", "pep", "renda_min", "renda_max"}
_CAMPOS_PJ = {
    "cnpj_formato", "cnpj_valido", "filial", "porte", "situacao_cadastral", "empresa_idade_anos",
    "num_socios", "socio_admin_situacao_cpf",
}  # fmt: skip


def _slug(texto: str, limite: int = 60) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    slug = re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", texto.lower())).strip("-")
    if len(slug) > limite:
        slug = slug[:limite].rsplit("-", 1)[0]  # corta em fronteira de palavra
    return slug or "cenario"


def _faixa(minimo: Any, maximo: Any, *, inteiro: bool) -> Any:
    if minimo is None and maximo is None:
        return None
    lo = minimo if minimo is not None else maximo
    hi = maximo if maximo is not None else minimo
    lo, hi = min(lo, hi), max(lo, hi)
    if inteiro:
        lo, hi = int(lo), int(hi)
        return lo if lo == hi else {"min": lo, "max": hi}
    return lo if lo == hi else {"min": lo, "max": hi, "casas": 2}


def plano_para_spec(plano: dict, descricao: str = "") -> tuple[dict, list[str]]:
    """Converte o plano preenchido pelo modelo em especificação de cenário.

    Retorna ``(spec, avisos)``. Campos incompatíveis com o tipo de cliente são ignorados
    e geram aviso, em vez de erro, para tolerar pequenas confusões de modelos pequenos.
    """
    avisos: list[str] = []
    tipo = plano.get("tipo_cliente")
    if tipo not in ("PF", "PJ"):
        raise ErroIA("o plano precisa de tipo_cliente PF ou PJ")
    prefixo = "pf-" if tipo == "PF" else "pj-"
    id_ = _slug(plano.get("id") or plano.get("nome") or "cenario")
    if not id_.startswith(prefixo):
        id_ = prefixo + re.sub(r"^p[fj]-", "", id_)

    proibidos = _CAMPOS_PJ if tipo == "PF" else _CAMPOS_PF
    for campo in sorted(proibidos & {k for k, v in plano.items() if v is not None}):
        avisos.append(f"campo '{campo}' ignorado: não se aplica a cliente {tipo}")

    cliente: dict[str, Any] = {"tipo": tipo}
    if tipo == "PF":
        idade = _faixa(plano.get("idade_min"), plano.get("idade_max"), inteiro=True)
        cliente["idade"] = idade if idade is not None else {"min": 18, "max": 75}
        cliente["situacao_cpf"] = plano.get("situacao_cpf") or "REGULAR"
        if plano.get("cpf_valido") is False:
            cliente["cpf"] = "invalido"
        if plano.get("pep"):
            cliente["pep"] = True
        renda = _faixa(plano.get("renda_min"), plano.get("renda_max"), inteiro=False)
        if renda is not None:
            cliente["renda_mensal"] = renda
    else:
        formato = plano.get("cnpj_formato") or "alfanumerico"
        extras_cnpj = {}
        if plano.get("cnpj_valido") is False:
            extras_cnpj["valido"] = False
        if plano.get("filial"):
            extras_cnpj["filial"] = True
        cliente["cnpj"] = {"formato": formato, **extras_cnpj} if extras_cnpj else formato
        if plano.get("porte"):
            cliente["porte"] = plano["porte"]
        cliente["situacao_cadastral"] = plano.get("situacao_cadastral") or "ATIVA"
        if plano.get("empresa_idade_anos") is not None:
            cliente["idade_empresa_anos"] = max(0, int(plano["empresa_idade_anos"]))
        num_socios = max(1, min(int(plano.get("num_socios") or (1 if plano.get("porte") == "MEI" else 2)), 10))
        situacao_admin = plano.get("socio_admin_situacao_cpf")
        if situacao_admin and situacao_admin != "REGULAR":
            socios = [{"situacao_cpf": situacao_admin, "administrador": True}]
            socios += [{"situacao_cpf": "REGULAR", "administrador": False} for _ in range(num_socios - 1)]
            cliente["socios"] = socios
        else:
            cliente["socios"] = num_socios

    conta_tipo = plano.get("conta")
    if conta_tipo == "sem_conta":
        conta: Any = False
    else:
        mei = tipo == "PJ" and plano.get("porte") == "MEI"
        conta = {"tipo": conta_tipo or ("pagamento" if mei else "corrente")}
        conta["status"] = plano.get("status_conta") or "ATIVA"
        if conta["status"] == "BLOQUEADA":
            conta["motivo_bloqueio"] = plano.get("motivo_bloqueio") or "SUSPEITA_FRAUDE"

    produtos = []
    for p in plano.get("produtos") or []:
        tipo_p = p.get("tipo")
        if tipo_p == "cartao_credito":
            limite = int(p.get("limite") or 5000)
            produto: dict[str, Any] = {"tipo": tipo_p, "limite": limite}
            if p.get("limite_excedido"):
                produto["utilizado"] = {"min": int(limite * 1.02) + 1, "max": int(limite * 1.3) + 2}
            produtos.append(produto)
        elif tipo_p == "emprestimo":
            produto = {"tipo": tipo_p}
            if p.get("em_atraso"):
                produto.update(
                    {
                        "parcelas": 24,
                        "parcelas_pagas": {"min": 3, "max": 10},
                        "parcelas_em_atraso": {"min": 1, "max": 3},
                    }
                )
            if p.get("solicitado"):
                produto.update({"parcelas_pagas": 0, "status": "SOLICITADO"})
            produtos.append(produto)
        elif tipo_p == "chave_pix":
            produtos.append({"tipo": tipo_p, **({"tipo_chave": p["tipo_chave"]} if p.get("tipo_chave") else {})})
        elif tipo_p == "investimento":
            produtos.append({"tipo": tipo_p})
        elif tipo_p:
            avisos.append(f"produto '{tipo_p}' desconhecido: ignorado")

    eventos = []
    for e in plano.get("eventos") or []:
        if not e.get("tipo"):
            continue
        evento = {"tipo": _slug(e["tipo"]).replace("-", "_")}
        for chave in ("canal", "descricao", "dias_atras"):
            if e.get(chave) not in (None, ""):
                evento[chave] = e[chave]
        eventos.append(evento)

    tags = [_slug(t) for t in plano.get("tags") or [] if _slug(t)]
    decisao = plano.get("decisao_esperada")
    natureza = {"APROVADO": "sucesso", "ERRO_VALIDACAO": "validacao-entrada"}.get(decisao, "excecao")
    for automatica in (tipo.lower(), natureza, "gerado-por-descricao"):
        if automatica not in tags:
            tags.append(automatica)
    if (
        tipo == "PJ"
        and (plano.get("cnpj_formato") or "alfanumerico") == "alfanumerico"
        and "cnpj-alfanumerico" not in tags
    ):
        tags.append("cnpj-alfanumerico")

    motivo = plano.get("motivo_esperado")
    esperado: dict[str, Any] = {"decisao": plano.get("decisao_esperada")}
    if motivo and plano.get("decisao_esperada") != "APROVADO":
        esperado["motivo"] = re.sub(r"[^A-Z0-9]+", "_", _slug(motivo).upper()).strip("_")

    spec: dict[str, Any] = {
        "id": id_,
        "nome": (plano.get("nome") or id_).strip(),
    }
    if descricao.strip():
        spec["descricao"] = descricao.strip()
    spec.update(
        {
            "tags": tags,
            "quantidade": max(1, min(int(plano.get("quantidade") or 1), 100)),
            "cliente": cliente,
            "conta": conta,
        }
    )
    if produtos:
        spec["produtos"] = produtos
    if eventos:
        spec["eventos"] = eventos
    spec["resultado_esperado"] = esperado
    return spec, avisos


def spec_para_yaml(spec: dict) -> str:
    return yaml.safe_dump(spec, allow_unicode=True, sort_keys=False, width=100)


# ------------------------------------------------------------------- pistas
#
# Abordagem híbrida: fatos literais ("inapta", "alfanumérico", "MEI", "dígito verificador errado")
# são lidos direto do texto por regras; o modelo cuida do que exige interpretação. Na avaliação
# com o Granite 4 Micro, o modelo sozinho entendia a descrição mas omitia campos estruturados.

NAO_INFORMADO = "nao_informado"
_NUMEROS = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7,
    "oito": 8, "nove": 9, "dez": 10, "vinte": 20, "trinta": 30, "cinquenta": 50, "cem": 100,
}  # fmt: skip
_SUBSTANTIVOS = (
    r"clientes?|pessoas?|empresas?|meis?|mes|epps?|jovens|contas?|registros?|cenarios?|casos?|"
    r"idosos?|correntistas?|usuarios?|titulares?|filiais|microempresas?|companhias?"
)


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", texto)


def inferir_tipo_com_certeza(descricao: str) -> tuple[str, bool]:
    """(PF ou PJ, se as palavras da descrição deixam isso claro)."""
    t = _normalizar(descricao)
    if re.search(r"\bpessoa fisica\b|\bpf\b", t):
        return "PF", True
    if re.search(
        r"\b(empresas?|cnpj|meis?|epps?|microempre\w*|socios?|filia(l|is)|pj|pessoa juridica|razao social|"
        r"capital de giro|corporativ\w*|companhias?|ltda|s\.?a\.?)\b",
        t,
    ) or re.search(r"\bMEs?\b", descricao):
        return "PJ", True
    if re.search(r"\bcpf\b|\b\d{1,3} anos\b|\bpessoas?\b", t):
        return "PF", True
    return "PF", False


def inferir_tipo(descricao: str) -> str:
    """PF ou PJ pelas palavras da descrição (PF quando não há sinal)."""
    return inferir_tipo_com_certeza(descricao)[0]


def _perto(texto: str, indice: int, palavra: str, janela: int = 30) -> bool:
    return palavra in texto[max(0, indice - janela) : indice + janela]


def extrair_pistas(descricao: str, tipo: str | None = None) -> dict:
    """Extrai do texto os fatos literais, no formato do plano. Não inventa nada que não esteja escrito."""
    original = descricao
    t = _normalizar(descricao)
    tipo = tipo or inferir_tipo(descricao)
    p: dict[str, Any] = {"tipo_cliente": tipo}

    # quantidade
    m = re.search(rf"\b(\d{{1,3}})\s+(?:{_SUBSTANTIVOS})\b", t)
    if m:
        p["quantidade"] = int(m.group(1))
    else:
        m = re.search(rf"\b({'|'.join(_NUMEROS)})\s+(?:{_SUBSTANTIVOS})\b", t)
        if m and _NUMEROS[m.group(1)] > 1:
            p["quantidade"] = _NUMEROS[m.group(1)]

    # idade (PF) ou tempo de empresa (PJ)
    if tipo == "PF":
        if m := re.search(r"entre (\d{1,3}) e (\d{1,3}) anos", t):
            p["idade_min"], p["idade_max"] = int(m.group(1)), int(m.group(2))
        elif m := re.search(r"(?:completou|fez|faz|acabou de fazer) (\d{1,3})(?: anos)?", t):
            p["idade_min"] = p["idade_max"] = int(m.group(1))
        elif m := re.search(r"(?:mais de|acima de) (\d{1,3}) anos", t):
            p["idade_min"], p["idade_max"] = int(m.group(1)) + 1, max(int(m.group(1)) + 10, 90)
        elif m := re.search(r"(?:menos de|abaixo de) (\d{1,3}) anos", t):
            p["idade_min"], p["idade_max"] = 12, int(m.group(1)) - 1
        elif m := re.search(r"\b(\d{1,3}) anos", t):
            p["idade_min"] = p["idade_max"] = int(m.group(1))
        elif re.search(r"menor de idade|\bmenor\b|adolescente", t):
            p["idade_min"], p["idade_max"] = 12, 17
        elif re.search(r"\bidos[oa]s?\b", t):
            p["idade_min"], p["idade_max"] = 65, 90
    else:
        if re.search(r"(menos de|ha menos de|com menos de) (um|1) ano|recem[- ]aberta|recem[- ]criada|nova empresa", t):
            p["empresa_idade_anos"] = 0
        elif m := re.search(r"(?:empresa|aberta) (?:ha|com) (\d{1,2}) anos", t):
            p["empresa_idade_anos"] = int(m.group(1))

    # situação do CPF (cliente PF ou sócio da PJ) e do CNPJ
    situacoes_cpf = [
        (r"falecid\w*|obito", "TITULAR_FALECIDO"),
        (r"pendente de regulariza\w*", "PENDENTE_REGULARIZACAO"),
        (r"cancelad[oa]s?", "CANCELADA"),
        (r"suspens[oa]s?", "SUSPENSA"),
        (r"cpf nul[oa]|nul[oa] na receita", "NULA"),
    ]
    situacoes_cnpj = [(r"inapt[ao]s?", "INAPTA"), (r"baixad[ao]s?", "BAIXADA"), (r"suspens[ao]s?", "SUSPENSA"),
                      (r"nul[ao]s?", "NULA"), (r"\bativ[ao]s?\b", "ATIVA")]  # fmt: skip
    if tipo == "PF":
        for padrao, valor in situacoes_cpf:
            if re.search(padrao, t):
                p["situacao_cpf"] = valor
                break
        else:
            if re.search(r"cpf regular", t):
                p["situacao_cpf"] = "REGULAR"
    else:
        for padrao, valor in situacoes_cpf:
            m = re.search(padrao, t)
            if m and (re.search(r"socio", t) or _perto(t, m.start(), "cpf")) and _perto(t, m.start(), "cpf", 40):
                p["socio_admin_situacao_cpf"] = valor
                break
        for padrao, valor in situacoes_cnpj:
            for m in re.finditer(padrao, t):
                if valor == "NULA" and _perto(t, m.start(), "cpf", 15):
                    continue
                if valor != "ATIVA" and p.get("socio_admin_situacao_cpf") and _perto(t, m.start(), "cpf", 25):
                    continue
                if valor == "ATIVA" and _perto(t, m.start(), "conta", 12):
                    continue
                p["situacao_cadastral"] = valor
                break
            if "situacao_cadastral" in p:
                break
        if re.search(r"alfanumeric\w*|com letras|de letras|novo cnpj|novo formato", t):
            p["cnpj_formato"] = "alfanumerico"
        elif re.search(r"qualquer formato|formato qualquer|qualquer tipo de cnpj", t):
            p["cnpj_formato"] = "qualquer"
        elif re.search(
            r"numeric\w*|so de numeros|somente numeros|apenas numeros|cnpj antigo|formato antigo|tradicional", t
        ):
            p["cnpj_formato"] = "numerico"
        if re.search(r"\bfilia(l|is)\b", t):
            p["filial"] = True
        if re.search(r"\bmeis?\b|microempreendedor", t):
            p["porte"] = "MEI"
        elif re.search(r"\bEPPs?\b", original) or "pequeno porte" in t:
            p["porte"] = "EPP"
        elif re.search(r"\bMEs?\b", original) or "microempresa" in t:
            p["porte"] = "ME"
        elif re.search(r"empresa grande|grande empresa|grande porte|\bs\.?a\.?\b|sociedade anonima", t):
            p["porte"] = "DEMAIS"
        if m := re.search(r"(\d{1,2}|" + "|".join(_NUMEROS) + r") socios", t):
            n = m.group(1)
            p["num_socios"] = int(n) if n.isdigit() else _NUMEROS[n]

    # documento com dígito verificador errado
    if re.search(r"(digito|digitos) verificador\w* (errad|invalid|incorret)\w*|\bdv (errad|invalid)\w*|"
                 r"(cpf|cnpj)( \w+)? invalid\w*|digito errado", t):  # fmt: skip
        p["cpf_valido" if tipo == "PF" else "cnpj_valido"] = False

    if re.search(r"\bpeps?\b|exposta?s? politicamente|politicamente expost", t):
        p["pep"] = True

    # conta
    if re.search(r"poupanca", t):
        p["conta"] = "poupanca"
    elif re.search(r"conta (de )?pagamento", t):
        p["conta"] = "pagamento"
    elif re.search(r"conta corrente", t):
        p["conta"] = "corrente"
    if re.search(r"bloquead\w*", t):
        p["status_conta"] = "BLOQUEADA"
    elif re.search(r"encerrad\w*", t):
        p["status_conta"] = "ENCERRADA"

    # produtos (ordem: crédito, cartão, investimento, Pix)
    produtos = []
    atraso = bool(re.search(r"atras\w*|inadimpl\w*", t))
    pediu = bool(re.search(r"capital de giro|(pede|pedindo|pediu|solicit\w*|quer)( um| uma)?( novo| nova)? "
                           r"(credito|emprestimo|financiamento)", t))  # fmt: skip
    if atraso or pediu or "emprestimo" in t:
        produtos.append({"tipo": "emprestimo", "em_atraso": atraso, "solicitado": pediu and not atraso})
    if re.search(r"cart(ao|oes)", t):
        estourou = bool(re.search(r"estourad\w*|acima do limite|limite (excedid|estourad|ultrapassad)\w*|"
                                  r"excede\w* (o )?limite|ultrapass\w* (o )?limite", t))  # fmt: skip
        produtos.append({"tipo": "cartao_credito", "limite_excedido": estourou})
    if re.search(r"investiment\w*|\bcdb\b|\blci\b|\blca\b|tesouro|fundo de", t):
        produtos.append({"tipo": "investimento"})
    if re.search(r"chave( |-)?pix", t):
        chave = next((v for v in TIPOS_CHAVE_PIX if re.search(rf"pix {v.lower()}|chave {v.lower()}", t)), None)
        produtos.append({"tipo": "chave_pix", **({"tipo_chave": chave} if chave else {})})
    if produtos:
        p["produtos"] = produtos

    # eventos
    if re.search(r"fraud\w*|golpe", t):
        canal = next(
            (
                c
                for padrao, c in [
                    (r"\bpix\b", "PIX"),
                    (r"internet banking", "INTERNET_BANKING"),
                    (r"\bapp\b|aplicativo", "APP"),
                ]
                if re.search(padrao, t)
            ),
            None,
        )
        p["eventos"] = [{"tipo": "tentativa_fraude", **({"canal": canal} if canal else {}), "dias_atras": 3}]

    # decisão dita no texto (prevalece sobre tudo)
    for padrao, decisao in [
        (r"erro de validacao|barrad\w* na validacao|falh\w* na validacao|rejeitad\w* na validacao", "ERRO_VALIDACAO"),
        (r"(vai|ir|enviad\w*|encaminhad\w*) (para|pra) (a )?analise|em analise|deve ser analisad\w*", "EM_ANALISE"),
        (r"\bpendente\b(?! de regulariza)|fica pendente|deve ficar pendente", "PENDENTE"),
        (r"recusad\w*|recusar|recusa\b|negad\w*|negar|barrad\w*|rejeitad\w*|bloquear a abertura", "RECUSADO"),
        (r"aprovad\w*|aprovar|aprova\b|com sucesso|deve passar|liberad\w*", "APROVADO"),
    ]:
        if re.search(padrao, t):
            p["decisao_esperada"] = decisao
            break
    return p


_CAMPOS_GATILHO = (
    "cpf_valido", "cnpj_valido", "situacao_cpf", "idade_max", "situacao_cadastral", "socio_admin_situacao_cpf",
    "status_conta", "pep", "empresa_idade_anos",
)  # fmt: skip


# Convenções do catálogo: decisão e motivo esperados para cada fato, quando o texto não diz.
def _decisao_canonica(p: dict) -> tuple[str, str] | None:
    pf = p.get("tipo_cliente") == "PF"
    if p.get("cpf_valido" if pf else "cnpj_valido") is False:
        return "ERRO_VALIDACAO", "CPF_DV_INVALIDO" if pf else "CNPJ_DV_INVALIDO"
    if pf:
        if p.get("situacao_cpf") == "TITULAR_FALECIDO":
            return "RECUSADO", "TITULAR_FALECIDO"
        if p.get("situacao_cpf") not in (None, "REGULAR"):
            return "RECUSADO", "CPF_IRREGULAR"
        if p.get("idade_max") is not None and p["idade_max"] < 18:
            return "RECUSADO", "MENOR_SEM_RESPONSAVEL"
    else:
        if p.get("situacao_cadastral") not in (None, "ATIVA"):
            return "RECUSADO", "CNPJ_IRREGULAR"
        if p.get("socio_admin_situacao_cpf") not in (None, "REGULAR"):
            return "PENDENTE", "SOCIO_CPF_IRREGULAR"
    if p.get("status_conta") == "BLOQUEADA":
        return "RECUSADO", "CONTA_BLOQUEADA"
    produtos = p.get("produtos") or []
    if any(x.get("em_atraso") for x in produtos):
        return "RECUSADO", "INADIMPLENCIA"
    if any(x.get("limite_excedido") for x in produtos):
        return "RECUSADO", "LIMITE_EXCEDIDO"
    if pf and p.get("pep"):
        return "EM_ANALISE", "DILIGENCIA_REFORCADA_PEP"
    if not pf and p.get("empresa_idade_anos") == 0 and any(x.get("solicitado") for x in produtos):
        return "EM_ANALISE", "EMPRESA_SEM_HISTORICO"
    return None


# ------------------------------------------------------- resposta do modelo
#
# O modelo responde um JSON plano, com TODOS os campos obrigatórios e o valor "nao_informado"
# disponível: assim ele precisa considerar cada campo em vez de pular os opcionais. Os fatos
# vêm antes da decisão, para que ela seja tomada depois de olhar os fatos.


def _enum(valores: list[str]) -> dict:
    return {"type": "string", "enum": [*valores, NAO_INFORMADO]}


def _bool(descricao: str) -> dict:
    return {"type": "boolean", "description": descricao}


def schema_resposta(tipo: str) -> dict:
    """JSON Schema da resposta do modelo para cliente PF ou PJ."""
    campos: dict[str, Any] = {"nome": {"type": "string", "description": "frase curta que resume o cenário"}}
    campos["quantidade"] = {"type": "integer", "description": "quantos registros; 1 se não disser"}
    if tipo == "PF":
        campos.update(
            {
                "idade_min": {"type": ["integer", "null"]},
                "idade_max": {"type": ["integer", "null"]},
                "situacao_cpf": _enum(SITUACOES_CPF),
                "cpf_com_digito_errado": _bool("o texto fala em CPF inválido ou dígito verificador errado"),
                "pep": _bool("pessoa exposta politicamente"),
            }
        )
    else:
        campos.update(
            {
                "cnpj_formato": _enum(["alfanumerico", "numerico", "qualquer"]),
                "cnpj_com_digito_errado": _bool("o texto fala em CNPJ inválido ou dígito verificador errado"),
                "filial": _bool("é uma filial"),
                "porte": _enum(PORTES),
                "situacao_cadastral": _enum(SITUACOES_CNPJ),
                "empresa_idade_anos": {"type": ["integer", "null"]},
                "num_socios": {"type": ["integer", "null"]},
                "socio_admin_situacao_cpf": _enum(SITUACOES_CPF),
            }
        )
    campos.update(
        {
            "conta": _enum(["corrente", "poupanca", "pagamento"]),
            "status_conta": _enum(STATUS_CONTA),
            "cartao_acima_do_limite": _bool("cartão de crédito estourado ou acima do limite"),
            "emprestimo_em_atraso": _bool("empréstimo com parcelas em atraso ou inadimplência"),
            "pede_credito": _bool("pede empréstimo, crédito ou capital de giro"),
            "tem_investimento": _bool("tem investimento (CDB, LCI, fundo...)"),
            "tem_chave_pix": _bool("tem chave Pix cadastrada"),
            "suspeita_fraude": _bool("há tentativa ou suspeita de fraude"),
            "decisao_esperada": _enum(DECISOES),
            "motivo_esperado": {"type": "string", "description": "MAIUSCULAS_COM_UNDERLINE ou vazio"},
        }
    )
    return {"type": "object", "properties": campos, "required": list(campos)}


# Mantido por compatibilidade: schema de uma resposta PJ (o mais completo).
PLANO_SCHEMA = schema_resposta("PJ")


def _sem_sentinela(valor: Any) -> Any:
    return None if valor in (NAO_INFORMADO, "", "nao informado", "N/A") else valor


def resposta_para_plano(resp: dict, tipo: str) -> dict:
    """Converte a resposta plana do modelo no formato do plano."""
    p: dict[str, Any] = {"tipo_cliente": tipo}
    for campo in ("nome", "quantidade", "idade_min", "idade_max", "situacao_cpf", "pep", "cnpj_formato", "filial",
                  "porte", "situacao_cadastral", "empresa_idade_anos", "num_socios", "socio_admin_situacao_cpf",
                  "conta", "status_conta", "decisao_esperada", "motivo_esperado"):  # fmt: skip
        valor = _sem_sentinela(resp.get(campo))
        if valor is not None and valor is not False:
            p[campo] = valor
    if resp.get("cpf_com_digito_errado"):
        p["cpf_valido"] = False
    if resp.get("cnpj_com_digito_errado"):
        p["cnpj_valido"] = False
    produtos = []
    if resp.get("emprestimo_em_atraso") or resp.get("pede_credito"):
        produtos.append(
            {
                "tipo": "emprestimo",
                "em_atraso": bool(resp.get("emprestimo_em_atraso")),
                "solicitado": bool(resp.get("pede_credito")) and not resp.get("emprestimo_em_atraso"),
            }
        )
    if resp.get("cartao_acima_do_limite"):
        produtos.append({"tipo": "cartao_credito", "limite_excedido": True})
    if resp.get("tem_investimento"):
        produtos.append({"tipo": "investimento"})
    if resp.get("tem_chave_pix"):
        produtos.append({"tipo": "chave_pix"})
    if produtos:
        p["produtos"] = produtos
    if resp.get("suspeita_fraude"):
        p["eventos"] = [{"tipo": "tentativa_fraude", "dias_atras": 3}]
    return p


def combinar(pistas: dict, modelo: dict | None, descricao: str = "") -> dict:
    """Junta pistas literais e a resposta do modelo e resolve decisão e motivo.

    Precedência dos fatos: pista do texto > modelo > padrão. Decisão: o que o texto diz >
    convenção do catálogo para os fatos > modelo > APROVADO.
    """
    modelo = modelo or {"tipo_cliente": pistas["tipo_cliente"]}
    p = {k: v for k, v in modelo.items() if k not in ("decisao_esperada", "motivo_esperado")}
    for chave, valor in pistas.items():
        if chave == "produtos":
            por_tipo = {x["tipo"]: x for x in p.get("produtos", [])}
            for prod in valor:
                por_tipo[prod["tipo"]] = {**por_tipo.get(prod["tipo"], {}), **{k: v for k, v in prod.items() if v}}
                por_tipo[prod["tipo"]].setdefault("tipo", prod["tipo"])
            ordem = [x["tipo"] for x in valor] + [t for t in por_tipo if t not in {x["tipo"] for x in valor}]
            p["produtos"] = [por_tipo[t] for t in ordem]
        elif chave == "eventos" and p.get("eventos"):
            p["eventos"] = [{**p["eventos"][0], **valor[0]}]
        elif chave != "decisao_esperada":
            p[chave] = valor
    # menor de idade: uma idade máxima abaixo de 18 sem mínimo vira uma faixa coerente
    if p.get("idade_max") is not None and p.get("idade_min") is None and p["idade_max"] < 18:
        p["idade_min"] = min(12, p["idade_max"])

    avisos: list[str] = []
    canonica = _decisao_canonica(p)
    decisao_modelo = modelo.get("decisao_esperada")
    so_do_modelo = canonica and not pistas.get("decisao_esperada") and not _decisao_canonica(pistas)
    if so_do_modelo and decisao_modelo and decisao_modelo != canonica[0]:
        # a convenção veio só de fatos que o modelo viu e contradiz a decisão do próprio modelo:
        # o fato é o suspeito (modelos pequenos inventam fatos para preencher campos obrigatórios)
        for campo in _CAMPOS_GATILHO:
            if campo in p and campo not in pistas:
                avisos.append(f"'{campo}: {p.pop(campo)}' descartado: contradiz a decisão do modelo")
        for prod in p.get("produtos", []):
            for flag in ("em_atraso", "limite_excedido", "solicitado"):
                if prod.get(flag) and not any(x.get(flag) for x in pistas.get("produtos", [])):
                    prod[flag] = False
                    avisos.append(f"'{prod['tipo']}.{flag}' descartado: contradiz a decisão do modelo")
        canonica = _decisao_canonica(p)
    if pistas.get("decisao_esperada"):
        decisao = pistas["decisao_esperada"]
        motivo = canonica[1] if canonica and canonica[0] == decisao else modelo.get("motivo_esperado")
    elif canonica:
        decisao, motivo = canonica
    else:
        decisao = decisao_modelo or "APROVADO"
        motivo = modelo.get("motivo_esperado")
    p["decisao_esperada"] = decisao
    if motivo and decisao != "APROVADO":
        p["motivo_esperado"] = motivo
    if not p.get("nome"):
        primeira = re.split(r"[;:]|, (?:a |o |deve|que deve)", descricao.strip())[0].strip().rstrip(".")
        p["nome"] = (primeira[:1].upper() + primeira[1:])[:90] if primeira else "Cenário gerado"
    p["id"] = _slug(p["nome"])
    p.setdefault("quantidade", 1)
    if avisos:
        p["_avisos"] = avisos
    return p


# -------------------------------------------------------------------- prompt

SISTEMA = """Você lê a descrição de um cenário de teste bancário brasileiro e preenche um JSON.
Responda SOMENTE com o JSON. Preencha TODOS os campos:
- Use "nao_informado" (ou null, false) quando a descrição não falar daquele assunto.
- Use os valores exatos das listas do schema.
- quantidade: o número de registros pedido (1 se não disser).
- Fatos primeiro, decisão depois: decisao_esperada é o que o sistema deve decidir.
  Documento com dígito verificador errado = ERRO_VALIDACAO. CPF ou CNPJ irregular = RECUSADO.
- "Situação regular": para CPF é REGULAR; para empresa é ATIVA. Não escolha uma situação irregular
  (SUSPENSA, INAPTA, BAIXADA, NULA, CANCELADA...) se a descrição não disser isso.
- motivo_esperado: MAIUSCULAS_COM_UNDERLINE curtas, ou vazio se aprovado.
"""

_EXEMPLOS_POR_TIPO: dict[str, list[tuple[str, dict]]] = {
    "PF": [
        (
            "5 clientes pessoa física com conta bloqueada por suspeita de fraude após tentativas pelo Pix",
            {"nome": "Cliente PF com conta bloqueada após tentativas de fraude no Pix", "quantidade": 5,
             "idade_min": None, "idade_max": None, "situacao_cpf": "nao_informado", "cpf_com_digito_errado": False,
             "pep": False, "conta": "nao_informado", "status_conta": "BLOQUEADA", "cartao_acima_do_limite": False,
             "emprestimo_em_atraso": False, "pede_credito": False, "tem_investimento": False, "tem_chave_pix": False,
             "suspeita_fraude": True, "decisao_esperada": "RECUSADO", "motivo_esperado": "CONTA_BLOQUEADA"},
        ),
        (
            "cliente de 16 anos com CPF suspenso tentando abrir poupança",
            {"nome": "Menor de idade com CPF suspenso tenta abrir poupança", "quantidade": 1,
             "idade_min": 16, "idade_max": 16, "situacao_cpf": "SUSPENSA", "cpf_com_digito_errado": False,
             "pep": False, "conta": "poupanca", "status_conta": "nao_informado", "cartao_acima_do_limite": False,
             "emprestimo_em_atraso": False, "pede_credito": False, "tem_investimento": False, "tem_chave_pix": False,
             "suspeita_fraude": False, "decisao_esperada": "RECUSADO", "motivo_esperado": "CPF_IRREGULAR"},
        ),
    ],
    "PJ": [
        (
            "empresa com o novo CNPJ com letras, sócio administrador com CPF suspenso; abertura fica pendente",
            {"nome": "Empresa com CNPJ alfanumérico e sócio administrador com CPF suspenso", "quantidade": 1,
             "cnpj_formato": "alfanumerico", "cnpj_com_digito_errado": False, "filial": False, "porte": "nao_informado",
             "situacao_cadastral": "nao_informado", "empresa_idade_anos": None, "num_socios": 2,
             "socio_admin_situacao_cpf": "SUSPENSA", "conta": "nao_informado", "status_conta": "PENDENTE_DOCUMENTACAO",
             "cartao_acima_do_limite": False, "emprestimo_em_atraso": False, "pede_credito": False,
             "tem_investimento": False, "tem_chave_pix": False, "suspeita_fraude": False,
             "decisao_esperada": "PENDENTE", "motivo_esperado": "SOCIO_CPF_IRREGULAR"},
        ),
        (
            "3 MEIs com CNPJ numérico e situação inapta abrindo conta de pagamento",
            {"nome": "MEI com CNPJ numérico inapto tenta abrir conta de pagamento", "quantidade": 3,
             "cnpj_formato": "numerico", "cnpj_com_digito_errado": False, "filial": False, "porte": "MEI",
             "situacao_cadastral": "INAPTA", "empresa_idade_anos": None, "num_socios": 1,
             "socio_admin_situacao_cpf": "nao_informado", "conta": "pagamento", "status_conta": "nao_informado",
             "cartao_acima_do_limite": False, "emprestimo_em_atraso": False, "pede_credito": False,
             "tem_investimento": False, "tem_chave_pix": False, "suspeita_fraude": False,
             "decisao_esperada": "RECUSADO", "motivo_esperado": "CNPJ_IRREGULAR"},
        ),
    ],
}  # fmt: skip

# Exemplos no formato do plano (usados nos testes e na documentação).
EXEMPLOS: list[tuple[str, dict]] = [
    (d, combinar(extrair_pistas(d, t), resposta_para_plano(r, t), d))
    for t, pares in _EXEMPLOS_POR_TIPO.items()
    for d, r in pares
]


_SISTEMA_TIPO = """Classifique o cliente do cenário de teste bancário: "PF" (pessoa física) ou
"PJ" (empresa de qualquer tipo: loja, comércio, startup, MEI, indústria, prestador de serviço...).
Responda só com o JSON."""
_SCHEMA_TIPO = {
    "type": "object",
    "properties": {"tipo_cliente": {"type": "string", "enum": ["PF", "PJ"]}},
    "required": ["tipo_cliente"],
}


def _mensagens(descricao: str, tipo: str) -> list[dict]:
    msgs: list[dict] = []
    for pergunta, resposta in _EXEMPLOS_POR_TIPO[tipo]:
        msgs.append({"role": "user", "content": pergunta})
        msgs.append({"role": "assistant", "content": json.dumps(resposta, ensure_ascii=False)})
    msgs.append({"role": "user", "content": descricao.strip()})
    return msgs


# ------------------------------------------------------------- configuração


@dataclass
class ConfigIA:
    provedor: str = "regras"
    modelo: str = ""
    url: str = ""
    chave: str = field(default="", repr=False)
    timeout: float = 180.0
    tentativas: int = 3
    temperatura: float = 0.0

    def __post_init__(self) -> None:
        self.provedor = (self.provedor or "regras").lower()
        if self.provedor not in PROVEDORES:
            raise ErroIA(f"Provedor desconhecido: {self.provedor!r}. Use um de: {', '.join(PROVEDORES)}.")
        padrao = PADROES[self.provedor]
        self.modelo = self.modelo or padrao["modelo"]
        self.url = (self.url or padrao["url"]).rstrip("/")

    def descricao(self) -> str:
        if self.provedor == "regras":
            return "regras (sem IA)"
        return f"{self.provedor} · {self.modelo or '(modelo não definido)'} · {self.url}"

    @property
    def usa_modelo(self) -> bool:
        return self.provedor != "regras"


def config_do_ambiente(**sobrescritas: Any) -> ConfigIA:
    """Monta a configuração a partir das variáveis ``MASSA_BR_IA_*`` (argumentos têm prioridade)."""
    env = os.environ
    provedor = sobrescritas.get("provedor") or env.get("MASSA_BR_IA_PROVEDOR", "regras")
    chave_padrao = {"anthropic": env.get("ANTHROPIC_API_KEY", ""), "openai": env.get("OPENAI_API_KEY", "")}
    valores = {
        "provedor": provedor,
        "modelo": sobrescritas.get("modelo") or env.get("MASSA_BR_IA_MODELO", ""),
        "url": sobrescritas.get("url") or env.get("MASSA_BR_IA_URL", ""),
        "chave": sobrescritas.get("chave") or env.get("MASSA_BR_IA_CHAVE") or chave_padrao.get(provedor, ""),
        "timeout": float(sobrescritas.get("timeout") or env.get("MASSA_BR_IA_TIMEOUT", 180)),
    }
    return ConfigIA(**valores)


# --------------------------------------------------------------------- HTTP


def _post(url: str, corpo: dict, cabecalhos: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(corpo).encode(),
        headers={"Content-Type": "application/json", **cabecalhos},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        detalhe = exc.read().decode(errors="replace")[:500]
        raise _ErroHTTP(exc.code, detalhe) from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise _ErroConexao(str(getattr(exc, "reason", exc))) from exc


class _ErroHTTP(Exception):
    def __init__(self, codigo: int, detalhe: str) -> None:
        super().__init__(f"HTTP {codigo}: {detalhe}")
        self.codigo, self.detalhe = codigo, detalhe


class _ErroConexao(Exception):
    pass


def _extrair_json(texto: str) -> dict:
    texto = texto.strip()
    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto)
    inicio, fim = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fim == -1:
        raise ValueError("a resposta não contém um objeto JSON")
    return json.loads(texto[inicio : fim + 1])


def _chamar(config: ConfigIA, mensagens: list[dict], schema: dict, sistema: str = SISTEMA) -> dict:
    """Chama o provedor e devolve o plano (dict). Levanta ErroIA com mensagens acionáveis."""
    try:
        if config.provedor == "ollama":
            resp = _post(
                f"{config.url}/api/chat",
                {
                    "model": config.modelo,
                    "messages": [{"role": "system", "content": sistema}, *mensagens],
                    "format": schema,
                    "stream": False,
                    "options": {"temperature": config.temperatura, "num_predict": 1200},
                },
                {},
                config.timeout,
            )
            return _extrair_json(resp["message"]["content"])

        if config.provedor == "anthropic":
            if not config.chave:
                raise ErroIA("Defina ANTHROPIC_API_KEY (ou MASSA_BR_IA_CHAVE) para usar a API da Anthropic.")
            resp = _post(
                f"{config.url}/v1/messages",
                {
                    "model": config.modelo,
                    "max_tokens": 2048,
                    "temperature": config.temperatura,
                    "system": sistema,
                    "messages": mensagens,
                    "tools": [
                        {
                            "name": "definir_plano",
                            "description": "Registra o plano do cenário de teste.",
                            "input_schema": schema,
                        }
                    ],
                    "tool_choice": {"type": "tool", "name": "definir_plano"},
                },
                {"x-api-key": config.chave, "anthropic-version": "2023-06-01"},
                config.timeout,
            )
            for bloco in resp.get("content", []):
                if bloco.get("type") == "tool_use":
                    return bloco["input"]
            raise ValueError("a resposta da Anthropic não trouxe o plano")

        # openai e compatíveis
        if not config.modelo:
            raise ErroIA("Defina MASSA_BR_IA_MODELO para usar uma API compatível com OpenAI.")
        cabecalhos = {"Authorization": f"Bearer {config.chave}"} if config.chave else {}
        corpo = {
            "model": config.modelo,
            "temperature": config.temperatura,
            "messages": [{"role": "system", "content": sistema}, *mensagens],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "plano_cenario", "schema": schema},
            },
        }
        try:
            resp = _post(f"{config.url}/chat/completions", corpo, cabecalhos, config.timeout)
        except _ErroHTTP as exc:
            sem_suporte = "response_format" in exc.detalhe or "json_schema" in exc.detalhe
            if exc.codigo not in (400, 422) or not sem_suporte:
                raise
            # servidor sem suporte a json_schema: cai para modo JSON simples
            corpo["response_format"] = {"type": "json_object"}
            corpo["messages"][0]["content"] += "\nSchema do plano:\n" + json.dumps(schema, ensure_ascii=False)
            resp = _post(f"{config.url}/chat/completions", corpo, cabecalhos, config.timeout)
        return _extrair_json(resp["choices"][0]["message"]["content"])

    except _ErroConexao as exc:
        if config.provedor == "ollama":
            raise ErroIA(
                f"Não consegui falar com o Ollama em {config.url} ({exc}).\n"
                "  1. Instale em https://ollama.com e deixe-o aberto (ou rode `ollama serve`).\n"
                f"  2. Baixe o modelo: ollama pull {config.modelo}"
            ) from exc
        raise ErroIA(f"Falha de conexão com {config.url}: {exc}") from exc
    except _ErroHTTP as exc:
        if config.provedor == "ollama" and exc.codigo == 404:
            raise ErroIA(f"O Ollama não tem o modelo {config.modelo}. Rode: ollama pull {config.modelo}") from exc
        if exc.codigo in (401, 403):
            raise ErroIA(f"O provedor recusou a chave de API ({exc.codigo}). Confira a chave configurada.") from exc
        raise ErroIA(f"O provedor respondeu com erro {exc}") from exc
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise _RespostaInvalida(str(exc)) from exc


class _RespostaInvalida(Exception):
    pass


# --------------------------------------------------------------------- API


@dataclass
class ResultadoIA:
    yaml: str
    spec: dict
    plano: dict
    tentativas: int
    segundos: float
    avisos: list[str] = field(default_factory=list)
    config: str = ""
    pistas: dict = field(default_factory=dict)
    resposta_modelo: dict | None = None


def _montar_resultado(plano: dict, descricao: str) -> tuple[str, dict, list[str]]:
    avisos_combinacao = plano.pop("_avisos", [])
    spec, avisos = plano_para_spec(plano, descricao)
    avisos = avisos_combinacao + avisos
    erros = validar_spec(spec)
    if erros:
        raise ErroIA("; ".join(erros))
    texto = spec_para_yaml(spec)
    carregar_yaml(texto, origem="ia")  # garante que o motor aceita o cenário
    return texto, spec, avisos


def criar_cenario(descricao: str, config: ConfigIA | None = None, *, usar_modelo: bool = True) -> ResultadoIA:
    """Gera um cenário YAML validado a partir de uma descrição em português.

    Com ``usar_modelo=False`` usa só as regras (pistas literais e convenções do catálogo),
    sem chamar nenhum modelo: útil como linha de base na avaliação.
    """
    if not descricao or not descricao.strip():
        raise ErroIA("Descreva o cenário que você quer gerar.")
    tipo, certeza = inferir_tipo_com_certeza(descricao)
    inicio = time.perf_counter()
    if usar_modelo:
        config = config or config_do_ambiente()
        usar_modelo = config.usa_modelo
    if usar_modelo and not certeza:
        # nenhuma palavra deixa claro se é pessoa ou empresa: pergunta ao modelo (chamada curta)
        try:
            mensagens_tipo = [{"role": "user", "content": descricao.strip()}]
            tipo = _chamar(config, mensagens_tipo, _SCHEMA_TIPO, _SISTEMA_TIPO).get("tipo_cliente", tipo)
        except _RespostaInvalida:
            pass
        tipo = tipo if tipo in ("PF", "PJ") else "PF"
    pistas = extrair_pistas(descricao, tipo)

    if not usar_modelo:
        plano = combinar(pistas, None, descricao)
        texto, spec, avisos = _montar_resultado(plano, descricao)
        return ResultadoIA(
            texto, spec, plano, 0, round(time.perf_counter() - inicio, 3), avisos, "regras (sem IA)", pistas
        )

    schema = schema_resposta(tipo)
    mensagens = _mensagens(descricao, tipo)
    ultimo_erro = ""
    for tentativa in range(1, config.tentativas + 1):
        try:
            resposta = _chamar(config, mensagens, schema)
        except _RespostaInvalida as exc:
            ultimo_erro = f"resposta não é um JSON válido: {exc}"
            mensagens.append(
                {"role": "user", "content": f"Sua resposta não pôde ser lida ({exc}). Responda só com o JSON."}
            )
            continue
        try:
            plano = combinar(pistas, resposta_para_plano(resposta, tipo), descricao)
            texto, spec, avisos = _montar_resultado(plano, descricao)
        except (ErroIA, CenarioInvalido, ValueError, TypeError) as exc:
            ultimo_erro = str(exc)
            mensagens.append({"role": "assistant", "content": json.dumps(resposta, ensure_ascii=False)})
            mensagens.append(
                {"role": "user", "content": f"Essa resposta tem problemas: {exc}. Corrija e responda só com o JSON."}
            )
            continue
        return ResultadoIA(
            yaml=texto,
            spec=spec,
            plano=plano,
            tentativas=tentativa,
            segundos=round(time.perf_counter() - inicio, 2),
            avisos=avisos,
            config=config.descricao(),
            pistas=pistas,
            resposta_modelo=resposta,
        )
    raise ErroIA(f"O modelo não produziu um cenário válido em {config.tentativas} tentativas: {ultimo_erro}")


def status(config: ConfigIA | None = None) -> dict:
    """Informa a configuração ativa e se o provedor parece disponível (sem gastar tokens)."""
    try:
        config = config or config_do_ambiente()
    except ErroIA as exc:
        return {"disponivel": False, "mensagem": str(exc)}
    base = {"provedor": config.provedor, "modelo": config.modelo, "url": config.url}
    if config.provedor == "regras":
        return {
            **base,
            "disponivel": True,
            "mensagem": "Sem IA: cenários criados só com regras. Para usar um modelo, veja docs/ia.md.",
        }
    if config.provedor == "ollama":
        try:
            with urllib.request.urlopen(f"{config.url}/api/tags", timeout=3) as resp:
                modelos = [m.get("name", "") for m in json.loads(resp.read()).get("models", [])]
        except (OSError, ValueError):
            return {**base, "disponivel": False, "mensagem": f"Ollama não encontrado em {config.url}."}
        tem = any(m == config.modelo or m.split(":")[0] == config.modelo for m in modelos) or any(
            m.startswith(config.modelo) for m in modelos
        )
        if not tem:
            return {**base, "disponivel": False, "mensagem": f"Modelo não baixado. Rode: ollama pull {config.modelo}"}
        return {**base, "disponivel": True, "mensagem": "Ollama pronto."}
    if config.provedor == "anthropic" and not config.chave:
        return {**base, "disponivel": False, "mensagem": "Defina ANTHROPIC_API_KEY."}
    if config.provedor == "openai" and not config.modelo:
        return {**base, "disponivel": False, "mensagem": "Defina MASSA_BR_IA_MODELO."}
    return {**base, "disponivel": True, "mensagem": "Configurado (a chave só é verificada na primeira chamada)."}
