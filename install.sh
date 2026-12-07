#!/usr/bin/env bash
# install.sh — symlink this repo into place.
#
#   ./install.sh            link everything (backs up real files first)
#   ./install.sh --dry-run  show what would happen, change nothing
#   ./install.sh --keyd     also install keyd to /etc (asks for sudo)
#
# Existing files that are not symlinks into this repo are moved to
# ~/.dotfiles-backup/<timestamp>/ rather than deleted.

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DRY_RUN=0
WITH_KEYD=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --keyd)    WITH_KEYD=1 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$HOME/.dotfiles-backup/$STAMP"
linked=0
skipped=0

say()  { printf '  %s\n' "$*"; }
run()  { if [ "$DRY_RUN" -eq 1 ]; then printf '  would: %s\n' "$*"; else "$@"; fi; }

backup() {
  local dst="$1"
  if [ "$DRY_RUN" -eq 0 ]; then mkdir -p "$BACKUP"; fi
  local flat="${dst#/}"
  flat="${flat//\//_}"
  run mv "$dst" "$BACKUP/$flat"
  if [ "$DRY_RUN" -eq 0 ]; then say "backed up $dst -> $BACKUP/$flat"; fi
}

link() {
  local src="$1" dst="$2"
  if [ ! -e "$src" ]; then
    say "skip (missing): $src"
    return
  fi
  if [ -L "$dst" ] && [ "$(readlink -f "$dst")" = "$(readlink -f "$src")" ]; then
    say "ok: $dst"
    skipped=$((skipped + 1))
    return
  fi
  if [ -e "$dst" ] || [ -L "$dst" ]; then
    backup "$dst"
  fi
  run mkdir -p "$(dirname "$dst")"
  run ln -sfn "$src" "$dst"
  if [ "$DRY_RUN" -eq 0 ]; then say "linked: $dst -> $src"; fi
  linked=$((linked + 1))
}

echo "==> dotfiles: $REPO"
[ "$DRY_RUN" -eq 1 ] && echo "==> dry run: nothing will be changed"
echo

echo "==> shells and editors"
link "$REPO/shell/bashrc"    "$HOME/.bashrc"
link "$REPO/git/gitconfig"   "$HOME/.gitconfig"
link "$REPO/git/gitignore_global" "$HOME/.gitignore_global"
link "$REPO/tmux/tmux.conf"  "$HOME/.tmux.conf"

echo "==> ssh"
link "$REPO/ssh/config" "$HOME/.ssh/config"
if [ "$DRY_RUN" -eq 0 ]; then
  chmod 700 "$HOME/.ssh"
  if [ -f "$HOME/.ssh/config" ]; then chmod 600 "$HOME/.ssh/config"; fi
fi

echo "==> kitty"
link "$REPO/kitty/kitty.conf"         "$HOME/.config/kitty/kitty.conf"
link "$REPO/kitty/themes.conf"        "$HOME/.config/kitty/themes.conf"
link "$REPO/kitty/current-theme.conf" "$HOME/.config/kitty/current-theme.conf"
link "$REPO/kitty/sessions"           "$HOME/.config/kitty/sessions"
link "$REPO/kitty/toolkit.conf"       "$HOME/.config/kitty/toolkit.conf"
link "$REPO/kitty/toolkit.toml"       "$HOME/.config/kitty/toolkit.toml"
if [ -d "$REPO/kitty/toolkit.d" ]; then
  link "$REPO/kitty/toolkit.d" "$HOME/.config/kitty/toolkit.d"
fi

echo "==> ghostty"
link "$REPO/ghostty/config.ghostty" "$HOME/.config/ghostty/config.ghostty"

echo "==> emacs"
link "$REPO/emacs/early-init.el" "$HOME/.config/emacs/early-init.el"
link "$REPO/emacs/init.el"       "$HOME/.config/emacs/init.el"
link "$REPO/emacs/README.md"     "$HOME/.config/emacs/README.md"
if [ ! -e "$HOME/.config/emacs/local.el" ]; then
  run cp "$REPO/emacs/local.el.example" "$HOME/.config/emacs/local.el"
  say "created ~/.config/emacs/local.el (edit your name and email)"
fi

echo "==> vim"
link "$REPO/vim/vimrc" "$HOME/.vimrc"

# Neovim is intentionally NOT linked: ~/.config/nvim is its own git repo and is
# kept live. The experimental LazyVim config lives in nvim-test/ and is linked
# separately; try it with: NVIM_APPNAME=nvim-test nvim
echo "==> neovim (experimental)"
link "$REPO/nvim-test" "$HOME/.config/nvim-test"

echo "==> starship"
link "$REPO/starship/starship.toml" "$HOME/.config/starship.toml"

echo "==> helper scripts"
for script in "$REPO"/bin/*; do
  [ -x "$script" ] || chmod +x "$script"
  link "$script" "$HOME/.local/bin/$(basename "$script")"
done

if [ "$WITH_KEYD" -eq 1 ]; then
  echo "==> keyd (system-wide, needs sudo)"
  run sudo install -Dm644 "$REPO/keyd/default.conf" /etc/keyd/default.conf
  run sudo systemctl restart keyd
  say "keyd updated"
fi

echo
if [ "$DRY_RUN" -eq 1 ]; then
  echo "==> done: would link $linked, $skipped already current"
else
  echo "==> done: $linked linked, $skipped already current"
fi
if [ -d "$BACKUP" ]; then echo "    backups: $BACKUP"; fi
echo
echo "Next:"
echo "  source ~/.bashrc          # load the new shell config"
echo "  tmux                      # start (prefix is C-a)"
echo "  systemctl --user enable --now emacs.service   # emacsclient daemon"
echo "  ./install.sh --keyd       # only if you edited keyd/default.conf"
