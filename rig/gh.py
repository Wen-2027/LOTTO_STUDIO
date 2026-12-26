"""Stands in for https://api.github.com (the browser maps the host name here): documented CORS headers, two fake tokens."""
import hashlib, json, ssl, sys, time, urllib.parse as up
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
R="github_pat_"+"R"*30; W="github_pat_"+"W"*30
S={"mode":"ok","probe":"","wait":0,"tok":{R:"read",W:"write"},"blob":b"","log":[]}
REPO="/repos/made-up-owner/made-up-data"
NO="Resource not accessible by personal access token"
ANSWERS={  # to the write probe alone
 "201":(201,"",{}),"422":(422,"Object does not exist",{}),"404":(404,"Not Found",{}),"401":(401,"Bad credentials",{}),"409":(409,"Git Repository is empty.",{}),
 "429":(429,"You have exceeded a secondary rate limit",{}),"500":(500,"",{}),"503":(503,"",{}),
 "primary":(403,"API rate limit exceeded for user ID 1.",{"x_ratelimit_remaining":"0"}),
 "zero":(403,NO,{"x_ratelimit_remaining":"0"}),  # words of no right, but the quota is used up
 "secondary":(403,"You have exceeded a secondary rate limit. Please wait a few minutes before you try again.",{}),
 "abuse":(403,"You have triggered an abuse detection mechanism.",{}),
 "unknown":(403,"Forbidden",{}),"near":(403,NO+"?",{}),"bare":(403,"",{}),"sso":(403,"Resource protected by organization SAML enforcement.",{}),
 "noright":(403,NO,{"x_ratelimit_remaining":"4999"})}
class H(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    def log_message(self,*a): pass
    def out(self,c,b=b"",**h):
        self.send_response(c); self.send_header("Access-Control-Allow-Origin","*"); self.send_header("Access-Control-Expose-Headers","ETag, Link, x-ratelimit-limit, x-ratelimit-remaining, x-ratelimit-reset")
        for k,v in h.items(): self.send_header(k.replace("_","-"),v)
        if c not in(204,304): self.send_header("Content-Length",str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def do_OPTIONS(self): self.out(204,Access_Control_Allow_Headers="Authorization, Content-Type, If-Match, If-Modified-Since, If-None-Match, If-Unmodified-Since, X-Requested-With",Access_Control_Allow_Methods="GET, POST, PATCH, PUT, DELETE")
    def role(self):
        m=S["mode"]
        if m=="503": self.out(503); return
        if m=="cut": self.close_connection=True; self.connection.close(); return
        if m=="limit": self.out(403,b'{"message":"You have exceeded a secondary rate limit"}'); return
        if m=="302": self.out(302,Location="https://api.github.com/elsewhere"); return
        r=S["tok"].get(self.headers.get("Authorization","").removeprefix("Bearer "))
        if not r: self.out(401,b'{"message":"Bad credentials"}')
        return r
    def do_GET(self):
        if self.path=="/_log": return self.out(200,json.dumps(S["log"]).encode())
        time.sleep(S["wait"]); r=self.role(); S["log"].append(["GET",self.path,r])
        if not r: return
        if self.path!=REPO+"/contents/draws.lsbundle?ref=main" or not S["blob"]: return self.out(404,b'{"message":"Not Found"}')
        tag='"'+hashlib.sha256(S["blob"]).hexdigest()+'"'
        if self.headers.get("If-None-Match")==tag: return self.out(304,ETag=tag)
        self.out(200,S["blob"],ETag=tag)
    def do_PUT(self): S["blob"]=self.rfile.read(int(self.headers["Content-Length"])); self.out(200)
    def do_POST(self):
        b=self.rfile.read(int(self.headers.get("Content-Length",0)))
        if self.path.startswith("/_?"):
            q=dict(up.parse_qsl(up.urlparse(self.path).query))
            if "mode" in q: S["mode"]=q["mode"]
            if "probe" in q or "clear" in q: S["probe"]=q.get("probe","")
            if "wait" in q: S["wait"]=float(q["wait"])
            if "revoke" in q: S["tok"].pop(q["revoke"],None)
            if "add" in q: S["tok"][q["add"]]="read"
            if "clear" in q: S["log"]=[]
            return self.out(200)
        r=self.role(); S["log"].append(["POST",self.path,r])
        if not r: return
        a=S["probe"]
        if a=="cut": self.close_connection=True; self.connection.close(); return
        if a: c,m,h=ANSWERS[a]; return self.out(c,json.dumps({"message":m}).encode(),**h)
        if r=="read": return self.out(403,b'{"message":"Resource not accessible by personal access token"}')
        self.out(422,b'{"message":"Object does not exist"}')
s=ThreadingHTTPServer(("127.0.0.1",int(sys.argv[1])),H); c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain(sys.argv[2]+"/c.pem",sys.argv[2]+"/k.pem"); s.socket=c.wrap_socket(s.socket,server_side=True); s.serve_forever()
