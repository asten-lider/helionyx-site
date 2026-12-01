const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../assets/analytics.js'), 'utf8');
const productsText = fs.readFileSync(path.join(__dirname, '../assets/products.js'), 'utf8');
const products = JSON.parse(productsText.match(/window\.HELIONYX_PRODUCTS\s*=\s*(\[.*?\]);/s)[1]);
function setup(value, options = {}) {
  const scripts = [], events = {}, elements = [], storage = {};
  if (value) storage['helionyx-analytics-consent-v1'] = JSON.stringify({version:1,value,time:Date.now()});
  const element = () => ({hidden:false, handlers:{}, appendChild(e){elements.push(e);},setAttribute(){},addEventListener(n,f){this.handlers[n]=f;},focus(){},querySelector(s){return this.children[s] ||= element();},children:{}});
  const head = element(), body = element();
  head.appendChild = e => { if(e.src) scripts.push(e); };
  const document = {readyState:'complete', head, body, createElement:element, addEventListener(n,f){events[n]=f;},querySelector(s){return s.startsWith('script[src') ? scripts.find(e=>e.src.startsWith('https://mc.yandex.ru/metrika/tag.js')) : null;},querySelectorAll(){return [];} };
  const location = {pathname: options.pathname || '/products/dyson-v7/', search:'?email=private@example.org&token=secret',hash:'#phone',origin:'https://helionyx.pro',href:'https://helionyx.pro/products/dyson-v7/?email=private@example.org',reload(){this.reloaded=true;}};
  const localStorage = {getItem(k){if(options.blocked) throw Error('blocked');return storage[k] || null;},setItem(k,v){if(options.blocked)throw Error('blocked');storage[k]=v;}};
  const context = {window:{HELIONYX_PRODUCTS:products},document,location,localStorage,Date,URL,Set};
  vm.createContext(context); vm.runInContext(source,context);
  const api = context.window.HELIONYX_ANALYTICS;
  const banner = elements.find(e=>e.className==='analytics-consent');
  return {context,api,banner,scripts,events,storage};
}
for (const choice of [null,'denied']) {
  const t=setup(choice);
  t.api.ecommerce('add','dyson-v7',1);t.api.goal('phone_click');
  assert.equal(t.scripts.length,0);assert.equal(t.context.window.dataLayer,undefined);
}
const t=setup('granted');
assert.equal(t.scripts.length,1);
assert.equal(t.context.window.dataLayer.length,1);
assert.ok(t.context.window.dataLayer[0].ecommerce.detail);
vm.runInContext(source,t.context);assert.equal(t.scripts.length,1);
t.api.ecommerce('add','dyson-v7',2);t.api.ecommerce('remove','dyson-v7',1);
assert.equal(t.context.window.dataLayer[1].ecommerce.add.products[0].quantity,2);
assert.equal(t.context.window.dataLayer[2].ecommerce.remove.products[0].quantity,1);
const length=t.context.window.dataLayer.length;
t.api.ecommerce('purchase','dyson-v7',1);t.api.ecommerce('add','private@example.org',1);
assert.equal(t.context.window.dataLayer.length,length); // No inferred purchase or arbitrary caller fields.
t.api.goal('battery_search',{count:3,query:'private@example.org',email:'private@example.org',phone:'79999999999'});
t.api.goal('shipping_selected',{method:'pvz',address:'Secret Street'});
const sent=JSON.stringify({layer:t.context.window.dataLayer,calls:t.context.window.ym.a});
for(const pii of ['private@example.org','79999999999','Secret Street','?email=','token=secret','#phone']) assert.ok(!sent.includes(pii),pii);
const init=Array.from(t.context.window.ym.a[0])[2];
assert.equal(init.webvisor,false);assert.equal(init.trackLinks,false);assert.equal(init.sendTitle,false);assert.equal(init.defer,true);
t.banner.querySelector('[data-analytics-reject]').handlers.click();
assert.ok(t.context.location.reloaded);assert.equal(t.context.window.dataLayer.length,0);
assert.equal(t.api.consent(),'denied');
const blocked=setup(null,{blocked:true});blocked.banner.querySelector('[data-analytics-accept]').handlers.click();
assert.equal(blocked.scripts.length,1);
const admin=setup('granted',{pathname:'/admin/'});assert.equal(admin.scripts.length,0);
const failure=setup('granted');failure.context.window.dataLayer.push=()=>{throw Error('tracker failure');};
assert.doesNotThrow(()=>failure.api.goal('payment_redirect'));
assert.doesNotThrow(()=>failure.api.ecommerce('add','dyson-v7',1));
for(const p of products){const detail=setup('granted',{pathname:'/products/'+p.slug+'/'});assert.equal(detail.context.window.dataLayer[0].ecommerce.detail.products[0].id,p.slug);}
console.log('Analytics consent, idempotence, ecommerce, withdrawal and PII allowlist: PASS');

for(const route of ["/about/","/compatibility/","/documents/"]){const t=setup("granted",{pathname:route});assert.equal(t.context.window.ym.a[0][2].url,"https://helionyx.pro"+route);assert.equal(setup(null,{pathname:route}).scripts.length,0);}
