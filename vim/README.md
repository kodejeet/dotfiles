# Vim

Classic Vim 9.1, pure vimscript, no `+lua`, no statusline plugin. This file
documents the keys that are **specific to this config** and the places where
Vim differs from Neovim/LazyVim. For stock Vim behaviour see `:help`.

The config is `vim/vimrc` (`install.sh` symlinks it to `~/.vimrc`). Leader is
**Space**, local leader is **`,`**. Reload with `<leader>r`.

---

## Statusline panel (new)

Vim can keep several statusline layouts, but only **one is ever built**. A
profile is just a function that returns a `statusline` string; it runs once
when you apply it, not on every redraw. Nothing is loaded at startup beyond
the tiny renderer functions.

| Key / command | What it does |
| --- | --- |
| `<leader>uS` / `<leader>us` | Open the statusline panel (fzf, loaded on demand) |
| `:Statusline` | Same panel |
| `:Statusline <name>` | Apply directly, with tab completion |
| `:Statusline none` | Hide the statusline |

Profiles:

| Name | Look |
| --- | --- |
| `default` | Mode badge · file · git branch · filetype · encoding · format · position |
| `minimal` | File and `line:col` only |
| `git` | File, flags, branch, filetype, position |
| `blocks` | Compact coloured blocks (uses `SLPath`/`SLGit`/`SLInfo`) |
| `full` | Absolute path, all flags, encoding, format, position |
| `none` | No statusline (`laststatus=0`) |

The choice is saved in `~/.vim/statusline` and restored on the next start.
The picker uses **fzf** and is only loaded when you open it; if fzf is
missing it falls back to an `inputlist()` prompt.

To add a profile, add a function in the "Statusline variants" section of
`vimrc`, then an entry in both `s:sl_desc` and `s:sl_render`.

> Neovim: the same idea lives in `nvim/lua/plugins/statusline.lua` for
> lualine. `<leader>z` opens the overlay there (`<leader>uS` is LazyVim's
> smooth-scroll toggle).

---

## Splits and windows

Vim calls visible panes **windows**. A buffer can be shown in zero, one or
many windows. The vertical line between them is the window separator
(`fillchars=vert:│`); it is not a bug.

| Key | Action |
| --- | --- |
| `<leader>sv` | Vertical split |
| `<leader>sh` | Horizontal split |
| `<leader>so` | **Only this window** — closes every other split |
| `<leader>sc` | Close this split (keep the buffer) |
| `<C-h>` `<C-j>` `<C-k>` `<C-l>` | Move to the split left/down/up/right |
| `C-h/j/k/l` in a terminal | Leave terminal mode and move |
| `<C-w>w` | Next window (cycles) |
| `N<C-w>w` | Go to window `N` |
| `<M-1>` … `<M-9>` (Alt+number) | Jump straight to window 1–9 |
| `<C-w>p` | Go to the **previous** window (handy back from the explorer) |
| `<C-Right>` `<C-Left>` | Grow / shrink the current split (NERDTree too) |
| `<C-Up>` `<C-Down>` | Grow / shrink height |
| `<C-w>>` `<C-w><` | Fallback for the two resize keys above |
| `<C-w>+` `<C-w>-` | Fallback for height |
| `<C-w>=` | Equalise all splits |
| `:only` or `:tabonly` | Close other windows/tabs |

**Last split → explorer directly.** NERDTree is usually window 1:

- `<M-1>` (or `1<C-w>w`) jumps straight to it from anywhere.
- `<leader>ef` focuses it even if it is not open yet (`:NERDTreeFocus`).
- `<C-w>p` jumps back to the window you came from.

**The stray empty split.** If a split opens empty (for example a `:vsplit`
that never got a file), `<leader>so` collapses everything to one window.
On startup the config also closes a single empty, unmodified, unnamed window
if it sits next to a real file (`:VimEnter` cleanup), so a leftover empty
split does not eat half the screen.

**Wrap in splits.** `wrap`/`linebreak`/`breakindent` are window-local, so the
config re-applies them on `BufWinEnter` and `WinNew` for every normal file
window. Wrapping is visual only: no newlines are written into the buffer.
`colorcolumn=80` marks the intended width. The tabline at the top is always
visible (`showtabline=2`); Vim has no `winbar` option, so the tabline also
carries the path and the buffer list.

---

## Buffers (files not shown in a split)

Buffers are files loaded in memory. Switching a buffer opens it **in the
current window**; it does not create a split.

| Key | Action |
| --- | --- |
| `<leader>bn` / `]b` | Next buffer |
| `<leader>bp` / `[b` | Previous buffer |
| `<leader>bd` | Delete current buffer |
| `<leader>bl` or `<leader>fb` | fzf list of buffers |
| `<leader>1` … `<leader>9` | Jump to the 1st … 9th listed buffer |
| `:buffer <Tab>` | Complete a buffer by name/number |
| `<leader>ff` / `<leader>fg` | fzf files / ripgrep |

`<leader>1`…`<leader>9` numbers the **listed buffers in buffer-number
order**, which is the order shown in the tabline at the top.

---

## Explorer (NERDTree) vs Neovim

In Neovim the sidebar is Snacks explorer; in Vim it is NERDTree. The keys
are different:

