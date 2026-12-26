# second-round checks: the write probe, what is stored, logout that cannot clear, a device behind the server
from lib import *
import hmac, t1
PHONE={"viewport":{"width":360,"height":740}}
SEED=hmac.digest(hmac.digest(bytes(32),M,"sha256"),bundle.SIGNING_INFO+b"\x01","sha256")
KEYS="()=>new Promise(d=>{const o=indexedDB.open('lotto-remote',1);o.onsuccess=()=>{const r=o.result.transaction('kv').objectStore('kv').getAllKeys();r.onsuccess=()=>{o.result.close();d(r.result)}}})"
INSPECT="""async()=>{
 const dbs=await indexedDB.databases(), stores=[], keys=[], hex=b=>Array.from(b,x=>x.toString(16).padStart(2,'0')).join('');
 const walk=(v,path)=>{ if(v instanceof CryptoKey){keys.push([path,v]);return '<CryptoKey>'} if(ArrayBuffer.isView(v)||v instanceof ArrayBuffer) return hex(new Uint8Array(v.buffer||v)); if(v&&typeof v==='object') return Object.fromEntries(Object.entries(v).map(([k,x])=>[k,walk(x,path+'.'+k)])); return v };
 const all={};
 for(const {name} of dbs){ const db=await new Promise(d=>{const o=indexedDB.open(name);o.onsuccess=()=>d(o.result)});
  for(const s of db.objectStoreNames){ const os=db.transaction(s).objectStore(s); const [k,v]=await Promise.all([os.getAllKeys(),os.getAll()].map(r=>new Promise(d=>r.onsuccess=()=>d(r.result)))); k.forEach((n,i)=>all[name+'/'+s+'/'+n]=walk(v[i],name+'/'+s+'/'+n)) } db.close() }
 const about=[]; for(const [p,k] of keys){ const t={}; for(const f of ['raw','jwk','pkcs8','spki']) t[f]=await crypto.subtle.exportKey(f,k).then(()=>'EXPORTED',e=>e.name); const e=await crypto.subtle.encrypt({name:'AES-GCM',iv:new Uint8Array(12)},k,new Uint8Array(1)).then(()=>'ENCRYPTED',e=>e.name); about.push([p,k.type,k.extractable,k.usages,k.algorithm.name,t,e]) }
 return {dbs:dbs.map(d=>d.name),all:JSON.stringify(all),names:Object.keys(all),keys:about,local:JSON.stringify({...localStorage}),session:JSON.stringify({...sessionStorage}),cookie:document.cookie,caches:await caches.keys()} }"""
# window.F: "" works; "clear" = the clearing is aborted; "both" = the mark cannot be written either
FAULT="""window.F='';const c=IDBObjectStore.prototype.clear,p=IDBObjectStore.prototype.put;
IDBObjectStore.prototype.clear=function(){ if(window.F==='both')throw new DOMException('x','UnknownError'); const r=c.call(this); if(window.F==='clear')this.transaction.abort(); return r};
IDBObjectStore.prototype.put=function(v,k){ if(window.F==='both'&&k==='out')throw new DOMException('x','QuotaExceededError'); return p.call(this,v,k)};"""
def fresh(pw,n): shutil.rmtree(D+"prof-"+n,ignore_errors=True); return ctx(pw,n,**PHONE)
def new(a,out=None,clock=False):
    p=a.new_page(); p.add_init_script(FAULT); 
    if clock: p.clock.install()
    if out is not None: t1.watch(a,p,out)
    p.goto(U); return p
def outs(): return {k:[] for k in("ws","app","gh","con","url")}
def plains(o): return sum(b'"plain"' in x or b'plain' in x for x in o["ws"])
def narrow(p): return p.evaluate("document.documentElement.scrollWidth")<=360
def poke(p,clock=True):
    """Everything that used to start a read again."""
    p.evaluate("()=>document.dispatchEvent(new Event('visibilitychange'))")
    if clock:
        for m in (1,2,11): p.clock.fast_forward(m*60000); p.wait_for_timeout(200)
    if p.locator("#ready").is_visible():
        if not p.locator("#again").is_visible(): p.click("#ready summary")
        p.click("#again")
    for x in ("資料健康","策略選號"): p.get_by_role("radio",name=x).or_(p.get_by_role("button",name=x)).first.click(); p.wait_for_timeout(700)
