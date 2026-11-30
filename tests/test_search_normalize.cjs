const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../assets/site.js'), 'utf8');
const context = { window: {} };
vm.runInNewContext(source.split('\n(function () {')[0], context);
const { matches } = context.window.HELIONYX_SEARCH;
for (const [text, query] of [
  ['Samsung Jet 60 VCA-SBT60', 'самсунг джет 60'],
  ['Dyson V7 SV11', 'дайсон v7'],
  ['Xiaomi Vacuum-Mop 2 Lite', 'сяоми mop-2 лайт'],
  ['Dreame D9 F9', 'дрими d9'],
  ['Roborock S5', 'роборок s5'],
  ['VCA-SBT90', 'vca sbt90'],
  ['Dyson V7', 'v7 dyson']
]) assert.ok(matches(text, query), query);
assert.equal(matches('Dyson V7', 'Dyson V11'), false);
assert.equal(matches('Samsung Jet 60', 'Jet 90'), false);
assert.equal(matches('Dyson V7', '   '), true);
console.log('Search normalization: 10 cases passed');
