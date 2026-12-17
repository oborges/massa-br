"""massa-br: massa de teste sintética para o domínio bancário brasileiro."""

__version__ = "0.1.0"

from .cenarios import Cenario, CenarioInvalido, carregar, carregar_yaml, catalogo, gerar  # noqa: E402
from .documentos import (  # noqa: E402
    formatar_cnpj,
    formatar_cpf,
    gerar_cnpj,
    gerar_cpf,
    validar_cnpj,
    validar_cpf,
)

__all__ = [
    "Cenario",
    "CenarioInvalido",
    "__version__",
    "carregar",
    "carregar_yaml",
    "catalogo",
    "formatar_cnpj",
    "formatar_cpf",
    "gerar",
    "gerar_cnpj",
    "gerar_cpf",
    "validar_cnpj",
    "validar_cpf",
]
