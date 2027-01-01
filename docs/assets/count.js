(()=>{const E='https://tb-stats.itabmum.workers.dev/hit?',h=location.hostname,send=q=>{try{fetch(E+q,{mode:'cors',keepalive:true,credentials:'omit'})}catch(e){}};
let r='';try{r=document.referrer?new URL(document.referrer).hostname:''}catch(e){}
const v=r===h?0:1;send('p='+encodeURIComponent(location.pathname)+'&v='+v+(v?'&r='+encodeURIComponent(r||'direct'):''));
document.addEventListener('click',e=>{const a=e.target.closest&&e.target.closest('a[href]');if(!a)return;let u;try{u=new URL(a.href)}catch(x){return}
if(u.hostname&&u.hostname!==h&&/^https?:$/.test(u.protocol))send('c='+encodeURIComponent(u.hostname))},{capture:true});})();
