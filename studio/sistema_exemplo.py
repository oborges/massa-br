"""Sistema de exemplo: uma "API de abertura de conta" fictícia para servir de sistema sob teste.

Ela recebe um registro gerado pelo massa-br e devolve ``{decisao, motivo}``. Existem três
versões (modos) para você ver a massa de teste encontrando defeitos:

- ``correto``: implementa as regras do catálogo.
- ``legado_cnpj``: valida CNPJ com a regra antiga (só dígitos), como um sistema que ainda não
  foi adaptado ao CNPJ alfanumérico.
- ``bug_maioridade``: usa ``idade > 18`` em vez de ``idade >= 18`` (erro clássico de borda).

As regras são ilustrativas e não representam a política de nenhuma instituição.
"""

from __future__ import annotations

import re
from datetime import date

from massa_br import documentos as doc

MODOS = {
    "correto": "Versão correta",
    "legado_cnpj": "Legado: só aceita CNPJ numérico",
    "bug_maioridade": "Bug: maioridade com > em vez de >=",
}


def _idade(nascimento: str, hoje: date) -> int:
    n = date.fromisoformat(nascimento)
    return hoje.year - n.year - ((hoje.month, hoje.day) < (n.month, n.day))


def _cnpj_valido(cnpj: str, modo: str) -> tuple[bool, str]:
    if modo == "legado_cnpj":
        # regra antiga: 14 dígitos numéricos. Letras são rejeitadas antes do cálculo do DV.
        limpo = doc.limpar(cnpj)
        if not re.fullmatch(r"\d{14}", limpo):
            return False, "CNPJ_FORMATO_INVALIDO"
    return (True, "") if doc.validar_cnpj(cnpj) else (False, "CNPJ_DV_INVALIDO")


def avaliar(registro: dict, modo: str = "correto", hoje: date | None = None) -> dict:
    """Decide a abertura de conta para um registro do massa-br."""
    if modo not in MODOS:
        raise ValueError(f"Modo desconhecido: {modo!r}")
    hoje = hoje or date.today()
    cliente = registro["cliente"]
    conta = registro.get("conta") or {}
    produtos = registro.get("produtos") or []

    def decisao(d: str, motivo: str | None = None) -> dict:
        return {"decisao": d, "motivo": motivo, "modo": modo}

    if cliente["tipo"] == "PF":
        if not doc.validar_cpf(cliente["cpf"]):
            return decisao("ERRO_VALIDACAO", "CPF_DV_INVALIDO")
        if cliente.get("situacao_cpf") == "TITULAR_FALECIDO":
            return decisao("RECUSADO", "TITULAR_FALECIDO")
        if cliente.get("situacao_cpf") != "REGULAR":
            return decisao("RECUSADO", "CPF_IRREGULAR")
        idade = _idade(cliente["data_nascimento"], hoje)
        maior = idade > 18 if modo == "bug_maioridade" else idade >= 18
        if not maior:
            return decisao("RECUSADO", "MENOR_SEM_RESPONSAVEL")
    else:
        ok, motivo = _cnpj_valido(cliente["cnpj"], modo)
        if not ok:
            return decisao("ERRO_VALIDACAO", motivo)
        if cliente.get("situacao_cadastral") != "ATIVA":
            return decisao("RECUSADO", "CNPJ_IRREGULAR")
        for socio in cliente.get("socios", []):
            if socio.get("administrador") and socio.get("situacao_cpf") != "REGULAR":
                return decisao("PENDENTE", "SOCIO_CPF_IRREGULAR")

    if conta.get("status") == "BLOQUEADA":
        return decisao("RECUSADO", "CONTA_BLOQUEADA")
    for p in produtos:
        if p.get("tipo") == "emprestimo" and p.get("parcelas_em_atraso", 0) > 0:
            return decisao("RECUSADO", "INADIMPLENCIA")
        if p.get("tipo") == "cartao_credito" and p.get("limite_excedido"):
            return decisao("RECUSADO", "LIMITE_EXCEDIDO")
    if cliente["tipo"] == "PF" and cliente.get("pep"):
        return decisao("EM_ANALISE", "DILIGENCIA_REFORCADA_PEP")
    if cliente["tipo"] == "PJ":
        dias = (hoje - date.fromisoformat(cliente["data_abertura"])).days
        pediu_credito = any(p.get("tipo") == "emprestimo" and p.get("status") == "SOLICITADO" for p in produtos)
        if pediu_credito and dias <= 366:
            return decisao("EM_ANALISE", "EMPRESA_SEM_HISTORICO")
    return decisao("APROVADO")
