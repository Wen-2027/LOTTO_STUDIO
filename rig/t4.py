# the size of the real files (about 4,200 rows), one browser
from lib import *
import test_ui_local_data as f; from test_ui_attribution import DIRECT
from datetime import timedelta
import pandas as pd
def big(g):
    parts=[]
    for y in range(20): parts.append(f.abstract_frame(list(range(1,106)),g,980+y,f.START+timedelta(days=366*y),DIRECT))
    return pd.concat(parts).to_csv(index=False).encode()
m={n:big(n[-5]) for n in bundle.MEMBERS}; b=bundle.pack(m,"0123456789"*4,M,stamp(-30)); put(b); ctl("mode=ok"); app=App()
try:
  with sync_playwright() as pw:
    shutil.rmtree(D+"prof-E",ignore_errors=True); a=ctx(pw,"E"); p=a.new_page(); p.goto(U); t=time.time(); fill(p); r=see(p,r"遠端資料：最新",40); ok("real size",r,f"{len(b)/1e6:.2f} MB, {time.time()-t:.1f}s from save to shown"); t=time.time(); p.reload(); ok("reload",see(p,r"遠端資料：最新",40),f"{time.time()-t:.1f}s"); a.close()
finally: app.stop()
