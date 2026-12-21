'use strict';
/* ═══════════ Nitya Tunes · Mini App ═══════════ */
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const LS={get(k,d){try{const v=localStorage.getItem(k);return v==null?d:JSON.parse(v)}catch(e){return d}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}};
const fmt=s=>{s=Math.max(0,s|0);const h=s/3600|0;return h?h+':'+String(s%3600/60|0).padStart(2,'0')+':'+String(s%60).padStart(2,'0'):(s/60|0)+':'+String(s%60).padStart(2,'0')};
const nf=n=>n>=1e6?(n/1e6).toFixed(1).replace('.0','')+'M':n>=1e4?(n/1e3).toFixed(1).replace('.0','')+'K':String(n);
const dayKey=(d=new Date())=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
const ago=t=>{const s=(Date.now()-t)/1000;return s<20?'just now':s<90?'1 min ago':s<3600?Math.round(s/60)+' min ago':Math.round(s/3600)+' hr ago'};

/* ── icons (24px material-style, filled) ── */
const I={play:'M8 5v14l11-7z',pause:'M6 5h4v14H6zM14 5h4v14h-4z',next:'M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z',prev:'M6 6h2v12H6zm3.5 6l8.5 6V6z',
heart:'M16.5 3c-1.74 0-3.41.81-4.5 2.09C10.91 3.81 9.24 3 7.5 3 4.42 3 2 5.42 2 8.5c0 3.78 3.4 6.86 8.55 11.54L12 21.35l1.45-1.32C18.6 15.36 22 12.28 22 8.5 22 5.42 19.58 3 16.5 3zm-4.4 15.55l-.1.1-.1-.1C7.14 14.24 4 11.39 4 8.5 4 6.5 5.5 5 7.5 5c1.54 0 3.04.99 3.57 2.36h1.87C13.46 5.99 14.96 5 16.5 5c2 0 3.5 1.5 3.5 3.5 0 2.89-3.14 5.74-7.9 10.05z',
hf:'M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z',
shuf:'M10.59 9.17L5.41 4 4 5.41l5.17 5.17 1.42-1.41zM14.5 4l2.04 2.04L4 18.59 5.41 20 17.96 7.46 20 9.5V4h-5.5zm.33 9.41l-1.41 1.41 3.13 3.13L14.5 20H20v-5.5l-2.04 2.04-3.13-3.13z',
rep:'M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4z',more:'M6 10a2 2 0 100 4 2 2 0 000-4zm6 0a2 2 0 100 4 2 2 0 000-4zm6 0a2 2 0 100 4 2 2 0 000-4z',
q:'M3 13h2v-2H3v2zm0 4h2v-2H3v2zm0-8h2V7H3v2zm4 4h14v-2H7v2zm0 4h14v-2H7v2zM7 7v2h14V7H7z',ly:'M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-2 12H6v-2h12v2zm0-3H6V9h12v2zm0-3H6V6h12v2z',
home:'M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z',search:'M15.5 14h-.79l-.28-.27A6.47 6.47 0 0016 9.5 6.5 6.5 0 109.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z',
lib:'M20 2H8c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-2 5h-3v5.5c0 1.38-1.12 2.5-2.5 2.5S10 13.88 10 12.5s1.12-2.5 2.5-2.5c.57 0 1.08.19 1.5.51V5h4v2zM4 6H2v14c0 1.1.9 2 2 2h14v-2H4V6z',
user:'M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z',down:'M7.41 8.59L12 13.17l4.59-4.58L18 10l-6 6-6-6z',up:'M7.41 15.41L12 10.83l4.59 4.58L18 14l-6-6-6 6z',
plus:'M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6z',back:'M15.41 7.41L14 6l-6 6 6 6 1.41-1.41L10.83 12z',chev:'M10 6L8.59 7.41 13.17 12l-4.58 4.59L10 18l6-6z',close:'M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z',
note:'M12 3v10.55A4 4 0 1014 17V7h4V3h-6z',timer:'M15 1H9v2h6V1zm-4 13h2V8h-2v6zm8.03-6.61l1.42-1.42c-.43-.51-.9-.99-1.41-1.41l-1.42 1.42A8.962 8.962 0 0012 4c-4.97 0-9 4.03-9 9s4.02 9 9 9 9-4.03 9-9c0-2.12-.74-4.07-1.97-5.61zM12 20c-3.87 0-7-3.13-7-7s3.13-7 7-7 7 3.13 7 7-3.13 7-7 7z',
speed:'M20.38 8.57l-1.23 1.85a8 8 0 01-.22 7.58H5.07A8 8 0 0115.58 6.85l1.85-1.23A10 10 0 003.35 19a2 2 0 001.72 1h13.85a2 2 0 001.74-1 10 10 0 00-.27-10.44zm-9.79 6.84a2 2 0 002.83 0l5.66-8.49-8.49 5.66a2 2 0 000 2.83z',
share:'M18 16.08c-.76 0-1.44.3-1.96.77L8.91 12.7c.05-.23.09-.46.09-.7s-.04-.47-.09-.7l7.05-4.11c.54.5 1.25.81 2.04.81 1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3c0 .24.04.47.09.7L8.04 9.81C7.5 9.31 6.79 9 6 9c-1.66 0-3 1.34-3 3s1.34 3 3 3c.79 0 1.5-.31 2.04-.81l7.12 4.16c-.05.21-.08.43-.08.65 0 1.61 1.31 2.92 2.92 2.92s2.92-1.31 2.92-2.92-1.31-2.92-2.92-2.92z',
trash:'M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z',edit:'M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a.996.996 0 000-1.41l-2.34-2.34a.996.996 0 00-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z',
check:'M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z',refresh:'M17.65 6.35A7.958 7.958 0 0012 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08A5.99 5.99 0 0112 18c-3.31 0-6-2.69-6-6s2.69-6 6-6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z',
vol:'M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0014 7.97v8.05c1.48-.73 2.5-2.25 2.5-4.02z',next1:'M4 18l8.5-6L4 6v12zm9-12v12l8.5-6L13 6z',clock:'M11.99 2C6.47 2 2 6.48 2 12s4.47 10 9.99 10C17.52 22 22 17.52 22 12S17.52 2 11.99 2zM12 20c-4.42 0-8-3.58-8-8s3.58-8 8-8 8 3.58 8 8-3.58 8-8 8zm.5-13H11v6l5.25 3.15.75-1.23-4.5-2.67z',
bm:'M17 3H7c-1.1 0-1.99.9-1.99 2L5 21l7-3 7 3V5c0-1.1-.9-2-2-2z',bmo:'M17 3H7c-1.1 0-2 .9-2 2v16l7-3 7 3V5c0-1.1-.9-2-2-2zm0 15l-5-2.18L7 18V5h10v13z',
album:'M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 14.5c-2.49 0-4.5-2.01-4.5-4.5S9.51 7.5 12 7.5s4.5 2.01 4.5 4.5-2.01 4.5-4.5 4.5zm0-5.5c-.55 0-1 .45-1 1s.45 1 1 1 1-.45 1-1-.45-1-1-1z',
inf:'M18.6 6.62c-1.44 0-2.8.56-3.77 1.53L12 10.66 10.48 12h.01L7.8 14.39c-.64.64-1.49.99-2.4.99-1.87 0-3.39-1.51-3.39-3.38S3.53 8.62 5.4 8.62c.91 0 1.76.35 2.44 1.03l1.13 1 1.51-1.34L9.22 8.2C8.2 7.18 6.84 6.62 5.4 6.62 2.42 6.62 0 9.04 0 12s2.42 5.38 5.4 5.38c1.44 0 2.8-.56 3.77-1.53l2.83-2.5.01.01L13.52 12h-.01l2.69-2.39c.64-.64 1.49-.99 2.4-.99 1.87 0 3.39 1.51 3.39 3.38s-1.52 3.38-3.39 3.38c-.9 0-1.76-.35-2.44-1.03l-1.14-1.01-1.51 1.34 1.27 1.12c1.02 1.01 2.37 1.57 3.82 1.57 2.98 0 5.4-2.41 5.4-5.38s-2.42-5.37-5.4-5.37z',
fire:'M13.5.67s.74 2.65.74 4.8c0 2.06-1.35 3.73-3.41 3.73-2.07 0-3.63-1.67-3.63-3.73l.03-.36C5.21 7.51 4 10.62 4 14c0 4.42 3.58 8 8 8s8-3.58 8-8C20 8.61 17.41 3.8 13.5.67zM11.71 19c-1.78 0-3.22-1.4-3.22-3.14 0-1.62 1.05-2.76 2.81-3.12 1.77-.36 3.6-1.21 4.62-2.58.39 1.29.59 2.65.59 4.04 0 2.65-2.15 4.8-4.8 4.8z',
radio:'M3.24 6.15C2.51 6.43 2 7.17 2 8v12c0 1.1.89 2 2 2h16c1.11 0 2-.9 2-2V8c0-1.11-.89-2-2-2H8.3l8.26-3.34L15.88 1 3.24 6.15zM7 20c-1.66 0-3-1.34-3-3s1.34-3 3-3 3 1.34 3 3-1.34 3-3 3zm13-8h-2v-2h-2v2H4V8h16v4z',
star:'M12 17.27L18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z',mic:'M12 14c1.66 0 2.99-1.34 2.99-3L15 5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm5.3-3c0 3-2.54 5.1-5.3 5.1S6.7 14 6.7 11H5c0 3.41 2.72 6.23 6 6.72V21h2v-3.28c3.28-.48 6-3.3 6-6.72h-1.7z',
tg:'M9.78 18.65l.28-4.23 7.68-6.92c.34-.31-.07-.46-.52-.19L7.74 13.3 3.64 12c-.88-.25-.89-.86.2-1.3l15.97-6.16c.73-.33 1.43.18 1.15 1.3l-2.72 12.81c-.19.91-.74 1.13-1.5.71L12.6 16.3l-1.99 1.93c-.23.23-.42.42-.83.42z'};
const ic=(n,s=24)=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="${I[n]}"/></svg>`;

/* ── images: google album art first, YouTube thumbnail as fallback ── */
const GH=/googleusercontent|ggpht/;
const yt=(id,n)=>`https://i.ytimg.com/vi/${id}/${n>420?'hq720':'mqdefault'}.jpg`;
function srcOf(o,n){if(!o)return'';if(o.c)return GH.test(o.c)?o.c.replace(/=.*$/,'')+`=w${n}-h${n}-l90-rj`:o.c;return o.k||!o.id?'':yt(o.id,n)}
function fbOf(o,n){if(!o||o.k||!o.id)return'';return o.c?yt(o.id,n):'/api/cover/'+o.id}
const img=(o,n=300)=>{const s=srcOf(o,n);return s?`<img src="${esc(s)}" data-f="${esc(fbOf(o,n))}" loading="lazy" decoding="async" alt="">`:''};
const art=(o,n=300,cls='')=>`<div class="art ${cls}">${img(o,n)}<div class="ph">${ic(o&&o.k=='ar'?'user':o&&o.k=='pl'?'lib':'note',28)}</div></div>`;
document.addEventListener('error',e=>{const i=e.target;if(!i||i.tagName!='IMG')return;const f=i.dataset.f;if(f&&!i.dataset.fd){i.dataset.fd=1;i.src=f}else if(/\/vi\/[\w-]{11}\/hq720\.jpg/.test(i.src)&&!i.dataset.f2){i.dataset.f2=1;i.src=i.src.replace('hq720','mqdefault')}else i.style.display='none'},true);
document.addEventListener('load',e=>{if(e.target&&e.target.tagName=='IMG')e.target.classList.add('ld')},true);
const hueOf=id=>{let h=0;for(const c of String(id))h=(h*31+c.charCodeAt(0))%360;return h};
const hsl=(h,s,l)=>{const a=s*Math.min(l,1-l),f=n=>{const k=(n+h/30)%12;return l-a*Math.max(-1,Math.min(k-3,9-k,1))};return[f(0),f(8),f(4)].map(x=>x*255|0).join()};

/* ── telegram ── */
const tg=window.Telegram?.WebApp||{};
const hap=()=>{try{tg.HapticFeedback?.impactOccurred?.('light')}catch(e){}};
const hapS=()=>{try{tg.HapticFeedback?.selectionChanged?.()}catch(e){}};
try{tg.ready?.();tg.expand?.();tg.disableVerticalSwipes?.()}catch(e){}

