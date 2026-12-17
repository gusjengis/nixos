local vars = require("platform-variables")
local features = require("desktop-features")
local sessions = features.contexts and require("sessions") or nil
local home = os.getenv("HOME")
local repo = os.getenv("NIXOS_CONFIG_ROOT") or "/etc/nixos"
local register_bind = features.rdp_keymap and require("rdp-keybinds").bind or hl.bind

local function bind(keys, dispatcher, description, flags)
	flags = flags or {}
	flags.description = description
	register_bind(keys, dispatcher, flags)
end

local function preserve_quickshell_focus(command)
	return "qs ipc call focusGuard suspend; " .. command .. "; qs ipc call focusGuard resume"
end

-- bind("SUPER + SPACE", hl.dsp.exec_cmd("qs ipc call launcher toggle"), "App Launcher")
bind("SUPER + SPACE", hl.dsp.exec_cmd(features.remoteLauncher and "conference-remotes" or "vicinae toggle"), "App Launcher")
bind("SUPER + CTRL + SPACE", hl.dsp.exec_cmd(features.remoteLauncher and "conference-remotes" or "qs ipc call launcher remote"), "Remote Launcher")
bind("SUPER + SHIFT + T", hl.dsp.exec_cmd("qs ipc call launcher tools"), "Tools Launcher")
bind("SUPER + Q", hl.dsp.exec_cmd(vars.terminal), "Launch Terminal")
bind("SUPER + B", hl.dsp.exec_cmd(vars.browser), "Launch Browser")
if features.contexts then
	bind("SUPER + Z", hl.dsp.exec_cmd("qs ipc call sessions toggle"), "Open Desktop Sessions")
	bind("SUPER + SHIFT + Z", hl.dsp.exec_cmd("qs ipc call sessions dispensary"), "Session Dispensary")
	bind("SUPER + CTRL + SHIFT + Z", function()
		local window = hl.get_active_window()
		if window and window.address:match("^0x%x+$") then
			hl.exec_cmd("qs ipc call sessions moveWindow " .. window.address)
		end
	end, "Move Window to Context and Follow")
	bind("SUPER + CTRL + grave", function()
		sessions.previous()
	end, "Previous Desktop Session")
end
bind("ALT + F4", hl.dsp.window.close(), "Close Program")
bind("SUPER + F11", function()
	local window = hl.get_active_window()
	if window and window.fullscreen == 1 and window.fullscreen_client == 2 then
		hl.dispatch(hl.dsp.window.fullscreen_state({
			internal = 0,
			client = 0,
			action = "set",
			window = "address:" .. window.address,
		}))
	else
		hl.dispatch(hl.dsp.window.fullscreen())
	end
end, "Fullscreen")
bind("SUPER + F", hl.dsp.exec_cmd(features.contexts and "contextctl files" or vars.fileManager), "Launch File Manager")
bind("SUPER + SHIFT + F", hl.dsp.exec_cmd(features.contexts and "contextctl files --session-directory" or vars.fileManager), "Open Session Directory")
bind("SUPER + V", hl.dsp.window.float(), "Toggle Floating")
bind("SUPER + W", hl.dsp.exec_cmd("qs ipc call wallpaper toggle"), "Wallpaper Picker")
bind("SUPER + R", hl.dsp.exec_cmd("qs ipc call bar toggle"), "Toggle Status Bar")
if features.contexts then
	bind("SUPER + SHIFT + K", hl.dsp.global("quickshell:contextWork"), "Hold to Show Context Work Widget")
	hl.bind("K", hl.dsp.global("quickshell:contextWork"), { release = true, ignore_mods = true, non_consuming = true })
	-- End the hold even when a modifier is released before K. Protocol events
	-- preserve press/release order without spawning competing IPC processes.
	for _, key in ipairs({ "Super_L", "Super_R", "Shift_L", "Shift_R" }) do
		hl.bind(key, hl.dsp.global("quickshell:contextWork"), { release = true, ignore_mods = true, non_consuming = true })
	end
end
bind("SUPER + J", hl.dsp.layout("togglesplit"), "Rotate Split")

-- Every dictation release also tells the capture popup recording has stopped
-- (a no-op when it is closed), so letting go of CTRL before the key still
-- completes a capture.
if features.personal then
	local stop_dictation = "handy --toggle-transcription; qs ipc call capture released"

	bind("code:202", hl.dsp.exec_cmd("handy --toggle-transcription"), "Dictate")
	hl.bind("code:202", hl.dsp.exec_cmd(stop_dictation), { release = true })
	-- Hold to dictate into the originating context's notebook.
	bind(
		"CTRL + code:202",
		hl.dsp.exec_cmd("qs ipc call capture open & handy --toggle-transcription"),
		"Dictate to Obsidian"
	)
	hl.bind("CTRL + code:202", hl.dsp.exec_cmd(stop_dictation), { release = true })
	if features.haAssist then
		bind("SHIFT + code:202", hl.dsp.exec_cmd("ha-assist start"), "Talk to Home Assistant")
		hl.bind("SHIFT + code:202", hl.dsp.exec_cmd("ha-assist stop"), { release = true })
	end
	bind("XF86AudioMicMute", hl.dsp.exec_cmd("handy --toggle-transcription"), "Dictate")
	hl.bind("XF86AudioMicMute", hl.dsp.exec_cmd("handy --toggle-transcription"), { release = true })
