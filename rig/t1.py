# secrets, set-up refusals, sessions, logout, revocation, tampering, disk
from lib import *
import signal
J=b"\n".join
def forms(k): e=base64.b64encode(k).decode(); return [k,e.encode(),e.rstrip("=").encode(),base64.urlsafe_b64encode(k).rstrip(b"="),k.hex().encode(),",".join(map(str,k)).encode(),json.dumps(list(k)).encode()]
hit=lambda b,k:any(f in b for f in forms(k))
def mem(pid):
    f=[False]*3
    with open(f"/proc/{pid}/maps") as a, open(f"/proc/{pid}/mem","rb",0) as g:
        for l in a:
            r,q=l.split()[:2]
            if q[:2]!="rw": continue
            s,e=(int(x,16) for x in r.split("-"))
            try: g.seek(s); d=g.read(e-s)
            except (OSError,ValueError,OverflowError): continue
            f[0]|=hit(d,M); f[1]|=R.encode() in d; f[2]|=b"999000060" in d
    return f
def leak(app,p,out):
    m=mem(app.p.pid); T=J(out["ws"]+out["app"]+out["con"]+out["url"]); L=open(D+f"app{PORT}.log","rb").read()
    bad=[n for n,x in (("key in traffic",hit(T,M)),("token in traffic",R.encode() in T),("key in log",hit(L,M)),("token in log",R.encode() in L),("key in memory",m[0]),("token in memory",m[1])) if x]
    return bad, f"controls: token in the GitHub request={R.encode() in J(out['gh'])}, plaintext in the WebSocket={b'plain' in J(out['ws'])}, draws in memory={m[2]}"
def watch(c,p,out):
    p.on("websocket",lambda w:(out["url"].append(w.url.encode()),w.on("framesent",lambda d:out["ws"].append(d if isinstance(d,bytes) else d.encode()))))
    def req(r): out["gh" if "api.github.com" in r.url else "app"].append(r.url.encode()+(r.post_data_buffer or b"")+json.dumps(r.all_headers() if 0 else r.headers).encode())
    p.on("request",req); p.on("console",lambda m:out["con"].append(m.text.encode()+json.dumps(m.location).encode())); p.on("framenavigated",lambda f:out["url"].append(f.url.encode()))
