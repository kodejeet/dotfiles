-- Left-hand file explorer, built on snacks.nvim (already part of LazyVim).
-- No extra plugin: <leader>e toggles the tree at the project root,
-- <leader>E at the current working directory.

return {
  { import = "lazyvim.plugins.extras.editor.snacks_explorer" },
  {
    "folke/snacks.nvim",
    opts = {
      explorer = {
        replace_netrw = true,
        trash = true,
      },
      picker = {
        sources = {
          explorer = {
            -- Keep the tree pinned to the left at a stable width.
            layout = { preset = "sidebar", preview = false, layout = { width = 34, min_width = 34 } },
            hidden = true,
            ignored = true,
          },
        },
      },
    },
  },
}
