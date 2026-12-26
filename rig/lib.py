import base64, json, os, re, shutil, ssl, subprocess, sys, time, urllib.request
sys.dont_write_bytecode=True; WT=os.environ["WT"]; sys.path[:0]=[WT+"/src",WT+"/tests/unit"]
from lotto_studio.data import bundle
from playwright.sync_api import sync_playwright
D=os.getcwd()+"/"; TOP=os.environ["RUN"]+"/"; G="https://127.0.0.1:"+os.environ.get("GH","9443"); REPO="made-up-owner/made-up-data"; PORT=os.environ.get("PORT","8811"); U=f"http://localhost:{PORT}/"
M=open(TOP+"M","rb").read(); OTHER=bytes(range(2,34)); R="github_pat_"+"R"*30; W="github_pat_"+"W"*30
CTX=ssl._create_unverified_context()
def call(path,data=None,method="POST"): return urllib.request.urlopen(urllib.request.Request(G+path,data if data is not None else b"",method=method),context=CTX).read()
def ctl(q): call("/_?"+q)
def ghlog(): return json.loads(urllib.request.urlopen(G+"/_log",context=CTX).read())
def stamp(d=0): return time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime(time.time()+d))
def members():
    if not os.path.exists(TOP+"csv.json"):
        import test_ui_local_data as f; from test_ui_attribution import DIRECT, rows
        json.dump({n:rows(DIRECT,60,n[-5]).to_csv(index=False) for n in bundle.MEMBERS},open(TOP+"csv.json","w"))
    return {n:t.encode() for n,t in json.load(open(TOP+"csv.json")).items()}
def make(d=0,key=M): return bundle.pack(members(),"0123456789"*4,key,stamp(d))
def put(b): call("/x",b,"PUT")
ENV={"LOTTO_STUDIO_BUNDLE_REPO":REPO,"LOTTO_STUDIO_BUNDLE_MIN_TIME":"2026-12-01T00:00:00Z","LOTTO_STUDIO_BUNDLE_VERIFY_KEY":bundle.verify_key(M)}
class App:
    def __init__(s,root=WT,**env): s.root,s.env=root,env; s.start()
    def start(s):
        s.log=open(D+f"app{PORT}.log","ab"); s.p=subprocess.Popen([os.path.dirname(sys.executable)+"/streamlit","run","streamlit_app.py","--server.port",PORT,"--server.address","localhost","--server.headless","true","--server.fileWatcherType","none"],cwd=s.root,env={**os.environ,**ENV,**s.env,"PYTHONDONTWRITEBYTECODE":"1"},stdout=s.log,stderr=s.log)
        for _ in range(100):
            try: urllib.request.urlopen(U+"_stcore/health").read(); return
            except OSError: time.sleep(.2)
    def stop(s): s.p.terminate(); s.p.wait()
def ctx(pw,n,**k): return pw.chromium.launch_persistent_context(D+"prof-"+n,headless=True,executable_path=os.environ["CHROME"],env={k:v for k,v in os.environ.items() if "proxy" not in k.lower()},args=["--no-proxy-server","--host-resolver-rules=MAP api.github.com "+G[8:]+", MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1","--ignore-certificate-errors"],ignore_https_errors=True,**k)
def text(p): 
    return p.inner_text("body")+"\n"+status(p)  # innerText leaves the shadow DOM out
def status(p): 
    return "\n".join(p.locator(x).inner_text() for x in ("#status","#next","#saved") if p.locator(x).count()) or "(no component)"
def see(p,rx,t=15):
    e=time.time()+t
    while time.time()<e:
        if re.search(rx,text(p)): return True
        p.wait_for_timeout(100)
    return False
SHOWN=r"最新.*60 期"
def shown(p): return bool(re.search(SHOWN,text(p)))
def fill(p,tok=R,key=M):
    for _ in range(50):  # the draws of before must be off the page, or they pass for new ones
        if not shown(p): break
        p.wait_for_timeout(100)
    p.locator("#token").wait_for(state="visible",timeout=20000); p.fill("#token",tok); p.fill("#key",base64.b64encode(key).decode()); p.click("#save")
def why(p): return " ".join(re.findall(r"遠端資料未載入：[^\n]*?。",text(p))[:1])
def ok(n,c,x=""): print("PASS" if c else "FAIL","|",n,"|",x,flush=True)

def press(p,x):  # the buttons fold away once the data is there
    p.locator("#ready").wait_for(state="visible",timeout=20000)
    if not p.locator(x).is_visible(): p.click("#ready summary")
    p.click(x)
