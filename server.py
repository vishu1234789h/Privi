"""PRIVI free pilot: owner login and public illustrated cinema. No live billing or paid AI."""
import os,json,pathlib,time,secrets,hmac,hashlib,re,base64,threading
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlsplit
from http.cookies import SimpleCookie
ROOT=pathlib.Path(__file__).resolve().parent/"public"
TOKEN=os.environ.get("PRIVI_OWNER_TOKEN","")
EMAIL=os.environ.get("PRIVI_OWNER_EMAIL","").strip().lower()
CREATOR=os.environ.get("PRIVI_CREATOR_ENABLED","0")=="1"
KEY=hmac.new(TOKEN.encode(),b"privi-session-v1",hashlib.sha256).digest()
LOCK=threading.Lock()
attempts=[]
def signature(payload): return hmac.new(KEY,payload.encode(),hashlib.sha256).hexdigest()
def new_session():
    p=str(int(time.time())+8*3600)+"."+secrets.token_hex(24)
    return p+"."+signature(p)
def allow_attempt():
    with LOCK:
        now=time.monotonic()
        attempts[:]=[t for t in attempts if now-t<300]
        if len(attempts)>=12:return False
        attempts.append(now)
        return True
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,directory=str(ROOT),**kwargs)
    def end_headers(self):
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Permissions-Policy","camera=(), microphone=(self), geolocation=()" if urlsplit(self.path).path=="/film-studio.html" else "camera=(), microphone=(), geolocation=()")
        super().end_headers()
    def owner(self):
        if len(TOKEN)<24:return False
        try:
            c=SimpleCookie(self.headers.get("Cookie",""))
            exp,nonce,sig=c["privi_owner"].value.split(".")
            return int(exp)>time.time() and hmac.compare_digest(signature(exp+"."+nonce),sig)
        except Exception:return False
    def session(self):
        owner=self.owner()
        return {"owner":owner,"premium":owner,"payments":False,"upi":False,"ai":False,"clonedVoice":False,"serverRender":False,"pilot":True}
    def response(self,status,data,kind,cookie=None):
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(data)))
        if cookie:self.send_header("Set-Cookie",cookie)
        self.end_headers()
        if self.command!="HEAD":self.wfile.write(data)
    def response_json(self,status,value,cookie=None):
        self.response(status,json.dumps(value).encode(),"application/json",cookie)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=="/api/health":
            return self.response_json(200,{"status":"ok","version":"public-creator-3","mode":"illustrated-creator","payments":False,"ai":False,"ownerLogin":bool(len(TOKEN)>=24 and EMAIL),"creatorEnabled":CREATOR})
        if path=="/film-studio.html" and not CREATOR:return self.send_error(503,"Creator not yet enabled")
        if path=="/api/session":return self.response_json(200,self.session())
        if path=="/api/catalog":return self.response_json(200,[])
        if path=="/api/jobs":
            return self.response_json(200,[]) if self.owner() else self.response_json(403,{"error":"Owner login required."})
        if path=="/icon.webp":
            m=re.search(r'data:image/webp;base64,([A-Za-z0-9+/=]+)',(ROOT/"index.html").read_text())
            if m:return self.response(200,base64.b64decode(m.group(1)),"image/webp")
        if path.startswith("/api/"):return self.response_json(503,{"error":"This feature is not available on the free pilot."})
        if path not in ("/","/index.html","/privacy.html","/manifest.json","/sw.js","/membership.html","/film-studio.html"):
            self.send_error(404);return
        super().do_GET()
    def do_POST(self):
        path=urlsplit(self.path).path
        if self.headers.get("X-Privi-Request")!="1" or self.headers.get("Sec-Fetch-Site") not in (None,"same-origin","none"):
            return self.response_json(403,{"error":"Invalid request origin."})
        if path=="/api/logout":
            return self.response_json(200,{"ok":True},"privi_owner=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict")
        if path!="/api/login":
            return self.response_json(403,{"error":"Server rendering, uploads, publishing and payments are disabled on the free pilot."})
        if not EMAIL or len(TOKEN)<24:return self.response_json(503,{"error":"Owner login not configured."})
        if not allow_attempt():return self.response_json(429,{"error":"Too many sign-in attempts. Try again later."})
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=4096:raise ValueError()
            data=json.loads(self.rfile.read(n))
            email=str(data.get("email","")).strip().lower()
            supplied=str(data.get("token",""))
            good=hmac.compare_digest(email.encode(),EMAIL.encode()) and hmac.compare_digest(supplied.encode(),TOKEN.encode())
        except Exception:good=False
        if not good:return self.response_json(401,{"error":"Invalid owner sign-in."})
        self.response_json(200,{"ok":True},"privi_owner="+new_session()+"; Path=/; Max-Age=28800; Secure; HttpOnly; SameSite=Strict")
if __name__=="__main__":
    ThreadingHTTPServer(("0.0.0.0",int(os.environ.get("PORT","10000"))),Handler).serve_forever()
