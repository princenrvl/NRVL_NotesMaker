#!/bin/bash
# Install the skill for Claude Code, Codex, or both. Usage: skill/install.sh [claude|codex|both]
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
app="$(dirname "$here")"
name="nrvl-notesmaker"

install_to() {
  local label="$1" target="$2/$name"
  if [ -e "$target" ] || [ -L "$target" ]; then
    printf '%s already has a skill at %s\nReplace its SKILL.md? The old one is kept as SKILL.md.backup. [y/N] ' "$label" "$target"
    local answer=""
    read -r answer || true
    case "$answer" in [yY]*) ;; *) echo; echo "Kept the existing $label skill."; return ;; esac
    if [ -f "$target/SKILL.md" ]; then cp "$target/SKILL.md" "$target/SKILL.md.backup"; fi
  fi
  mkdir -p "$target"
  # awk keeps characters such as & in the folder name intact.
  APP_DIR="$app" awk '{ while ((i = index($0, "__APP_DIR__"))) $0 = substr($0, 1, i - 1) ENVIRON["APP_DIR"] substr($0, i + 11); print }' \
    "$here/$name/SKILL.md" > "$target/SKILL.md.new"
  mv "$target/SKILL.md.new" "$target/SKILL.md"
  echo "Installed for $label: $target"
}

case "${1:-both}" in
  claude) install_to "Claude Code" "$HOME/.claude/skills" ;;
  codex) install_to "Codex" "$HOME/.agents/skills" ;;
  both) install_to "Claude Code" "$HOME/.claude/skills"; install_to "Codex" "$HOME/.agents/skills" ;;
  *) echo "Usage: skill/install.sh [claude|codex|both]" >&2; exit 1 ;;
esac
