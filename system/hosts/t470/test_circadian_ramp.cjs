// Emits fixtures for the isolated HA/installed-AL comparison; no live state changes.
const assert = require('node:assert/strict');
const {model, whiteRGB, parameters, clock} = require('./circadian-light-card');
const {automation, valid, phase, rampWindow, morningAutomation} = require('./circadian');
const base = {wake:27000,sleep:82800,morning_ramp:30,sunset_lead:180,transition:60,
  golden:60,dawn:30,dusk:60,lamp_level:65,ceiling_day:100,ceiling_night:1,white_day:5500,white_night:2000};
const fixtures = [];
for (const wake of [27000, 600, 72000]) {
  for (const ramp of [0, 5, 30, 120]) {
    const p = {...base, wake, sleep:(wake+55800)%86400, morning_ramp:ramp};
    for (const lamps of [false,true]) {
      const curve = model(p, lamps);
      const times = new Set(Array.from({length:288}, (_,i) => i*300));
      for (const t of [curve.rampStart, curve.wake, curve.noon, curve.sunset])
        for (const d of [-1,0,1]) times.add(((t+d)%86400+86400)%86400);
      fixtures.push({p, lamps, samples:[...times].map(curve.sample)});
      assert.equal(curve.sample(wake + 1).brightness, lamps ? 65 : 100);
      assert.equal(curve.sample(wake).kelvin, 5500);
      if (ramp) assert.equal(curve.sample(curve.rampStart).brightness, 1);
    }
  }
}
assert.throws(() => model({...base, sleep:base.wake}), /Schedule not applied/);
assert.throws(() => model({...base, white_day:1000}), /Schedule not applied/);
assert.throws(() => model(parameters({})), /Schedule unavailable/);
assert.notEqual(whiteRGB(2000), whiteRGB(5500));
assert.notEqual(whiteRGB(5500,1), whiteRGB(5500,100));
assert.equal(whiteRGB(5500,0), 'rgb(0,0,0)');
assert.equal(clock(0), '12:00 AM');
assert.equal(clock(43200), '12:00 PM');
assert.equal(clock(48600), '1:30 PM');
assert.equal(clock(86400), '12:00 AM');
assert.equal(morningAutomation.actions.at(-1).target.entity_id, 'light.bedroom');
console.log(JSON.stringify({fixtures, automation, valid, phase, rampWindow}));