end

bind(
	"SUPER + SHIFT + S",
	hl.dsp.exec_cmd(preserve_quickshell_focus("take-screenshot output " .. home .. "/Pictures/Screenshots")),
	"Screenshot"
)
bind(
	"SUPER + SHIFT + A",
	hl.dsp.exec_cmd(preserve_quickshell_focus("take-screenshot region " .. home .. "/Pictures/Screenshots")),
	"Screenshot Area"
)
bind(
	"SUPER + SHIFT + W",
	hl.dsp.exec_cmd(preserve_quickshell_focus("take-screenshot window " .. home .. "/Pictures/Screenshots")),
	"Screenshot Window"
)

for _, direction in ipairs({ "left", "right", "up", "down" }) do
	bind(
		"SUPER + " .. direction,
		hl.dsp.focus({ direction = direction }),
		"Focus " .. direction:gsub("^%l", string.upper)
	)
end

for _, direction in ipairs({ "left", "right", "up", "down" }) do
	bind(
		"SUPER + SHIFT + " .. direction,
		hl.dsp.window.swap({ direction = direction }),
		"Swap Window " .. direction:gsub("^%l", string.upper)
	)
end

register_bind("SUPER + SHIFT + P", hl.dsp.window.pin({ action = "enable" }))

for workspace = 1, 10 do
	local key = workspace % 10
	bind("SUPER + " .. key, function()
		if features.contexts then
			sessions.select_workspace(workspace)
		else
			hl.get_active_monitor():set_workspace(tostring(workspace))
		end
	end, "Workspace " .. workspace)
	bind("SUPER + SHIFT + " .. key, function()
		if features.contexts then
			sessions.move_window(workspace)
		else
			hl.dispatch(hl.dsp.window.move({ workspace = tostring(workspace) }))
		end
	end, "Move to Workspace " .. workspace)
end

-- logind performs bounded best-effort checkpointing for reboot/poweroff.
-- Compositor exit has no logind phase, so use the bounded exit helper.
bind(
	"SUPER + CTRL + ALT + SHIFT + E",
	hl.dsp.exec_cmd(
		features.contexts and "context-session-exit" or "hyprctl dispatch exit"
	),
	"Exit Hyprland"
)
bind(
	"SUPER + CTRL + ALT + SHIFT + S",
	hl.dsp.exec_cmd("systemctl poweroff"),
	"Shutdown"
)
bind("SUPER + CTRL + ALT + SHIFT + R", hl.dsp.exec_cmd("systemctl reboot"), "Restart")

bind("SUPER + mouse:272", hl.dsp.window.drag(), "Move Window", { mouse = true })
bind("SUPER + mouse:273", hl.dsp.window.resize(), "Resize Window", { mouse = true })

bind(
	"XF86AudioRaiseVolume",
	hl.dsp.exec_cmd("wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+"),
	"Hidden",
	{ locked = true, repeating = true }
)
bind(
	"XF86AudioLowerVolume",
	hl.dsp.exec_cmd("wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-"),
	"Hidden",
	{ locked = true, repeating = true }
)
bind(
	"XF86AudioMute",
	hl.dsp.exec_cmd("wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle"),
	"Hidden",
	{ locked = true, repeating = true }
)
bind("XF86AudioNext", hl.dsp.exec_cmd("playerctl next"), "Hidden", { locked = true })
bind("XF86AudioPause", hl.dsp.exec_cmd("playerctl play-pause"), "Hidden", { locked = true })
bind("XF86AudioPlay", hl.dsp.exec_cmd("playerctl play-pause"), "Hidden", { locked = true })
bind("XF86AudioPrev", hl.dsp.exec_cmd("playerctl previous"), "Hidden", { locked = true })

bind(
	"SUPER + H",
	hl.dsp.exec_cmd(
		"pkill wl-kbptr || ("
			.. preserve_quickshell_focus("wl-kbptr -c " .. repo .. "/home/features/desktop/cursor/wl-kbptr.conf")
			.. ")"
	),
	"Hop"
)

hl.window_rule({
	name = "suppress-maximize-events",
	match = { class = ".*" },
	suppress_event = "maximize",
})

hl.window_rule({
	name = "fix-xwayland-drags",
	match = {
		class = "^$",
		title = "^$",
		xwayland = true,
		float = true,
		fullscreen = false,
		pin = false,
	},
	no_focus = true,
})

hl.window_rule({
	name = "hide-xwayland-video-bridge",
	match = { class = "^(xwaylandvideobridge)$" },
	opacity = "0.0 override",
	no_anim = true,
	no_initial_focus = true,
	max_size = { 1, 1 },
	no_blur = true,
	no_focus = true,
})

hl.window_rule({
	name = "move-hyprland-run",
	match = { class = "hyprland-run" },
	move = "20 monitor_h-120",
	float = true,
})