/* ── state ── */
let TOK='',ME={},CFG={},HOME={shelves:[],cats:[],region:'',ytm:true};
let LIB={recent:[],favs:[],playlists:[],saved:[],artists:[],top:[],days:{},plays:0,secs:0,settings:{},since:0};
const ST=Object.assign({theme:'auto',accent:'#fa2d48',autoplay:true,speed:1,full:false,lite:false},LS.get('it_set',{}));
let Q=[],ORIG=null,QI=-1,SH=false,RP=0,SRC='',cur=null,tries=0,logged=0,PT=0,drag=0,resumeAt=0,pendingSeek=null,liveMode=0,lastT=0,pend=0,SLEEP=null,tab='home',QEDIT=false,LY=[],lyI=-1,stuck=0,lastSave=0,HIST=[];
const LISTS={};let LC=0;const reg=a=>{LISTS[++LC]=a;if(LC>400)delete LISTS[LC-400];return LC};
const A=new Audio();A.preload='auto';try{A.preservesPitch=true}catch(e){}
const D=()=>isFinite(A.duration)&&A.duration>1?A.duration:(cur?.d||0);
const isCur=s=>!!cur&&cur.id==s.id,isFav=id=>LIB.favs.some(x=>x.id==id);
const isSaved=(k,id)=>LIB.saved.some(x=>x.k==k&&x.id==id);
const priArtist=a=>String(a||'').split(/\s*(?:,|&| feat\.?| ft\.?| x )\s*/i)[0].trim();

/* ── api ── */
async function api(p,body,ms=30000){
  const go=async()=>{const c=new AbortController(),t=setTimeout(()=>c.abort(),ms);try{return await fetch('/api/'+p,{method:body?'POST':'GET',headers:{'X-Tok':TOK||'','Content-Type':'application/json'},body:body?JSON.stringify(body):undefined,signal:c.signal})}finally{clearTimeout(t)}};
  let r;try{r=await go();if(r.status==401&&await login(true))r=await go()}catch(e){return{error:'offline'}}
  let j;try{j=await r.json()}catch(e){j={error:'bad response'}}
  if(!r.ok&&!j.error)j.error='error '+r.status;return j}
async function login(quiet){
  try{const r=await fetch('/api/me',{headers:{'X-Init':tg.initData||''}});if(!r.ok)throw 0;ME=await r.json();TOK=ME.token;return true}
  catch(e){if(!quiet)bootMsg();return false}}
function bootMsg(){hideSplash();const d=document.createElement('div');d.className='boot';d.innerHTML=`${ic('note',56)}<b>Open ${esc(CFG.name||'Nitya Tunes')} from Telegram</b><span class="dim">This music app works inside the Telegram bot.${CFG.link?'':' Send /app to the bot to open it.'}</span>${CFG.link?`<a class="btn" href="${esc(CFG.link)}">Open the bot</a>`:''}`;document.body.appendChild(d)}
function toast(t,ms=2400){const e=$('#toast');e.textContent=t;e.className='s';clearTimeout(toast.t);toast.t=setTimeout(()=>e.className='',ms)}

/* ── boot splash: shown inline in the HTML so it paints instantly, hidden once real content is ready ── */
const BOOT_T0=Date.now();let bootHidden=0;
function hideSplash(){
  if(bootHidden)return;bootHidden=1;
  const e=document.getElementById('boot-splash');if(!e)return;
  const wait=Math.max(0,550-(Date.now()-BOOT_T0)); // avoid a flash-cut on fast/cached loads
  setTimeout(()=>{e.classList.add('out');setTimeout(()=>e.remove(),420)},wait)
}
setTimeout(hideSplash,6000); // safety net so the splash can never get stuck
const MC=new Map();
async function cget(p,ttl=600000,fresh){const h=MC.get(p);if(h&&!fresh&&Date.now()-h.t<ttl)return h.v;const r=await api(p);if(!r.error){MC.set(p,{t:Date.now(),v:r});if(MC.size>160)MC.delete(MC.keys().next().value)}return r}
const errText=e=>e=='offline'?'You are offline. Check your connection.':'Something went wrong. Please try again.';

/* ── theme / settings ── */
function applyTheme(){const th=ST.theme=='auto'?(tg.colorScheme||'dark'):ST.theme;const de=document.documentElement;de.dataset.th=th;const a=ST.accent||'#fa2d48';const r=de.style;r.setProperty('--acc',a);r.setProperty('--accrgb',[1,3,5].map(i=>parseInt(a.substr(i,2),16)).join());
  document.body.classList.toggle('lite',!!ST.lite||(navigator.hardwareConcurrency||8)<=2);
  try{const c=th=='light'?'#f5f5f7':'#000000';tg.setBackgroundColor?.(c);tg.setHeaderColor?.(c);tg.setBottomBarColor?.(c)}catch(e){}
  insets()}
function insets(){try{const st=tg.isFullscreen?((tg.safeAreaInset?.top||0)+(tg.contentSafeAreaInset?.top||0)):0;document.documentElement.style.setProperty('--tgst',st+'px')}catch(e){}}
function applyFull(){try{if(ST.full&&tg.isVersionAtLeast?.('8.0')){if(!tg.isFullscreen)tg.requestFullscreen?.()}else if(tg.isFullscreen)tg.exitFullscreen?.()}catch(e){}insets()}
let setT;function saveSet(){LS.set('it_set',ST);clearTimeout(setT);setT=setTimeout(()=>api('settings',{accent:ST.accent,theme:ST.theme,autoplay:ST.autoplay,speed:ST.speed}),800)}

/* ═══════════ player engine ═══════════ */
const audioUrl=(id,full)=>`/api/audio/${id}?t=${TOK}${full?'&live=0':''}`;
function start(){const s=cur;if(!s)return;A.src=audioUrl(s.id,tries>=2);A.playbackRate=ST.speed;A.play().catch(()=>{})}
function load(){const s=Q[QI];if(!s)return;++PT;flush();cur=s;tries=0;logged=0;liveMode=0;pendingSeek=null;resumeAt=0;lastT=0;stuck=0;busy(1);A.pause();UI(s);start();saveQ(1);
  if(ST.autoplay&&RP!=1&&Q.length-QI-1<=3)more(1)}
function play(list,i,src){if(!list||!list.length)return;hap();Q=list.map(x=>x.auto?{...x,auto:0}:x);QI=Math.max(0,Math.min(i,Q.length-1));ORIG=null;SRC=src||SRC||'Queue';if(SH)reshuffle();load()}
function shuf(a){for(let i=a.length-1;i>0;i--){const j=Math.random()*(i+1)|0;[a[i],a[j]]=[a[j],a[i]]}return a}
function reshuffle(){ORIG=[...Q];const up=shuf(Q.slice(QI+1));Q=[...Q.slice(0,QI+1),...up]}
function toggleShuffle(){SH=!SH;if(SH){if(Q.length>1)reshuffle()}else if(ORIG){const ids=new Set(Q.map(x=>x.id)),base=ORIG.filter(x=>ids.has(x.id)),bi=new Set(base.map(x=>x.id));Q=[...base,...Q.filter(x=>!bi.has(x.id))];QI=Math.max(0,Q.findIndex(x=>cur&&x.id==cur.id));ORIG=null}
  paintToggles();if($('#np').dataset.v=='q')showQ();saveQ(1);toast(SH?'Shuffle on':'Shuffle off',1300)}
function cycleRepeat(){RP=(RP+1)%3;paintToggles();if($('#np').dataset.v=='q')showQ();saveQ(1);toast(['Repeat off','Repeat all','Repeat one'][RP],1300)}
function paintToggles(){const s=$('#sh'),r=$('#rp');s.classList.toggle('on',SH);r.classList.toggle('on',RP>0);r.classList.toggle('ro',RP==2);r.innerHTML=ic('rep',24)+'<span class="one">1</span>';s.innerHTML=ic('shuf',24)}

/* autoplay: YouTube Music "radio" of the song you chose - never a keyword search, never repeats, no clips or ads */
let moreBusy=0;
async function fetchRadio(seed,n=25){
  const ex=[...new Set([...Q.map(x=>x.id),...HIST.slice(-80),...LIB.recent.slice(0,30).map(x=>x.id)])].slice(0,140);
  const r=await api(`radio?vid=${seed.id}&n=${n}&t=${encodeURIComponent(seed.t||'')}&a=${encodeURIComponent(seed.a||'')}&ex=${ex.join(',')}`);
  return r.items||[]}
async function more(prefetch){
  if(moreBusy||!ST.autoplay||!Q.length)return false;moreBusy=1;
  try{const last=Q[Q.length-1],manual=[...Q].reverse().find(x=>!x.auto)||last,autos=Q.filter(x=>x.auto).length;
    let a=await fetchRadio(autos<20?manual:last);if(a.length<5&&manual.id!=last.id)a=a.concat(await fetchRadio(last));
    const have=new Set(Q.map(x=>x.id));a=a.filter(x=>!have.has(x.id));if(!a.length)return false;
    Q.push(...a.map(x=>({...x,auto:1})));if($('#np').dataset.v=='q')showQ();saveQ(1);return true}
  finally{moreBusy=0}}
async function next(auto){if(!Q.length)return;if(auto&&RP==2){A.currentTime=0;A.play().catch(()=>{});return}
  let n=QI+1;if(n>=Q.length){if(RP==1&&Q.length>0)n=0;else{busy(1);const ok=ST.autoplay&&await more();busy(0);if(ok){n=QI+1}else{if(auto){A.pause();A.currentTime=0;setPlay(0);toast('End of queue')}else A.currentTime=0;return}}}
  QI=n;hap();load()}
function prev(){if(!Q.length)return;if(A.currentTime>3||(QI<=0&&RP!=1)){A.currentTime=0;return}QI=QI<=0?Q.length-1:QI-1;hap();load()}
function toggle(){if(!cur)return;hap();if(!A.getAttribute('src'))return start();A.paused?A.play().catch(()=>{}):A.pause()}
function canSeek(t){const r=isFinite(A.duration)?A.seekable:A.buffered;for(let i=0;i<r.length;i++)if(t>=r.start(i)-.05&&t<=r.end(i)+.05)return true;return false}
function seekTo(t){if(!cur)return;const d=D();t=Math.max(0,d?Math.min(t,d-.3):t);
  if(!A.getAttribute('src')){resumeAt=t;return start()}
  if(A.readyState>0&&canSeek(t)){A.currentTime=t;tick();return}
  pendingSeek=t;$('#t1').textContent=fmt(t);if(!liveMode){liveMode=1;pollLive()}toast('Loading the rest of the song…',2000);busy(1)}
const skip=s=>{if(!cur)return;hap();seekTo((pendingSeek??A.currentTime)+s)};
async function pollLive(){const my=PT,id=cur?.id;for(let n=0;n<240&&my==PT&&liveMode;n++){await sleep(2000);if(my!=PT||!liveMode)return;const r=await api('status/'+id);if(my!=PT||!liveMode)return;if(r.cached){swapFull();return}}}
function swapFull(){if(!cur)return;const t=pendingSeek??A.currentTime,was=!A.paused||pendingSeek!=null;liveMode=0;pendingSeek=null;resumeAt=t;A.src=audioUrl(cur.id,true);A.playbackRate=ST.speed;if(was)A.play().catch(()=>{})}
function busy(b){['#pp','#mp'].forEach(s=>$(s).classList.toggle('busy',!!b))}
function setPlay(p){document.body.classList.toggle('playing',p);$('#pp').innerHTML=ic(p?'pause':'play',40);$('#mp').innerHTML=ic(p?'pause':'play',30);if(p)busy(0);try{navigator.mediaSession.playbackState=p?'playing':'paused'}catch(e){}}
function failSkip(){busy(0);if(QI<Q.length-1){toast('Couldn’t play this one – skipping');QI++;setTimeout(load,900)}else toast('Could not play this song')}
A.onerror=()=>{if(!cur||!A.getAttribute('src'))return;const my=PT,fid=cur.id;api('status/'+fid,null,8000).then(j=>{if(my==PT&&cur&&cur.id==fid&&j&&j.failed){++PT;tries=99;A.removeAttribute('src');toast(j.msg||'Not available');failSkip()}}).catch(()=>{});if(++tries<=10){if(tries==2)toast('Preparing song…');setTimeout(()=>{if(my==PT)start()},tries==1?300:2500)}else failSkip()};
A.onloadedmetadata=()=>{A.playbackRate=ST.speed;if(resumeAt&&canSeek(resumeAt)){A.currentTime=resumeAt;resumeAt=0}if(pendingSeek!=null&&canSeek(pendingSeek)){A.currentTime=pendingSeek;pendingSeek=null}
  const live=!isFinite(A.duration);if(live&&!liveMode){liveMode=1;pollLive()}else if(!live)liveMode=0};
A.onplay=()=>setPlay(1);A.onpause=()=>{setPlay(0);saveQ(1)};A.onwaiting=()=>busy(1);A.onseeked=()=>{busy(0);tick()};
A.onended=()=>{if(SLEEP&&SLEEP.eos){stopSleep();A.pause();toast('Sleep timer: stopped');return}next(true)};
A.onplaying=()=>{busy(0);stuck=0;if(!logged&&cur){logged=1;tries=0;api('played',{song:cur,day:dayKey()});HIST.push(cur.id);if(HIST.length>200)HIST.shift();
  [1,2].forEach(k=>{const n=Q[QI+k];if(n)api('prep/'+n.id)});LIB.recent=[cur,...LIB.recent.filter(x=>x.id!=cur.id)].slice(0,60);LIB.plays++;bump('recent')}};