| Action | Vim (NERDTree) | Neovim (Snacks) |
| --- | --- | --- |
| Toggle tree | `<leader>e` | `<leader>e` |
| Reveal current file | `<leader>E` | `<leader>E` |
| Focus tree | `<leader>ef` | `<leader>e` |
| Open file / enter directory | `<CR>` or `o` | `<CR>` |
| Go up one directory | **`u`**, also `<BS>` and `-` | `<BS>` |
| Open in horizontal split | `i` | `<C-s>` (picker) |
| Open in vertical split | `s` | `<C-v>` (picker) |
| Open in new tab | `t` | `<C-t>` |
| Zoom tree | `A` | resize with `<C-Arrows>` |
| Resize tree | `<C-Right>` / `<C-Left>` | `<C-Right>` / `<C-Left>` |
| Close tree | `q` | `<leader>e` |
| Refresh | `r` / `R` | `r` |
| Hidden files | `I` (on by default here) | `H` / options |

Notes:

- `<BS>` and `-` are mapped to NERDTree's `u` (root up one directory) only
  inside the tree buffer; they do nothing elsewhere.
- `g:NERDTreeQuitOnOpen = 1`, so opening a file closes the tree.
- `<C-Right>`/`<C-Left>` adjust the current window, so they also resize the
  tree from inside it.
- Netrw (`vim .`) keeps its native keys: `<CR>` enters a directory and `-`
  goes up (the listing is already tree-style via `g:netrw_liststyle=3`).

---

## Search, git and terminal

| Key | Action |
| --- | --- |
| `<leader>ff` | fzf files |
| `<leader>fg` | ripgrep (`Rg`) |
| `<leader>fb` / `<leader>bl` | Buffers |
| `<leader>gs` | `:Git` status (fugitive) |
| `<leader>gd` | `:Gdiffsplit` |
| `<leader>gb` | `:Git blame` |
| `<leader>t` | `:terminal` (opens a split) |
| `<Esc>` in terminal | Back to normal mode |
| `gcc` / `gc` (visual) | Comment via vim-commentary |
| `ys` / `cs` / `ds` | vim-surround |

---

## Editing in normal/visual mode

| Key | Action |
| --- | --- |
| `Y` | Yank to end of line (consistent with `D`, `C`) |
| `J` / `K` in visual | Move selection down / up |
| `n` / `N` | Search and centre the result |
| `<leader>x` | Write and quit |
| `<leader>w` / `<leader>q` | Write / quit |
| `<Esc>` | Clear search highlighting |
| `<` `>` in visual | Indent and keep the selection |
| `:w !sudo tee %` | Save a root-owned file (no plugin) |

Indentation is 4 spaces, 2 for JS/TS/JSON/YAML/HTML/CSS/SCSS, tabs for
`make`, `spell` + wrapping for Markdown, and a 73-column `colorcolumn` for
git commits.

---

## Differences from Neovim / LazyVim

| Area | Vim here | Neovim/LazyVim |
| --- | --- | --- |
| Language | vimscript | Lua |
| Statusline | native, profiles via `<leader>uS` / `<leader>us` | lualine + `<leader>z` overlay |
| Top bar | `tabline` doubles as a winbar | real `winbar` |
| Sidebar | NERDTree | Snacks explorer |
| Dimming | `wincolor` on `WinLeave` | `winblend`/plugins |
| Split separator | `fillchars=vert:│` | default border |
| Explorer one-key up | `u` / `<BS>` / `-` | `<BS>` |
| Wrapping | `wrap` + `linebreak` + `breakindent` on every file window | LazyVim toggles via `<leader>uw` |
| Buffers | built-in `:bnext`, `:bdelete`, fzf | bufferline + Snacks |
| LSP/completion | none (classic Vim) | LSP, blink.cmp |

The tabline at the top is a winbar substitute: current path on the left,
listed buffers in the middle (current highlighted, `●` modified), filetype
and git branch on the right. Vim has no `statuscolumn`, so the sign column is
always reserved for gitgutter.

---

## Performance notes

- Plugins are loaded **on demand** with `vim-plug` (`on:`), including fzf:
  opening the statusline panel is the only thing that loads fzf.
- Only the active statusline renderer runs; profiles are not evaluated in
  the background.
- Git branch is read from `.git/HEAD` directly and cached per buffer; no
  subprocess on redraw.
- Yank flash uses `matchaddpos()` + a 160 ms timer; dimming uses native
  `wincolor`.
- `set lazyredraw`, `ttyfast`, no swap/backup files, persistent undo.
- The stray-split cleanup is a single `VimEnter` check.
- `updatetime=1000` and `timeoutlen=600` (keys still resolve instantly via
  `ttimeoutlen=10`); `CursorHold` work is rare, not per-keystroke.
- Gitgutter no longer diffs on every `CursorHold`: idle updates are removed at
  the first `BufWinEnter`, and signs refresh on `InsertLeave`/`BufWritePost`
  (plus the plugin's own `BufEnter`). Signs are capped at 300 and line
  highlighting is off.
- NERDTree skips heavy directories (`node_modules`, `.git`, `.cache`, `target`,
  `dist`, `build`, virtualenvs, `__pycache__`) via `NERDTreeIgnore`.
- **Big files** (>2 MB, or any file with a >5000-char line such as minified
  JS): wrap, list chars, smoothscroll, cursorline, relativenumber, signcolumn,
  folds, syntax and gitgutter are disabled for that buffer only. Normal files
  keep the full UI.
- `wildignore` covers object files, caches, build output, virtualenvs and VCS
  metadata, so completion and fzf do not walk junk.
