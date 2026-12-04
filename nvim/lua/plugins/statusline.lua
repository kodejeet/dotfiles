-- Statusline profiles for lualine + a floating picker.
--
-- Only the selected profile is applied. Profiles are plain tables, no extra
-- plugin, and nothing is evaluated until you pick one. In LazyVim
-- vim.ui.select is rendered by the Snacks picker, so this opens as an overlay
-- panel (j/k to move, Enter to apply, Esc to cancel).
--
--   :Statusline            open the panel
--   :Statusline minimal    apply directly (tab completion works)
--   <leader>z              same as :Statusline
--
-- LazyVim already uses <leader>uS for the scroll/smooth animation toggle,
-- so the picker lives on <leader>z instead.
--
-- The choice is remembered in stdpath("state")/dot-statusline.

local state_file = vim.fn.stdpath("state") .. "/dot-statusline"

local dirname = {
  "filename",
  path = 1,
  symbols = { modified = " ●", readonly = "  ", unnamed = "[No Name]", newfile = "[New]" },
}

local profiles = {
  default = {
    desc = "mode · branch/diff/diagnostics · file · filetype · position",
    options = {
      theme = "auto",
      globalstatus = true,
      component_separators = { left = "│", right = "│" },
      section_separators = { left = "", right = "" },
    },
    sections = {
      lualine_a = { "mode" },
      lualine_b = { "branch", "diff", "diagnostics" },
      lualine_c = { dirname },
      lualine_x = { "filetype", "encoding", "fileformat" },
      lualine_y = { "progress" },
      lualine_z = { "location" },
    },
  },

  minimal = {
    desc = "file and position only",
    options = {
      theme = "auto",
      globalstatus = true,
      component_separators = { left = "", right = "" },
      section_separators = { left = "", right = "" },
    },
    sections = {
      lualine_a = {},
      lualine_b = {},
      lualine_c = { dirname },
      lualine_x = {},
      lualine_y = {},
      lualine_z = { "location" },
    },
  },

  powerline = {
    desc = "arrow separators, full segments",
    options = {
      theme = "auto",
      globalstatus = true,
      component_separators = {
        left = vim.fn.nr2char(0xE0B1),
        right = vim.fn.nr2char(0xE0B3),
      },
      section_separators = {
        left = vim.fn.nr2char(0xE0B0),
        right = vim.fn.nr2char(0xE0B2),
      },
    },
    sections = {
      lualine_a = { "mode" },
      lualine_b = { "branch", "diff", "diagnostics" },
      lualine_c = { dirname },
      lualine_x = { "filetype", "encoding", "fileformat" },
      lualine_y = { "progress" },
      lualine_z = { "location" },
    },
  },

  plain = {
    desc = "no separators, everything on one flat bar",
    options = {
      theme = "auto",
      globalstatus = true,
      component_separators = { left = "", right = "" },
      section_separators = { left = "", right = "" },
    },
    sections = {
      lualine_a = { "mode" },
      lualine_b = { "branch", "diff", "diagnostics" },
      lualine_c = { dirname },
      lualine_x = { "filetype", "fileformat" },
      lualine_y = { "progress" },
      lualine_z = { "location" },
    },
  },

  focus = {
    desc = "distraction-free: filename and progress",
    options = {
      theme = "auto",
      globalstatus = true,
      component_separators = { left = "", right = "" },
      section_separators = { left = "", right = "" },
    },
    sections = {
      lualine_a = {},
      lualine_b = {},
      lualine_c = { dirname },
      lualine_x = {},
      lualine_y = { "progress" },
      lualine_z = {},
    },
  },
}

local function read_choice()
  local ok, lines = pcall(vim.fn.readfile, state_file)
  if ok and lines[1] and profiles[lines[1]] then
    return lines[1]
  end
  return "default"
end

local function apply(name)
  local profile = profiles[name]
  if not profile then
    vim.notify("Unknown statusline: " .. name, vim.log.levels.WARN, { title = "statusline" })
    return
  end
  require("lualine").setup({
    options = profile.options,
    sections = profile.sections,
  })
  pcall(vim.fn.writefile, { name }, state_file)
  vim.notify("Statusline → " .. name, vim.log.levels.INFO, { title = "statusline" })
end

pcall(vim.api.nvim_del_user_command, "Statusline")
vim.api.nvim_create_user_command("Statusline", function(opts)
  if opts.args ~= "" then
    apply(opts.args)
    return
  end
  local names = vim.tbl_keys(profiles)
  table.sort(names)
  vim.ui.select(names, {
    prompt = "Statusline",
    format_item = function(name)
      return string.format("%-10s %s", name, profiles[name].desc)
    end,
  }, function(choice)
    if choice then
      apply(choice)
    end
  end)
end, {
  nargs = "?",
  desc = "Pick the statusline profile",
  complete = function()
    local names = vim.tbl_keys(profiles)
    table.sort(names)
    return names
  end,
})

vim.keymap.set("n", "<leader>z", "<cmd>Statusline<cr>", { desc = "Statusline picker" })

return {
  {
    "nvim-lualine/lualine.nvim",
    opts = function(_, opts)
      local profile = profiles[read_choice()]
      opts.options = vim.tbl_deep_extend("force", opts.options or {}, profile.options)
      opts.sections = profile.sections
      return opts
    end,
  },
}