A.onprogress=()=>updBuf();A.ontimeupdate=()=>tick();
function updBuf(){const d=D();let e=0;for(let i=0;i<A.buffered.length;i++)if(A.currentTime>=A.buffered.start(i)-.3&&A.currentTime<=A.buffered.end(i)+.3)e=A.buffered.end(i);$('#seek').style.setProperty('--b',(d?Math.min(100,e/d*100):0)+'%')}
function tick(){const t=A.currentTime,d=D();if(lastT&&t>lastT&&t-lastT<2)pend+=t-lastT;lastT=t;
  if(!drag){const v=d?t/d*1000:0,sk=$('#seek');sk.value=v;sk.style.setProperty('--p',v/10+'%');$('#t1').textContent=fmt(pendingSeek??t);$('#t2').textContent='-'+fmt(Math.max(0,d-(pendingSeek??t)))}
  $('#mb').style.width=(d?t/d*100:0)+'%';updBuf();
  if(LY.length&&$('#np').dataset.v=='lyr'){let k=-1;LY.forEach((l,i)=>{if(l[0]<=t+.25)k=i});if(k!=lyI){lyI=k;$$('#lyr p').forEach((p,i)=>p.classList.toggle('a',i==k));$('#ly'+k)?.scrollIntoView({block:'center',behavior:'smooth'})}}
  if(SLEEP&&SLEEP.at&&Date.now()>=SLEEP.at){stopSleep();A.pause();toast('Sleep timer: stopped')}
  if(Date.now()-lastSave>5000)saveQ();
  try{navigator.mediaSession.setPositionState({duration:d||0,position:Math.min(t,d||0),playbackRate:ST.speed})}catch(e){}}
function flush(){if(pend>5)api('played',{secs:pend|0,day:dayKey()});if(pend>5){const k=dayKey();LIB.days[k]=(LIB.days[k]||0)+(pend|0);LIB.secs+=pend|0}pend=0}
function saveQ(force){lastSave=Date.now();if(!cur)return;const off=Math.max(0,QI-20),w=Q.slice(off,QI+100);LS.set('it_q',{Q:w.map(s=>({id:s.id,t:s.t,a:s.a,d:s.d,c:s.c,ar:s.ar,al:s.al,auto:s.auto})),QI:QI-off,t:A.currentTime||0,SH,RP,SRC})}
function restore(){const s=LS.get('it_q',null);if(!s||!s.Q||!s.Q.length)return;Q=s.Q;QI=Math.min(s.QI||0,Q.length-1);SH=!!s.SH;RP=s.RP||0;SRC=s.SRC||'Queue';cur=Q[QI];resumeAt=s.t||0;UI(cur);setPlay(0);const d=cur.d||0;if(d&&resumeAt){$('#mb').style.width=resumeAt/d*100+'%';$('#seek').value=resumeAt/d*1000;$('#seek').style.setProperty('--p',resumeAt/d*100+'%');$('#t1').textContent=fmt(resumeAt);$('#t2').textContent='-'+fmt(d-resumeAt)}}
function closePlayer(){flush();++PT;cur=null;A.pause();A.removeAttribute('src');try{A.load()}catch(e){}Q=[];QI=-1;ORIG=null;LY=[];liveMode=0;pendingSeek=null;LS.set('it_q',null);
  $('#mini').style.display='none';openNP(0);setPlay(0);busy(0);document.documentElement.style.setProperty('--amb','90,60,120');try{navigator.mediaSession.metadata=null}catch(e){}markPlaying();toast('Player closed',1200)}
function setSpeed(v){ST.speed=v;A.playbackRate=v;saveSet()}
function stopSleep(){SLEEP=null}
function setSleep(min){if(min=='eos'){SLEEP={eos:1};toast('Will stop after this song')}else if(min){SLEEP={at:Date.now()+min*60000};toast('Sleep timer: '+min+' min')}else{stopSleep();toast('Sleep timer off')}}

/* ═══════════ now playing UI ═══════════ */
function setImg(sel,o,n){const e=$(sel);if(!e)return;e.classList.remove('ld');delete e.dataset.fd;delete e.dataset.f2;e.style.display='';e.dataset.f=fbOf(o,n);const s=srcOf(o,n);if(s)e.src=s;else e.removeAttribute('src')}
function UI(s){const np=$('#np');$('#mini').style.display='flex';setImg('#mc',s,128);setImg('#nc',s,720);setImg('#nc2',s,160);
  $('#mm').innerHTML=`<b class="ell">${esc(s.t)}</b><span class="ell">${esc(s.a)}</span>`;
  ['#nt','#nt2'].forEach(x=>$(x).textContent=s.t);['#na','#na2'].forEach(x=>$(x).textContent=s.a);$('#npsrc').textContent=SRC?'Playing from '+SRC:'Now playing';
  heart();LY=[];lyI=-1;const sk=$('#seek');sk.value=0;sk.style.setProperty('--p','0%');sk.style.setProperty('--b','0%');$('#t1').textContent='0:00';$('#t2').textContent='-'+fmt(s.d||0);$('#mb').style.width='0';
  if(np.dataset.v=='lyr')showLy();if(np.dataset.v=='q')showQ();markPlaying();palette(s);
  try{if(navigator.mediaSession){const u=s.c&&GH.test(s.c)?location.origin+'/api/img?s=256&u='+encodeURIComponent(s.c.replace(/=.*$/,'')):location.origin+'/api/cover/'+s.id;navigator.mediaSession.metadata=new MediaMetadata({title:s.t,artist:s.a,album:'',artwork:[{src:u,sizes:'256x256',type:'image/jpeg'}]})}}catch(e){}}
function palette(s){
  const set=(c1,c2,c3)=>{if(cur!=s)return;const n=$('#np').style,r=document.documentElement.style;n.setProperty('--c1',c1);n.setProperty('--c2',c2);n.setProperty('--c3',c3);r.setProperty('--amb',c1)};
  const h=hueOf(s.id);set(hsl(h,.7,.42),hsl((h+40)%360,.65,.34),hsl((h+300)%360,.6,.3));
  const u=s.c&&GH.test(s.c)?`/api/img?s=48&u=${encodeURIComponent(s.c.replace(/=.*$/,''))}`:`/api/cover/${s.id}`;
  const im=new Image();im.onload=()=>{try{const N=20,c=document.createElement('canvas');c.width=c.height=N;const x=c.getContext('2d',{willReadFrequently:true});x.drawImage(im,0,0,N,N);const d=x.getImageData(0,0,N,N).data;
    const bins=Array.from({length:12},()=>({w:0,r:0,g:0,b:0}));
    for(let i=0;i<d.length;i+=4){const r=d[i],g=d[i+1],b=d[i+2],mx=Math.max(r,g,b),mn=Math.min(r,g,b),v=mx/255,sa=mx?(mx-mn)/mx:0;if(v<.16)continue;
      let hh=0;if(mx!=mn){const df=mx-mn;hh=mx==r?((g-b)/df)%6:mx==g?(b-r)/df+2:(r-g)/df+4;hh=(hh*60+360)%360}
      const k=Math.floor(hh/30)%12,w=sa*sa*(.4+v)+.015;const bn=bins[k];bn.w+=w;bn.r+=r*w;bn.g+=g*w;bn.b+=b*w}
    const top=bins.map((b,i)=>({...b,i})).filter(b=>b.w>0).sort((a,b)=>b.w-a.w).slice(0,3);
    const col=b=>{let r=b.r/b.w,g=b.g/b.w,bl=b.b/b.w;const m=Math.max(r,g,bl);if(m<150){const f=150/Math.max(m,1);r=Math.min(255,r*f);g=Math.min(255,g*f);bl=Math.min(255,bl*f)}return[r,g,bl].map(Math.round).join()};
    if(!top.length)return;const cs=top.map(col);while(cs.length<3)cs.push(cs[cs.length-1]);set(cs[0],cs[1],cs[2])}catch(e){}};
  im.src=u}
function markPlaying(){$$('[data-id]').forEach(r=>r.classList.toggle('now',!!cur&&r.dataset.id==cur.id))}
function heart(){if(!cur)return;const f=isFav(cur.id);['#nf','#nf2'].forEach(x=>{const e=$(x);e.innerHTML=ic(f?'hf':'heart',22);e.style.color=f?'var(--acc)':'#fff';e.style.background=f?'#fff':''})}
async function toggleFav(s){const was=isFav(s.id);LIB.favs=was?LIB.favs.filter(x=>x.id!=s.id):[s,...LIB.favs];heart();bump('favs');
  const r=await api('fav',{song:s});if(r.error){LIB.favs=was?[s,...LIB.favs]:LIB.favs.filter(x=>x.id!=s.id);heart();bump('favs');return toast('Could not update favorites')}
  if(r.fav!=!was){LIB.favs=r.fav?[s,...LIB.favs.filter(x=>x.id!=s.id)]:LIB.favs.filter(x=>x.id!=s.id);heart();bump('favs')}
  toast(r.fav?'Added to Favorites':'Removed from Favorites',1500);hapS()}
async function showLy(){const s=cur,el=$('#lyr');el.innerHTML='<p class="s">Loading lyrics…</p>';const r=await api(`lyrics?t=${encodeURIComponent(s.t)}&a=${encodeURIComponent(s.a||'')}&d=${s.d||0}`);if(cur!=s)return;LY=r.synced||[];lyI=-1;
  el.innerHTML=LY.length?LY.map((l,i)=>`<p id="ly${i}" data-a="lyrseek" data-ts="${l[0]}">${esc(l[1])||'♪'}</p>`).join('')+'<div class="pad"></div>':r.plain?`<p class="s" style="white-space:pre-wrap">${esc(r.plain)}</p><div class="pad"></div>`:`<p class="s">No lyrics found for this song.</p>`}
function showQ(){const keep=$('#qv').scrollTop;let firstAuto=true;
  const rows=Q.map((s,i)=>{let pre='';if(i>QI&&s.auto&&firstAuto){firstAuto=false;pre=`<div class="qs">${ic('inf',16)}Autoplay · similar to what you’re playing</div>`}
    if(i==QI)pre=`<div class="qs">Now playing</div>`;else if(i==QI+1&&!s.auto)pre=`<div class="qs">Playing next</div>`;
    return pre+`<div class="row${i==QI?' now':''}" data-a="qplay" data-i="${i}" data-id="${s.id}" style="${i<QI?'opacity:.5':''}">${art(s,96)}<div class="mt"><b class="ell">${esc(s.t)}</b><span class="ell">${esc(s.a)}</span></div>${QEDIT?`<button class="ib" data-a="qup" data-i="${i}" aria-label="Move up">${ic('up',20)}</button><button class="ib" data-a="qdn" data-i="${i}" aria-label="Move down">${ic('down',20)}</button><button class="ib" data-a="qrm" data-i="${i}" aria-label="Remove">${ic('close',18)}</button>`:''}</div>`}).join('');
  $('#qv').innerHTML=`<div class="qh"><h3>Queue</h3><div class="r"><button class="${SH?'on':''}" data-a="shuffle" aria-label="Shuffle">${ic('shuf',16)}</button><button class="${RP?'on':''}" data-a="repeat" aria-label="Repeat">${ic('rep',16)}</button><button class="${ST.autoplay?'on':''}" data-a="autoplay_q" aria-label="Autoplay">${ic('inf',20)}</button><button class="${QEDIT?'on':''}" data-a="qedit">${QEDIT?'Done':'Edit'}</button></div></div>`+(rows||'<p class="dim" style="padding:24px 0">Queue is empty</p>')+'<div style="height:30px"></div>';
  if(!QEDIT)$('#qv .row.now')?.scrollIntoView({block:'start'});else $('#qv').scrollTop=keep}
function setView(v){const n=$('#np');n.dataset.v=n.dataset.v==v?'':v;$('#bl').classList.toggle('on',n.dataset.v=='lyr');$('#bq').classList.toggle('on',n.dataset.v=='q');if(n.dataset.v=='lyr')showLy();if(n.dataset.v=='q')showQ()}
function openNP(o){$('#np').classList.toggle('open',o);document.body.classList.toggle('np',!!o);back();if(o)tick()}

