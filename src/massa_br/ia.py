"""Cenários em linguagem natural (OPCIONAL).

Descreva um cenário em português e um modelo de linguagem preenche um *plano* simples
(campos rasos, valores de listas fechadas). Um código determinístico converte o plano em
cenário YAML, que é validado antes de ser devolvido. O modelo escreve só a especificação;
os dados continuam vindo do gerador, reproduzíveis por semente.

Nada aqui é necessário para usar o massa-br. Este módulo usa apenas a biblioteca padrão
(sem dependências extras) e só faz chamadas de rede quando ``criar_cenario`` é chamado.

Provedores (variável ``MASSA_BR_IA_PROVEDOR``):

- ``ollama`` (padrão): local, gratuito, nada sai da máquina. Modelo padrão ``ibm/granite4:micro``.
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
    "PROVEDORES",
    "ConfigIA",
    "ErroIA",
    "ResultadoIA",
    "config_do_ambiente",
    "criar_cenario",
    "plano_para_spec",
    "status",
]

PROVEDORES = ("ollama", "anthropic", "openai")
PADROES = {
    "ollama": {"modelo": "ibm/granite4:micro", "url": "http://localhost:11434"},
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

PLANO_SCHEMA: dict[str, Any] = {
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


def _slug(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", texto.lower())).strip("-")[:60] or "cenario"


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
    for automatica in (tipo.lower(), "gerado-por-ia"):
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


# -------------------------------------------------------------------- prompt

SISTEMA = f"""Você converte a descrição de um cenário de teste bancário brasileiro em um PLANO JSON.
Responda SOMENTE com o JSON do plano, seguindo o schema. Não invente campos.

Regras:
- tipo_cliente: "PF" (pessoa física, CPF) ou "PJ" (empresa, CNPJ, MEI).
- id: kebab-case começando com "pf-" ou "pj-". nome: frase curta em português.
- quantidade: quantos registros a pessoa pediu (padrão 1).
- Preencha só os campos que a descrição pede; omita o resto.
- PF: idade_min/idade_max, situacao_cpf ({", ".join(SITUACOES_CPF)}), cpf_valido=false para
  "CPF inválido / dígito errado", pep=true para "pessoa exposta politicamente", renda_min/renda_max.
- PJ: cnpj_formato ("alfanumerico" se falar em CNPJ com letras/novo CNPJ, "numerico" se falar em CNPJ antigo,
  "qualquer" se não importar), cnpj_valido=false para "dígito verificador errado", filial=true para filial,
  porte ({", ".join(PORTES)}), situacao_cadastral ({", ".join(SITUACOES_CNPJ)}), empresa_idade_anos,
  num_socios, socio_admin_situacao_cpf quando o sócio administrador tiver CPF irregular.
- conta: "corrente", "poupanca", "pagamento" ou "sem_conta" (quando a conta nem chega a ser aberta).
  status_conta ({", ".join(STATUS_CONTA)}); motivo_bloqueio quando BLOQUEADA.
- produtos: cartao_credito (limite_excedido=true quando estourou o limite), emprestimo (em_atraso=true
  para inadimplência, solicitado=true para pedido de crédito), investimento, chave_pix.
- eventos: fatos como tentativa_fraude, com canal (APP, PIX, INTERNET_BANKING...) e dias_atras.
- decisao_esperada: o que o sistema deve decidir ({", ".join(DECISOES)}). Erros de formato ou dígito
  verificador são ERRO_VALIDACAO. motivo_esperado em MAIUSCULAS_COM_UNDERLINE (ex.: CPF_IRREGULAR).
