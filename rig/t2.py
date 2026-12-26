# outages, clocks, lost message, 12 h
from lib import *
import t1
def shift(h): return "const _n=Date.now.bind(Date);Date.now=()=>_n()+%d"%(h*3600e3)
if __name__=="__main__":
  shutil.rmtree(D+"prof-C",ignore_errors=True)
  ctl("mode=ok"); put(make(-900)); app=App()
  try:
   with sync_playwright() as pw:
    a=ctx(pw,"C"); p=a.new_page(); p.goto(U); fill(p); ok("setup",see(p,SHOWN)); p.close()
    for h,want in ((2,True),(23,True),(25,False)):
        ctl("mode="+("503" if h!=2 else "cut")); q=a.new_page(); q.add_init_script(shift(h)); q.goto(U); see(q,"沿用|未載入：連不上",12); q.wait_for_timeout(800); ok(f"GitHub away {h} h: {'kept, and said so' if want else 'gone'}",shown(q)==want,status(q)+why(q)); q.close(); ctl("mode=ok")
        if not want: q=a.new_page(); q.goto(U); ok("GitHub back: recovers",see(q,SHOWN)); q.close()
    ctl("mode=503"); q=a.new_page(); q.add_init_script(shift(-2)); q.goto(U); see(q,"未載入：連不上",12); ok("clock set back while away: gone",not shown(q),why(q)); q.close(); ctl("mode=ok")
    ctl("mode=limit"); q=a.new_page(); q.goto(U); see(q,"未載入：連不上",12); ok("rate limit is no revocation",not shown(q),why(q)); q.close(); ctl("mode=ok")
    q=a.new_page(); q.goto(U); see(q,SHOWN); q.evaluate("()=>{indexedDB.deleteDatabase('lotto-remote')}"); q.reload(); ok("site data cleared: set-up again, no data",see(q,"未載入：此裝置尚未設定") and not shown(q)); a.close()
  finally: app.stop()