/* ═══════════ sheets, toasts, screen stack ═══════════ */
let SS={},ASK=null;const STACK=[];
function back(){const o=$('#np').classList.contains('open')||$('#sheet').classList.contains('open')||STACK.length;try{o?tg.BackButton?.show?.():tg.BackButton?.hide?.()}catch(e){}}
function sheet(h){$('#shc').innerHTML='<div class="gr"></div>'+h;$('#shc').scrollTop=0;$('#sheet').classList.add('open');back()}
function closeSheet(){$('#sheet').classList.remove('open');back()}
function closeTop(){if($('#sheet').classList.contains('open'))return closeSheet();if($('#np').classList.contains('open'))return openNP(0);if(STACK.length)popScreen()}
try{tg.BackButton?.onClick?.(closeTop)}catch(e){}
function pushScreen(id,html){const d=document.createElement('div');d.className='screen';d.dataset.sid=id;d.innerHTML='<div class="bgc"></div>'+html;$('#stack').appendChild(d);STACK.push(d);d.addEventListener('scroll',()=>d.classList.toggle('scr',d.scrollTop>40),{passive:true});requestAnimationFrame(()=>requestAnimationFrame(()=>d.classList.add('in')));back();markPlaying();return d}
function popScreen(){const d=STACK.pop();if(!d)return;d.classList.remove('in');setTimeout(()=>d.remove(),400);back()}
function clearScreens(){while(STACK.length){STACK.pop().remove()}back()}
function setScreen(id,html,hc){const t=STACK[STACK.length-1];if(t&&t.dataset.sid==id){const sc=t.scrollTop;t.innerHTML='<div class="bgc"></div>'+html;t.scrollTop=sc;if(hc)t.style.setProperty('--hc',hc);markPlaying();return t}const d=pushScreen(id,html);if(hc)d.style.setProperty('--hc',hc);return d}
const topId=()=>STACK.length?STACK[STACK.length-1].dataset.sid:'';
function ask(title,val,cb,label){sheet(`<b style="font-size:19px;display:block;margin:2px 0 2px">${esc(title)}</b><input id="ai" value="${esc(val)}" maxlength="50" autocomplete="off" enterkeyhint="done" placeholder="Name"><button class="o" data-a="askok" style="color:var(--acc);font-weight:700;justify-content:center">${label||'Save'}</button>`);ASK=cb;setTimeout(()=>$('#ai')?.focus(),200)}
function confirmSheet(msg,label,cb){sheet(`<b style="font-size:18px;display:block;margin:2px 0 8px">${esc(msg)}</b><button class="o red" data-a="confok">${ic('trash',22)}${esc(label)}</button><button class="o" data-a="sheetclose" style="justify-content:center;font-weight:600">Cancel</button>`);ASK=cb}
function songHead(s){return`<div class="shh">${art(s,128)}<div style="min-width:0"><b class="ell">${esc(s.t)}</b><span class="ell">${esc(s.a)}</span></div></div>`}
function menu(s,ctx={}){SS={s,ctx};const f=isFav(s.id);
  sheet(songHead(s)+[['pn','Play next','next1'],['aq','Add to queue','q'],['fv',f?'Remove from favorites':'Add to favorites',f?'hf':'heart'],['pl','Add to playlist…','plus'],['rad','Start radio','radio'],s.a?['ga','Go to artist','user']:0,s.al?['gal','Go to album','album']:0,
    ctx.pl?['up','Move up','up']:0,ctx.pl?['dn','Move down','down']:0,ctx.pl?['rm','Remove from this playlist','trash','red']:0,['sh','Share','share']].filter(Boolean).map(([a,t,i,c])=>`<button class="o ${c||''}" data-a="act" data-act="${a}">${ic(i,22)}${t}</button>`).join(''))}
function pickPl(songs){SS.many=songs;sheet('<b style="font-size:19px;display:block;margin:2px 0 6px">Add to playlist</b>'+LIB.playlists.map(p=>`<button class="o" data-a="addpl" data-id="${p.id}">${ic('lib',22)}<span class="ell" style="flex:1">${esc(p.name)}</span><span class="dim" style="font-size:14px">${p.tracks.length}</span></button>`).join('')+`<button class="o" data-a="act" data-act="newpl" style="color:var(--acc);font-weight:600">${ic('plus',22)}New playlist</button>`)}
async function plOp(b){const r=await api('pl',b);if(r.error){toast(r.error=='offline'?'You are offline':'Playlist error: '+r.error);return null}LIB.playlists=r.playlists;bump('playlists');return r}
const songsOf=()=>SS.many||(SS.s?[SS.s]:[]);
async function startRadio(s){toast('Starting radio…',1500);const a=await fetchRadio(s,40);if(!a.length)return toast('No radio available for this song');play([s,...a.map(x=>({...x,auto:0}))],0,(s.t||'Song')+' · Radio')}
async function openArtistByName(name,id){if(id)return openDetail('ar',id,{t:name});const r=await cget('artist_find?name='+encodeURIComponent(name),864e5);const a=r.items?.[0];if(a)openDetail('ar',a.id,a);else openSearchFor(name)}
const ACT={
 pn(){const s=SS.s;if(QI<0||!Q.length){Q=[s];QI=0;SRC='Queue';load()}else Q.splice(QI+1,0,{...s,auto:0});toast('Playing next',1300);closeSheet();if($('#np').dataset.v=='q')showQ()},
 aq(){const s=SS.s;if(QI<0||!Q.length){Q=[s];QI=0;SRC='Queue';load()}else{const i=Q.findIndex((x,k)=>k>QI&&x.auto);if(i<0)Q.push({...s,auto:0});else Q.splice(i,0,{...s,auto:0})}toast('Added to queue',1300);closeSheet();if($('#np').dataset.v=='q')showQ()},
 fv(){closeSheet();toggleFav(SS.s)},pl(){pickPl(null)},rad(){closeSheet();startRadio(SS.s)},
 newpl(){const m=songsOf();ask('New playlist','',async n=>{const r=await plOp({op:'new',name:n,songs:m});if(!r)return;toast('Added to '+n);closeSheet()})},
 ga(){closeSheet();openArtistByName(priArtist(SS.s.a),SS.s.ar)},gal(){closeSheet();openDetail('al',SS.s.al,{t:'Album'})},
 async rm(){const pid=SS.ctx.pl;closeSheet();if(await plOp({op:'rm',id:pid,vid:SS.s.id}))openPlaylist(pid)},
 async up(){movePl(-1)},async dn(){movePl(1)},
 sh(){closeSheet();shareSong(SS.s)}};
function shareSong(s){const u=`https://youtu.be/${s.id}`;try{if(tg.openTelegramLink)tg.openTelegramLink(`https://t.me/share/url?url=${encodeURIComponent(u)}&text=${encodeURIComponent(s.t+' · '+(s.a||'')+' — via '+(CFG.name||'Nitya Tunes'))}`);else navigator.clipboard?.writeText(u).then(()=>toast('Link copied'))}catch(e){}}
async function movePl(d){const pid=SS.ctx.pl,p=LIB.playlists.find(x=>x.id==pid);if(!p)return;const ids=p.tracks.map(t=>t.id),i=ids.indexOf(SS.s.id),j=i+d;if(i<0||j<0||j>=ids.length){toast(d<0?'Already first':'Already last',1200);return}[ids[i],ids[j]]=[ids[j],ids[i]];closeSheet();if(await plOp({op:'order',id:pid,ids}))openPlaylist(pid)}

/* ═══════════ components ═══════════ */
const EQ='<div class="eq"><i></i><i></i><i></i><i></i></div>';
const songArt=(s,n=128)=>`<div class="art">${img(s,n)}<div class="ph">${ic('note',22)}</div>${EQ}</div>`;
const subOf=s=>(s.a||'')+(s.d?(s.a?' · ':'')+fmt(s.d):'');
const row=(s,k,i,o={})=>`<div class="row${isCur(s)?' now':''}${o.no?' noart':''}" data-a="play" data-k="${k}" data-i="${i}" data-id="${s.id}" data-src="${esc(o.src||'')}">${o.no?`<div class="no">${o.no}</div>`:o.rank?`<div class="rank">${o.rank}</div>${songArt(s)}`:songArt(s)}<div class="mt"><b class="ell">${esc(s.t)}</b><span class="ell">${esc(o.no?(s.a||''):s.a||'')}${o.no&&s.d?' · '+fmt(s.d):''}</span></div>${o.plays?`<span class="dim" style="font-size:13px">${s.n} plays</span>`:''}<button class="ib" data-a="menu" data-k="${k}" data-i="${i}" data-pl="${o.pl||''}" aria-label="More">${ic('more',20)}</button></div>`;
const list=(a,o={})=>{const k=reg(a);return a.map((s,i)=>row(s,k,i,{...o,no:o.num?i+1:0,rank:o.rank?i+1:0})).join('')};
const kindIc={ar:'user',pl:'lib',al:'album',mix:'radio'};
function mosaic(a){return`<div class="mos">${[0,1,2,3].map(i=>a[i]?`<div class="art">${img(a[i],128)}</div>`:'<div class="art"></div>').join('')}</div>`}
function card(o,k,i,src,cls=''){const col=!!o.k;const isAr=o.k=='ar';
  const a=o.k=='mix'?`<div class="art">${mosaic(o.items||[])}</div>`:col?`<div class="art">${img(o,320)}<div class="ph">${ic(kindIc[o.k]||'note',30)}</div></div>`:`<div class="art">${img(o,320)}<div class="ph">${ic('note',30)}</div>${EQ}<div class="pb">${ic('play',18)}</div></div>`;
  return`<div class="cd ${isAr?'ar':''} ${cls}${!col&&isCur(o)?' now':''}" data-a="card" data-k="${k}" data-i="${i}" data-src="${esc(src||'')}" data-id="${esc(o.id)}">${a}<b class="ell">${esc(o.t)}</b><span class="ell">${esc(col?(o.s||''):(o.a||''))}</span></div>`}
const cards=(a,src,cls='')=>{const k=reg(a);return`<div class="hs ${cls}">${a.map((o,i)=>card(o,k,i,src)).join('')}</div>`};
const grid=(a,src)=>{const k=reg(a);return`<div class="grid">${a.map((o,i)=>card(o,k,i,src)).join('')}</div>`};
const songcols=(a,src,rank)=>{const k=reg(a);return`<div class="sc">${a.map((s,i)=>row(s,k,i,{src,rank:rank?i+1:0})).join('')}</div>`};
const sk=(n)=>Array(n).fill(`<div class="row"><div class="art sk"></div><div class="mt"><div class="sk" style="height:14px;width:60%;margin-bottom:7px"></div><div class="sk" style="height:11px;width:35%"></div></div></div>`).join('');
const skCards=(n=5,ar)=>`<div class="hs">${Array(n).fill(`<div class="cd sk ${ar?'ar':''}"><div class="art"></div><div class="sk" style="height:12px;width:80%;margin:10px 0 6px"></div><div class="sk" style="height:10px;width:50%"></div></div>`).join('')}</div>`;
const sh=(t,o={})=>`<div class="sh${o.a?' tap':''}" ${o.a?`data-a="${o.a}" ${o.d||''}`:''}><h2>${esc(t)}${o.s?`<small>${esc(o.s)}</small>`:''}</h2>${o.a?`<span class="all">${esc(o.all||'See All')}${ic('chev',18)}</span>`:''}</div>`;
const totalDur=a=>{const s=a.reduce((n,x)=>n+(x.d||0),0);return s>=3600?Math.floor(s/3600)+' hr '+Math.round(s%3600/60)+' min':Math.round(s/60)+' min'};
const empty=(ico,t,s,btn)=>`<div class="empty">${ic(ico,52)}<b>${esc(t)}</b>${esc(s||'')}${btn||''}</div>`;
const backBtn=`<button class="circ" data-a="pop" aria-label="Back">${ic('back',22)}</button>`;
const navbar=(ttl,r='',ov)=>`<div class="nav${ov?' ov':''}"><div class="l">${backBtn}</div><div class="ttl ell" style="padding:0 90px">${esc(ttl)}</div><div class="r">${r}</div></div>`;
const avatar=()=>ME.photo?`<img src="${esc(ME.photo)}" alt="">`:esc((ME.name||'?').trim()[0]||'?');
const greet=()=>{const h=new Date().getHours();return h<5?'Good night':h<12?'Good morning':h<18?'Good afternoon':'Good evening'};
function paneScroll(p){p.addEventListener('scroll',()=>p.classList.toggle('scr',p.scrollTop>46),{passive:true})}

/* ═══════════ Home ═══════════ */
const SHELF={},MIXES={};let LASTUP=0,HOMEREADY=0,io=null,shq=[],shrun=0,shfail=0;
const slim=o=>o;
function renderHome(){const p=$('#p-home');
  p.innerHTML=`<div class="nav"><div class="l"><span class="live" id="live"><i></i><span id="livet">Live</span></span></div><div class="ttl">Home</div><div class="r"><button class="circ" data-a="refresh" aria-label="Refresh">${ic('refresh',19)}</button><button class="mav" data-a="tab" data-t="me" aria-label="Profile">${avatar()}</button></div></div>
  <div class="ptr" id="ptr">${ic('refresh',18)}&nbsp;Refreshing</div><h1 class="lt">${greet()}</h1><div id="qt" class="qt"></div><div id="hero"></div><div id="jb"></div><div id="mfy"></div>
  <div id="shelves">${HOME.shelves.map(s=>`<section class="shelf" data-sid="${s.id}"><div class="sh"><h2>${esc(s.t)}${s.s?`<small>${esc(s.s)}</small>`:''}</h2></div>${s.layout=='songcols'?`<div class="sc">${sk(4)}</div>`:skCards(5,s.layout=='artists')}</section>`).join('')}</div>`;
  HOMEREADY=1;renderQuick();renderJump();
  if(io)io.disconnect();io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){io.unobserve(e.target);queueShelf(e.target.dataset.sid)}}),{root:p,rootMargin:'800px 0px'});
  $$('.shelf',p).forEach(el=>{const s=LS.get('it_sh_'+el.dataset.sid,null);if(s&&!SHELF[el.dataset.sid]){SHELF[el.dataset.sid]=s;paintShelf(el.dataset.sid)}io.observe(el)});
  Object.keys(SHELF).forEach(paintShelf);renderHero();loadMixes();stamp(1)}
