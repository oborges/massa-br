"""Geração e validação de documentos brasileiros: CPF e CNPJ (numérico e alfanumérico).

O CNPJ alfanumérico segue a IN RFB nº 2.229/2024: as 12 primeiras posições aceitam
dígitos 0-9 e letras maiúsculas A-Z; as 2 últimas (dígitos verificadores) são numéricas.
Cada caractere vale ``ord(c) - 48`` (então '0'..'9' = 0..9 e 'A'..'Z' = 17..42) e os
DVs são calculados pelo módulo 11, exatamente como no CNPJ numérico tradicional.

Atenção: um documento com DV válido gerado aleatoriamente PODE coincidir com o de uma
pessoa ou empresa real. Use apenas em ambientes de teste e marque os dados como sintéticos.
"""

from __future__ import annotations

import random
import re
import string

__all__ = [
    "calcular_dv_cpf",
    "calcular_dv_cnpj",
    "formatar_cnpj",
    "formatar_cpf",
    "gerar_cnpj",
    "gerar_cpf",
    "limpar",
    "cnpj_e_alfanumerico",
    "validar_cnpj",
    "validar_cpf",
]

_CARACTERES_CNPJ = string.digits + string.ascii_uppercase
_PESOS_CNPJ_DV1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_PESOS_CNPJ_DV2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_RE_CNPJ = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")
_RE_CPF = re.compile(r"^[0-9]{11}$")


def limpar(documento: str) -> str:
    """Remove máscara (pontos, barra, hífen, espaços) e converte para maiúsculas."""
    return re.sub(r"[.\-/\s]", "", documento or "").upper()


# --------------------------------------------------------------------------- CPF


def calcular_dv_cpf(base: str) -> str:
    """Calcula os 2 dígitos verificadores de um CPF a partir dos 9 primeiros dígitos."""
    if not re.fullmatch(r"[0-9]{9}", base):
        raise ValueError("A base do CPF deve ter exatamente 9 dígitos numéricos.")
    digitos = [int(c) for c in base]
    for _ in range(2):
        peso_inicial = len(digitos) + 1
        soma = sum(d * p for d, p in zip(digitos, range(peso_inicial, 1, -1)))
        resto = soma % 11
        digitos.append(0 if resto < 2 else 11 - resto)
    return f"{digitos[9]}{digitos[10]}"


def validar_cpf(cpf: str) -> bool:
    """Valida um CPF com ou sem máscara."""
    cpf = limpar(cpf)
    if not _RE_CPF.match(cpf) or cpf == cpf[0] * 11:
        return False
    return calcular_dv_cpf(cpf[:9]) == cpf[9:]


def gerar_cpf(rng: random.Random | None = None, *, valido: bool = True) -> str:
    """Gera um CPF (sem máscara). Com ``valido=False`` gera um CPF com DV incorreto."""
    rng = rng or random.Random()
    while True:
        base = "".join(rng.choice(string.digits) for _ in range(9))
        if base != base[0] * 9:
            break
    dv = calcular_dv_cpf(base)
    if not valido:
        dv = _corromper_dv(dv, rng)
    return base + dv


def formatar_cpf(cpf: str) -> str:
    cpf = limpar(cpf)
    return f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"


# -------------------------------------------------------------------------- CNPJ


def _valor_cnpj(caractere: str) -> int:
    return ord(caractere) - 48


def calcular_dv_cnpj(base: str) -> str:
    """Calcula os 2 DVs de um CNPJ (numérico ou alfanumérico) a partir das 12 primeiras posições."""
    base = limpar(base)
    if not re.fullmatch(r"[0-9A-Z]{12}", base):
        raise ValueError("A base do CNPJ deve ter 12 caracteres entre 0-9 e A-Z.")
    valores = [_valor_cnpj(c) for c in base]
    for pesos in (_PESOS_CNPJ_DV1, _PESOS_CNPJ_DV2):
        soma = sum(v * p for v, p in zip(valores, pesos))
        resto = soma % 11
        valores.append(0 if resto < 2 else 11 - resto)
    return f"{valores[12]}{valores[13]}"


def validar_cnpj(cnpj: str) -> bool:
    """Valida um CNPJ numérico ou alfanumérico, com ou sem máscara (aceita minúsculas)."""
    cnpj = limpar(cnpj)
    if not _RE_CNPJ.match(cnpj) or cnpj == cnpj[0] * 14:
        return False
    return calcular_dv_cnpj(cnpj[:12]) == cnpj[12:]


def cnpj_e_alfanumerico(cnpj: str) -> bool:
    """True se o CNPJ contém ao menos uma letra."""
    return any(c.isalpha() for c in limpar(cnpj))


def gerar_cnpj(
    rng: random.Random | None = None,
    *,
    alfanumerico: bool = True,
    ordem: str | None = "0001",
    valido: bool = True,
) -> str:
    """Gera um CNPJ (sem máscara).

    - ``alfanumerico=True`` garante ao menos uma letra na raiz (8 primeiras posições).
    - ``ordem`` é o número do estabelecimento (4 posições); ``"0001"`` = matriz.
      Use ``None`` para gerar uma ordem aleatória (filial).
    - ``valido=False`` gera um CNPJ com DV incorreto (útil para cenários de erro).
    """
    rng = rng or random.Random()
    alfabeto = _CARACTERES_CNPJ if alfanumerico else string.digits

    while True:
        raiz = "".join(rng.choice(alfabeto) for _ in range(8))
        if alfanumerico and not any(c.isalpha() for c in raiz):
            continue
        if raiz != raiz[0] * 8:
            break

    if ordem is None:
        while True:
            ordem = "".join(rng.choice(alfabeto) for _ in range(4))
            if ordem not in ("0000", "0001"):
                break
    ordem = limpar(ordem)
    if not re.fullmatch(r"[0-9A-Z]{4}", ordem):
        raise ValueError("A ordem do estabelecimento deve ter 4 caracteres entre 0-9 e A-Z.")

    base = raiz + ordem
    dv = calcular_dv_cnpj(base)
    if not valido:
        dv = _corromper_dv(dv, rng)
    return base + dv


def formatar_cnpj(cnpj: str) -> str:
    cnpj = limpar(cnpj)
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"


# ------------------------------------------------------------------------ util


def _corromper_dv(dv: str, rng: random.Random) -> str:
    """Retorna um par de DVs diferente do correto."""
    while True:
        errado = f"{rng.randint(0, 9)}{rng.randint(0, 9)}"
        if errado != dv:
            return errado
