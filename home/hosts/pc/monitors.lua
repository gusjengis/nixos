hl.monitor({
	output = "HDMI-A-1",
	mode = "3840x2160@144.00",
	position = "0x0",
	scale = 1.0,

	bitdepth = 10,
	cm = "hdr",
	sdr_max_luminance = 350,
	sdr_min_luminance = 0,
})

require("monitor-modes").configure({
	["HDMI-A-1"] = {
		enabled = true,
		margins = { top = 200, right = 747, bottom = 200, left = 747 },
	},
})

hl.config({
	render = {
		cm_client_protocol = false,
	},
})

hl.window_rule({
	name = "place-mirror",
	match = { class = "mpv", title = "^Mirror$" },
	monitor = "HDMI-A-1",
	float = true,
	size = "690 517",
	move = "3119 56",
	pin = true,
})

-- Keep every normal notification/popup below the OLED protection surface.
hl.layer_rule({
	name = "office-blackout",
	match = { namespace = "^office-blackout$" },
	no_anim = true,
	-- Hyprland sorts descending, then paints forwards: lowest order is topmost.
	order = -10000,
	no_workspace_blur = true,
})