function queueShelf(sid,force){shq.push([sid,force]);pumpShelves()}
function pumpShelves(){while(shrun<3&&shq.length){const[sid,f]=shq.shift();shrun++;loadShelf(sid,f).finally(()=>{shrun--;pumpShelves()})}}
async function loadShelf(sid,force){const r=await api('shelf/'+sid+(force?'?f=1':''),null,40000);
  if(r.error||!r.items||!r.items.length){shfail++;if(!SHELF[sid]){const el=$(`.shelf[data-sid="${sid}"]`);if(el&&(r.error||shfail>2))el.style.display='none'}if(shfail>=3&&!Object.keys(SHELF).length&&!$('#hfail'))$('#shelves')?.insertAdjacentHTML('beforebegin',`<div id="hfail">${empty('search',HOME.ytm?'Couldn’t load music':'Music catalog unavailable',HOME.ytm?errText(r.error):'Ask the bot owner to install ytmusicapi.',`<p><button class="btn" data-a="retry">Try again</button></p>`)}</div>`);return}
  $('#hfail')?.remove();const old=SHELF[sid];
  if(!old||old.h!=r.h||force){SHELF[sid]={items:r.items,h:r.h,t:r.t,s:r.s,layout:r.layout};LS.set('it_sh_'+sid,SHELF[sid]);paintShelf(sid,!!old)}
  LASTUP=Date.now();stamp()}
function paintShelf(sid,fade){const d=SHELF[sid],el=$(`.shelf[data-sid="${sid}"]`);if(!d||!el)return;const meta=HOME.shelves.find(s=>s.id==sid)||{t:sid};
  const items=d.items||[];if(!items.length){el.style.display='none';return}el.style.display='';
  const src=meta.t+(meta.s?' · '+meta.s:'');const lay=meta.layout||d.layout;
  const body=lay=='songcols'?songcols(items.slice(0,40),meta.t,sid.startsWith('chart')):lay=='artists'?cards(items,meta.t):cards(items,meta.t);
  el.innerHTML=sh(meta.t,{s:meta.s,a:'shelfall',d:`data-sid="${sid}"`})+body;if(fade)el.classList.add('fade');
  if(sid=='new'||sid=='chart_in')renderHero();markPlaying()}
function stamp(init){const e=$('#livet');if(!e)return;const l=$('#live');const off=!navigator.onLine;l.classList.toggle('off',off);e.textContent=off?'Offline':(init&&!LASTUP?'Live':'Live · '+ago(LASTUP||Date.now()))}
setInterval(stamp,30000);
function renderHero(){const e=$('#hero');if(!e)return;const n=(SHELF.new?.items||[]).slice(0,5),c=(SHELF.chart_in?.items||[])[0];const a=[...(c?[{...c,_l:'#1 in '+(HOME.region||'your country')}]:[]),...n.map(x=>({...x,_l:'New release'}))];
  if(!a.length){e.innerHTML='';return}const k=reg(a);
  e.innerHTML=sh('Featured')+`<div class="hero">${a.map((o,i)=>`<div class="hc" data-a="card" data-k="${k}" data-i="${i}" data-src="Featured" data-id="${esc(o.id)}"><img src="${esc(srcOf(o,544))}" data-f="${esc(fbOf(o,544))}" alt="" decoding="async"><div class="cap"><div><small>${esc(o._l)}</small><b class="ell">${esc(o.t)}</b><span class="ell">${esc(o.k?o.s:o.a)}</span></div><div class="go">${ic('play',20)}</div></div></div>`).join('')}</div>`}
function renderQuick(){const e=$('#qt');if(!e)return;const L=LIB,n=x=>x+(x==1?' song':' songs');
  const t=(cls,inner,title,sub,attrs)=>`<button class="tile ${cls}" ${attrs}><div class="ic">${inner}</div><div style="min-width:0"><b>${esc(title)}</b>${sub?`<small>${esc(sub)}</small>`:''}</div></button>`;
  let h=t('fav',ic('hf',26),'Favorites',n(L.favs.length),'data-a="lib" data-kind="fav"')+t('lik',ic('bm',26),'Liked',L.saved.length+' saved','data-a="liked"')+t('rec',ic('clock',26),'Recently played',n(L.recent.length),'data-a="lib" data-kind="rec"');
  const pls=L.playlists.slice(-5).reverse();
  h+=pls.map(p=>t('pl',p.tracks.length>=4?mosaic(p.tracks):p.tracks[0]?img(p.tracks[0],128):ic('lib',24),p.name,n(p.tracks.length),`data-a="pld" data-id="${p.id}"`)).join('');
  if(pls.length<5)h+=t('new',ic('plus',26),'New playlist','','data-a="newpl"');e.innerHTML=h.split('</button>').filter(x=>x.trim()).slice(0,8).map(x=>x+'</button>').join('')}
function renderJump(){const e=$('#jb');if(!e)return;const r=LIB.recent;e.innerHTML=r.length?sh('Jump back in',{a:'lib',d:'data-kind="rec"'})+cards(r.slice(0,20),'Recently played'):''}
async function loadMixes(){if(!LIB.recent.length)return;const r=await cget('mixes',900000);const e=$('#mfy');if(!e||!r.items?.length)return;r.items.forEach(m=>MIXES[m.id]=m);
  e.innerHTML=sh('Made for you',{s:'Mixes built from what you listen to'})+cards(r.items,'Made for you')}

/* detail screens */
const DETC={};
function openDetail(kind,id,pre={}){const sid=kind+':'+id;if(topId()==sid)return;
  const cover=kind=='ar'?`<div class="ahero"><h1 class="ell">${esc(pre.t||'')}</h1></div>`:`<div class="dh"><div class="art sk" style="aspect-ratio:1"></div><h1>${esc(pre.t||'')}</h1></div>`;
  setScreen(sid,navbar(pre.t||'','',kind=='ar')+cover+`<div style="margin-top:14px">${sk(7)}</div>`);
  cget(`b/${kind}/${id}`,600000).then(r=>{if(topId()!=sid)return;
    if(r.error){setScreen(sid,navbar('')+empty('search','Couldn’t open this',errText(r.error),`<p><button class="btn" data-a="redetail" data-kind="${kind}" data-id="${id}">Try again</button></p>`));return}
    DETC[sid]=r;kind=='ar'?renderArtist(sid,r):setScreen(sid,detailHtml({...r,src:r.t,num:kind=='al',save:1}))})}
function saveBtn(o){const on=isSaved(o.k,o.id);return`<button class="pill sq${on?' on':''}" data-a="save" data-sid="${esc(o.k+':'+o.id)}" aria-label="${on?'Remove from Liked':'Add to Liked'}">${ic(on?'bm':'bmo',22)}</button>`}
function paintSaves(){$$('[data-a="save"]').forEach(b=>{const[k,id]=b.dataset.sid.split(':');const on=isSaved(k,id);b.classList.toggle('on',on);b.innerHTML=ic(on?'bm':'bmo',22)})}
function detailHtml(o){const items=o.items||[],k=reg(items),src=o.src||o.t,real=items.length;
  const cover=o.mosaic&&items.length>=4?`<div class="art">${mosaic(items)}</div>`:`<div class="art">${img(o.c?o:items[0]||{},560)}<div class="ph">${ic(kindIc[o.k]||'note',48)}</div></div>`;
  const who=o.k=='al'&&o.an?`<button class="who ell" data-a="artistn" data-name="${esc(o.an)}" data-id="${esc(o.ar||'')}">${esc(o.an)}</button>`:o.who?`<div class="who ell" style="color:var(--fg)">${esc(o.who)}</div>`:'';
  const hc=o.items&&o.items[0]?hsl(hueOf(o.items[0].id),.5,.4):'60,60,80';
  return navbar(o.t,o.more||'')+`<div class="dh">${cover}<h1>${esc(o.t)}</h1>${who}<div class="meta">${esc([o.k=='al'?(o.s||'').split(' · ').slice(1).join(' · '):o.s,real?real+(real==1?' song':' songs')+' · '+totalDur(items):''].filter(Boolean).join(' · '))}</div>${o.ds?`<div class="ds">${esc(o.ds)}</div>`:''}</div>
  <div class="btns"><button class="pill fill" data-a="playall" data-k="${k}" data-src="${esc(src)}">${ic('play',22)}Play</button><button class="pill" data-a="playall" data-k="${k}" data-sh="1" data-src="${esc(src)}">${ic('shuf',20)}Shuffle</button>${o.save?saveBtn(o):''}${real?`<button class="pill sq" data-a="addall" data-k="${k}" aria-label="Add all to playlist">${ic('plus',22)}</button>`:''}</div>
  ${real?list(items,{src,pl:o.pl,num:o.num}):empty('note','Nothing here yet',o.pl?'Add songs from anywhere with “Add to playlist”.':'')}${real?`<div class="foot">${real} ${real==1?'song':'songs'}, ${totalDur(items)}</div>`:''}`}
function renderArtist(sid,r){const items=r.items||[],k=reg(items),src=r.t;
  const hid=items.slice(5);const mk=(t,a,all)=>a&&a.length?sh(t)+cards(a,t):'';
  const html=navbar(r.t,'',1)+`<div class="ahero">${r.c?`<img src="${esc(srcOf(r,800))}" alt="" decoding="async">`:''}<h1>${esc(r.t)}</h1></div>
  <div class="btns" style="margin-top:6px"><button class="pill fill" data-a="playall" data-k="${k}" data-src="${esc(src)}">${ic('play',22)}Play</button><button class="pill" data-a="playall" data-k="${k}" data-sh="1" data-src="${esc(src)}">${ic('shuf',20)}Shuffle</button>${saveBtn({...r,k:'ar'})}${r.radio||items[0]?`<button class="pill sq" data-a="artradio" data-k="${k}" aria-label="Artist radio">${ic('radio',22)}</button>`:''}</div>
  ${r.s?`<div class="dim" style="font-size:13px;margin:-2px 0 4px">${esc(r.s)}${r.views?' · '+esc(r.views):''}</div>`:''}
  ${items.length?sh('Top songs')+list(items.slice(0,5),{src})+(hid.length?`<div class="hid" hidden>${hid.map((s,i)=>row(s,k,i+5,{src})).join('')}</div><button class="more-btn" data-a="reveal">Show all ${items.length}</button>`:''):''}
  ${mk('Albums',r.albums)}${mk('Singles & EPs',r.singles)}${mk('Fans also like',r.related)}
  ${r.ds?sh('About')+`<div class="about c" id="about">${esc(r.ds)}</div><button class="more-btn" data-a="aboutmore">More</button>`:''}`;
  setScreen(sid,html)}

function openList(o){const sid=o.id;setScreen(sid,detailHtml({...o,src:o.src||o.t}))}
function openPlaylist(id){const p=LIB.playlists.find(x=>x.id==id);if(!p){if(STACK.length)popScreen();return}
  openList({id:'pl:'+id,t:p.name,s:'Playlist',items:p.tracks,pl:id,mosaic:1,src:p.name,more:`<button class="circ" data-a="plmore" data-id="${id}" aria-label="Playlist options">${ic('more',22)}</button>`})}
function openLib(kind){const m={fav:['Favorites',LIB.favs,'Songs you love'],rec:['Recently played',LIB.recent,'Latest first']}[kind];openList({id:'lib:'+kind,t:m[0],s:m[2],items:m[1],mosaic:1,src:m[0]})}
function openLiked(){const S=LIB.saved,by=k=>S.filter(x=>x.k==k);
  const sec=(t,a)=>a.length?sh(t)+cards(a,t):'';
  setScreen('liked',navbar('Liked')+`<h1 class="lt" style="margin-top:4px">Liked</h1>`+(S.length?sec('Albums',by('al'))+sec('Playlists',by('pl'))+sec('Artists',by('ar')):empty('bmo','Nothing liked yet','Tap the bookmark on any album, playlist or artist to keep it here.')))}
