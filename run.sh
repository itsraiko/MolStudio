#!/usr/bin/env bash
# Arayüzü başlat. Bağımlılıkları her seferinde kurmaz: bunu bir kez
# yapmak yeterli ve ağ olmadan da açılabilmesi gerekiyor.
set -euo pipefail
cd "$(dirname "$0")"

if ! python3 -c "import PySide6" 2>/dev/null; then
  echo "PySide6 yok. Kurmak için:"
  echo "    python3 -m pip install -r requirements.txt"
  exit 1
fi

exec python3 src/main.py "$@"
