# 💤 LazyVim

A starter template for [LazyVim](https://github.com/LazyVim/LazyVim).
Refer to the [documentation](https://lazyvim.github.io/installation) to get started.

## Kitty, Ghostty, Starship and helper scripts

This repo also tracks my kitty, ghostty and starship configuration plus a few
small helpers. Install them with symlinks so edits here take effect
immediately:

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
| `alt+shift+arrows` | Resize the active pane |
| `ctrl+shift+alt+arrows` | Move the active pane |
| `ctrl+shift+alt+o` | Swap with another pane |
| `ctrl+shift+alt+l` / `p` | Next / previous layout |
| `ctrl+shift+alt+r` | Reset pane sizes |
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

## keyd

`keyd/default.conf` is my system-wide keyd remap: press right Alt to toggle an
arrow layer where `w/a/s/d` become up/left/down/right.

```sh
sudo install -Dm644 keyd/default.conf /etc/keyd/default.conf
sudo systemctl restart keyd
keyd monitor        # verify
```
