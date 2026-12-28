#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
reader="$HOME/.local/share/kokoro-reader"
avatar="$HOME/.local/share/kokoro-avatar"
config="$HOME/.config/kokoro-reader"
units="$HOME/.config/systemd/user"
bin="$HOME/.local/bin"
mkdir -p "$reader" "$avatar" "$config" "$units" "$bin"
if [[ ! -f "$reader/runtime/lib/libkokopop.so" || ! -f "$reader/kokoro.gguf" ]]; then
  ./build-runtime.sh "$reader"
fi
install -m 644 reader/*.py "$reader/"
install -m 755 desktop/kokoro-reader desktop/kokoro-switch "$bin/"
install -m 644 avatar/*.py avatar/*.html avatar/*.png "$avatar/"
chmod +x "$avatar/record-comparison.py"
cp -r avatar/frames-v* "$avatar/"
install -m 644 systemd/*.service "$units/"
python3 - "$config" "$reader" <<'PY'
import pathlib, secrets, sys
config, reader = map(pathlib.Path, sys.argv[1:])
token = config / 'token'
if not token.exists():
    with token.open('x') as f:
        f.write(secrets.token_hex(32))
source = pathlib.Path('browser/reader.user.js').read_text()
(reader / 'kokoro-reader.user.js').write_text(source.replace('__TOKEN__', token.read_text().strip()))
PY
systemctl --user daemon-reload
systemctl --user enable --now kokoro-reader.service
systemctl --user start kokoro-selection-watch.service
