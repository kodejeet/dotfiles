return {
  "sphamba/smear-cursor.nvim",
  event = "VeryLazy", -- cosmetic: never delay the first frame

  opts = {
    smear_between_buffers = true,
    smear_between_neighbor_lines = true,
    scroll_buffer_space = true,

    legacy_computing_symbols_support = false,

    -- Disable animation while typing.
    smear_insert_mode = false,

    -- Disable animation in the command line.
    smear_to_cmd = false,
  },
}
