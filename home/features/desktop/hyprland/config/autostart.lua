local features = require("desktop-features")

hl.on("hyprland.start", function()
	hl.exec_cmd("finish-boot-splash")
	if features.appliance then
		hl.exec_cmd("session-env-sync")
		hl.exec_cmd("hyprpaper")
		hl.exec_cmd("qs -d -n")
		return
	end
	hl.exec_cmd("xset r rate 190 50")
	hl.exec_cmd("hyprctl setcursor $cursor_theme $cursor_size")
	-- Refreshes the systemd/D-Bus copies of WAYLAND_DISPLAY and friends before
	-- starting the services that need the current compositor's sockets.
	local services = "session-env-sync tailscale-tray.service"
	if features.contexts then
		services = services .. " desktop-contexts.service context-shutdown-barrier.service"
	end
	hl.exec_cmd(services)
	hl.exec_cmd("if systemctl --user cat circadian.service >/dev/null 2>&1; then session-env-sync circadian.service; else hyprsunset; fi")
	hl.exec_cmd("if command -v office-display >/dev/null 2>&1; then session-env-sync office-display.service office-hypridle.service; else hypridle; fi")
	hl.exec_cmd("hyprpaper")

	-- NOT REPRODUCIBLE: hyprlogd and timeline-hyprfocusd-snitch are installed by
	-- hand with `cargo install` into ~/.cargo/bin, so they only run where that
	-- has been done. Deliberate for now; hyprlog is being rewritten and will be
	-- packaged in packages/ when it is.
	if features.development then
		hl.exec_cmd("hyprlogd snitch")
		hl.exec_cmd("timeline-hyprfocusd-snitch")
	end


	-- Low-battery warnings are a systemd user timer now, on laptops only.
	-- See features/hardware/battery.

	hl.exec_cmd("qs -d -n")
	hl.exec_cmd("vicinae-with-glass server")
	if features.personal then
		hl.exec_cmd("kdeconnect-indicator")
		hl.exec_cmd("handy --start-hidden")
		hl.exec_cmd("mailspring-after-tray")
	end
end)
