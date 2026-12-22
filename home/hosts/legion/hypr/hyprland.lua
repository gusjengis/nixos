-- require() registers the monitor file for Hyprland's automatic config reload.
require((os.getenv("NIXOS_CONFIG_ROOT") or "/etc/nixos") .. "/home/hosts/legion/monitors.lua")
hl.config({
    cursor = { inactive_timeout = 2 },
    misc = { disable_hyprland_logo = true, disable_splash_rendering = true },
    general = { gaps_out = 0, border_size = 0 },
    decoration = {
        rounding = 16,
        blur = { enabled = true, size = 3, passes = 2, special = true, vibrancy = 0.1696 },
    },
})
hl.workspace_rule({ workspace = "", blur = true })
hl.layer_rule({ name = "instant-blackout", match = { namespace = "^legion-blackout$" }, no_anim = true })

hl.on("hyprland.start", function()
    hl.exec_cmd("finish-boot-splash")
    hl.exec_cmd("session-env-sync")
    hl.exec_cmd("hyprpaper")
    hl.exec_cmd("qs -d -n")
end)
