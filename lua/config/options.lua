-- Options are automatically loaded before lazy.nvim startup
-- Default options that are always set: https://github.com/LazyVim/LazyVim/blob/main/lua/lazyvim/config/options.lua
-- Add any additional options here

-- Format asynchronously after save instead of blocking the write (see autocmds.lua)
vim.g.autoformat = false

-- highlight current line
vim.opt.cursorline = true

vim.api.nvim_set_hl(0, "CursorLine", { bg = "#2a2a2a" })

-- OPTIONAL: highlight current column
vim.opt.cursorcolumn = false
