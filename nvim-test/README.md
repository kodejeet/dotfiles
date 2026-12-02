# Neovim (LazyVim)

This directory is symlinked to `~/.config/nvim` by `install.sh`. It is a
LazyVim setup with a few local plugins (colorschemes, formatting, markdown,
snippets, smear-cursor) plus an autosave-on-insert-leave hook.

- Startup: ~35 ms warm (`nvim --startuptime /tmp/nvim.log +qa`)
- Explorer: `<leader>e` (project root) / `<leader>E` (cwd) — Snacks sidebar
- Fuzzy find: `<leader><space>` files, `<leader>/` grep, `<leader>fb` buffers
- LSP: `gd`, `K`, `<leader>ca`, `<leader>rn`; Mason installs servers
- Lazy: `:Lazy` to inspect, `:Lazy sync` to update

`vim.loader.enable()` is on in `init.lua`, and cosmetic plugins load on
`VeryLazy`. Machine-specific tweaks can go in a new file under `lua/plugins/`;
lazy.nvim loads every module there automatically.
