const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

let Card;
vm.runInNewContext(fs.readFileSync(`${__dirname}/card.js`, 'utf8'), {
  HTMLElement: class {},
  customElements: {define: (_, card) => { Card = card; }},
  window: {},
});
const format = value => Card.prototype.time(value);
const options = {year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'};
for (const value of ['2026-12-16T20:30:00Z', '2026-12-17T20:30:00Z', '2025-12-17T20:30:00Z']) {
  assert.equal(format(value), new Date(value).toLocaleString([], options));
}
assert.notEqual(format('2026-12-16T20:30:00Z'), format('2026-12-17T20:30:00Z'));
assert.notEqual(format('2025-12-17T20:30:00Z'), format('2026-12-17T20:30:00Z'));
assert.equal(format(undefined), '');
console.log('PASS: local date, year, and time; different days remain distinguishable.');
