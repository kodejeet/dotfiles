return {
  {
    "L3MON4D3/LuaSnip",
    lazy = true, -- never load automatically; use :LuaSnipToggle
    dependencies = {
      "rafamadriz/friendly-snippets",
    },
    init = function()
      local function loaded()
        return require("lazy.core.config").plugins["LuaSnip"]._.loaded ~= nil
      end

      vim.api.nvim_create_user_command("LuaSnipToggle", function()
        if loaded() then
          vim.notify("LuaSnip is already loaded (Blink stays on its default vim.snippet preset)")
          return
        end

        require("lazy").load({ plugins = { "LuaSnip" } })
        pcall(require, "luasnip")

        if loaded() then
          vim.notify("LuaSnip loaded on demand (Blink stays on its default vim.snippet preset)")
        else
          vim.notify("LuaSnip failed to load", vim.log.levels.ERROR)
        end
      end, { desc = "Load LuaSnip on demand" })
    end,
    config = function()
      require("luasnip.loaders.from_vscode").lazy_load()
    end,
  },
}