function openGrid(title,items,id){setScreen('grid:'+(id||title),navbar(title)+`<h1 class="lt" style="margin-top:4px">${esc(title)}</h1>`+(items[0]&&!items[0].k?`<div class="btns" style="margin-top:0"><button class="pill fill" data-a="playall" data-k="${reg(items)}" data-src="${esc(title)}">${ic('play',22)}Play</button><button class="pill" data-a="playall" data-k="${LC}" data-sh="1" data-src="${esc(title)}">${ic('shuf',20)}Shuffle</button></div>${list(items,{src:title,rank:/Top Songs|Top songs/.test(title)})}`:grid(items,title)))}
function openShelfAll(sid){const d=SHELF[sid],m=HOME.shelves.find(s=>s.id==sid);if(d)openGrid(m.t+(m.s?' · '+m.s:''),d.items,sid)}
async function openCat(id){const c=HOME.cats.find(x=>x.id==id)||{t:id,col:['#555','#222']};const sid='cat:'+id;if(topId()==sid)return;
  const head=`<div style="margin:-2px -16px 6px;padding:calc(var(--st) + 66px) 16px 20px;background:linear-gradient(160deg,${c.col[0]},${c.col[1]});position:relative"><h1 style="font-size:38px;font-weight:800;letter-spacing:-1px;color:#fff">${esc(c.t)}</h1></div>`;
  const nb=`<div class="nav" style="position:absolute;left:0;right:0;top:0;margin:0"><div class="l">${backBtn}</div></div>`;
  setScreen(sid,nb+head+sk(6));
  const r=await cget('cat/'+id,600000);if(topId()!=sid)return;
  if(r.error)return setScreen(sid,nb+head+empty('search','Couldn’t load '+c.t,errText(r.error),`<p><button class="btn" data-a="recat" data-id="${id}">Try again</button></p>`));
  const body=(r.sections||[]).map(s=>{if(s.layout=='list'){const k=reg(s.items);return sh(s.t,{s:s.items.length+' songs'})+`<div class="btns" style="margin-top:0"><button class="pill fill" data-a="playall" data-k="${k}" data-src="${esc(c.t)}">${ic('play',22)}Play</button><button class="pill" data-a="playall" data-k="${k}" data-sh="1" data-src="${esc(c.t)}">${ic('shuf',20)}Shuffle</button></div>`+list(s.items,{src:c.t+' · Top songs',rank:1})}
    const kk=reg(s.items);return sh(s.t,{a:s.items.length>6?'gridall':'',d:`data-k="${kk}" data-t="${esc(c.t+' · '+s.t)}"`})+cards(s.items,c.t+' · '+s.t,s.layout=='artists'?'':'')}).join('');
  setScreen(sid,nb+head+(body||empty('note','Nothing here yet','Try again in a moment.')),hsl(hueOf(id),.5,.4))}

/* ═══════════ Search ═══════════ */
const SQ={q:'',res:null,filter:'all',loading:0,sug:[],err:''};let sT;
const RS=()=>LS.get('it_rs',[]);const addRS=q=>{q=q.trim();if(q.length<2)return;LS.set('it_rs',[q,...RS().filter(x=>x.toLowerCase()!=q.toLowerCase())].slice(0,12))};
function renderSearch(){const p=$('#p-search');
  p.innerHTML=`<div style="height:calc(var(--st) + 10px)"></div><h1 class="lt" style="margin-top:6px">Search</h1><div class="sbar"><div class="srch">${ic('search',20)}<input id="q" type="search" placeholder="Artists, songs, albums" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="search" value="${esc(SQ.q)}"><button data-a="qx" id="qx" aria-label="Clear" style="display:${SQ.q?'flex':'none'}">${ic('close',18)}</button></div></div><div id="res"></div>`;
  const q=$('#q');q.oninput=()=>{SQ.q=q.value;$('#qx').style.display=q.value?'flex':'none';clearTimeout(sT);if(!q.value.trim()){SQ.res=null;SQ.sug=[];SQ.loading=0;return paintSearch()}sT=setTimeout(()=>doSearch(),320);suggest(q.value.trim())};
  q.onkeydown=e=>{if(e.key=='Enter'){clearTimeout(sT);q.blur();doSearch(1)}};paintSearch()}
async function suggest(q){if(q.length<2)return;const r=await cget('suggest?q='+encodeURIComponent(q),3600000);if(SQ.q.trim()==q&&r.items){SQ.sug=r.items.filter(x=>x.toLowerCase()!=q.toLowerCase()).slice(0,6);if(!SQ.res||SQ.loading)paintSearch()}}
async function doSearch(enter){const q=SQ.q.trim();if(!q)return;SQ.loading=1;SQ.err='';SQ.filter='all';paintSearch();
  const r=await cget('search2?q='+encodeURIComponent(q),600000,enter);if(SQ.q.trim()!=q)return;SQ.loading=0;
  if(r.error&&!(r.songs||[]).length){SQ.err=r.error;SQ.res=null}else{SQ.res=r;if(enter)addRS(q);else if((r.songs||[]).length>2)addRS(q)}paintSearch()}
function paintSearch(){const el=$('#res');if(!el||tab!='search')return;const q=SQ.q.trim();
  if(!q){const rs=RS(),groups=['India','Moods','Genres','Decades'];
    el.innerHTML=(rs.length?sh('Recent searches',{a:'rsclear',all:'Clear'})+`<div class="chips">${rs.map(x=>`<button class="chip" data-a="sugg" data-q="${esc(x)}">${ic('clock',15)}${esc(x)}</button>`).join('')}</div>`:'')+
      groups.map(g=>{const cs=HOME.cats.filter(c=>c.g==g);return cs.length?`<div class="grp-t">${g=='India'?'Indian music':g=='Moods'?'Moods & moments':g}</div><div class="cats">${cs.map(c=>`<button class="cat" style="background:linear-gradient(135deg,${c.col[0]},${c.col[1]})" data-a="cat" data-id="${c.id}"><span>${esc(c.t)}</span></button>`).join('')}</div>`:''}).join('');return}
  const sugs=SQ.sug.length&&(!SQ.res||SQ.loading)?SQ.sug.map(x=>`<button class="sug" data-a="sugg" data-q="${esc(x)}">${ic('search',18)}<span class="ell">${esc(x)}</span></button>`).join(''):'';
  if(SQ.loading){el.innerHTML=sugs+sk(7);return}
  if(SQ.err){el.innerHTML=empty('search','Search failed',errText(SQ.err),`<p><button class="btn" data-a="retrysearch">Retry</button></p>`);return}
  const r=SQ.res;if(!r)return;const S=r.songs||[],Al=r.albums||[],Ar=r.artists||[],P=r.playlists||[];
  if(!S.length&&!Al.length&&!Ar.length&&!P.length){el.innerHTML=sugs+empty('search','No results for “'+q+'”','Check the spelling or try a different search.');return}
  const f=SQ.filter,chips=[['all','All'],['songs','Songs',S],['albums','Albums',Al],['artists','Artists',Ar],['playlists','Playlists',P]].filter(c=>!c[2]||c[2].length);
  let h=`<div class="chips">${chips.map(c=>`<button class="chip${f==c[0]?' on':''}" data-a="sfilter" data-f="${c[0]}">${c[1]}</button>`).join('')}</div>`;
  if(f=='all'){const t=r.top;
    if(t){const col=t.type!='song',k=reg([t]);h+=sh('Top result')+`<div class="top1${t.type=='artist'?' ar':''}" data-a="card" data-k="${k}" data-i="0" data-src="Search" data-id="${esc(t.id)}">${art(t,300)}<div style="min-width:0;flex:1"><b class="ell">${esc(t.t)}</b><span class="ell">${t.type=='artist'?'Artist':t.type=='album'?'Album · '+esc(t.s):'Song · '+esc(t.a)}</span></div><div class="acc">${ic('play',34)}</div></div>`}
    if(S.length){const k=reg(S);h+=sh('Songs',{a:S.length>5?'sfilter':'',d:'data-f="songs"'})+list(S.slice(0,5),{src:'Search · '+q})}
    if(Ar.length)h+=sh('Artists',{a:'sfilter',d:'data-f="artists"'})+cards(Ar,'Search');
    if(Al.length)h+=sh('Albums',{a:'sfilter',d:'data-f="albums"'})+cards(Al,'Search');
    if(P.length)h+=sh('Playlists',{a:'sfilter',d:'data-f="playlists"'})+cards(P,'Search')}
  else if(f=='songs'){const k=reg(S);h+=`<div class="btns" style="margin-top:6px"><button class="pill fill" data-a="playall" data-k="${k}" data-src="Search · ${esc(q)}">${ic('play',22)}Play all</button><button class="pill" data-a="playall" data-k="${k}" data-sh="1" data-src="Search · ${esc(q)}">${ic('shuf',20)}Shuffle</button></div>`+list(S,{src:'Search · '+q})}
  else h+='<div style="margin-top:10px"></div>'+grid(f=='albums'?Al:f=='artists'?Ar:P,'Search');
  el.innerHTML=h;markPlaying()}
function openSearchFor(q){SQ.q=q;SQ.res=null;clearScreens();tab='search';render();doSearch(1)}

/* ═══════════ Library ═══════════ */
let LB='playlists';
function renderLib(){const p=$('#p-lib');const L=LIB,n=x=>x+(x==1?' song':' songs');
  const seg=[['playlists','Playlists'],['songs','Songs'],['albums','Albums'],['artists','Artists']];
  let body='';
  if(LB=='playlists'){
    const sm=[['fav','hf','Favorites',n(L.favs.length),'linear-gradient(135deg,#ff5e7a,#b3123a)','lib','data-kind="fav"'],['lik','bm','Liked',L.saved.length+' saved','linear-gradient(135deg,#b06bff,#4b2fb3)','liked',''],['rec','clock','Recently played',n(L.recent.length),'linear-gradient(135deg,#4cb4ff,#1b4bb8)','lib','data-kind="rec"']];
    body=sm.map(([c,i,t,s,g,a,d])=>`<button class="li" data-a="${a}" ${d}><div class="art g" style="background:${g}">${ic(i,26)}</div><div class="mt"><b>${t}</b><span>${s}</span></div><span class="chev">${ic('chev',22)}</span></button>`).join('')+
      `<button class="li" data-a="newpl"><div class="art g" style="background:var(--fill);color:var(--acc)">${ic('plus',28)}</div><div class="mt"><b style="color:var(--acc)">New playlist</b><span>Collect songs your way</span></div></button>`+
      L.playlists.slice().reverse().map(pl=>`<button class="li" data-a="pld" data-id="${pl.id}"><div class="art">${pl.tracks.length>=4?mosaic(pl.tracks):pl.tracks[0]?img(pl.tracks[0],128):`<div class="ph">${ic('lib',24)}</div>`}</div><div class="mt"><b class="ell">${esc(pl.name)}</b><span>${n(pl.tracks.length)}</span></div><span class="chev">${ic('chev',22)}</span></button>`).join('')+
      L.saved.filter(x=>x.k=='pl').map((o,i,a)=>{const k=reg(a);return`<button class="li" data-a="card" data-k="${k}" data-i="${i}"><div class="art">${img(o,128)}<div class="ph">${ic('lib',24)}</div></div><div class="mt"><b class="ell">${esc(o.t)}</b><span class="ell">Playlist · ${esc(o.s||'Saved')}</span></div><span class="chev">${ic('chev',22)}</span></button>`}).join('')}
  else if(LB=='songs'){const k=reg(L.favs);body=L.favs.length?`<div class="btns" style="margin-top:2px"><button class="pill fill" data-a="playall" data-k="${k}" data-src="Favorites">${ic('play',22)}Play</button><button class="pill" data-a="playall" data-k="${k}" data-sh="1" data-src="Favorites">${ic('shuf',20)}Shuffle</button></div>`+list(L.favs,{src:'Favorites'}):empty('heart','No favorites yet','Tap the heart on a song to add it here. Favorites also sync with /fav in the bot.')}
  else if(LB=='albums'){const a=L.saved.filter(x=>x.k=='al');body=a.length?grid(a,'Liked albums'):empty('album','No albums yet','Tap the bookmark on an album to keep it here.')}
  else{const sv=L.saved.filter(x=>x.k=='ar');const seen=new Set(sv.map(x=>x.t.toLowerCase()));const pl=L.artists.filter(a=>!seen.has(a.name.toLowerCase())).map(a=>({k:'ar',id:a.ar||'',t:a.name,s:a.n+' plays',c:a.c,_n:1}));const all=[...sv,...pl];
    body=all.length?grid(all,'Artists'):empty('user','No artists yet','Artists you like or listen to a lot will show up here.')}
  p.innerHTML=`<div class="nav"><div class="l"></div><div class="ttl">Library</div><div class="r"><button class="circ acc" data-a="newpl" aria-label="New playlist">${ic('plus',22)}</button></div></div><h1 class="lt">Library</h1><div class="chips" style="margin-bottom:8px">${seg.map(([k,t])=>`<button class="chip${LB==k?' on':''}" data-a="seg" data-s="${k}">${t}</button>`).join('')}</div>${body}`;markPlaying()}

