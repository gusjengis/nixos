hl.monitor({
	output = "HDMI-A-1",
	mode = "3840x2160@60.0",
	position = "0x0",
	scale = 1.6,

	bitdepth = 10,
	cm = "hdr",
	sdr_max_luminance = 350,
	sdr_min_luminance = 0,
})

hl.monitor({
	output = "eDP-1",
	mode = "1920x1080@143.99899",
	scale = 1.0,
	transform = 0,
	position = "0x2160",
})
