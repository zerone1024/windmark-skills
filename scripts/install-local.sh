#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SKILLS_SRC="$REPO_ROOT/skills"

# Standard global skill directories across Agent clients
TARGET_DIRS=(
  "$HOME/.agents/skills"
  "$HOME/.gemini/config/skills"
  "$HOME/.claude/skills"
)

for target_dir in "${TARGET_DIRS[@]}"; do
  mkdir -p "$target_dir"
  for skill_path in "$SKILLS_SRC"/*; do
    [ -d "$skill_path" ] || continue
    skill_name="$(basename "$skill_path")"
    link_path="$target_dir/$skill_name"
    if [ -L "$link_path" ] || [ -e "$link_path" ]; then
      rm -rf "$link_path"
    fi
    ln -s "$skill_path" "$link_path"
    echo "Linked $skill_name -> $link_path"
  done
done

echo ""
echo "Done. All skills from $REPO_ROOT are now globally linked."
echo "Tip: set KB_VAULT_PATH in ~/.zshrc (default: \$HOME/KnowledgeVault)."
