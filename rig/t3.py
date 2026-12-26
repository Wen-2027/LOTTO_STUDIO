# other tabs on logout (10x), live offline/online change, leak mutants, revocation by the timer
from lib import *
import t1
if __name__=="__main__":
  ctl("mode=ok"); ctl("add="+R); put(make(-60)); app=App()
  try:
   with sync_playwright() as pw:
    n=0
    for i in range(10):
        shutil.rmtree(D+"prof-D",ignore_errors=True); a=ctx(pw,"D"); p=a.new_page(); p.goto(U); fill(p); see(p,SHOWN); q=a.new_page(); q.goto(U); see(q,SHOWN); press(p,"#out"); n+=see(q,"未載入：此裝置已登出",5) and see(p,"未載入：此裝置已登出",5) and not shown(q)
        if i<9: a.close()
    ok("logout reaches the other tab, 10 of 10",n==10,n); a.close()
    shutil.rmtree(D+"prof-D",ignore_errors=True); a=ctx(pw,"D"); p=a.new_page(); p.clock.install(); p.goto(U); fill(p); see(p,SHOWN)
    ctl("mode=503"); p.clock.fast_forward(11*60000); ok("open page, GitHub goes away: noticed by itself",see(p,"沿用 1[12] 分鐘") and shown(p),status(p))
    ctl("mode=ok"); p.clock.fast_forward(2*60000); ok("... and back",see(p,"已載入。") and shown(p),status(p))
    ctl("revoke="+R); p.clock.fast_forward(11*60000); ok("open page, token revoked: gone by itself within a recheck",see(p,"未載入：GitHub 不接受") and not shown(p),why(p)); ctl("add="+R); a.close()
  finally: app.stop()
  src=open(WT+"/src/lotto_studio/ui/remote.js").read(); root=D+"mutant"
  for name,old,new in (("token in a message","send({plain: base64(plain), late});","send({plain: base64(plain), late, t: auth.token});"),("key on the console","raw.fill(0);","console.log(text); raw.fill(0);"),("token in a page URL",'tell("檢查權杖與金鑰…");','history.replaceState(null, "", "?t=" + token);')):
    assert src.count(old)==1,name; shutil.rmtree(root,ignore_errors=True); shutil.copytree(WT,root,ignore=shutil.ignore_patterns(".git","tests")); open(root+"/src/lotto_studio/ui/remote.js","w").write(src.replace(old,new)); open(D+f"app{PORT}.log","w").close(); app=App(root)
    try:
      with sync_playwright() as pw:
        shutil.rmtree(D+"prof-D",ignore_errors=True); a=ctx(pw,"D"); p=a.new_page(); out={k:[] for k in("ws","app","gh","con","url")}; t1.watch(a,p,out); p.goto(U); fill(p); see(p,SHOWN); bad,_=t1.leak(app,p,out); ok("deliberate leak is caught: "+name,bool(bad),bad); a.close()
    finally: app.stop()
  shutil.rmtree(root,ignore_errors=True)