/* ═══════════ Profile ═══════════ */
const streakOf=d=>{let n=0,t=new Date();if(!(d[dayKey(t)]>=30))t.setDate(t.getDate()-1);while(d[dayKey(t)]>=30){n++;t.setDate(t.getDate()-1)}return n};
function countUp(el){const to=+el.dataset.n,fmtf=el.dataset.f;const t0=performance.now();const step=t=>{const p=Math.min(1,(t-t0)/700),v=to*(1-Math.pow(1-p,3));el.textContent=fmtf=='h'?(to<3600?Math.round(v/60)+'m':(v/3600).toFixed(1)+'h'):Math.round(v);if(p<1)requestAnimationFrame(step)};requestAnimationFrame(step)}
function renderMe(quiet){const p=$('#p-me'),L=LIB,sc=p.scrollTop;const streak=streakOf(L.days),a=L.artists[0],k=reg(L.top);
  const days=[...Array(7)].map((_,i)=>{const d=new Date();d.setDate(d.getDate()-(6-i));return{k:dayKey(d),l:d.toLocaleDateString(undefined,{weekday:'short'})[0],t:i==6}});
  const vals=days.map(d=>L.days[d.k]||0),mx=Math.max(60,...vals),tot=vals.reduce((x,y)=>x+y,0);
  const since=L.since?new Date(L.since*1000).toLocaleDateString(undefined,{month:'short',year:'numeric'}):'';
  const BD=[['Starter','note',L.plays>=1],['Regular','play',L.plays>=50],['Marathon','clock',L.secs>=36000],['Collector','hf',L.favs.length>=10],['Curator','lib',L.playlists.length>=3],['On fire','fire',streak>=7]];
  const topA=L.artists.slice(0,5),maxA=topA[0]?.n||1;
  p.innerHTML=`<div class="nav"><div class="l"></div><div class="ttl">Profile</div><div class="r"><button class="circ" data-a="refresh" aria-label="Refresh">${ic('refresh',19)}</button></div></div>
  <div class="pf"><div class="av"><div>${avatar()}</div></div><h1 class="ell">${esc(ME.name||'You')}</h1><div class="un">${ME.username?'@'+esc(ME.username):'Music lover'}</div>
  <div class="tags">${streak?`<span class="tag">${ic('fire',15)}${streak}-day streak</span>`:''}${since?`<span class="tag">Listening since ${esc(since)}</span>`:''}</div></div>
  <div class="stats"><div class="stat gl a">${ic('play',22)}<b data-n="${L.plays}">${L.plays}</b><span>Songs played</span></div><div class="stat gl b">${ic('clock',22)}<b data-n="${L.secs}" data-f="h">${L.secs<3600?Math.round(L.secs/60)+'m':(L.secs/3600).toFixed(1)+'h'}</b><span>Listening time</span></div><div class="stat gl c">${ic('hf',22)}<b data-n="${L.favs.length}">${L.favs.length}</b><span>Favorites</span></div><div class="stat gl d">${ic('lib',22)}<b data-n="${L.playlists.length}">${L.playlists.length}</b><span>Playlists</span></div></div>
  <div class="wk gl"><div class="top"><b>This week</b><span>${tot<3600?Math.round(tot/60)+' min':(tot/3600).toFixed(1)+' hr'} · ${Math.round(tot/7/60)} min a day</span></div><div class="bars">${days.map((d,i)=>`<div class="${d.t?'t':''}"><i style="height:${Math.max(5,vals[i]/mx*100)}%"></i><em>${d.l}</em></div>`).join('')}</div></div>
  ${a?sh('Top artist')+`<div class="ta gl" data-a="artistn" data-name="${esc(a.name)}" data-id="${esc(a.ar||'')}"><div class="art">${img({id:a.id,c:a.c},256)}<div class="ph">${ic('user',34)}</div></div><div style="min-width:0"><b class="ell">${esc(a.name)}</b><span>${a.n} ${a.n==1?'play':'plays'}</span></div></div>`:''}
  ${topA.length>1?sh('Your artists')+`<div class="gl" style="padding:8px 16px">${topA.map((x,i)=>`<button class="rk" data-a="artistn" data-name="${esc(x.name)}" data-id="${esc(x.ar||'')}"><span class="n">${i+1}</span><div class="art">${img({id:x.id,c:x.c},128)}</div><div class="mt"><b class="ell">${esc(x.name)}</b><div class="bar"><i style="width:${Math.max(6,x.n/maxA*100)}%"></i></div></div><em>${x.n}</em></button>`).join('')}</div>`:''}
  ${L.top.length?sh('Your top songs')+list(L.top.slice(0,5),{src:'Your top songs',plays:1}):''}
  ${sh('Badges',{s:BD.filter(b=>b[2]).length+' of '+BD.length+' earned'})}<div class="badges">${BD.map(b=>`<div class="bdg gl${b[2]?' on':''}"><i>${ic(b[1],20)}</i>${b[0]}</div>`).join('')}</div>
  ${sh('Appearance')}<div class="grp gl"><div><span>Theme</span><div class="seg">${['auto','dark','light'].map(x=>`<button data-a="th" data-v="${x}" class="${ST.theme==x?'on':''}">${x[0].toUpperCase()+x.slice(1)}</button>`).join('')}</div></div><div><span>Accent</span><div class="dots">${['#fa2d48','#ff375f','#ff9f0a','#30d158','#0a84ff','#bf5af2'].map(c=>`<button class="dot${ST.accent==c?' on':''}" data-a="accent" data-c="${c}" style="background:${c}" aria-label="Accent ${c}"></button>`).join('')}</div></div>
  ${tg.isVersionAtLeast?.('8.0')?`<button data-a="full"><span>Full screen<small>Hide Telegram’s top bar</small></span><div class="sw${ST.full?' on':''}"></div></button>`:''}<button data-a="lite"><span>Reduce effects<small>Smoother on slower phones</small></span><div class="sw${ST.lite?' on':''}"></div></button></div>
  ${sh('Playback')}<div class="grp gl"><button data-a="autoplay"><span>Autoplay<small>Keep going with similar songs when the queue ends</small></span><div class="sw${ST.autoplay?' on':''}"></div></button><button data-a="speed"><span>Playback speed</span><span class="dim">${ST.speed}×</span></button><button data-a="sleep"><span>Sleep timer</span><span class="dim">${SLEEP?'On':'Off'}</span></button></div>
  ${sh('Data')}<div class="grp gl"><button data-a="clearhist" class="acc"><span>Clear listening history</span></button><button data-a="clearsearch"><span>Clear recent searches</span></button></div>
  <div style="text-align:center;margin:26px 0 6px" class="dim"><b style="color:var(--fg)">${esc(CFG.name||'Nitya Tunes')}</b><br>Made by <span class="acc" data-a="tl" data-u="https://t.me/Nityamuscbot">𓆩꯭𝐌𝗮𝘅𝘅𓏲</span></div>`;
  p.scrollTop=sc;if(!quiet)$$('.stat b[data-n]',p).forEach(countUp);markPlaying()}

/* ═══════════ render / tabs ═══════════ */
const TABS=[['home','Home','home'],['search','Search','search'],['lib','Library','lib'],['me','Profile','user']];
const DONE={};
function render(only){TABS.forEach(([t])=>{$('#p-'+t).classList.toggle('on',t==tab)});
  $$('#tabs button').forEach(b=>b.classList.toggle('on',b.dataset.t==tab));
  if(tab=='home'){if(!DONE.home){DONE.home=1;renderHome()}}else if(tab=='search'){if(!DONE.search||only){DONE.search=1;renderSearch()}}else if(tab=='lib')renderLib();else renderMe();markPlaying()}
let bt;function bump(){clearTimeout(bt);bt=setTimeout(()=>{if(HOMEREADY){renderQuick();renderJump()}if(tab=='lib')renderLib();if(tab=='me')renderMe(true);paintSaves();heart();
  const t=topId();if(t=='lib:fav')openLib('fav');else if(t=='lib:rec')openLib('rec');else if(t.startsWith('pl:')&&LIB.playlists.some(p=>p.id==t.slice(3)))openPlaylist(t.slice(3));else if(t=='liked')openLiked()},140)}

/* ═══════════ actions ═══════════ */
const A_={
 tab(x){const t=x.dataset.t;if(t==tab&&!STACK.length){const p=$('#p-'+t);p.scrollTo({top:0,behavior:'smooth'});return}tab=t;clearScreens();render();hapS()},
 card(x){const o=LISTS[x.dataset.k]?.[+x.dataset.i];if(!o)return;
  if(o.k=='mix'){return openList({id:'mix:'+o.id,t:o.t,s:'Made for you',items:o.items,mosaic:1,src:o.t})}
  if(o.k){if(!o.id)return openArtistByName(o.t);return openDetail(o.k,o.id,o)}
  if(x.closest('#res'))addRS(SQ.q);play(LISTS[x.dataset.k],+x.dataset.i,x.dataset.src)},
 play(x){const a=LISTS[x.dataset.k];if(!a)return;if(x.closest('#res'))addRS(SQ.q);play(a,+x.dataset.i,x.dataset.src)},
 menu(x){const s=LISTS[x.dataset.k]?.[+x.dataset.i];if(s)menu(s,{pl:x.dataset.pl||undefined})},
 playall(x){const a=LISTS[x.dataset.k];if(!a||!a.length)return;SH=!!x.dataset.sh;paintToggles();play(a,SH?Math.random()*a.length|0:0,x.dataset.src)},
 addall(x){const a=LISTS[x.dataset.k];if(a&&a.length)pickPl(a)},
 artradio(x){const a=LISTS[x.dataset.k];if(a&&a[0])startRadio(a[0])},
 miniclose(){closePlayer()},toggle(){toggle()},next(){next()},prev(){prev()},shuffle(){toggleShuffle()},repeat(){cycleRepeat()},
 opennp(){openNP(1)},npclose(){openNP(0)},npmenu(){if(cur)menu(cur)},npfav(){if(cur)toggleFav(cur)},view(x){setView(x.dataset.v)},
 npartist(){if(cur&&cur.a){openNP(0);openArtistByName(priArtist(cur.a),cur.ar)}},
 pop(){popScreen()},sheetclose(){closeSheet()},
 artistn(x){openArtistByName(x.dataset.name,x.dataset.id||'')},
 cat(x){openCat(x.dataset.id)},recat(x){const id=x.dataset.id;MC.delete('cat/'+id);const t=STACK.pop();t&&t.remove();openCat(id)},
 redetail(x){const{kind,id}=x.dataset;MC.delete(`b/${kind}/${id}`);const t=STACK.pop();t&&t.remove();openDetail(kind,id)},
 shelfall(x){openShelfAll(x.dataset.sid)},gridall(x){const a=LISTS[x.dataset.k];if(a)openGrid(x.dataset.t,a)},
 lib(x){openLib(x.dataset.kind)},liked(){openLiked()},pld(x){openPlaylist(x.dataset.id)},seg(x){LB=x.dataset.s;renderLib()},
 save(x){const sid=x.dataset.sid,o=DETC[sid];if(o)toggleSave(o)},
 reveal(x){const h=x.previousElementSibling;if(h){h.hidden=false;x.remove();markPlaying()}},aboutmore(x){$('#about')?.classList.remove('c');x.remove()},
 plmore(x){const id=x.dataset.id,p=LIB.playlists.find(q=>q.id==id);if(!p)return;sheet(`<b style="font-size:19px;display:block;margin:2px 0 6px">${esc(p.name)}</b><button class="o" data-a="plren" data-id="${id}">${ic('edit',22)}Rename</button><button class="o" data-a="plq" data-id="${id}">${ic('q',22)}Add all to queue</button><button class="o red" data-a="pldel" data-id="${id}">${ic('trash',22)}Delete playlist</button>`)},
 plren(x){const id=x.dataset.id,p=LIB.playlists.find(q=>q.id==id);ask('Rename playlist',p.name,async n=>{if(await plOp({op:'rename',id,name:n})){closeSheet();openPlaylist(id)}})},
 plq(x){const p=LIB.playlists.find(q=>q.id==x.dataset.id);if(!p||!p.tracks.length)return closeSheet();if(!Q.length)play(p.tracks,0,p.name);else{Q.push(...p.tracks);toast('Added to queue')}closeSheet()},
 pldel(x){const id=x.dataset.id;confirmSheet('Delete this playlist?','Delete',async()=>{if(await plOp({op:'del',id})){closeSheet();popScreen();toast('Playlist deleted')}})},
 newpl(){SS={s:null};ask('New playlist','',async n=>{if(await plOp({op:'new',name:n})){closeSheet();toast('Playlist created')}})},
 act(x){ACT[x.dataset.act]?.()},
 async addpl(x){const id=x.dataset.id,m=songsOf();if(!m.length)return;if(await plOp({op:'addmany',id,songs:m})){toast('Added to playlist');closeSheet()}},
 askok(){const v=$('#ai')?.value.trim();if(v&&ASK)ASK(v)},confok(){ASK&&ASK()},
 sugg(x){SQ.q=x.dataset.q;if(tab!='search'){tab='search';clearScreens()}render(1);doSearch(1)},sfilter(x){SQ.filter=x.dataset.f;paintSearch();$('#p-search').scrollTo({top:0})},
 rsclear(){LS.set('it_rs',[]);paintSearch()},qx(){SQ.q='';SQ.res=null;SQ.sug=[];SQ.loading=0;const q=$('#q');if(q){q.value='';q.focus()}$('#qx').style.display='none';paintSearch()},retrysearch(){doSearch(1)},
 refresh(){refreshAll(1)},retry(){shfail=0;$('#hfail')?.remove();HOME.shelves.forEach(s=>queueShelf(s.id,true))},
 th(x){ST.theme=x.dataset.v;saveSet();applyTheme();renderMe(true)},accent(x){ST.accent=x.dataset.c;saveSet();applyTheme();renderMe(true)},
 full(){ST.full=!ST.full;saveSet();applyFull();renderMe(true)},lite(){ST.lite=!ST.lite;saveSet();applyTheme();renderMe(true)},
 autoplay(){ST.autoplay=!ST.autoplay;saveSet();renderMe(true)},autoplay_q(){ST.autoplay=!ST.autoplay;saveSet();showQ();toast(ST.autoplay?'Autoplay on':'Autoplay off',1300);if(ST.autoplay)more(1)},
 speed(){sheet('<b style="font-size:19px;display:block;margin:2px 0 6px">Playback speed</b>'+[.5,.75,1,1.25,1.5,2].map(v=>`<button class="o${ST.speed==v?' sel':''}" data-a="setspd" data-v="${v}">${ic('speed',22)}${v==1?'Normal (1×)':v+'×'}${ST.speed==v?`<span style="margin-left:auto">${ic('check',20)}</span>`:''}</button>`).join(''))},
 setspd(x){setSpeed(+x.dataset.v);closeSheet();if(tab=='me')renderMe(true)},
 sleep(){sheet('<b style="font-size:19px;display:block;margin:2px 0 6px">Sleep timer</b>'+[[0,'Off'],[5,'5 minutes'],[15,'15 minutes'],[30,'30 minutes'],[45,'45 minutes'],[60,'1 hour'],['eos','End of this song']].map(([v,t])=>`<button class="o" data-a="setslp" data-v="${v}">${ic('timer',22)}${t}</button>`).join(''))},
 setslp(x){const v=x.dataset.v;setSleep(v=='eos'?'eos':+v);closeSheet();if(tab=='me')renderMe(true)},
 clearhist(){confirmSheet('Clear your listening history and stats?','Clear history',async()=>{await api('clear',{what:'all'});LIB.recent=[];LIB.top=[];LIB.artists=[];LIB.plays=0;LIB.secs=0;LIB.days={};closeSheet();toast('History cleared');bump()})},
 clearsearch(){LS.set('it_rs',[]);toast('Search history cleared')},
 tl(x){try{tg.openTelegramLink?tg.openTelegramLink(x.dataset.u):window.open(x.dataset.u)}catch(e){}},
 lyrseek(x){seekTo(+x.dataset.ts)},
 qplay(x){QI=+x.dataset.i;load();showQ()},
 qrm(x){const i=+x.dataset.i;if(i==QI)return;Q.splice(i,1);if(i<QI)QI--;showQ()},
 qup(x){const i=+x.dataset.i;if(i<=0)return;[Q[i-1],Q[i]]=[Q[i],Q[i-1]];if(QI==i)QI--;else if(QI==i-1)QI++;showQ()},
 qdn(x){const i=+x.dataset.i;if(i>=Q.length-1)return;[Q[i+1],Q[i]]=[Q[i],Q[i+1]];if(QI==i)QI++;else if(QI==i+1)QI--;showQ()},
 qedit(){QEDIT=!QEDIT;showQ()}};
