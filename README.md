# 💤 LazyVim

A starter template for [LazyVim](https://github.com/LazyVim/LazyVim).
Refer to the [documentation](https://lazyvim.github.io/installation) to get started.

## Install everything

```sh
./install.sh            # symlink shell, git, ssh, tmux, kitty, ghostty, emacs, starship
./install.sh --dry-run  # preview, change nothing
./install.sh --keyd     # also install keyd to /etc (uses sudo)
```

Existing real files are backed up to `~/.dotfiles-backup/<timestamp>/`, never
deleted. The script is idempotent: running it again only reports what is
already current.

## Shell

`shell/bashrc` → `~/.bashrc`: history of 100k entries with `erasedups`,
starship prompt with a plain fallback, `EDITOR` set to `emacsclient -c -a ""`,
guarded toolchain init (nvm, cargo, rbenv, bun, pixi), and short aliases.
`shell/inputrc` → `~/.inputrc` keeps readline in Emacs mode.

### Readline (Emacs keys)

| Shortcut | Action |
| --- | --- |
| `C-x C-e` | Edit the current command line in Emacs, run it on exit |
| `C-x C-m` / `C-x C-v` | Switch back to Emacs keys / to vi keys |
| `Up` / `Down` | Search history using the text already typed |
| `M-f` / `M-b` | Forward / backward one word |
| `M-t` | Swap the two words around the cursor |
| `C-f` / `C-b` | Forward / backward one character |
| `C-t` | Swap the two characters around the cursor |
| `C-w` | Delete the word before the cursor |
| `C-u` | Delete everything left of the cursor |
| `C-r` | Reverse history search |
| `M-.` | Insert the last argument of the previous command |

`C-x C-e` uses `$VISUAL`/`$EDITOR`. Start the Emacs daemon once with
`systemctl --user enable --now emacs.service` so it opens instantly.

| Alias | Command |
| --- | --- |
| `e` / `et` | Emacs GUI / terminal frame via `emacsclient` |
| `t` / `ta` / `tl` | tmux new-or-attach `main` / attach / list |
| `v` | nvim |
| `gs` / `gl` / `gc` / `gp` | git status / log / commit / push |
| `ll` / `la` / `..` | listing and parent-directory shortcuts |
| `gt` | today's GitHub contribution count (`--this`, `--all`) |

Reload with `source ~/.bashrc`.

## Git

`git/gitconfig` → `~/.gitconfig`, plus `git/gitignore_global`. Rebasing pulls,
`zdiff3` conflicts, auto-setup-remote pushes, histogram diffs, rerere, and
`emacsclient` as the commit editor. Handy aliases: `git st`, `git lg`, `git
last`, `git unstage`, `git amend`, `git undo`, `git wip`.

Machine-specific settings go in `~/.gitconfig.local` (included automatically,
untracked).

## SSH

`ssh/config` → `~/.ssh/config`: keepalives, agent forwarding, hashed known
hosts, and GitHub/Gist identities. No keys or secrets in the repo; the
installer sets `~/.ssh` to `700` and the config to `600`.

## tmux

`tmux/tmux.conf` → `~/.tmux.conf`: `C-a` prefix, mouse on, 50k scrollback,
`|` and `-` splits in the current directory, vim pane movement (`h/j/k/l`) and
resizing (`H/J/K/L`), vi copy-mode, and a Tokyo Night status bar. Reload with
`prefix + r`.

## Zellij

`zellij/config.kdl` → `~/.config/zellij/config.kdl`: Tokyo Night theme, bash as
the default shell, wayland clipboard via `wl-copy`, Neovim as the scrollback
editor, and the startup/release-note screens disabled. Everything else is
zellij's default (`Ctrl-p` panes, `Ctrl-t` tabs, `Ctrl-n` resize, `Ctrl-s`
scroll, `Ctrl-o` sessions). Those mode keys are captured by zellij, so bash's
`C-t` transpose only works outside a zellij session.

## Kitty, Ghostty, Starship and helper scripts

This repo also tracks my kitty, ghostty, emacs, neovim, vim, shell, git, ssh,
tmux, zellij and starship configuration plus a few small helpers. `./install.sh` links
them all (see above); the manual equivalent is:

```sh
mkdir -p ~/.config/kitty ~/.config/ghostty ~/.config ~/.local/bin
ln -sf "$PWD/kitty/kitty.conf"          ~/.config/kitty/kitty.conf
ln -sf "$PWD/kitty/themes.conf"         ~/.config/kitty/themes.conf
ln -sf "$PWD/kitty/current-theme.conf"  ~/.config/kitty/current-theme.conf
ln -sfn "$PWD/kitty/sessions"           ~/.config/kitty/sessions
ln -sf "$PWD/ghostty/config.ghostty"    ~/.config/ghostty/config.ghostty
ln -sf "$PWD/starship/starship.toml"    ~/.config/starship.toml
ln -sf "$PWD/bin/kitty-themes"          ~/.local/bin/kitty-themes
ln -sf "$PWD/bin/kitty-opacity"         ~/.local/bin/kitty-opacity
ln -sf "$PWD/bin/kitty-copy-all"        ~/.local/bin/kitty-copy-all
ln -sf "$PWD/bin/kitty-copy-output"     ~/.local/bin/kitty-copy-output
```

`~/.local/bin` must be on `PATH`. Restart kitty after changing `listen_on`,
`dynamic_background_opacity` or `allow_remote_control`; those options are only
read at startup.

### Keybinds

| Keys | Action |
| --- | --- |
| `ctrl+shift+y` | Theme picker (instant, uses the cached theme list) |
| `ctrl+shift+alt+b` | Toggle background opacity (1.0 ↔ 0.9) |
| `ctrl+shift+alt+,` / `.` | Decrease / increase opacity by 0.05 |
| `ctrl+shift+alt+1` | Reset to fully opaque |
| `alt+1` through `alt+9` / `alt+0` | Jump to tabs 1–9 / tab 10 |
| `alt+shift+arrows` | Resize the active pane |
| `ctrl+shift+alt+arrows` | Move the active pane |
| `ctrl+shift+alt+o` | Swap with another pane |
| `ctrl+shift+alt+l` / `p` | Next / previous layout |
| `ctrl+shift+alt+r` | Reset pane sizes |
| `ctrl+shift+alt+y` | Copy the entire terminal scrollback to the clipboard |
| `ctrl+shift+alt+c` | Open the last command output in Neovim for copying |
| `ctrl+shift+alt+s` | Pick and load a session |
| `ctrl+shift+alt+n` | Save the current layout as a session |
| `ctrl+shift+alt+-` | Load the previous session |

### Notes

- Opacity defaults to `1.0` (fully opaque). Transparency costs a little GPU
  work, so keep it opaque unless you want it.
- `ctrl+shift+alt+c` needs kitty's shell integration (enabled by default) to
  know where the last command output starts. In the overlay, select with
  `V`/`v`/`ctrl+v`, yank with `y`, and quit with `q`.
- Sessions are layout snapshots (tabs, splits, cwd, commands), not persistent
  processes. `dev` opens an editor plus a shell; `scratch` is a single shell.
- Remote control is socket-only and bound to `$XDG_RUNTIME_DIR`, so it stays
  local to the logged-in session.

## Ghostty

`ghostty/config.ghostty` mirrors the kitty setup: Tokyo Night, JetBrainsMono
Nerd Font at 11.5, 12px padding, bottom tabs, splits, clipboard and search
keys. Ghostty 1.4 on Linux reads `~/.config/ghostty/config.ghostty`.

```sh
ghostty +validate-config        # check the config
ghostty +list-themes            # browse the 800+ built-in themes
```

Reload a running window with `ctrl+shift+,`; a few options (font, quick
terminal position) only apply to new windows.

### Keybinds

| Keys | Action |
| --- | --- |
| `ctrl+shift+c` / `ctrl+shift+v` | Copy / paste |
| `ctrl+shift+f` | Search |
| `ctrl+shift+t` / `ctrl+shift+w` | New tab / close tab |
| `ctrl+tab` / `ctrl+shift+tab` | Next / previous tab |
| `ctrl+shift+o` / `ctrl+shift+e` | Split right / down |
| `ctrl+shift+enter` | Toggle split zoom |
| `alt+arrows` | Move between splits |
| `alt+shift+arrows` | Resize the active split |
| `ctrl+shift+alt+r` | Equalize splits |
| `ctrl+shift+up/down` | Jump between shell prompts |
| `ctrl+shift+alt+c` | Copy the whole screen to the clipboard |
| `` ctrl+` `` | Drop-down quick terminal |
| `ctrl+shift+,` | Reload config |

### Notes

- `background-opacity` is `0.96`. Set `background-blur` if your compositor
  supports it (KDE does; stock GNOME usually does not).
- The single-instance D-Bus service (`app-com.mitchellh.ghostty.service`) must
  stay unmasked, otherwise GNOME app-icon launches silently fail:
  `systemctl --user unmask app-com.mitchellh.ghostty.service`.
- Notifications fire only for commands that run longer than 10s in an
  unfocused window.

## Neovim

Not managed by `install.sh`, on purpose: `~/.config/nvim` is your own git repo
and is left exactly as it is. The repo keeps two snapshots instead:

- `nvim/` — the original config (reference/backup, not linked), plus one
  addition: `lua/plugins/statusline.lua`, an lualine profile picker
  (`<leader>z` / `:Statusline`) that applies only the selected profile
- `nvim-test/` — an experimental LazyVim variant with `vim.loader` and the
  Snacks explorer on `<leader>e`, linked to `~/.config/nvim-test`

Try the experimental one without touching the real config:

```sh
NVIM_APPNAME=nvim-test nvim
```

That uses its own data dir (`~/.local/share/nvim-test`), so the first launch
installs plugins fresh.

## Vim

`vim/vimrc` → `~/.vimrc`: classic Vim 9.1 (no `+lua`), pure vimscript, **no
statusline plugin**. The whole UI is native and loads in ~70 ms. Full key
cheat sheet (including the differences from Neovim): [`vim/README.md`](vim/README.md).

- **Statusline** — six switchable profiles (`default`, `minimal`, `git`,
  `blocks`, `full`, `none`) picked on demand with `<leader>uS` / `<leader>us` /
  `:Statusline`; only the chosen renderer is built and the choice is saved in
  `~/.vim/statusline`.
- **Tabline as winbar** — current path on the left, open buffers in the middle
  (current one highlighted, `●` for modified), filetype + branch on the right.
  Always visible via `showtabline=2`. (Vim has no `winbar` option; this is the
  native equivalent.)
- **Gutter** — relative numbers, tuned `LineNr`/`CursorLineNr`, `signcolumn`
  for gitgutter, `CursorLineSign`.
- **Command area** — `showcmdloc=statusline` (mode/keys in the statusline),
  `wildmenu` + `wildoptions=pum,fuzzy`, rounded-edge popup menu with shadow,
  `messagesopt` history.
- **Extras** — yank flash, inactive windows dimmed via `wincolor`, smooth
  scroll, `splitkeep=screen`, persistent undo.
- **Soft wrap** — long lines wrap visually (`wrap` + `linebreak` +
  `breakindent`, `↪` marker) in every filetype, code included; nothing is
  inserted into the buffer. `colorcolumn=80` still marks the intended width.

Plugins: gruvbox, NERDTree (`<leader>e`), fzf (`<leader>ff` / `<leader>fg`),
fugitive, gitgutter, commentary, surround. NERDTree/fzf/fugitive load on first
use. `<leader>r` reloads the config in place.

Keys are space-leader: `<leader>w` save, `<leader>q` quit, `<leader>bn/bp/bd`
buffers (`1`–`9` jump straight to a buffer), `<leader>sv/sh` splits
(`so` = only this window, `sc` = close it), `C-h/j/k/l` windows,
`Alt-1`–`Alt-9` jump to a window, `C-Arrows` resize, `J/K` move lines.
The explorer uses NERDTree keys: `Enter`/`o` open, `u` (also `<BS>`/`-`) up a
directory, `<leader>ef` focus it.

## Emacs

`emacs/` is a small starter config that uses only built-ins — no package
downloads, works offline. Symlink it and start the server once:

```sh
ln -sfn "$PWD/emacs/early-init.el" ~/.config/emacs/early-init.el
ln -sfn "$PWD/emacs/init.el"       ~/.config/emacs/init.el
ln -sfn "$PWD/emacs/README.md"     ~/.config/emacs/README.md
cp "$PWD/emacs/local.el.example"   ~/.config/emacs/local.el   # fill in your identity
systemctl --user enable --now emacs.service
```

Then `emacsclient -c -a ""` from anywhere. If `~/.emacs.d` exists, move it
aside (`mv ~/.emacs.d ~/.emacs.d.bak`) so `~/.config/emacs` is used.

What you get: Modus themes with `C-c t t`, ibuffer, Dired, fuzzy minibuffer
completion, Org (capture `C-c c`, agenda `C-c a`, `~/org/`, Babel), project.el
(`C-x p p`), eglot (`C-c e s`), tree-sitter, compile (`C-c b`), and scrollback
that remembers where you were.

Full key guide: [`emacs/README.md`](emacs/README.md). Machine-specific bits
(name, email, msmtp) belong in the untracked `local.el`.

## keyd

`keyd/default.conf` is my system-wide keyd remap: press right Alt to toggle an
arrow layer where `w/a/s/d` become up/left/down/right.

```sh
sudo install -Dm644 keyd/default.conf /etc/keyd/default.conf
sudo systemctl restart keyd
keyd monitor        # verify
```
