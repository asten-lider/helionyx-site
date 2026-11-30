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

const catalog=fs.readFileSync(path.join(__dirname,'../catalog/index.html'),'utf8');
const cards=[...catalog.matchAll(/<article\b([^>]*)>([\s\S]*?)<\/article>/g)].filter(m=>m[1].includes('product-card')).map(m=>({search:(m[1].match(/data-search="([^"]*)"/)||[])[1]||'',slug:(m[2].match(/products\/([^/]+)\//)||[])[1]}));
assert.equal(cards.length,19);
const records=fs.readdirSync(path.join(__dirname,'../deploy')).filter(n=>/^helionyx-batteries-[1-4]\.json$/.test(n)).flatMap(n=>JSON.parse(fs.readFileSync(path.join(__dirname,'../deploy',n),'utf8')).records);
let cases=0;
for(const r of records){
 const card=cards.find(c=>c.slug===r.slug);assert.ok(card,r.slug);
 for(const q of [r.site_sku,r.source_model,...r.compatible_devices,...r.compatible_codes,...r.compatible_part_no]) {assert.ok(matches(card.search,q),r.slug+': '+q);cases++;}
}
for(const slug of ['batlfp12100','batlfp12100h']) assert.ok(matches(cards.find(c=>c.slug===slug).search,slug));
console.log('All 19 catalog products and '+cases+' authoritative compatibility/SKU queries: PASS');

assert.equal(matches("Samsung Jet 75 / 90 6500 INR18650", "самсунг джет 60"), false);
