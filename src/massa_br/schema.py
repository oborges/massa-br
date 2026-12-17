"""JSON Schema do formato de cenário (YAML).

Serve para validação e autocomplete em editores. No VS Code, com a extensão YAML da Red Hat,
basta colocar na primeira linha do cenário:

    # yaml-language-server: $schema=https://raw.githubusercontent.com/oborges/massa-br/main/schema/cenario.schema.json

O schema é mais permissivo que o necessário em blocos que aceitam campos extras (cliente,
conta, produtos e eventos copiam campos desconhecidos para o registro gerado).
"""

from __future__ import annotations

import json
from typing import Any

from .geradores import PORTES, SITUACOES_CNPJ, SITUACOES_CPF

URL_SCHEMA = "https://raw.githubusercontent.com/oborges/massa-br/main/schema/cenario.schema.json"
DECISOES = ["APROVADO", "RECUSADO", "PENDENTE", "EM_ANALISE", "ERRO_VALIDACAO"]
TIPOS_CONTA = ["corrente", "poupanca", "pagamento"]
STATUS_CONTA = ["ATIVA", "BLOQUEADA", "ENCERRADA", "PENDENTE_DOCUMENTACAO", "PENDENTE_ANALISE"]
TIPOS_PRODUTO = ["cartao_credito", "emprestimo", "investimento", "chave_pix"]
TIPOS_CHAVE_PIX = ["CPF", "CNPJ", "EMAIL", "TELEFONE", "ALEATORIA"]
FORMATOS_CNPJ = ["alfanumerico", "numerico", "qualquer"]


def _ou_lista(base: dict) -> dict:
    """Valor fixo ou lista de valores (sorteio)."""
    return {"anyOf": [base, {"type": "array", "items": base, "minItems": 1}]}


def _enum(valores: list[str], descricao: str) -> dict:
    return {**_ou_lista({"type": "string", "enum": valores}), "description": descricao}


def _numero(descricao: str, inteiro: bool = False) -> dict:
    tipo = "integer" if inteiro else "number"
    return {"anyOf": [*_ou_lista({"type": tipo})["anyOf"], {"$ref": "#/$defs/faixa"}], "description": descricao}


