local cursorTheme = "macOS"
local cursorSize = "24"

hl.env("HYPRCURSOR_THEME", cursorTheme)
hl.env("HYPRCURSOR_SIZE", cursorSize)
hl.env("XCURSOR_THEME", cursorTheme)
hl.env("XCURSOR_SIZE", cursorSize)
hl.env("GTK_THEME", "Adwaita:dark")

hl.config({
	general = {
		gaps_in = 5,
		gaps_out = 0,
		-- Inner gray hairline; borders-plus-plus supplies the outer black pixel.
		border_size = 1,
		col = {
			active_border = "rgba(404040ff)",
			inactive_border = "rgba(404040ff)",
		},
		resize_on_border = false,
		-- Permit asynchronous presentation when a fullscreen app requests it.
		allow_tearing = true,
		layout = "dwindle",
	},
	decoration = {
		rounding = 16,
		rounding_power = 2,
		active_opacity = 1.0,
		inactive_opacity = 1.0,
		shadow = {
			enabled = true,
			range = 4,
			render_power = 3,
			color = "rgba(1a1a1aee)",
		},
		blur = {
			enabled = true,
			size = 3,
			passes = 2,
			special = true,
			vibrancy = 0.1696,
		},
		dim_special = 0.0,
	},
	animations = {
		enabled = true,
	},
})

hl.workspace_rule({ workspace = "", blur = true })
hl.window_rule({
	name = "pin-no-workspace-blur",
	match = { pin = true },
	workspace_blur = false,
})

-- Match the glass shader's circular contour and Finder's dark hairline.
hl.window_rule({
	name = "strata-finder-window",
	match = { class = "^io.github.lgse.Strata$" },
	-- Single-instance activation creates windows in the old process. Ignore its
	-- persistent launch token so each file-manager window opens where invoked.
	workspace = "unset",
	rounding = 21,
	rounding_power = 2,
})

-- URL routing explicitly focuses the current context's browser. Chromium's
-- global singleton activation must never pull us into another context.
hl.window_rule({
	name = "chromium-focus-on-activate",
	match = { class = "^(chromium|chromium-browser)$" },
	focus_on_activate = not require("desktop-features").contexts,
})

-- Overwatch opts into low-latency tearing; ordinary windows stay synchronized.
hl.window_rule({
	name = "overwatch-immediate",
	match = { class = "^(steam_app_2357570|[Oo]verwatch[.]exe)$" },
	immediate = true,
})

hl.curve("easeOutQuint", { type = "bezier", points = { { 0.23, 1 }, { 0.32, 1 } } })
hl.curve("easeInOutCubic", { type = "bezier", points = { { 0.65, 0.05 }, { 0.36, 1 } } })
hl.curve("linear", { type = "bezier", points = { { 0, 0 }, { 1, 1 } } })
hl.curve("almostLinear", { type = "bezier", points = { { 0.5, 0.5 }, { 0.75, 1 } } })
hl.curve("quick", { type = "bezier", points = { { 0.15, 0 }, { 0.1, 1 } } })

hl.animation({ leaf = "global", enabled = true, speed = 10, bezier = "default" })
hl.animation({ leaf = "border", enabled = true, speed = 5.39, bezier = "easeOutQuint" })
hl.animation({ leaf = "windows", enabled = true, speed = 5, bezier = "easeOutQuint" })
hl.animation({ leaf = "windowsMove", enabled = true, speed = 5, bezier = "easeOutQuint" })
hl.animation({ leaf = "windowsIn", enabled = true, speed = 5, bezier = "easeOutQuint", style = "popin 87%" })
hl.animation({ leaf = "windowsOut", enabled = true, speed = 5, bezier = "easeOutQuint", style = "popin 87%" })
hl.animation({ leaf = "fadeIn", enabled = true, speed = 1.73, bezier = "almostLinear" })
hl.animation({ leaf = "fadeOut", enabled = true, speed = 1.46, bezier = "almostLinear" })
hl.animation({ leaf = "fade", enabled = true, speed = 3.03, bezier = "quick" })
hl.animation({ leaf = "layers", enabled = true, speed = 3.81, bezier = "easeOutQuint" })
hl.animation({ leaf = "layersIn", enabled = true, speed = 1.21, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "layersOut", enabled = true, speed = 1.94, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "fadeLayersIn", enabled = true, speed = 1.79, bezier = "almostLinear" })
hl.animation({ leaf = "fadeLayersOut", enabled = true, speed = 1.39, bezier = "almostLinear" })
hl.animation({ leaf = "workspaces", enabled = true, speed = 1.94, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "workspacesIn", enabled = true, speed = 1.21, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "workspacesOut", enabled = true, speed = 1.94, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "specialWorkspace", enabled = true, speed = 1.94, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "specialWorkspaceIn", enabled = true, speed = 1.21, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "specialWorkspaceOut", enabled = true, speed = 1.94, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "zoomFactor", enabled = true, speed = 7, bezier = "quick" })

hl.layer_rule({
	name = "wallpaper-overlay-fade",
	match = { namespace = "^quickshell-wallpaper-overlay$" },
	animation = "fade",
})

hl.layer_rule({
	name = "quickshell-popup-blur",
	match = { namespace = "^quickshell-bar$" },
	blur_popups = true,
	ignore_alpha = 0.2,
})

hl.layer_rule({
	name = "quickshell-dropdown-no-animation",
	match = { namespace = "^quickshell-(menu|panel|inbox|cc-.*|notification-card|dock-menu(-end)?)$" },
	no_anim = true,
})

-- Dock labels disappear/reappear at each icon; never tween a shared surface.
hl.layer_rule({
	name = "quickshell-dock-tooltip-no-animation",
	match = { namespace = "^quickshell-dock-tip$" },
	no_anim = true,
})

-- Notification Center cards carry their own blurred material.
hl.layer_rule({
	name = "quickshell-inbox-blur",
	match = { namespace = "^quickshell-inbox$" },
	blur = true,
	ignore_alpha = 0.2,
})

hl.layer_rule({
	name = "quickshell-scrim-no-animation",
	match = { namespace = "^quickshell-bar-scrim$" },
	no_anim = true,
})

hl.layer_rule({
	name = "quickshell-notifications-blur",
	match = { namespace = "^quickshell-notifications$" },
	blur = true,
	ignore_alpha = 0.2,
})

hl.layer_rule({
	name = "quickshell-launcher-blur",
	match = { namespace = "^quickshell-(tools-)?launcher$" },
	blur = true,
	ignore_alpha = 0.2,
})

hl.layer_rule({
	name = "vicinae-spotlight-no-animation",
	match = { namespace = "^vicinae$" },
	no_anim = true,
})

colorPickerNoAnimationRule = hl.layer_rule({
	name = "tools-launcher-no-animation",
	enabled = false,
	match = { namespace = "^quickshell-tools-launcher$" },
	no_anim = true,
})

require("glass")
require("borders")
