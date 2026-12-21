#!/usr/bin/env bash
# Arayüzü başlat. Bağımlılık kurmaz: bunu install.sh bir kez yapıyor ve
# program ağ olmadan da açılabilmeli.
set -euo pipefail
cd "$(dirname "$0")"

# install.sh'ın kurduğu ortam varsa onu kullan; yoksa sistem python'u.
if [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
else
  PY="python3"
  if ! "$PY" -c "import PySide6" 2>/dev/null; then
    echo "PySide6 bulunamadı."
    echo "  Sıfırdan her şeyi kurmak için:  ./install.sh"
    echo "  Yalnızca arayüz için:           ./install.sh --gui-only"
    exit 1
  fi
fi

exec "$PY" src/main.py "$@"
