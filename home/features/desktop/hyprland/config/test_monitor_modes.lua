local directory = assert(arg[0]:match("^(.*[/])"))
package.path = directory .. "?.lua;" .. package.path
package.loaded["desktop-features"] = { contexts = true }

local callbacks, rules, binds = {}, {}, {}
local first = { addressable_name = "first", windows = 1 }
local second = { addressable_name = "second", windows = 2 }
local third = { addressable_name = "third", windows = 1 }
local terminal = { addressable_name = "special:terminal", windows = 1, special = true }
local left = { name = "DP-1", active_workspace = first }
local right = { name = "HDMI-A-1", active_workspace = second }
local focused, mutations, state = left, 0, nil
local original_open, original_rename = io.open, os.rename
io.open = function()
	return {
		write = function(_, ...) state = table.concat({ ... }) end,
		close = function() end,
	}
end
os.rename = function() return true end
hl = {
	get_monitors = function() return { left, right } end,
	get_active_monitor = function() return focused end,
	get_active_workspace = function(name) return (name == left.name and left or right).active_workspace end,
	on = function(event, callback) callbacks[event] = callback end,
	bind = function(keys, action, flags) binds[keys] = { action = action, flags = flags } end,
	workspace_rule = function(config)
		mutations = mutations + 1
		-- Match compositor replaceOrAdd semantics, not an append-only mock.
		for _, rule in ipairs(rules) do
			if rule.enabled and rule.config.workspace == config.workspace then
				for key, value in pairs(config) do rule.config[key] = value end
				return rule
			end
		end
		local rule = { config = config, enabled = config.enabled ~= false }
		function rule:set_enabled(enabled)
			mutations = mutations + 1
			self.enabled = enabled
		end
		table.insert(rules, rule)
		return rule
	end,
}
local function matches(selector, workspace, output)
	local monitor, suffix = selector:match("^m%[([^%]]+)%](.*)$")
	if not monitor then return selector == workspace.addressable_name end
	if monitor ~= output then return false end
	if suffix:find("w[1]", 1, true) and workspace.windows ~= 1 then return false end
	if suffix:find("s[false]", 1, true) and workspace.special then return false end
	if suffix:find("s[true]", 1, true) and not workspace.special then return false end
	return true
end
local function gaps(workspace, output)
	local result
	for _, rule in ipairs(rules) do
		if rule.enabled and matches(rule.config.workspace, workspace, output or left.name) then
			result = rule.config.gaps_out
		end
	end
	return assert(result, "Missing geometry")
end
local modes = require("monitor-modes")
modes.configure({
	["DP-1"] = { margins = 100, single_window_margins = 200, bar_margins = 130 },
	["HDMI-A-1"] = { margins = 300 },
})
assert(gaps(first).left == 200 and gaps(second, right.name).left == 300, "Default margins on")
assert(gaps(first).bottom == 294, "Dock clearance is workspace geometry, not a global reservation")
binds["SUPER + F12"].action()
assert(gaps(first).left == 0 and gaps(first).top == 30, "Toggle creates exact workspace override below bar")
assert(gaps(third).left == 200 and gaps(second, right.name).left == 300, "Other workspaces stay unchanged immediately")
assert(state:find('"DP%-1":false') and state:find('"HDMI%-A%-1":true'), "UI state follows visible workspace")
local before = mutations
left.active_workspace = third
callbacks["workspace.active"]()
assert(gaps(first).left == 0 and gaps(first).bottom == 0, "Leaving never restores inactive workspace margins")
assert(gaps(third).left == 200, "Destination already has its own margins")
left.active_workspace = first
callbacks["workspace.active"]()
assert(gaps(first).left == 0, "Returning needs no geometry rewrite")
assert(mutations == before, "Workspace switches must make ZERO geometry rule mutations")
left.active_special_workspace = terminal
callbacks["workspace.special_active"]()
assert(gaps(first).left == 0 and gaps(terminal).left == 200, "Special and underlying workspace remain independent")
modes.toggle()
assert(gaps(terminal).left == 0 and gaps(first).left == 0, "Special toggle affects only special")
left.active_special_workspace = nil
before = mutations
callbacks["workspace.special_active"]()
assert(gaps(terminal).left == 0 and gaps(first).left == 0 and mutations == before, "Closing special never rewrites either workspace")
modes.toggle()
assert(gaps(first).left == 200 and gaps(terminal).left == 0, "Restore only targeted workspace")
modes.set_fullscreen(left.name, true)
assert(gaps(first).top == 0 and gaps(first).bottom == 0, "Fullscreen removes only target workspace gaps")
left.active_workspace = third
before = mutations
callbacks["workspace.active"]()
modes.set_fullscreen(left.name, false)
assert(mutations == before and gaps(first).left == 0 and gaps(third).left == 200, "Fullscreen workspace stays unchanged when hidden")
left.active_workspace = first
modes.set_fullscreen(left.name, false)
assert(gaps(first).left == 200, "Fullscreen exit restores target margins")
modes.set_bar_visible(false)
assert(gaps(terminal).top == 0 and gaps(first).left == 200, "Bar hiding updates off-workspace top gap only")
modes.set_bar_visible(true)
assert(gaps(terminal).top == 30, "Bar showing restores top clearance")
left.active_special_workspace = terminal
focused = left
modes.toggle()
modes.toggle()
assert(gaps(terminal).left == 0, "Repeated toggles reuse exact override without losing precedence")
left.active_special_workspace = nil
right.active_workspace, left.active_workspace = first, second
callbacks["workspace.move_to_monitor"](first, right)
focused = right
modes.toggle()
assert(gaps(first, right.name).left == 0 and gaps(second).left == 130, "Moved workspace override uses destination geometry independently")
before = mutations
callbacks["workspace.active"]()
callbacks["workspace.special_active"]()
callbacks["config.reloaded"]()
assert(mutations == before, "Publication and reload events never mutate layout rules")
io.open, os.rename = original_open, original_rename
print("PASS: actual workspace-scoped geometry; zero focus-time mutations; specials, moves, bar, fullscreen, dock clearance")
