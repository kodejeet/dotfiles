-- bootstrap lazy.nvim, LazyVim and your plugins
require("config.lazy")

vim.api.nvim_create_autocmd({ "InsertLeave", "TextChanged", "BufLeave" }, {
  pattern = "*",
  command = "silent! write",
})
