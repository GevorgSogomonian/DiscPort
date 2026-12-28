#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
echo 'DiscPort • Подготовка приложения для macOS'
if [[ "$(uname -s)" != Darwin ]]; then echo 'Сборка требует macOS.'; exit 1; fi
PYTHON=""
for candidate in python3.12 python3.13 python3.11 python3.10 python3.9 python3; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(not (9 <= sys.version_info.minor <= 13 and sys.version_info.major == 3))' 2>/dev/null; then
    PYTHON="$candidate"
    break
  fi
done
if [[ -z "$PYTHON" ]]; then
  echo 'Установите Python 3.12 с python.org или выполните brew install python@3.12 и запустите сборку снова.'
  exit 1
fi
"$PYTHON" -m venv .venv
source .venv/bin/activate
python -m pip install --disable-pip-version-check -r requirements.txt
python fetch_tool.py
export ISO2GOD="$PWD/iso2god"
python -m unittest -v test_engine
python -m PyInstaller --noconfirm --clean --windowed --onedir --name DiscPort \
  --osx-bundle-identifier org.discport.converter --add-binary "iso2god:." \
  --add-data "LICENSE.iso2god:." discport.py
echo 'Готово. Перетащите DiscPort.app из dist в Программы.'
if [[ -z "${CI:-}" ]]; then open -R "$PWD/dist/DiscPort.app"; fi
