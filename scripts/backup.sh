#!/usr/bin/env bash
# Back up your UniHarness data (courses, memory, sessions) as a dated archive.
#
#   scripts/backup.sh /path/to/synced/folder      a folder (Dropbox, Nextcloud, external drive…)
#   scripts/backup.sh gdrive:uniharness-backups   an rclone remote (set one up with `rclone config`)
#
# Keeps the newest 7 archives (change with KEEP=14). Top-level files that hold sign-in tokens or API keys are
# left out: after a restore, reconnect those services. Restore: tar -xzf <archive> -C <your data folder>
set -euo pipefail

dest="${1:?usage: backup.sh <folder | rclone-remote:path>}"
data="${UNIHARNESS_DATA:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/data}"
keep="${KEEP:-7}"
[[ "$keep" =~ ^[1-9][0-9]*$ ]] || { echo "KEEP must be a positive number" >&2; exit 1; }
[ -d "$data" ] || { echo "No data folder at $data" >&2; exit 1; }

umask 077
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
name="uniharness-$(date +%Y%m%d-%H%M%S).tar.gz"

skip=(--exclude=./agent_work --exclude=./server.json --exclude=./settings.yaml --exclude=./backup.json --exclude='./before-restore-*' --exclude='./.restore-*' --exclude='.tmp-*')
while IFS= read -r f; do skip+=("--exclude=./$(basename "$f")"); done \
  < <(find "$data" -maxdepth 1 -type f -exec grep -lE '"?([a-z_]*token|api_key)"? *:' {} +)

# tar exits 1 if a file changed while it was read (the app may be running); anything above that is a real failure
tar -czf "$tmp/$name" "${skip[@]}" -C "$data" . || [ $? -eq 1 ]
gzip -t "$tmp/$name"

if [[ "$dest" == *:* ]]; then
  rclone copy "$tmp/$name" "$dest"
  rclone lsf "$dest" --include 'uniharness-*.tar.gz' | sort -r | tail -n +"$((keep + 1))" \
    | while IFS= read -r old; do rclone deletefile "$dest/$old"; done
else
  mkdir -p "$dest"
  cp "$tmp/$name" "$dest/.$name.part" && mv "$dest/.$name.part" "$dest/$name"
  find "$dest" -maxdepth 1 -name 'uniharness-*.tar.gz' | sort -r | tail -n +"$((keep + 1))" \
    | while IFS= read -r old; do rm -- "$old"; done
fi
echo "Backed up to $dest/$name"
