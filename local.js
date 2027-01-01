// The database calls index.html makes, backed by server.py.
{
const listeners=new Set();let rows=null,rev=0,source,quiet,warned=false;
const err=code=>Object.assign(new Error(code),{code});
const note=t=>{const e=document.getElementById('state');if(e)e.textContent=t;warned=!!t};
const snap=()=>({docs:Object.keys(rows).sort().map(id=>({id,exists:true,data:()=>rows[id]}))});
function take(s,fresh){if(!fresh&&s.rev<=rev)return;rev=s.rev;rows=s.rows;listeners.forEach(f=>f(snap()))}
// The server sends the whole list on every change and a beat every 15 s; silence means the link is dead.
function heard(){clearTimeout(quiet);quiet=setTimeout(connect,40000);if(warned)note('')}
function connect(){source?.close();clearTimeout(quiet);let first=true;const es=source=new EventSource('/api/events');
 quiet=setTimeout(connect,40000);
 es.onmessage=e=>{take(JSON.parse(e.data),first);first=false;heard()};es.addEventListener('beat',heard);
 es.onerror=()=>{note('Can’t reach the computer running StockMan. Trying again…');es.close();clearTimeout(quiet);quiet=setTimeout(connect,3000)}}
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&listeners.size)connect()});
async function call(method,id,data){let r;
 try{r=await fetch('/api/stock'+(id?'/'+encodeURIComponent(id):''),{method,cache:'no-store',headers:data?{'Content-Type':'application/json'}:{},body:data&&JSON.stringify(data)})}catch{throw err('unavailable')}
 if(!r.ok)throw err(r.status>=500?'unavailable':'invalid_argument');const s=await r.json();if(rows)take(s);return s}
const col={
 onSnapshot(next){listeners.add(next);if(rows)next(snap());else connect();return()=>listeners.delete(next)},
 doc:id=>({get:async()=>{const d=(await call('GET')).rows[id];return{id,exists:!!d,data:()=>d}},
  set:async d=>{await call('PUT',id,d)},update:async d=>{await call('PATCH',id,d)},delete:async()=>{await call('DELETE',id)}})};
window.stockDb={collection:()=>col};
}
