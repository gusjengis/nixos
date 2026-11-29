local M = {}

local hugeMarginsByMonitor = {}
local hugeMarginsByWorkspace = {}
local fullscreenByWorkspace = {}
local overridesByWorkspace = {}
local monitorModes = {}
local barRulesByMonitor = {}
local barVisible = true
local statePath = (os.getenv("XDG_RUNTIME_DIR") or "/tmp") .. "/hyprland-monitor-modes.json"
local lastState
-- Match Dock.bodyHeight + Dock.bottomGap and Theme.barHeight. Shell surfaces
-- must not change a monitor-wide work area when switching workspace modes.
local dockSpace = require("desktop-features").contexts and 94 or 0
local barHeight = 30

local function writeState()
	local names = {}
	for name in pairs(hugeMarginsByMonitor) do
		table.insert(names, name)
	end
	table.sort(names)

	local entries = {}
	for _, name in ipairs(names) do
		local escaped = name:gsub("\\", "\\\\"):gsub('"', '\\"')
		table.insert(entries, string.format('"%s":%s', escaped, hugeMarginsByMonitor[name] and "true" or "false"))
	end

	local state = '{"hugeMargins":{' .. table.concat(entries, ",") .. "}}\n"
	if state == lastState then
		return
	end
	local temporaryPath = statePath .. ".tmp"
	local file = assert(io.open(temporaryPath, "w"))
	file:write(state)
	file:close()
	assert(os.rename(temporaryPath, statePath))
	lastState = state
end

local function withDockSpace(gaps)
	if type(gaps) == "number" then
		return { top = gaps, right = gaps, bottom = gaps + dockSpace, left = gaps }
	end
	return { top = gaps.top, right = gaps.right, bottom = gaps.bottom + dockSpace, left = gaps.left }
end

local function activeWorkspace(monitor)
	local workspace = monitor.active_special_workspace or monitor.active_workspace
	return workspace and workspace.addressable_name
end

-- This is UI publication only. Focus changes never mutate workspace rules.
local function publish()
	for _, monitor in ipairs(hl.get_monitors()) do
		local name = monitor.name
		if monitorModes[name] then
			local workspace = activeWorkspace(monitor)
			hugeMarginsByMonitor[name] = hugeMarginsByWorkspace[workspace] ~= false
		end
	end
	writeState()
end

local function applyOverride(workspace, monitorName)
	local mode = monitorModes[monitorName]
	if not mode then
		return
	end
	local previous = overridesByWorkspace[workspace]
	local enabled = hugeMarginsByWorkspace[workspace] == false or fullscreenByWorkspace[workspace] == true
	if not enabled then
		if previous and previous.enabled then
			previous.rule:set_enabled(false)
			previous.enabled = false
		end
		return
	end
	local top = barVisible and not mode.bar_reserved and not fullscreenByWorkspace[workspace] and barHeight or 0
	if previous and previous.enabled and previous.top == top then
		previous.monitor = monitorName
		return
	end
	-- replaceOrAdd merges enabled rules by exact selector. Re-enable our existing
	-- rule before replacing its gaps rather than accumulating disabled rules.
	if previous and not previous.enabled then
		previous.rule:set_enabled(true)
	end
	local rule = hl.workspace_rule({
		workspace = workspace,
		gaps_out = { top = top, right = 0, bottom = 0, left = 0 },
	})
	overridesByWorkspace[workspace] = { rule = rule, enabled = true, top = top, monitor = monitorName }
end

function M.set_bar_visible(visible)
	if barVisible == visible then
		return
	end
	barVisible = visible
	for _, rules in pairs(barRulesByMonitor) do
		for _, rule in ipairs(rules) do
			rule:set_enabled(barVisible)
		end
	end
	for workspace, override in pairs(overridesByWorkspace) do
		applyOverride(workspace, override.monitor)
	end
end

function M.set_fullscreen(name, fullscreen)
	if not monitorModes[name] then
		return
	end
	local workspace = hl.get_active_workspace(name)
	workspace = workspace and workspace.addressable_name
	if not workspace or (fullscreenByWorkspace[workspace] == true) == fullscreen then
		return
	end
	fullscreenByWorkspace[workspace] = fullscreen
	applyOverride(workspace, name)
end

function M.toggle()
	local monitor = hl.get_active_monitor()
	if not monitor or hugeMarginsByMonitor[monitor.name] == nil then
		return
	end

	local workspace = activeWorkspace(monitor)
	if not workspace then
		return
	end
	hugeMarginsByWorkspace[workspace] = hugeMarginsByWorkspace[workspace] == false
	applyOverride(workspace, monitor.name)
	publish()
end

function M.configure(monitors)
	monitorModes = monitors
	for name, mode in pairs(monitors) do
		hugeMarginsByMonitor[name] = true
		-- Defaults stay enabled for every workspace, visible or not. Exact
		-- workspace overrides are appended only by explicit toggles/fullscreen.
		hl.workspace_rule({
			workspace = "m[" .. name .. "]",
			gaps_out = withDockSpace(mode.multiple_window_margins or mode.margins),
		})

		if mode.bar_margins then
			barRulesByMonitor[name] = {}
			for _, special in ipairs({ false, true }) do
				table.insert(
					barRulesByMonitor[name],
					hl.workspace_rule({
						workspace = "m[" .. name .. "] s[" .. tostring(special) .. "]",
						gaps_out = withDockSpace(mode.bar_margins),
						enabled = barVisible,
					})
				)
			end
		end

		if mode.single_window_margins then
			hl.workspace_rule({
				workspace = "m[" .. name .. "] w[1]",
				gaps_out = withDockSpace(mode.single_window_margins),
			})
		end
	end

	publish()
	hl.on("workspace.active", publish)
	hl.on("workspace.special_active", publish)
	hl.on("workspace.move_to_monitor", function(workspace, monitor)
		applyOverride(workspace.addressable_name, monitor.name)
		publish()
	end)
	hl.on("monitor.added", publish)
	hl.on("monitor.removed", publish)
	hl.on("config.reloaded", publish)

	hl.bind("SUPER + F12", M.toggle, {
		description = "Toggle Huge Margins on Active Workspace",
	})
end

return M
