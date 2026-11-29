-- Browser restore transactions only. Never match an ordinary Chromium launch:
-- a preloaded extension tab supplies a random title before its window maps.
local M = {}
local transaction
local rule_owners = {}
local stage = "special:context-browser-restore"
local bootstrap_class = "^chrome-fkampjjiakeipdedibbocakcahahehpa__bootstrap\\.html-.*$"

local function owned(window, current)
	if window.class:match("^chrome%-fkampjjiakeipdedibbocakcahahehpa__bootstrap%.html%-") then
		return true
	end
	for _, token in pairs(current.tokens) do
		if window.initial_title == token or window.initial_title:sub(1, #token + 3) == token .. " - " then
			return true
		end
	end
	return false
end

local function clear(current, abort)
	if transaction ~= current then
		return
	end
	if abort then
		-- Only incomplete, restore-owned windows still on our hidden workspace.
		-- Completed/user windows on normal workspaces are never closed here.
		for _, window in ipairs(hl.get_windows()) do
			if window.workspace and window.workspace.name == stage and owned(window, current) then
				hl.dispatch(hl.dsp.window.close({ window = "address:" .. window.address }))
			end
		end
		for i, rule in ipairs(current.rules) do
			rule:set_enabled(false)
			rule_owners[current.names[i]] = nil
		end
	else
		-- Animation state advances on a later compositor tick, not during this IPC
		-- evaluation. Retain no_anim briefly so that first tick warps geometry and
		-- opacity to final values rather than tweening from staging.
		for _, name in ipairs(current.names) do
			hl.window_rule({ name = name, opacity = "1.0 override", no_focus = false, no_anim = true })
		end
		hl.timer(function()
			for i, rule in ipairs(current.rules) do
				local name = current.names[i]
				if rule_owners[name] == current then
					rule:set_enabled(false)
					rule_owners[name] = nil
				end
			end
		end, { timeout = 250, type = "oneshot" })
	end
	transaction = nil
end

local function watchdog(current)
	current.lease = (current.lease or 0) + 1
	local lease = current.lease
	hl.timer(function()
		if transaction == current and current.lease == lease then
			clear(current, true)
		end
	end, { timeout = 120000, type = "oneshot" })
end

function M.begin(runtime_id)
	assert(not transaction, "Browser restore already in progress")
	require("sessions").state(runtime_id) -- Validate before arming any rules.
	local current = { runtime = runtime_id, rules = {}, tokens = {}, names = { "context-browser-bootstrap" } }
	transaction = current
	current.rules[1] = hl.window_rule({
		name = "context-browser-bootstrap",
		match = { initial_class = bootstrap_class },
		workspace = stage .. " silent",
		float = true,
		no_initial_focus = true,
		no_focus = true,
		no_anim = true,
		opacity = "0.0 override",
	})
	rule_owners[current.names[1]] = current
	watchdog(current)
end

function M.arm(runtime_id, slot, token)
	local current = assert(transaction, "No browser restore in progress")
	assert(current.runtime == runtime_id, "Browser restore runtime changed")
	assert(type(slot) == "number" and slot % 1 == 0 and slot >= 1, "Invalid browser restore slot")
	assert(
		type(token) == "string" and token:match("^context%-window%-[0-9a-f%-]+$") and #token == 51,
		"Invalid browser token"
	)
	assert(not current.tokens[slot], "Browser restore slot already armed")
	current.tokens[slot] = token
	-- Pool names are reused across transactions. Python serializes browser restore
	-- coordinators, so neither rules nor their regexes grow once per reopen.
	local name = "context-browser-window-" .. slot
	current.names[#current.names + 1] = name
	current.rules[#current.rules + 1] = hl.window_rule({
		name = name,
		match = { initial_class = "^(chromium|chromium-browser)$", initial_title = "^" .. token .. "( - .*)?$" },
		workspace = stage .. " silent",
		float = true,
		no_initial_focus = true,
		no_focus = true,
		no_anim = true,
		opacity = "0.0 override",
	})
	rule_owners[name] = current
	watchdog(current)
end

function M.commit(runtime_id, placements)
	local current = assert(transaction, "No browser restore in progress")
	assert(current.runtime == runtime_id, "Browser restore runtime changed")
	-- One compositor evaluation: no frame can show intermediate moves, floating
	-- insertions, or swapped tile identities. Reveal only after final placement.
	local no_warps = hl.get_config("cursor.no_warps")
	hl.config({ cursor = { no_warps = true } })
	local ok, err = pcall(function()
		local terminals = require("context-terminals")
		for _, placement in ipairs(placements) do
			terminals.place(runtime_id, placement)
		end
		terminals.reorder(placements)
	end)
	hl.config({ cursor = { no_warps = no_warps } })
	clear(current, not ok)
	assert(ok, err)
end

function M.abort(runtime_id)
	if transaction and transaction.runtime == runtime_id then
		clear(transaction, true)
	end
end

return M
