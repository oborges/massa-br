#!/usr/bin/env bash
# macOS e Linux: inicia o massa-br Studio. Repassa os argumentos para iniciar.py.
#   ./studio/iniciar.sh              ./studio/iniciar.sh --porta 9000
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.homebrew/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

for candidato in python3.13 python3.12 python3.11 python3.10 python3 python; do
  if command -v "$candidato" >/dev/null 2>&1 &&
     "$candidato" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    exec "$candidato" studio/iniciar.py "$@"
  fi
done

echo "É preciso Python 3.10 ou mais novo." >&2
echo "  macOS: brew install python@3.12" >&2
echo "  Linux: sudo apt install python3 python3-venv (ou o equivalente da sua distribuição)" >&2
exit 1
