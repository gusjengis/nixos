local directory = assert(arg[0]:match("^(.*[/])"), "Use a path to this test")
package.path = directory .. "?.lua;" .. package.path

for _, appliance in ipairs({ false, true }) do
	local configs, monitors, startup, commands, rules, loaded = {}, {}, {}, {}, {}, {}
	for _, name in ipairs({
		"hyprland", "autostart", "appliance", "desktop-features",
		"platform-variables", "appearance", "workspaces", "keybinds", "monitors",
	}) do
		package.loaded[name] = nil
	end
	package.loaded["desktop-features"] = { appliance = appliance }
	for _, name in ipairs({ "platform-variables", "appearance", "workspaces", "keybinds" }) do
		package.preload[name] = function()
			assert(not appliance, "Appliance loaded desktop module: " .. name)
			loaded[name] = true
			return {}
		end
	end
	package.preload.monitors = function()
		hl.monitor({ output = "host-output", sdr_max_luminance = 350 })
	end
	hl = {
		config = function(value) configs[#configs + 1] = value end,
		monitor = function(value) monitors[#monitors + 1] = value end,
		on = function(event, callback) startup[event] = callback end,
		exec_cmd = function(command) commands[#commands + 1] = command end,
		workspace_rule = function(value) rules.workspace = value end,
		layer_rule = function(value) rules.layer = value end,
		gesture = function() assert(not appliance) end,
	}
	require("hyprland")
	assert(#monitors == 1 and monitors[1].output == "host-output", "Core must load host monitors")
	assert(monitors[1].sdr_max_luminance == 350)
	startup["hyprland.start"]()
	if appliance then
		assert(table.concat(commands, "|") == "finish-boot-splash|session-env-sync|hyprpaper|qs -d -n")
		assert(configs[1].cursor.inactive_timeout == 2)
		assert(configs[2].general.border_size == 0)
		assert(configs[2].decoration.blur.vibrancy == 0.1696)
		assert(rules.workspace.blur)
		assert(rules.layer.match.namespace == "^legion-blackout$" and rules.layer.no_anim)
	else
		assert(loaded.appearance and loaded.workspaces and loaded.keybinds)
		assert(configs[1].cursor.inactive_timeout == 3)
		assert(configs[2].input.kb_layout == "us")
	end
	print("PASS: shared core, host monitors, and " .. (appliance and "appliance" or "desktop") .. " behavior")
end
