# Emacs

A small starter config, built entirely from what ships with Emacs 30. Nothing
to download, so it works offline and cold-starts fast. Everything lives in
`~/.config/emacs`, symlinked back to this repo.

```sh
mkdir -p ~/.config/emacs
ln -sfn "$PWD/emacs/early-init.el" ~/.config/emacs/early-init.el
ln -sfn "$PWD/emacs/init.el"       ~/.config/emacs/init.el
ln -sfn "$PWD/emacs/README.md"     ~/.config/emacs/README.md
cp "$PWD/emacs/local.el.example"   ~/.config/emacs/local.el   # optional, untracked
```

If `~/.emacs.d` exists, Emacs uses it instead of `~/.config/emacs`. Move it
aside once:

```sh
mv ~/.emacs.d ~/.emacs.d.bak
```

Check the config parses without opening a window:

```sh
emacs --batch -l ~/.config/emacs/init.el
```

## Starting it

| Command | What you get |
| --- | --- |
| `emacs` | Normal GUI window |
| `emacs -nw` | In the terminal |
| `emacs --daemon` | Background server, then `emacsclient -c` for frames |
| `emacsclient -c -a ""` | GUI frame, starting the daemon if needed |
| `emacsclient -t -a ""` | Terminal frame, starting the daemon if needed |
| `emacsclient -e '(+ 1 2)'` | Evaluate one expression in the running Emacs |

Run the daemon at login so `emacsclient` is instant:

```sh
systemctl --user enable --now emacs.service
```

The config also calls `server-start` when you launch GUI Emacs, so
`emacsclient -c` attaches to that instance.

## Surviving Emacs

| Keys | Meaning |
| --- | --- |
| `C-g` | Cancel whatever is happening. Press it twice if stuck. |
| `C-x C-c` | Quit Emacs (asks about unsaved files) |
| `C-x C-s` | Save the buffer |
| `C-x C-f` | Open a file |
| `C-x C-w` | Save as |
| `M-x` | Run any command by name (Tab completes) |
| `C-h` | Help prefix; `C-h ?` lists help commands |
| `C-x u` or `C-/` | Undo |

Emacs notation: `C-` is Ctrl, `M-` is Alt, `S-` is Shift. `C-x C-s` means hold
Ctrl and press x, then Ctrl and press s.

## Moving around

| Keys | Motion |
| --- | --- |
| `C-f` / `C-b` | One character forward / back |
| `C-n` / `C-p` | Next / previous line |
| `C-a` / `C-e` | Start / end of line |
| `M-f` / `M-b` | One word forward / back |
| `M-<` / `M->` | Start / end of buffer |
| `C-v` / `M-v` | Page down / up |
| `M-g g` | Go to line |
| `M-g i` | Go to an identifier (imenu) |

Mark and region: `C-SPC` sets the mark, move, then `C-w` cuts, `M-w` copies,
`C-y` pastes. `C-x h` selects the whole buffer. Search is `C-s` (incremental)
and `C-r` backwards; `M-%` is query-replace.

## Buffers, windows, files

| Keys | Action |
| --- | --- |
| `C-x b` | Switch buffer (fuzzy completion) |
| `C-x C-b` | Ibuffer buffer list |
| `C-x k` | Kill a buffer |
| `C-x 2` / `C-x 3` | Split below / right |
| `C-x 0` | Close this window |
| `C-x 1` | Keep only this window |
| `C-x o` | Move to the other window |
| `C-x <left>` / `C-x <right>` | Previous / next buffer in this window |
| `C-x d` | Dired (file manager) |

In Dired: `RET` opens, `+` makes a directory, `g` refreshes, `d` marks for
deletion, `x` really deletes, `C` copies, `R` renames, `!` runs a shell
command on the marked files.

## Org mode

Tasks, notes, agenda, journal and literate code, all built in. Files live in
`~/org/` (created on first start), with `inbox.org` for capture.

| Keys | Action |
| --- | --- |
| `C-c c` | Capture (then `t` task, `n` note, `j` journal) |
| `C-c a` | Agenda (then `a` week, `t` todos, `m` tags) |
| `C-c l` | Store a link to this spot |
| `TAB` / `S-TAB` | Fold / unfold a subtree |
| `C-c C-t` | Cycle TODO state |
| `C-c C-s` / `C-c C-d` | Schedule / set a deadline |
| `C-c C-w` | Refile the entry elsewhere |
| `C-c C-e` | Export (HTML, PDF, Markdown...) |
| `C-c C-c` | Run a code block / update a table |
| `C-c C-x A` | Archive a subtree |

Type `<s` then `TAB` in an Org buffer to expand a source-code block; press
`C-c C-c` inside it to execute. Add more languages in `init.el` under
`org-babel-load-languages`.

## Coding

| Keys | Action |
| --- | --- |
| `C-x p p` | Switch project (asks for a directory) |
| `C-x p f` | Find a file in the project |
| `C-x p g` | Search the project with grep |
| `C-c e s` | Start a language server (eglot) for this buffer |
| `C-c e r` | Rename symbol |
| `C-c e a` | Code action / quick fix |
| `C-c e f` | Format buffer |
| `C-c e d` | Show documentation for symbol at point |
| `C-c b` | Compile (prompts for the command, remembers it) |
| `` M-g ` `` | Jump to the next compile error |
| `M-g n` / `M-g p` | Next / previous diagnostic |

Syntax highlighting uses tree-sitter. Debian ships no grammars, so install
the ones you need once with `M-x treesit-install-language-grammar` (e.g.
`python`, `bash`, `javascript`), then open the file with the matching
`*-ts-mode`.

## Customizing

- `M-x customize` — graphical settings browser (writes `custom.el`, untracked).
- `C-c t e` — open `init.el`; `C-c t t` — toggle dark/light theme.
- `M-x load-file RET ~/.config/emacs/init.el` — reload without restarting.
- `local.el` — machine-specific settings (name, email, mail transport). It is
  gitignored; start from `local.el.example`.
- `C-h v` / `C-h f` / `C-h k` — describe a variable, function, or key.
