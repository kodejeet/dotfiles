return {
  "MeanderingProgrammer/render-markdown.nvim",
  event = "BufReadPre [Rr][Ee][Aa][Dd][Mm][Ee].[Mm][Dd]",
  dependencies = {
    "nvim-treesitter/nvim-treesitter",
    "nvim-mini/mini.icons",
  },
  opts = {
    enabled = true,
    render_modes = { "n", "i", "v", "c" },
    ignore = function(buf)
      return vim.fn.fnamemodify(vim.api.nvim_buf_get_name(buf), ":t"):lower() ~= "readme.md"
    end,
  },
}
