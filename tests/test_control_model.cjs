const assert=require('node:assert/strict');const m=require('../admin/control-model.js');
const rows=[{sku:'BATJET60',name:'Samsung Jet 60',in_published_yml:true,review_notes:['warranty']},{sku:'BATLFP12100',name:'LiFePO4',in_published_yml:false,review_notes:[]}];
assert.equal(m.selectProducts(rows,'jet','all').length,1);assert.equal(m.selectProducts(rows,'','missing')[0].sku,'BATLFP12100');assert.equal(m.selectProducts(rows,'','review').length,1);assert.equal(m.selectProducts(rows,'missing','all').length,0);
const orders=[{status:'paid',amount:4490,created_at:'2026-11-30T21:00:00Z'},{status:'pending',amount:100,created_at:'2026-12-01T12:00:00Z'},{status:'refunded',amount:3190,created_at:'2026-12-01T12:00:00Z'},{status:'paid',amount:99,created_at:'2026-12-01T21:00:00Z'}];
let s=m.periodSummary(orders,'2026-12-01','2026-12-01');assert.deepEqual(s,{count:3,paidCount:1,paidSampleAmount:4490,refundStatuses:1});
for(const [a,b] of [['','2026-12-01'],['2026-12-02','2026-12-01'],['2026-02-30','2026-03-02']])assert.throws(()=>m.periodSummary(orders,a,b));
assert.equal(m.periodSummary([{status:'paid',amount:null,created_at:'2026-12-01T00:00:00Z'}],'2026-12-01','2026-12-01').paidSampleAmount,null);
console.log('Control model: product filters, MSK period boundaries, refund statuses, invalid dates and unknown amounts PASS');
