(function () {
 'use strict';
 const bar=document.querySelector('[data-mobile-purchase]');
 const panel=document.getElementById('purchase-panel');
 if(!bar||!panel||!window.IntersectionObserver)return;
 const buy=panel.querySelector('.add-to-cart, a.button');
 if(!buy)return;
 // The static duplicate button uses the existing cart handler. This file only
 // controls presentation and never mutates a cart, order, payment or consent.
 document.body.classList.add('has-mobile-purchase');
 const observer=new IntersectionObserver(entries=>{bar.hidden=entries[0].isIntersecting;},{threshold:0,rootMargin:'-80px 0px 0px 0px'});
 observer.observe(buy);
})();
