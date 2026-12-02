-- Cache compiled Lua modules for a faster cold start (Neovim 0.9+).
if vim.loader and vim.loader.enable then
  pcall(vim.loader.enable)
end

-- bootstrap lazy.nvim, LazyVim and your plugins
require("config.lazy")

local autosave_group = vim.api.nvim_create_augroup("UserAutoSave", { clear = true })
local autosave_timers = {}

vim.api.nvim_create_autocmd("InsertLeave", {
  group = autosave_group,
  callback = function(ev)
    local buf = ev.buf
    if not vim.bo[buf].modified then
      return
    end
    if vim.bo[buf].buftype ~= "" or not vim.bo[buf].buflisted then
      return
    end
    if vim.bo[buf].readonly then
      return
    end

    local name = vim.api.nvim_buf_get_name(buf)
    if name == "" then
      return
    end

    local stat = vim.uv.fs_stat(name)
    if stat and stat.size > 1.5 * 1024 * 1024 then
      return
    end

    autosave_timers[buf] = autosave_timers[buf] or vim.uv.new_timer()
    autosave_timers[buf]:stop()
    autosave_timers[buf]:start(
      1000,
      0,
      vim.schedule_wrap(function()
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
    )
  end,
})

vim.api.nvim_create_autocmd("BufDelete", {
  group = autosave_group,
  callback = function(ev)
    local timer = autosave_timers[ev.buf]
    if timer then
      timer:stop()
      timer:close()
      autosave_timers[ev.buf] = nil
    end
  end,
})

-- Exit terminal mode using Esc
vim.keymap.set("t", "<Esc>", [[<C-\><C-n>]], {
  desc = "Exit terminal mode"
})
