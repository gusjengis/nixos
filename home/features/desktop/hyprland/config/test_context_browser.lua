local directory = assert(arg[0]:match("^(.*[/])"))
package.path = directory .. "?.lua;" .. package.path
local rules, timers, windows, calls = {}, {}, {}, {}
local fail
local no_warps = false
package.loaded.sessions = { state = function(id) assert(id == "s1", "bad runtime"); return {} end }
package.loaded["context-terminals"] = {
 place = function(id, placement)
  calls[#calls + 1] = "place:" .. placement.address
  if fail then error("placement failed") end
 end,
 reorder = function() calls[#calls + 1] = "reorder" end,
}
hl = {
 get_config = function() return no_warps end,
 config = function(value) no_warps = value.cursor.no_warps end,
 window_rule = function(config)
  local rule = rules[config.name] or { config = {}, enabled = true }
  for key, value in pairs(config) do rule.config[key] = value end
  rule.enabled = true
  function rule:set_enabled(value) self.enabled = value end
  rules[config.name] = rule
  return rule
 end,
 timer = function(callback) timers[#timers + 1] = callback end,
 get_windows = function() return windows end,
 dispatch = function(op) calls[#calls + 1] = "close:" .. op.window; return { ok = true } end,
 dsp = { window = { close = function(args) return args end } },
}
local module = require("context-browser")
local token = "context-window-11111111-1111-1111-1111-111111111111"
module.begin("s1")
module.arm("s1", 1, token)
local rule = rules["context-browser-window-1"].config
assert(rule.match.initial_title == "^" .. token .. "( - .*)?$")
assert(rule.match.initial_class == "^(chromium|chromium-browser)$")
assert(rule.workspace == "special:context-browser-restore silent")
assert(rule.no_focus and rule.no_initial_focus and rule.no_anim and rule.float)
assert(rule.opacity == "0.0 override")
local ok = pcall(module.begin, "s1")
assert(not ok, "Overlapping transactions must not replace rules")
module.commit("s1", { { address = "one" }, { address = "two" } })
assert(not no_warps, "Cursor policy must be restored")
assert(table.concat(calls, ",") == "place:one,place:two,reorder")
assert(rules["context-browser-window-1"].config.opacity == "1.0 override")
assert(rules["context-browser-window-1"].enabled, "No-animation rule must survive first render tick")
timers[#timers]() -- bounded post-reveal animation cleanup
for _, item in pairs(rules) do assert(not item.enabled) end

-- Abort/timeout only closes fresh restore windows still hidden on staging.
module.begin("s1")
module.arm("s1", 1, token)
windows = {
 { address = "staged", class = "chromium", initial_title = token .. " - Chromium", workspace = { name = "special:context-browser-restore" } },
 { address = "user", class = "chromium", initial_title = "User", workspace = { name = "special:context-browser-restore" } },
 { address = "completed", class = "chromium", initial_title = token, workspace = { name = "normal" } },
}
calls = {}
timers[#timers]()
assert(table.concat(calls, ",") == "close:address:staged")
for _, item in pairs(rules) do assert(not item.enabled) end
module.abort("s1") -- idempotent

module.begin("s1")
module.arm("s1", 1, token)
fail = true
ok = pcall(module.commit, "s1", { { address = "one" } })
assert(not ok)
assert(not no_warps, "Failure must restore cursor policy")
for _, item in pairs(rules) do assert(not item.enabled) end
module.begin("s1") -- failed commit released transaction
module.abort("s1")
fail = false
module.begin("s1")
module.arm("s1", 1, token)
module.commit("s1", { { address = "one" } })
local old_release = timers[#timers]
module.begin("s1")
module.arm("s1", 1, token)
old_release()
assert(rules["context-browser-window-1"].enabled, "Old cleanup must not disable reused rules")
module.abort("s1")
print("browser routing, atomic commit, scoped cleanup and timeout tests passed")
