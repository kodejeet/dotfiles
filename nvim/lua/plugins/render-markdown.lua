return {
  "MeanderingProgrammer/render-markdown.nvim",
  ft = { "markdown" },
  dependencies = {
    "nvim-treesitter/nvim-treesitter",
    "nvim-mini/mini.icons",
  },
  opts = {
    enabled = true,
    -- Render in normal/command mode only: the buffer stays raw in insert and
    -- visual mode, so typing never triggers a re-render.
    render_modes = { "n", "c" },
    -- Skip the extra full redraw pass on every cursor move.
    anti_conceal = { enabled = false },
    -- Coalesce rapid buffer changes into a single render.
    debounce = 150,
    -- The plugin only renders the visible range; skip huge files entirely
    -- instead of filtering by filename.
    max_file_size = 2.0,
  },
}
