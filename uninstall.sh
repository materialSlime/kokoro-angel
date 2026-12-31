#!/usr/bin/env bash
# Remove the user-level installation created by install.sh.
set -euo pipefail

purge_settings=false
dry_run=false
for arg in "$@"; do
  case "$arg" in
    --purge-settings) purge_settings=true ;;
    --dry-run) dry_run=true ;;
    -h|--help)
      cat <<'HELP'
Usage: ./uninstall.sh [--dry-run] [--purge-settings]

Remove Kokoro Angel's user services, commands, runtime, model and avatar files.
Settings and the access token are kept by default. --purge-settings also removes
reader and avatar settings, including the token. --dry-run only prints actions.

Hyprland, Waybar, Codex hooks and Violentmonkey integrations must be removed
manually. The Git checkout, backups, recordings and system packages are kept.
HELP
      exit 0 ;;
    *) printf 'Unknown option: %s\nUse --help for usage.\n' "$arg" >&2; exit 2 ;;
  esac
done

units=(kokoro-avatar-controls.service kokoro-avatar.service kokoro-selection-watch.service kokoro-reader.service)
paths=(
  "$HOME/.local/share/kokoro-reader"
  "$HOME/.local/share/kokoro-avatar"
  "$HOME/.local/bin/kokoro-reader"
  "$HOME/.local/bin/kokoro-switch"
  "$HOME/.config/systemd/user/kokoro-reader.service"
  "$HOME/.config/systemd/user/kokoro-avatar.service"
  "$HOME/.config/systemd/user/kokoro-selection-watch.service"
  "$HOME/.config/systemd/user/kokoro-avatar-controls.service"
  "$HOME/.cache/kokoro-reader"
)
if "$purge_settings"; then
  paths+=("$HOME/.config/kokoro-reader" "$HOME/.config/kokoro-avatar")
fi

printf 'Stop these user services: %s\n' "${units[*]}"
printf 'Disable user service: kokoro-reader.service\n'
printf 'Remove these paths if present:\n'
printf '  %s\n' "${paths[@]}"
if "$purge_settings"; then
  printf 'Settings and the access token will be removed.\n'
else
  printf 'Settings and the access token will be kept.\n'
fi
printf 'Remove Kokoro entries from Hyprland, Waybar, Codex hooks and Violentmonkey manually.\n'
if "$dry_run"; then exit 0; fi

if ! systemctl --user show-environment >/dev/null; then
  printf 'Cannot connect to the systemd user session. Run this in your desktop session.\n' >&2
  exit 1
fi
for unit in "${units[@]}"; do
  if systemctl --user is-active --quiet "$unit"; then
    systemctl --user stop "$unit"
  fi
done
if systemctl --user is-enabled --quiet kokoro-reader.service; then
  systemctl --user disable kokoro-reader.service
fi
for path in "${paths[@]}"; do
  rm -rf -- "$path"
done
systemctl --user daemon-reload
printf 'Kokoro Angel installation removed.\n'
