-- Autocmds are automatically loaded on the VeryLazy event
-- Default autocmds that are always set: https://github.com/LazyVim/LazyVim/blob/main/lua/lazyvim/config/autocmds.lua
--
-- Add any additional autocmds here
-- with `vim.api.nvim_create_autocmd`
--
-- Or remove existing autocmds by their group name (which is prefixed with `lazyvim_` for the defaults)
-- e.g. vim.api.nvim_del_augroup_by_name("lazyvim_wrap_spell")

-- Format asynchronously after saving so :w returns immediately.
-- LazyVim's synchronous autoformat is disabled with vim.g.autoformat = false.
local format_group = vim.api.nvim_create_augroup("UserAsyncFormat", { clear = true })
local formatting = {}

vim.api.nvim_create_autocmd("BufWritePost", {
  group = format_group,
  callback = function(ev)
    local buf = ev.buf
    if formatting[buf] then
      return
    end
    if vim.bo[buf].buftype ~= "" or not vim.bo[buf].buflisted then
      return
    end
    if vim.api.nvim_buf_get_name(buf) == "" then
      return
    end

    formatting[buf] = true
    require("conform").format({
      bufnr = buf,
      async = true,
      timeout_ms = 3000,
      lsp_format = "fallback",
    }, function(err)
      formatting[buf] = nil
      if err then
        return
      end
      if
        vim.api.nvim_buf_is_valid(buf)
        and vim.api.nvim_buf_is_loaded(buf)
        and vim.bo[buf].modified
      then
        pcall(vim.api.nvim_buf_call, buf, function()
          vim.cmd("silent! noautocmd write")
        end)
      end
    end)
  end,
})

vim.api.nvim_create_autocmd("BufDelete", {
  group = format_group,
  callback = function(ev)
    formatting[ev.buf] = nil
  end,
})