def gerar_schema() -> dict[str, Any]:
    cliente_pf = {
        "tipo": {"const": "PF"},
        "nome": _ou_lista({"type": "string"}),
        "idade": _numero("Idade em anos (ex.: 30 ou {min: 18, max: 25})", inteiro=True),
        "cpf": {"enum": ["valido", "invalido"], "description": "invalido gera DV errado (teste negativo)"},
        "situacao_cpf": _enum(SITUACOES_CPF, "Situação cadastral do CPF na Receita"),
        "renda_mensal": _numero("Renda mensal em reais"),
        "pep": {"type": "boolean", "description": "Pessoa exposta politicamente"},
        "estado_civil": _ou_lista({"type": "string"}),
        "profissao": _ou_lista({"type": "string"}),
    }
    spec_cnpj = {
        "anyOf": [
            _enum(FORMATOS_CNPJ, "Formato do CNPJ"),
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "formato": {"enum": FORMATOS_CNPJ},
                    "valido": {"type": "boolean", "description": "false gera DV errado"},
                    "filial": {"type": "boolean", "description": "ordem de estabelecimento diferente de 0001"},
                    "ordem": {"type": "string", "pattern": "^[0-9A-Za-z]{4}$"},
                },
            },
        ],
        "description": "alfanumerico | numerico | qualquer, ou {formato, valido, filial, ordem}",
    }
    socio = {
        "type": "object",
        "properties": {
            **{k: v for k, v in cliente_pf.items() if k != "tipo"},
            "administrador": {"type": "boolean"},
            "participacao_percentual": {"type": "number", "minimum": 0, "maximum": 100},
        },
    }
    cliente_pj = {
        "tipo": {"const": "PJ"},
        "razao_social": _ou_lista({"type": "string"}),
        "nome_fantasia": _ou_lista({"type": "string"}),
        "cnpj": spec_cnpj,
        "porte": _enum(PORTES, "Porte da empresa"),
        "situacao_cadastral": _enum(SITUACOES_CNPJ, "Situação cadastral do CNPJ"),
        "idade_empresa_anos": _numero("Anos desde a abertura", inteiro=True),
        "capital_social": _numero("Capital social em reais"),
        "faturamento_anual": _numero("Faturamento anual em reais"),
        "cnae": _ou_lista({"type": "string"}),
        "socios": {
            "anyOf": [{"type": "integer", "minimum": 1}, {"$ref": "#/$defs/faixa"}, {"type": "array", "items": socio}],
            "description": "Número de sócios, faixa ou lista de especificações de sócio",
        },
    }
    produto = {
        "type": "object",
        "required": ["tipo"],
        "properties": {
            "tipo": {
                "anyOf": [{"enum": TIPOS_PRODUTO}, {"type": "string"}],
                "description": "Tipos com gerador: " + ", ".join(TIPOS_PRODUTO) + ". Outros aceitam campos livres.",
            },
            "status": _ou_lista({"type": "string"}),
            "limite": _numero("Limite do cartão"),
            "utilizado": _numero("Valor utilizado do cartão"),
            "bandeira": _ou_lista({"type": "string"}),
            "modalidade": _ou_lista({"type": "string"}),
            "valor_contratado": _numero("Valor do empréstimo"),
            "parcelas": _numero("Número de parcelas", inteiro=True),
            "parcelas_pagas": _numero("Parcelas pagas", inteiro=True),
            "parcelas_em_atraso": _numero("Parcelas em atraso", inteiro=True),
            "taxa_mensal_percentual": _numero("Taxa mensal (%)"),
            "ativo": _ou_lista({"type": "string"}),
            "valor_aplicado": _numero("Valor aplicado"),
            "tipo_chave": _enum(TIPOS_CHAVE_PIX, "Tipo da chave Pix"),
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": URL_SCHEMA,
        "title": "Cenário massa-br",
        "description": "Cenário de teste declarativo do massa-br. Veja https://github.com/oborges/massa-br",
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "id": {"type": "string", "pattern": "^[a-z0-9][a-z0-9-]*$", "description": "Identificador kebab-case"},
            "nome": {"type": "string"},
            "descricao": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "herda": {"type": "string", "description": "id de outro cenário (merge profundo; listas são substituídas)"},
            "quantidade": {"type": "integer", "minimum": 1},
            "cliente": {
                "type": "object",
                "properties": {**cliente_pf, **cliente_pj, "tipo": {"enum": ["PF", "PJ"]}},
                "description": "Pessoa física (tipo: PF) ou jurídica (tipo: PJ). Campos extras são copiados.",
            },
            "conta": {
                "anyOf": [
                    {"const": False},
                    {"type": "null"},
                    {
                        "type": "object",
                        "properties": {
                            "tipo": _enum(TIPOS_CONTA, "Tipo de conta"),
                            "status": _enum(STATUS_CONTA, "Status da conta"),
                            "motivo_bloqueio": _ou_lista({"type": "string"}),
                            "saldo": _numero("Saldo"),
                            "limite_cheque_especial": _numero("Limite do cheque especial"),
                            "agencia": {"type": ["string", "integer"]},
                        },
                    },
                ],
                "description": "Omitida = conta corrente padrão; false = sem conta",
            },
            "produtos": {"type": "array", "items": produto},
            "eventos": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["tipo"],
                    "properties": {"tipo": {"type": "string"}, "dias_atras": _numero("Dias atrás", inteiro=True)},
                },
            },
            "resultado_esperado": {
                "type": "object",
                "properties": {"decisao": {"enum": DECISOES}, "motivo": {"type": ["string", "null"]}},
            },
        },
        "$defs": {
            "faixa": {
                "type": "object",
                "required": ["min", "max"],
                "additionalProperties": False,
                "properties": {"min": {"type": "number"}, "max": {"type": "number"}, "casas": {"type": "integer"}},
                "description": "Faixa sorteada: {min, max} e, opcionalmente, casas decimais",
            }
        },
    }


def schema_json() -> str:
    return json.dumps(gerar_schema(), ensure_ascii=False, indent=2) + "\n"
