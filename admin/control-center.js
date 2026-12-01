(function(){
 'use strict';
 const model=window.HELIONYX_CONTROL_MODEL;
 let snapshot=null,orders=null,feedState=null;
 const money=v=>v==null?'Цена уточняется':new Intl.NumberFormat('ru-RU').format(v)+' ₽';
 const $=s=>document.querySelector(s);
 const text=(selector,value)=>{$(selector).textContent=value;};
 function node(tag,value){const n=document.createElement(tag);if(value!=null)n.textContent=String(value);return n;}
 function safePath(value){
  const url=new URL(value,'https://helionyx.pro');
  if(url.origin!=='https://helionyx.pro'||!/^\/(assets|products|documents|docs)\/[a-zA-Z0-9_./-]+$/.test(url.pathname))throw Error('Недопустимая ссылка');
  return url.pathname;
 }
 function link(label,url){const a=node('a',label);a.href=safePath(url);return a;}
 function table(target,headers,rows){
  const wrap=node('div');wrap.className='control-table-wrap';wrap.tabIndex=0;wrap.setAttribute('aria-label','Таблица, прокручивается горизонтально');
  const t=node('table');t.className='control-table';const head=node('thead'),hr=node('tr');headers.forEach(h=>{const th=node('th',h);th.scope='col';hr.append(th);});head.append(hr);t.append(head);const body=node('tbody');
  rows.forEach(values=>{const tr=node('tr');values.forEach(value=>{const td=node('td');if(value instanceof Node)td.append(value);else td.textContent=String(value);tr.append(td);});body.append(tr);});t.append(body);wrap.append(t);$(target).replaceChildren(wrap);
 }
 function log(label){const ul=$('[data-control-log]');if(!ul.dataset.started){ul.replaceChildren();ul.dataset.started='true';}const li=node('li',new Date().toLocaleTimeString('ru-RU',{timeZone:'Europe/Moscow'})+' — '+label);ul.prepend(li);while(ul.children.length>20)ul.lastElementChild.remove();}
 function renderCatalog(){
  if(!snapshot)return;const rows=model.selectProducts(snapshot.products,$('[data-catalog-query]').value,$('[data-catalog-mode]').value);
  text('[data-catalog-count]','Показано товаров: '+rows.length+' из 19');
  table('[data-catalog-table]',['Товар','Цена / статус сайта','Фактическое наличие','YML','Гарантия','Документы'],rows.map(p=>{
   const product=node('div');const img=node('img');img.src=safePath(p.image);img.alt=p.name;img.loading='lazy';img.referrerPolicy='no-referrer';product.append(img,node('strong',p.sku),link(p.name,p.url));
   const price=node('div');price.append(node('strong',money(p.price_rub)),node('small',p.catalog_status));
   const stock=node('div');stock.append(node('strong','Н/Д'),node('small','Свежая проверка: Н/Д'),node('small',p.historical_stock_date?'Историческая запись: '+p.historical_stock_date:'Исторической записи склада нет'));
   const warranty=node('div',p.warranty_months?p.warranty_months+' месяцев по HTML':'Требует подтверждения');
   if(p.slug==='samsung-jet60'){const warning=node('small','На изображении 6 месяцев — на контроле');warning.className='control-warning';warranty.append(warning);}
   const docs=node('div',p.document_status);p.review_notes.forEach(note=>docs.append(node('small',note)));
   return [product,price,stock,p.in_published_yml?'В снимке':'Нет в снимке',warranty,docs];
  }));
 }
 function renderFeed(){
  if(!snapshot)return;const state=feedState||snapshot.feed,ids=new Set(state.offer_ids);
  text('[data-feed-summary]',(feedState?'Прочитанный действующий файл':'Сохранённый снимок')+': '+ids.size+' предложений. Дата файла: '+state.generated_at+'. Проверено: '+state.checked_on+'.');
  table('[data-feed-table]',['Артикул','В файле YML','Причина / контроль'],snapshot.products.map(p=>[p.sku,ids.has(p.sku)?'Да':'Нет',ids.has(p.sku)?(state.mismatches?.includes(p.sku)?'Расхождение цены или статуса с каталогом — требуется проверка':'Предложение присутствует; физический склад этим не подтверждён'):p.price_rub==null?'Нет подтверждённой цены, подготовка партии':'Есть цена в каталоге, отсутствует в файле; сверить склад и предложение']));
 }
 async function refreshFeed(){
  const button=$('[data-feed-refresh]');button.disabled=true;text('[data-feed-message]','Читаем публичный YML…');
  try{
   const response=await fetch('/helionyx-yandex.yml',{cache:'no-store',credentials:'omit',redirect:'error'});if(!response.ok)throw Error();const raw=await response.text();if(raw.length>2000000||/<!DOCTYPE/i.test(raw))throw Error();
   const xml=new DOMParser().parseFromString(raw,'application/xml');if(xml.querySelector('parsererror')||xml.documentElement.tagName!=='yml_catalog')throw Error();
   const offers=[...xml.querySelectorAll('shop > offers > offer')];if(!offers.length||offers.length>1000)throw Error();const ids=offers.map(o=>o.getAttribute('id'));if(new Set(ids).size!==ids.length)throw Error();
   const mismatches=[];offers.forEach(o=>{const p=snapshot.products.find(p=>p.sku===o.getAttribute('id'));if(p&&(Number(o.querySelector('price')?.textContent)!==p.price_rub||o.getAttribute('available')!==(p.catalog_status==='В наличии на сайте'?'true':'false')))mismatches.push(p.sku);});
   feedState={offer_ids:ids,generated_at:xml.documentElement.getAttribute('date')||'Не указана',checked_on:new Date().toLocaleString('ru-RU',{timeZone:'Europe/Moscow'}),mismatches};renderFeed();text('[data-feed-message]',mismatches.length?'Найдены расхождения. Ничего не опубликовано.':'Файл прочитан. Остатки и принятие Яндексом не подтверждаются этой проверкой.');log('Прочитан публичный YML');
  }catch(_){text('[data-feed-message]','Не удалось проверить действующий файл. Сохранённый снимок не считается свежей проверкой.');log('Проверка YML недоступна');}finally{button.disabled=false;}
 }
 function renderDeliveries(){
  if(orders===null){text('[data-delivery-table]','Заказы не загружены.');return;}
  const labels={creating:'Создаётся',accepted:'Принято',created:'Создано',error:'Есть ошибка',waiting:'Ожидание',delivered:'Доставлено'};
  table('[data-delivery-table]',['Заказ','Сохранённый статус','Отправление'],orders.map(o=>[o.id,labels[o.cdek_status]||'Другой / не указан',o.has_shipment?'Создано':'Не создано']));
 }
 function period(){
  if(orders===null){text('[data-period-result]','Сначала загрузите заказы с ключом администратора.');return;}
  try{const s=model.periodSummary(orders,$('[data-period-from]').value,$('[data-period-to]').value);text('[data-period-result]','В выбранном периоде создания: '+s.count+' из загруженной выборки. paid/fulfilled: '+s.paidCount+', сумма этих заказов с доставкой: '+(s.paidSampleAmount==null?'Н/Д':money(s.paidSampleAmount))+'. Статусов возврата: '+s.refundStatuses+'. Это не выручка по дате оплаты и не net revenue.');}catch(e){text('[data-period-result]',e.message);}
 }
 function downloadTemplate(){if(!snapshot)return;const lines=['sku,price_rub,stock',...snapshot.products.filter(p=>p.price_rub!=null).map(p=>p.sku+','+p.price_rub+',')];const blob=new Blob(['\ufeff'+lines.join('\r\n')+'\r\n'],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob);const a=node('a');a.href=url;a.download='helionyx-stock-review-UNCONFIRMED.csv';a.click();URL.revokeObjectURL(url);log('Создан пустой шаблон сверки без остатков');}
 async function health(){
  const button=$('[data-health-refresh]');button.disabled=true;text('[data-health-result]','Проверяем публичный API…');
  try{const [a,b]=await Promise.all(['/api/health','/api/payment/config'].map(async path=>{const r=await fetch(path,{cache:'no-store',credentials:'omit',redirect:'error'});if(!r.ok)throw Error();return r.json();}));if(a.ok!==true||typeof b.available!=='boolean')throw Error();text('[data-health-result]','API отвечает. Конфиг оплаты: '+(b.available?'доступна':'недоступна')+'. Проверка '+new Date().toLocaleString('ru-RU',{timeZone:'Europe/Moscow'})+'. Платёж не создавался.');log('Проверена доступность публичного API');}catch(_){text('[data-health-result]','Состояние недоступно или ответ неполный. Оплата не проверялась.');log('Проверка API недоступна');}finally{button.disabled=false;}
 }
 document.querySelectorAll('[data-control-view]').forEach(button=>button.addEventListener('click',()=>{
  const view=button.dataset.controlView;document.querySelectorAll('[data-control-panel]').forEach(p=>p.hidden=p.dataset.controlPanel!==view);document.querySelectorAll('[data-control-view]').forEach(b=>b.setAttribute('aria-current',b===button?'page':'false'));
  $('[data-control-panel="'+view+'"]').focus({preventScroll:true});
 }));
 $('[data-catalog-query]').addEventListener('input',renderCatalog);$('[data-catalog-mode]').addEventListener('change',renderCatalog);$('[data-feed-refresh]').addEventListener('click',refreshFeed);$('[data-health-refresh]').addEventListener('click',health);$('[data-stock-template]').addEventListener('click',downloadTemplate);$('[data-period-apply]').addEventListener('click',period);
 document.addEventListener('helionyx:orders-loaded',event=>{
  orders=event.detail.map(o=>({id:/^HNX-[A-Z0-9-]+$/.test(o.id)?o.id:'Неизвестный заказ',status:o.status,amount:Number.isFinite(o.amount)?o.amount:null,created_at:o.created_at,cdek_status:o.cdek_status,has_shipment:o.has_shipment===true}));text('[data-cc-orders]',String(orders.length));renderDeliveries();period();log('Загружена защищённая выборка заказов');
 });
 document.addEventListener('helionyx:orders-cleared',()=>{orders=null;text('[data-cc-orders]','Не загружено');renderDeliveries();period();log('Закрытые данные этой вкладки очищены');});
 async function init(){try{
  const r=await fetch('/admin/catalog-snapshot.json',{credentials:'omit',cache:'no-store',redirect:'error'});if(!r.ok)throw Error();snapshot=await r.json();if(snapshot.products.length!==19||new Set(snapshot.products.map(p=>p.sku)).size!==19)throw Error();
  text('[data-cc-count]','19');text('[data-cc-feed]',String(snapshot.feed.offer_ids.length));text('[data-cc-feed-date]','Файл: '+snapshot.feed.generated_at);text('[data-cc-source]','Источник ассортимента: публичные карточки и снимок YML, проверенный '+snapshot.feed.checked_on+'. Запись в магазин не подключена.');renderCatalog();renderFeed();
  table('[data-price-table]',['Артикул','Название','Цена'],snapshot.products.map(p=>[p.sku,link(p.name,p.url),money(p.price_rub)]));
  table('[data-document-table]',['Артикул','Документы','На контроле'],snapshot.products.map(p=>{const docs=node('div',p.document_status);p.documents.forEach((url,i)=>docs.append(node('br'),link('PDF '+(i+1),url)));return [p.sku,docs,p.review_notes.join(' ')||'Дополнительных замечаний в реестре нет'];}));
 }catch(_){text('[data-cc-count]','Н/Д');text('[data-cc-source]','Публичный снимок каталога недоступен. Данные не подменены примерами.');}}
 init();
})();
