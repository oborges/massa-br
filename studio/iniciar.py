#!/usr/bin/env python3
"""Inicia o massa-br Studio em qualquer sistema (Windows, macOS ou Linux).

Na primeira execução cria um ambiente virtual (.venv na raiz do repositório) e instala o
massa-br com as dependências do Studio. Depois sobe o servidor e abre o navegador.

    python studio/iniciar.py                  # http://127.0.0.1:8765
    python studio/iniciar.py --porta 9000     # outra porta
    python studio/iniciar.py --sem-navegador  # não abre o navegador
    python studio/iniciar.py --reinstalar     # força reinstalar as dependências
    python studio/iniciar.py --verificar      # instala, sobe, testa e encerra (usado no CI)

Usa só a biblioteca padrão do Python, então roda com qualquer Python 3.10+.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

VERSAO_MINIMA = (3, 10)
RAIZ = Path(__file__).resolve().parent.parent
VENV = RAIZ / ".venv"
WINDOWS = os.name == "nt"
PYTHON_VENV = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
MARCA = VENV / ".massa-br-studio"  # guarda o hash do pyproject para saber quando reinstalar


def info(msg: str) -> None:
    print(f"• {msg}", flush=True)


def falhar(msg: str) -> None:
    print(f"\n✗ {msg}\n", file=sys.stderr, flush=True)
    sys.exit(1)


def checar_python() -> None:
    if sys.version_info < VERSAO_MINIMA:
        atual = ".".join(map(str, sys.version_info[:3]))
        falhar(
            f"É preciso Python {VERSAO_MINIMA[0]}.{VERSAO_MINIMA[1]} ou mais novo (este é o {atual}).\n"
            "  Windows: https://www.python.org/downloads/  ou  winget install Python.Python.3.12\n"
            "  macOS:   brew install python@3.12\n"
            "  Linux:   use o gerenciador de pacotes da sua distribuição (ex.: apt install python3.12-venv)"
        )


def assinatura() -> str:
    return hashlib.sha256((RAIZ / "pyproject.toml").read_bytes()).hexdigest()


def preparar_ambiente(reinstalar: bool) -> None:
    if not PYTHON_VENV.exists():
        info(f"Criando ambiente virtual em {VENV.name}/ (Python {sys.version.split()[0]})…")
        try:
            venv.EnvBuilder(with_pip=True, clear=VENV.exists()).create(VENV)
        except Exception as exc:  # noqa: BLE001
            falhar(
                f"Não foi possível criar o ambiente virtual: {exc}\n"
                "  No Debian/Ubuntu, instale o pacote python3-venv (ex.: sudo apt install python3-venv)."
            )
        reinstalar = True

    if reinstalar or not MARCA.exists() or MARCA.read_text(encoding="utf-8") != assinatura():
        info("Instalando massa-br e as dependências do Studio (só na primeira vez)…")
        pip = [str(PYTHON_VENV), "-m", "pip", "install", "--quiet", "--disable-pip-version-check"]
        try:
            subprocess.run([*pip, "--upgrade", "pip"], check=True, cwd=RAIZ)
            subprocess.run([*pip, "-e", ".[studio]"], check=True, cwd=RAIZ)
        except subprocess.CalledProcessError:
            falhar("A instalação falhou. Verifique sua conexão com a internet (PyPI) e tente com --reinstalar.")
        MARCA.write_text(assinatura(), encoding="utf-8")
    else:
        info("Ambiente já instalado.")


def porta_livre(porta: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", porta)) != 0


def esperar_servidor(url: str, segundos: float = 30) -> bool:
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        try:
            with urllib.request.urlopen(f"{url}/api/info", timeout=2) as resp:
                return resp.status == 200
        except OSError:
            time.sleep(0.4)
    return False


def iniciar_servidor(porta: int) -> subprocess.Popen:
    comando = [str(PYTHON_VENV), "-m", "uvicorn", "studio.app:app", "--host", "127.0.0.1", "--port", str(porta)]
    return subprocess.Popen(comando, cwd=RAIZ)


def verificar(porta: int) -> int:
    """Sobe o servidor, chama a API e encerra. Retorna 0 se tudo estiver ok."""
    url = f"http://127.0.0.1:{porta}"
    processo = iniciar_servidor(porta)
    try:
        if not esperar_servidor(url):
            print("✗ O servidor não respondeu.", file=sys.stderr)
            return 1
        corpo = json.dumps({"todos": True, "quantidade": 2, "seed": 1, "modo": "correto"}).encode()
        req = urllib.request.Request(
            f"{url}/api/testes/executar", data=corpo, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            resultado = json.loads(resp.read())
        print(f"✓ Studio respondeu: {resultado['passou']}/{resultado['total']} casos passaram.")
        return 0 if resultado["falhou"] == 0 else 1
    finally:
        processo.terminate()
        try:
            processo.wait(timeout=10)
        except subprocess.TimeoutExpired:
            processo.kill()


def main() -> int:
    for fluxo in (sys.stdout, sys.stderr):  # consoles antigos do Windows não exibem ✓ e •
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="Inicia o massa-br Studio.")
    parser.add_argument("--porta", type=int, default=int(os.environ.get("PORTA", 8765)))
    parser.add_argument("--sem-navegador", action="store_true", help="não abre o navegador")
    parser.add_argument("--reinstalar", action="store_true", help="reinstala as dependências")
    parser.add_argument("--verificar", action="store_true", help="instala, sobe, testa e encerra")
    args = parser.parse_args()

    checar_python()
    os.chdir(RAIZ)
    preparar_ambiente(args.reinstalar)

    if not porta_livre(args.porta):
        url = f"http://127.0.0.1:{args.porta}"
        if not args.verificar and esperar_servidor(url, segundos=1):
            info(f"O Studio já está rodando em {url}")
            if not args.sem_navegador:
                webbrowser.open(url)
            return 0
        falhar(f"A porta {args.porta} está ocupada por outro programa. Use --porta 9000, por exemplo.")

    if args.verificar:
        return verificar(args.porta)

    url = f"http://127.0.0.1:{args.porta}"
    print(f"\n  massa-br Studio: {url}\n  API (Swagger):   {url}/docs\n  Para parar: Ctrl+C\n", flush=True)
    if not args.sem_navegador:
        threading.Thread(target=lambda: esperar_servidor(url) and webbrowser.open(url), daemon=True).start()

    processo = iniciar_servidor(args.porta)
    try:
        return processo.wait()
    except KeyboardInterrupt:
        processo.terminate()
        try:
            processo.wait(timeout=10)
        except subprocess.TimeoutExpired:
            processo.kill()
        print("\nStudio encerrado.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