async function toggleSave(o){const on0=isSaved(o.k,o.id),rec={k:o.k,id:o.id,t:o.t,s:o.s||'',c:o.c||''};
  LIB.saved=on0?LIB.saved.filter(x=>!(x.k==o.k&&x.id==o.id)):[rec,...LIB.saved];paintSaves();bump();hapS();
  const r=await api('save',rec);if(r.error){LIB.saved=on0?[rec,...LIB.saved]:LIB.saved.filter(x=>!(x.k==o.k&&x.id==o.id));paintSaves();bump();return toast('Could not update Liked')}
  LIB.saved=r.saved;paintSaves();bump();toast(r.on?'Added to Liked':'Removed from Liked',1400)}
document.addEventListener('click',e=>{const x=e.target.closest('[data-a]');if(!x)return;const f=A_[x.dataset.a];if(f){e.preventDefault();f(x)}});
$('#mini').addEventListener('click',e=>{if(!e.target.closest('button'))openNP(1)});
$('#sheet').addEventListener('click',e=>{if(e.target.id=='sheet')closeSheet()});
$('#shc').addEventListener('keydown',e=>{if(e.key=='Enter'&&e.target.id=='ai')A_.askok()});

/* seek bar, volume */
const SKB=$('#seek');
SKB.addEventListener('input',()=>{drag=1;const d=D(),v=SKB.value/1000;SKB.style.setProperty('--p',v*100+'%');$('#t1').textContent=fmt(v*d);$('#t2').textContent='-'+fmt(d-v*d)});
SKB.addEventListener('change',()=>{seekTo(SKB.value/1000*D());drag=0});SKB.addEventListener('pointercancel',()=>drag=0);
$('#vol').addEventListener('input',e=>{A.volume=e.target.value/100});

/* gestures: drag the player down to close, swipe artwork for next / previous, swipe from the left edge to go back, pull to refresh */
const np=$('#np');let ty=null,tx=0,tgt=null,dy=0,dx=0;
np.addEventListener('touchstart',e=>{tgt=e.target;if(e.target.closest('#lyr,#qv,#seek,.ctl,.brow,.nb,.tinfo'))return ty=null;ty=e.touches[0].clientY;tx=e.touches[0].clientX;dy=dx=0},{passive:true});
np.addEventListener('touchmove',e=>{if(ty==null)return;dy=e.touches[0].clientY-ty;dx=e.touches[0].clientX-tx;if(dy>10&&Math.abs(dx)<dy){np.classList.add('drag');np.style.transform=`translateY(${dy}px)`}},{passive:true});
np.addEventListener('touchend',()=>{if(ty==null)return;np.classList.remove('drag');np.style.transform='';const my=dy,mx=dx;ty=null;
  if(my>120&&Math.abs(mx)<80)return openNP(0);if(Math.abs(mx)>70&&Math.abs(my)<50&&tgt&&tgt.closest('#artw')){mx<0?next():prev()}},{passive:true});
let ex0=null,ey0=0;
document.addEventListener('touchstart',e=>{const t=e.touches[0];ex0=(t.clientX<22&&STACK.length&&!$('#np').classList.contains('open')&&!$('#sheet').classList.contains('open'))?t.clientX:null;ey0=t.clientY},{passive:true});
document.addEventListener('touchend',e=>{if(ex0==null)return;const t=e.changedTouches[0];if(t.clientX-ex0>80&&Math.abs(t.clientY-ey0)<60)popScreen();ex0=null},{passive:true});
(function ptr(){const p=$('#p-home');let y0=null,pull=0;
  p.addEventListener('touchstart',e=>{y0=p.scrollTop<=0?e.touches[0].clientY:null;pull=0},{passive:true});
  p.addEventListener('touchmove',e=>{if(y0==null)return;pull=e.touches[0].clientY-y0;if(pull>0&&p.scrollTop<=0){$('#ptr').style.height=Math.min(pull*.5,48)+'px';$('#ptr').classList.toggle('on',pull>90)}},{passive:true});
  p.addEventListener('touchend',()=>{if(y0==null)return;const ok=pull>90;y0=null;$('#ptr').style.height='';$('#ptr').classList.remove('on');if(ok)refreshAll(1)},{passive:true})})();
document.addEventListener('keydown',e=>{if(/INPUT|TEXTAREA/.test(document.activeElement?.tagName)&&document.activeElement.id!='seek')return;const k=e.key;
  if(k==' '){e.preventDefault();toggle()}else if(k=='ArrowRight')skip(e.shiftKey?30:10);else if(k=='ArrowLeft')skip(e.shiftKey?-30:-10);else if(k=='n'||k=='N')next();else if(k=='p'||k=='P')prev();else if(k=='s'||k=='S')toggleShuffle();else if(k=='r'||k=='R')cycleRepeat();else if(k=='Escape')closeTop()});
document.addEventListener('visibilitychange',()=>{if(document.hidden){flush();saveQ(1)}else{stamp();pulseNow()}});window.addEventListener('pagehide',()=>{flush();saveQ(1)});
window.addEventListener('online',()=>{stamp();pulseNow()});window.addEventListener('offline',stamp);
try{if(navigator.mediaSession){const h=(a,f)=>{try{navigator.mediaSession.setActionHandler(a,f)}catch(e){}};h('play',()=>{A.play().catch(()=>{})});h('pause',()=>A.pause());h('previoustrack',prev);h('nexttrack',()=>next());h('seekbackward',d=>skip(-(d.seekOffset||10)));h('seekforward',d=>skip(d.seekOffset||10));h('seekto',d=>seekTo(d.seekTime));h('stop',()=>A.pause())}}catch(e){}

/* ═══════════ live updates ═══════════ */
let LASTLIB=null,pulsing=0;
async function reloadLib(){const l=await api('lib');if(!l.error){LIB=Object.assign(LIB,l);cacheLib();bump()}}
const cacheLib=()=>LS.set('it_lib',{recent:LIB.recent.slice(0,40),favs:LIB.favs,playlists:LIB.playlists,saved:LIB.saved,artists:LIB.artists,top:LIB.top.slice(0,20),days:LIB.days,plays:LIB.plays,secs:LIB.secs,since:LIB.since});
async function pulseNow(){if(pulsing||document.hidden||!TOK)return;pulsing=1;try{const r=await api('pulse');if(r.error)return;
  for(const sid in r.shelves||{})if(SHELF[sid]&&SHELF[sid].h!=r.shelves[sid])queueShelf(sid);
  if(r.lib){if(LASTLIB&&(r.lib[0]!=LASTLIB[0]||r.lib[1]!=LASTLIB[1]))await reloadLib();LASTLIB=r.lib}
  LASTUP=Date.now();stamp()}finally{pulsing=0}}
setInterval(pulseNow,60000);
async function refreshAll(manual){if(manual){toast('Refreshing…',1100);hap()}shfail=0;MC.delete('mixes');
  await reloadLib();Object.keys(SHELF).forEach(sid=>queueShelf(sid,true));loadMixes();if(tab=='search'&&SQ.q)doSearch(1)}

/* ═══════════ boot ═══════════ */
$('#tabs').innerHTML=TABS.map(([t,l,i])=>`<button data-a="tab" data-t="${t}">${ic(i,24)}${l}</button>`).join('');
$('#mn').innerHTML=ic('next',30);$('#pv').innerHTML=ic('prev',30);$('#nx').innerHTML=ic('next',30);$('#mx').innerHTML=ic('close',18);$('#npx').innerHTML=ic('down',26);$('#vi').innerHTML=ic('vol',18);
$('#npm').innerHTML=ic('more',22);$('#npm2').innerHTML=ic('more',22);$('#bl').innerHTML=ic('ly',24);$('#bq').innerHTML=ic('q',24);
setPlay(0);paintToggles();applyTheme();applyFull();
['home','search','lib','me'].forEach(t=>paneScroll($('#p-'+t)));
try{tg.onEvent?.('themeChanged',applyTheme);['fullscreenChanged','safeAreaChanged','contentSafeAreaChanged'].forEach(ev=>tg.onEvent?.(ev,insets))}catch(e){}
(async()=>{
  const h=LS.get('it_home',null);if(h)HOME=h;const lc=LS.get('it_lib',null);if(lc)LIB=Object.assign(LIB,lc);
  try{CFG=await (await fetch('/api/cfg')).json()}catch(e){}
  if(HOME.shelves.length){restore();render();hideSplash()}
  if(!await login())return;
  const [hm,l]=await Promise.all([api('home'),api('lib')]);
  if(!hm.error){HOME={shelves:hm.shelves,cats:hm.cats,region:hm.region,ytm:hm.ytm};LS.set('it_home',HOME)}
  if(!l.error){LIB=Object.assign(LIB,l);cacheLib();if(l.settings){const loc=LS.get('it_set',{});Object.assign(ST,l.settings,loc);applyTheme()}}
  if(!cur)restore();
  DONE.home=0;DONE.search=0;render();
  if(HOMEREADY)bump();
  hideSplash();
  api('pulse').then(r=>{if(r.lib)LASTLIB=r.lib});
})();