if __name__=="__main__":
  shutil.rmtree(D+"prof-A",ignore_errors=True); shutil.rmtree(D+"prof-B",ignore_errors=True); ctl("mode=ok"); ctl("add="+R); ctl("clear=1"); put(make(-3600)); open(D+f"app{PORT}.log","w").close(); app=App()
  mark=D+"mark"; open(mark,"w").close(); time.sleep(.05)
  try:
   with sync_playwright() as pw:
    out={k:[] for k in("ws","app","gh","con","url")}; a=ctx(pw,"A",**{k:v for k,v in pw.devices["Pixel 7"].items() if k!="default_browser_type"}|{"viewport":{"width":360,"height":740}}); p=a.new_page(); watch(a,p,out); p.goto(U)
    ok("not set up: no data",see(p,"遠端資料未載入：此裝置尚未設定") and not shown(p))
    fill(p,"github_pat_"+"X"*30); ok("wrong token: refused, not kept",see(p,"未保存：GitHub 不接受") and not shown(p),status(p))
    fill(p,W); ok("NAS write token: refused, not kept",see(p,"未保存：這把權杖可以寫入.*建議到 GitHub 撤銷並更換") and not shown(p),status(p))
    fill(p,"ghp_"+"a"*36); ok("classic token: refused",see(p,"不是 fine-grained"))
    fill(p,R,OTHER); ok("wrong key: refused, not kept",see(p,"未保存：解密失敗") and not shown(p),status(p))
    ok("fields emptied",p.input_value("#token")=="" and p.input_value("#key")=="")
    n=p.evaluate("()=>new Promise(d=>{const o=indexedDB.open('lotto-remote',1);o.onsuccess=()=>{const r=o.result.transaction('kv').objectStore('kv').getAllKeys();r.onsuccess=()=>d(r.result)}})"); ok("nothing stored so far",n==[],n)
    fill(p); ok("right pair: draws shown",see(p,SHOWN),status(p))
    p.click("#ready summary"); w=p.evaluate("document.documentElement.scrollWidth"); h=[p.locator(x).bounding_box()["height"] for x in("#again","#out")]; ok("360 px wide: no sideways scroll, buttons >= 44 px",w<=360 and min(h)>=44,(w,h)); p.screenshot(path=D+"360.png")
    bad,ctrl=leak(app,p,out); ok("token and key in no traffic, URL, console, log or server memory",not bad,f"{bad} {ctrl}")
    u=J(out["url"]+out["con"]); ok("repository name not in page URLs",b"made-up-data" not in J(out["url"]),f"in Chrome's own console entries: {b'made-up-data' in J(out['con'])}")
    k=p.evaluate("()=>new Promise(d=>{const o=indexedDB.open('lotto-remote',1);o.onsuccess=()=>{const s=o.result.transaction('kv').objectStore('kv');const r=s.get('auth');const q=s.getAllKeys();q.onsuccess=()=>{const K=r.result.key;crypto.subtle.exportKey('raw',K).then(()=>d(['exported']),()=>d([K.extractable,K.usages,q.result]))}}})"); ok("key cannot be exported; ciphertext only",k[0] is False and k[1]==["decrypt"],k)
    b=ctx(pw,"B"); q=b.new_page(); q.goto(U); see(q,"遠端資料未載入"); ok("another visitor at the same time: no data",not shown(q) and "999000060" not in text(q),why(q)); b.close()
    ctl("clear=1"); p.reload(); ok("reload: no action, no new request within 10 min",see(p,SHOWN) and ghlog()==[],ghlog())
    app.stop(); app.start(); ok("app restarted: page recovers by itself",see(p,"已載入",30) and see(p,SHOWN,30),status(p))
    a.close(); a=ctx(pw,"A"); p=a.new_page(); p.goto(U); ok("browser restarted: no action",see(p,SHOWN))
    p2=a.new_page(); p2.goto(U); ok("second tab",see(p2,SHOWN))
    good=make(-1800); x=bytearray(good); x[-1]^=1; put(bytes(x)); press(p,"#again"); ok("altered bundle: data gone",see(p,"未載入：解密失敗") and not shown(p),why(p))
    put(good); press(p,"#again"); ok("good again: recovers",see(p,SHOWN))
    put(make(-7200)); press(p,"#again"); ok("older bundle: refused",see(p,"未載入：資料包早於") and not shown(p),why(p))
    import t_v3; put(t_v3.v3()); press(p,"#again"); ok("version 3: refused by the app",see(p,"未載入：資料包不是目前支援的版本") and not shown(p),why(p))
    put(make(86400)); press(p,"#again"); ok("dated ahead: refused by the server",see(p,"未載入：資料包建立時間超前") and not shown(p),why(p)+status(p))
    put(b""); press(p,"#again"); ok("404: data gone",see(p,"未載入：找不到資料包") and not shown(p),why(p))
    ctl("mode=302"); press(p,"#again"); ok("redirect: not followed",see(p,"未載入：GitHub 要求轉址"),why(p)); ctl("mode=ok")
    put(make(-900)); press(p,"#again"); see(p,SHOWN); p2.reload(); see(p2,SHOWN); ctl("revoke="+R); press(p,"#again"); ok("token revoked: data gone",see(p,"未載入：GitHub 不接受") and not shown(p),why(p))
    ctl("mode=503"); press(p,"#again"); ok("... and stays gone when GitHub is then down",see(p,"未載入：連不上") and not shown(p),why(p)); ctl("mode=ok"); ctl("add="+R); press(p,"#again"); see(p,SHOWN); p2.reload(); see(p2,SHOWN)
    press(p,"#out"); ok("logout: data gone at once",see(p,"未載入：此裝置已登出") and not shown(p),why(p)); ok("... in the other tab too",see(p2,"遠端資料未載入") and not shown(p2),why(p2))
    n=p.evaluate("()=>new Promise(d=>{const o=indexedDB.open('lotto-remote',1);o.onsuccess=()=>{const r=o.result.transaction('kv').objectStore('kv').getAllKeys();r.onsuccess=()=>d(r.result)}})"); ok("... nothing left in the browser",n==[],n)
    p.reload(); ok("... nor after a reload",see(p,"遠端資料未載入") and not shown(p),why(p)); a.close()
  finally: app.stop()
  new=subprocess.run(["find","/tmp",os.path.expanduser("~"),WT,"-xdev","-newer",mark,"-type","f","-size","+0","-not","-path",D+"prof-*","-not","-path","/tmp/claude-0/-home*","-not","-path","*/.claude/*"],capture_output=True,text=True).stdout.split("\n")[:-1]
  found=[f for f in new if os.path.isfile(f) and (b"999000060" in open(f,"rb").read())]; ok("no decrypted draws in any file written meanwhile",not [f for f in found if not f.endswith("csv.json")],f"{len(new)} files looked at {found}")
