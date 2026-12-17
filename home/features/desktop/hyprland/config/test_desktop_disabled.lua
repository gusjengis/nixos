local directory = assert(arg[0]:match("^(.*[/])"), "Use a path to this test")
package.path = directory .. "?.lua;" .. package.path
package.loaded["desktop-features"] = { contexts = false, personal = false, development = false }
package.loaded["platform-variables"] = { terminal = "kitty", browser = "chromium", fileManager = "thunar" }
package.preload.sessions = function()
	error("Disabled contexts must not load session manager")
end
package.preload["context-terminals"] = function()
	error("Disabled contexts must not load terminal restoration")
end

local binds, bind_flags, startup, launched, dispatches = {}, {}, {}, {}, {}
local selected
local function dispatchers(path)
	return setmetatable({}, {
		__index = function(_, key)
			return dispatchers(path .. "." .. key)
		end,
		__call = function(_, value)
			return { kind = path, value = value }
		end,
	})
end
hl = {
	dsp = dispatchers("dsp"),
	bind = function(keys, action, flags)
		binds[keys] = action
		bind_flags[keys] = flags or {}
	end,
	window_rule = function() end,
	on = function(event, callback)
		startup[event] = callback
	end,
	exec_cmd = function(command)
		launched[#launched + 1] = command
	end,
	dispatch = function(action)
		dispatches[#dispatches + 1] = action
	end,
	get_active_monitor = function()
		return {
			set_workspace = function(_, value)
				selected = value
			end,
		}
	end,
}
require("workspaces")
require("keybinds")
require("autostart")
assert(not binds["SUPER + Z"] and not binds["SUPER + SHIFT + Z"])
assert(not binds["SUPER + SHIFT + K"] and not binds["code:202"])
assert(binds["SUPER + F"].value == "thunar")
binds["SUPER + 3"]()
assert(selected == "3", "Plain workspace shortcut failed")
binds["SUPER + SHIFT + 3"]()
assert(dispatches[1].kind == "dsp.window.move" and dispatches[1].value.workspace == "3")
assert(binds["SUPER + CTRL + ALT + SHIFT + R"].value == "systemctl reboot")
assert(binds["SUPER + CTRL + ALT + SHIFT + S"].value == "systemctl poweroff")
assert(binds["SUPER + CTRL + ALT + SHIFT + E"].value == "hyprctl dispatch exit")
startup["hyprland.start"]()
for _, command in ipairs(launched) do
	assert(not command:find("context", 1, true), command)
	assert(not command:find("mailspring", 1, true), command)
	assert(not command:find("handy", 1, true), command)
	assert(not command:find("kdeconnect", 1, true), command)
end
print("PASS: ordinary workspaces, direct file launch, restart, and no context/personal autostarts")

package.loaded["desktop-features"] = { contexts = true, personal = false, development = false }
package.loaded.sessions = {}
package.loaded.keybinds = nil
require("keybinds")
assert(binds["SUPER + SHIFT + K"].kind == "dsp.global")
assert(binds["SUPER + SHIFT + K"].value == "quickshell:contextWork")
assert(not bind_flags["SUPER + SHIFT + K"].release and not bind_flags["SUPER + SHIFT + K"]["repeat"])
for _, key in ipairs({ "K", "Super_L", "Super_R", "Shift_L", "Shift_R" }) do
	assert(binds[key].kind == "dsp.global" and binds[key].value == "quickshell:contextWork")
	assert(bind_flags[key].release and bind_flags[key].ignore_mods and bind_flags[key].non_consuming)
end
print("PASS: Kanban hold uses ordered global shortcut events; K and modifier releases hide without consuming input")
assert(binds["SUPER + CTRL + ALT + SHIFT + R"].value == "systemctl reboot")
assert(binds["SUPER + CTRL + ALT + SHIFT + S"].value == "systemctl poweroff")
assert(binds["SUPER + CTRL + ALT + SHIFT + E"].value == "context-session-exit")
hl.get_active_window = function() return { address = "0xabc" } end
binds["SUPER + CTRL + SHIFT + Z"]()
assert(launched[#launched] == "qs ipc call sessions moveWindow 0xabc", "capture focused window before opening picker")
local launch_count = #launched
hl.get_active_window = function() return nil end
binds["SUPER + CTRL + SHIFT + Z"]()
assert(#launched == launch_count, "no focused window means no picker")
print("PASS: context saves never gate reboot/poweroff; compositor exit uses bounded helper")
