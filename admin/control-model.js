(function(root){
 'use strict';
 function selectProducts(rows,query,mode){
  const q=String(query||'').toLocaleLowerCase('ru');
  return rows.filter(p=>(!q||(p.sku+' '+p.name).toLocaleLowerCase('ru').includes(q))&&(!mode||mode==='all'||mode==='feed'&&p.in_published_yml||mode==='missing'&&!p.in_published_yml||mode==='review'&&p.review_notes.length));
 }
 function periodSummary(rows,from,to){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(from)||!/^\d{4}-\d{2}-\d{2}$/.test(to))throw Error('Укажите обе даты.');
  if([from,to].some(d=>!Number.isFinite(Date.parse(d+'T00:00:00Z'))||new Date(d+'T00:00:00Z').toISOString().slice(0,10)!==d))throw Error('Некорректная дата.');
  const start=Date.parse(from+'T00:00:00+03:00'),end=Date.parse(to+'T00:00:00+03:00')+86400000;
  if(!Number.isFinite(start)||!Number.isFinite(end)||end<=start)throw Error('Проверьте границы периода.');
  const selected=rows.filter(o=>{const time=Date.parse(o.created_at);return Number.isFinite(time)&&time>=start&&time<end;});
  const paid=selected.filter(o=>['paid','fulfilled'].includes(o.status));
  const valid=paid.every(o=>Number.isFinite(o.amount)&&o.amount>=0);
  return {count:selected.length,paidCount:paid.length,paidSampleAmount:valid?paid.reduce((sum,o)=>sum+o.amount,0):null,refundStatuses:selected.filter(o=>['refunded','partially_refunded'].includes(o.status)).length};
 }
 const api={selectProducts,periodSummary};if(typeof module==='object'&&module.exports)module.exports=api;else root.HELIONYX_CONTROL_MODEL=api;
})(typeof window==='undefined'?globalThis:window);