def kept(p,want): return want in status(p) and not shown(p) and "已載入" not in status(p)
def probes(pw):
    revoke="建議到 GitHub 撤銷並更換"; a=fresh(pw,"P"); p=new(a)
    for name,want in (("201","這把權杖可以寫入"),("422","這把權杖可以寫入"),("429","連不上 GitHub 或服務忙碌"),("500","連不上 GitHub 或服務忙碌"),("503","連不上 GitHub 或服務忙碌"),("primary","連不上 GitHub 或服務忙碌"),("secondary","連不上 GitHub 或服務忙碌"),("zero","連不上 GitHub 或服務忙碌"),("abuse","無法確認"),("unknown","無法確認"),("near","無法確認"),("bare","無法確認"),("sso","無法確認"),("401","無法確認"),("409","無法確認"),("cut","連不上 GitHub 或服務忙碌")):
        ctl("clear=1"); ctl("probe="+name); p.locator("#saved").evaluate("e=>e.textContent=''"); fill(p); r=see(p,"未保存："+want); p.wait_for_timeout(200); k=p.evaluate(KEYS); log=[x[0] for x in ghlog()]
        ok(f"probe answered {name}: not kept",r and k==[] and not shown(p) and log in (["GET","POST"],["GET","POST","POST"] if name=="cut" else 0) and narrow(p) and (want=="連不上 GitHub 或服務忙碌" or revoke in status(p)),(p.locator('#saved').inner_text(),k,log))
    ctl("clear=1"); ctl("mode=limit"); fill(p); r=see(p,"未保存：連不上"); ok("GET limited: not probed, not kept",r and [x[0] for x in ghlog()]==["GET"] and p.evaluate(KEYS)==[],ghlog()); ctl("mode=ok")
    for name in ("noright","404"):
        ctl("clear=1"); ctl("probe="+name); fill(p); ok(f"probe answered {name}, GET had worked: kept",see(p,SHOWN) and "auth" in p.evaluate(KEYS),[x[0] for x in ghlog()]); press(p,"#out"); see(p,"遠端資料未載入：此裝置已登出"); p.wait_for_timeout(300)  # the page itself, or its old draws pass for new ones
    ctl("clear=1"); a.close()
def storage(pw):
    a=fresh(pw,"S"); p=new(a); fill(p); see(p,SHOWN); s=p.evaluate(INSPECT)
    everything=json.dumps(s,ensure_ascii=False).encode(); bad=[n for n,k in (("key",M),("signing seed",SEED)) if t1.hit(everything,k)]
    ok("stored: one CryptoKey, decrypt only, not exportable in any format",len(s["keys"])==1 and s["keys"][0][:4]==["lotto-remote/kv/auth.key","secret",False,["decrypt"]] and "EXPORTED" not in str(s["keys"]) and s["keys"][0][-1]!="ENCRYPTED",s["keys"])
    ok("no key or signing seed in IndexedDB, localStorage, sessionStorage, cookie, Cache",not bad,f"{bad} databases={s['dbs']} entries={s['names']} local={s['local'][:120]} session={s['session'][:80]} cookie={s['cookie'][:60]!r} caches={s['caches']}")
    ok("no decrypted draws in them either; control: the token is seen there",b"999000060" not in everything and "999000060".encode().hex().encode() not in everything and R.encode() in everything)
    a.close(); disk=[open(os.path.join(r,f),"rb").read() for r,_,fs in os.walk(D+"prof-S") for f in fs if os.path.isfile(os.path.join(r,f))]
    ok("signing seed not in the browser's own files",not any(t1.hit(d,SEED) for d in disk)); print("INFO | the browser's own profile files hold the key bytes of the CryptoKey |",any(M in d for d in disk),flush=True)
def caught(pw,fault,reload):
    """One failed logout on a changed remote.js: is the data back?"""
    a=fresh(pw,"M"); p=new(a,None,True); fill(p); see(p,SHOWN); p.evaluate("F="+json.dumps(fault)); press(p,"#out"); see(p,"登出後仍有內容|登出未完成")
    if reload: p.reload()
    poke(p); back=see(p,SHOWN,8); a.close(); return back
