-- Appliance presentation only. Monitor loading and startup belong to the core.
hl.config({
	general = { gaps_out = 0, border_size = 0 },
	decoration = {
		rounding = 16,
		blur = { enabled = true, size = 3, passes = 2, special = true, vibrancy = 0.1696 },
	},
})
hl.workspace_rule({ workspace = "", blur = true })
hl.layer_rule({ name = "instant-blackout", match = { namespace = "^legion-blackout$" }, no_anim = true })