"""

EXEMPLOS: list[tuple[str, dict]] = [
    (
        "5 clientes pessoa física com conta bloqueada por suspeita de fraude após tentativas pelo Pix",
        {
            "id": "pf-conta-bloqueada-fraude-pix",
            "nome": "Cliente PF com conta bloqueada após tentativas de fraude no Pix",
            "tipo_cliente": "PF",
            "quantidade": 5,
            "status_conta": "BLOQUEADA",
            "motivo_bloqueio": "SUSPEITA_FRAUDE",
            "eventos": [{"tipo": "tentativa_fraude", "canal": "PIX", "dias_atras": 2}],
            "decisao_esperada": "RECUSADO",
            "motivo_esperado": "CONTA_BLOQUEADA",
            "tags": ["fraude", "conta"],
        },
    ),
    (
        "empresa com o novo CNPJ com letras, sócio administrador com CPF suspenso; abertura fica pendente",
        {
            "id": "pj-alfanumerico-socio-suspenso",
            "nome": "Empresa com CNPJ alfanumérico e sócio administrador com CPF suspenso",
            "tipo_cliente": "PJ",
            "quantidade": 1,
            "cnpj_formato": "alfanumerico",
            "num_socios": 2,
            "socio_admin_situacao_cpf": "SUSPENSA",
            "status_conta": "PENDENTE_DOCUMENTACAO",
            "decisao_esperada": "PENDENTE",
            "motivo_esperado": "SOCIO_CPF_IRREGULAR",
            "tags": ["socios", "abertura-conta"],
        },
    ),
    (
        "3 MEIs com CNPJ numérico abrindo conta de pagamento, deve aprovar",
        {
            "id": "pj-mei-numerico-conta-pagamento",
            "nome": "MEI com CNPJ numérico abre conta de pagamento",
            "tipo_cliente": "PJ",
            "quantidade": 3,
            "cnpj_formato": "numerico",
            "porte": "MEI",
            "num_socios": 1,
            "conta": "pagamento",
            "decisao_esperada": "APROVADO",
            "tags": ["mei", "abertura-conta", "sucesso"],
        },
    ),
]


def _mensagens(descricao: str) -> list[dict]:
    msgs: list[dict] = []
    for pergunta, plano in EXEMPLOS:
        msgs.append({"role": "user", "content": pergunta})
        msgs.append({"role": "assistant", "content": json.dumps(plano, ensure_ascii=False)})
    msgs.append({"role": "user", "content": descricao.strip()})
    return msgs


# ------------------------------------------------------------- configuração


@dataclass
class ConfigIA:
    provedor: str = "ollama"
    modelo: str = ""
    url: str = ""
    chave: str = field(default="", repr=False)
    timeout: float = 180.0
    tentativas: int = 3
    temperatura: float = 0.0

    def __post_init__(self) -> None:
        self.provedor = (self.provedor or "ollama").lower()
        if self.provedor not in PROVEDORES:
            raise ErroIA(f"Provedor desconhecido: {self.provedor!r}. Use um de: {', '.join(PROVEDORES)}.")
        padrao = PADROES[self.provedor]
        self.modelo = self.modelo or padrao["modelo"]
        self.url = (self.url or padrao["url"]).rstrip("/")

    def descricao(self) -> str:
        return f"{self.provedor} · {self.modelo or '(modelo não definido)'} · {self.url}"


def config_do_ambiente(**sobrescritas: Any) -> ConfigIA:
    """Monta a configuração a partir das variáveis ``MASSA_BR_IA_*`` (argumentos têm prioridade)."""
    env = os.environ
    provedor = sobrescritas.get("provedor") or env.get("MASSA_BR_IA_PROVEDOR", "ollama")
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


def _chamar(config: ConfigIA, mensagens: list[dict]) -> dict:
    """Chama o provedor e devolve o plano (dict). Levanta ErroIA com mensagens acionáveis."""
    try:
        if config.provedor == "ollama":
            resp = _post(
                f"{config.url}/api/chat",
                {
                    "model": config.modelo,
                    "messages": [{"role": "system", "content": SISTEMA}, *mensagens],
                    "format": PLANO_SCHEMA,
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
                    "system": SISTEMA,
                    "messages": mensagens,
                    "tools": [
                        {
                            "name": "definir_plano",
                            "description": "Registra o plano do cenário de teste.",
                            "input_schema": PLANO_SCHEMA,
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
            "messages": [{"role": "system", "content": SISTEMA}, *mensagens],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "plano_cenario", "schema": PLANO_SCHEMA},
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
            corpo["messages"][0]["content"] += "\nSchema do plano:\n" + json.dumps(PLANO_SCHEMA, ensure_ascii=False)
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


def criar_cenario(descricao: str, config: ConfigIA | None = None) -> ResultadoIA:
    """Gera um cenário YAML validado a partir de uma descrição em português."""
    if not descricao or not descricao.strip():
        raise ErroIA("Descreva o cenário que você quer gerar.")
    config = config or config_do_ambiente()
    mensagens = _mensagens(descricao)
    inicio = time.perf_counter()
    ultimo_erro = ""
    for tentativa in range(1, config.tentativas + 1):
        try:
            plano = _chamar(config, mensagens)
        except _RespostaInvalida as exc:
            ultimo_erro = f"resposta não é um plano JSON válido: {exc}"
            mensagens.append(
                {"role": "user", "content": f"Sua resposta não pôde ser lida ({exc}). Responda só com o JSON."}
            )
            continue
        try:
            spec, avisos = plano_para_spec(plano, descricao)
            erros = validar_spec(spec)
            if erros:
                raise ErroIA("; ".join(erros))
            texto = spec_para_yaml(spec)
            carregar_yaml(texto, origem="ia")  # garante que o motor aceita o cenário
        except (ErroIA, CenarioInvalido, ValueError, TypeError) as exc:
            ultimo_erro = str(exc)
            mensagens.append({"role": "assistant", "content": json.dumps(plano, ensure_ascii=False)})
            mensagens.append(
                {"role": "user", "content": f"Esse plano tem problemas: {exc}. Corrija e responda só com o JSON."}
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
        )
    raise ErroIA(f"O modelo não produziu um cenário válido em {config.tentativas} tentativas: {ultimo_erro}")


def status(config: ConfigIA | None = None) -> dict:
    """Informa a configuração ativa e se o provedor parece disponível (sem gastar tokens)."""
    try:
        config = config or config_do_ambiente()
    except ErroIA as exc:
        return {"disponivel": False, "mensagem": str(exc)}
    base = {"provedor": config.provedor, "modelo": config.modelo, "url": config.url}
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