def logouts(pw):
    a=fresh(pw,"L"); o=outs(); p=new(a,o,True); fill(p); see(p,SHOWN); q=new(a); see(q,SHOWN)
    ctl("clear=1"); p.evaluate("F='clear'"); n=plains(o); press(p,"#out"); see(p,"登出後仍有內容"); poke(p); r=kept(p,"登出後仍有內容留在此裝置") and plains(o)==n and ghlog()==[]
    ok("clearing fails: stays logged out, the warning stays, nothing read or sent (timer, visibility, button, page change)",r and narrow(p),(status(p),plains(o)-n,ghlog(),p.evaluate(KEYS)))
    ok("... the server says so too",see(p,"遠端資料未載入：此裝置已登出，但保存的.*未能清除"),why(p)); p.screenshot(path=D+"kept360.png",full_page=True)
    poke(q,False); ok("... the other tab stops as well",kept(q,"登出後仍有內容留在此裝置") and ghlog()==[],(status(q),why(q)))
    p.reload(); see(p,"登出後仍有內容"); poke(p); ok("... after a reload nothing loads by itself",kept(p,"登出後仍有內容留在此裝置") and ghlog()==[] and plains(o)==n,(status(p),why(p)))
    z=new(a); ok("... nor in a new tab",see(z,"登出後仍有內容") and kept(z,"登出後仍有內容留在此裝置"),status(z)); z.close()
    press(p,"#out"); ok("... logging out again clears it",see(p,"此裝置已登出。\n下一步") and p.evaluate(KEYS)==[],(status(p),p.evaluate(KEYS)))
    fill(p); ok("... a new set-up works again",see(p,SHOWN) and see(p,"已載入。"),status(p)); ok("... and survives a reload",p.reload() is not None and see(p,SHOWN),p.evaluate(KEYS))
    p.evaluate("F='clear'"); press(p,"#out"); see(p,"登出後仍有內容"); p.evaluate("F=''"); fill(p); ok("set-up over a failed logout: works, mark gone",see(p,SHOWN) and "out" not in p.evaluate(KEYS),p.evaluate(KEYS))
    ctl("clear=1"); n=plains(o); p.evaluate("F='both'"); press(p,"#out"); see(p,"登出未完成"); poke(p); ok("not even the mark can be written: stays out, says so",kept(p,"登出未完成") and "請現在就用瀏覽器清除本網站的資料" in status(p) and plains(o)==n and ghlog()==[] and narrow(p),(status(p),why(p)))
    p.reload(); see(p,SHOWN,6); ok("... then a reload without clearing the site data: loads again, as the warning says",shown(p),status(p))
    # a read under way when logging out; the clearing fails too
    ctl("wait=2"); n=plains(o); press(p,"#again"); p.wait_for_timeout(300); p.evaluate("F='clear'"); press(p,"#out"); see(p,"登出後仍有內容"); p.wait_for_timeout(3500); poke(p); ok("logout during a read: its answer is not used",kept(p,"登出後仍有內容留在此裝置") and plains(o)==n,(status(p),plains(o)-n)); ctl("wait=0")
    p.evaluate("F=''"); press(p,"#out"); see(p,"此裝置已登出。\n下一步"); poke(p); ok("ordinary logout: the same, nothing stored",kept(p,"此裝置已登出。") and p.evaluate(KEYS)==[] and why(p)=="遠端資料未載入：此裝置已登出，本次連線的資料已清除。",(status(p),why(p)))
    ctl("wait=2"); fill(p); p.wait_for_timeout(300); q.reload(); q.locator("#ready").wait_for(state="attached"); q.evaluate("()=>new BroadcastChannel('lotto-remote').postMessage('logout')"); p.wait_for_timeout(5500); ok("logout in another tab during a save: not kept",p.evaluate(KEYS)==[] and not shown(p),(status(p),p.evaluate(KEYS))); ctl("wait=0"); a.close()
def behind(pw):
    old,fresher,last=make(-500),make(-400),make(-300)
    put(old); b=fresh(pw,"B2"); o=outs(); p=new(b,o); fill(p); see(p,SHOWN); p.close()
    put(fresher); a=fresh(pw,"A2"); q=new(a); fill(q); ok("first device: the server takes a newer one",see(q,SHOWN)); a.close()
    ctl("clear=1"); o=outs(); p=new(b,o,True); r=see(p,SHOWN); ok("second device with a copy under 10 min old: re-reads by itself, once",r and [x[0] for x in ghlog()]==["GET"] and plains(o)==2,(status(p),ghlog(),plains(o))); b.close()
    put(old); c=fresh(pw,"C2"); ctl("clear=1"); o=outs(); p=new(c,o,True); fill(p); r=see(p,"未載入：資料包早於固定最低時間"); p.wait_for_timeout(1500); n,m=[x[0] for x in ghlog()],plains(o)
    for _ in range(8): p.clock.fast_forward(61000); p.evaluate("()=>document.dispatchEvent(new Event('visibilitychange'))"); p.wait_for_timeout(250)
    ok("GitHub itself has the old one: refused, one re-read, no loop in 8 min",r and not shown(p) and n==["GET","POST","GET"] and m==1 and [x[0] for x in ghlog()]==n and plains(o)==1 and "已拒絕" in status(p),(status(p),[x[0] for x in ghlog()],plains(o)))
    put(last); p.clock.fast_forward(4*60000); ok("... a newer one appears: taken at the ordinary recheck",see(p,SHOWN),status(p)); c.close()
if __name__=="__main__":
  ctl("mode=ok"); ctl("clear=1"); put(make(-600)); app=App()
  try:
   with sync_playwright() as pw: probes(pw); storage(pw); logouts(pw); behind(pw)
  finally: app.stop()
  src=open(WT+"/src/lotto_studio/ui/remote.js").read(); root=D+"mutant"; STOP="  if (stopped) return gone(stopped);\n"; MARK='  if (await get("out")) throw new Stop("kept");\n'
  for name,cuts,fault,reload in (("no stop, no mark (as before)",(STOP,MARK),"clear",False),("no stop",(STOP,),"both",False),("mark not looked at",(MARK,),"clear",True)):
    new_src=src
    for c in cuts: assert src.count(c)==1; new_src=new_src.replace(c,"")
    shutil.rmtree(root,ignore_errors=True); shutil.copytree(WT,root,ignore=shutil.ignore_patterns(".git","tests")); open(root+"/src/lotto_studio/ui/remote.js","w").write(new_src); app=App(root)
    try:
      with sync_playwright() as pw: ok("deliberate fault is caught: "+name,caught(pw,fault,reload))
    finally: app.stop(); shutil.rmtree(root,ignore_errors=True)
