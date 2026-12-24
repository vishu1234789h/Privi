"""PRIVI free pilot: owner login and public illustrated cinema. No live billing or paid AI."""
import os,json,pathlib,time,secrets,hmac,hashlib,re,base64,threading,datetime,socket,logging
import cloud_clip
import kaggle_personal
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlsplit, urlencode, quote, parse_qs
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from http.cookies import SimpleCookie
ROOT=pathlib.Path(__file__).resolve().parent/"public"
PUBLIC_ORIGIN=os.environ.get("PRIVI_PUBLIC_ORIGIN","https://privi-cinema-demo.onrender.com").rstrip("/")
STATIC_PATHS=frozenset(("/last-train.webp","/midnight.mp3","/shorts.js","/cast-hd-1.png","/cast-hd-1-thumb.jpg","/cast-hd-2.png","/cast-hd-2-thumb.jpg","/cast-hd-3.png","/cast-hd-3-thumb.jpg","/cast-hd-4.png","/cast-hd-4-thumb.jpg","/cast-hd-5.png","/cast-hd-5-thumb.jpg","/cast-hd-6.png","/cast-hd-6-thumb.jpg","/cast-hd-7.png","/cast-hd-7-thumb.jpg","/cast-hd-8.png","/cast-hd-8-thumb.jpg","/cast-1.jpg","/cast-2.jpg","/cast-3.jpg","/cast-4.jpg","/cast-5.jpg","/cast-6.jpg","/cast-7.jpg","/cast-8.jpg","/brand.svg","/brand.css","/index.html","/privacy.html","/manifest.json","/sw.js","/film-studio.html","/classic-studio.html","/account.html","/neural-voice-worker.js","/cinema3d.js"))
logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
LOG=logging.getLogger("privi")
TOKEN=os.environ.get("PRIVI_OWNER_TOKEN","")
EMAIL=os.environ.get("PRIVI_OWNER_EMAIL","").strip().lower()
CREATOR=os.environ.get("PRIVI_CREATOR_ENABLED","0")=="1"
SUPABASE=os.environ.get("PRIVI_SUPABASE_URL","").rstrip("/")
PUBLISHABLE=os.environ.get("PRIVI_SUPABASE_PUBLISHABLE_KEY","")
NATIVE_VIDEO=os.environ.get("PRIVI_NATIVE_VIDEO_ENABLED","0")=="1"
FILM_ORIGIN=os.environ.get("PRIVI_FILM_ORIGIN","").rstrip("/")
FILM_TOKEN=os.environ.get("PRIVI_FILM_INTERNAL_TOKEN","")
FILM_ENABLED=os.environ.get("PRIVI_FILM_ENABLED","0")=="1"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
FILM_OPENER=build_opener(NoRedirect())
SALES=False # Legacy ₹99 checkout retired; new plan entitlements are not yet implemented.
STREAMING=os.environ.get("PRIVI_STREAMING_ENABLED","0")=="1"
UPI=os.environ.get("PRIVI_UPI_ID","")
# Fixed, public reference assets only. Never fetch a URL supplied by a customer.
REFERENCE_ASSETS={
 "woman3":("https://upload.wikimedia.org/wikipedia/commons/1/1c/This_Person_Does_Not_Exist_example.jpg","image/jpeg"),
 "younggirl":("https://upload.wikimedia.org/wikipedia/commons/7/77/StyleGAN2_Example_3.jpg","image/jpeg"),
 "youngboy":("https://upload.wikimedia.org/wikipedia/commons/5/5c/Boy_1.jpg","image/jpeg"),
 "man3":("https://upload.wikimedia.org/wikipedia/commons/d/de/GAN_Mensch_StyleGAN2.png","image/png"),
 "man":("https://upload.wikimedia.org/wikipedia/commons/a/a7/Man_2.jpg","image/jpeg"),
 "woman":("https://upload.wikimedia.org/wikipedia/commons/1/1f/Woman_1.jpg","image/jpeg"),
 "woman2":("https://upload.wikimedia.org/wikipedia/commons/4/4f/Light_brown_hair_woman.jpg","image/jpeg"),
 "forest":("https://upload.wikimedia.org/wikipedia/commons/6/61/The_Path_to_the_Black_Forest_%28FLUX_1.1_Pro_Ultra%29.webp","image/webp"),
 "room":("https://upload.wikimedia.org/wikipedia/commons/e/ee/Room_with_an_urealistic_view_on_a_forest_landscape_by_AI%3B_%27The_Television%27s_in_Another_Room%27.jpg","image/jpeg"),
}
REFERENCE_CACHE={}
REFERENCE_LOCK=threading.Lock()
REFERENCE_KEY_LOCKS={key:threading.Lock() for key in REFERENCE_ASSETS}
def reference_asset(key):
    if key not in REFERENCE_ASSETS:return None
    # Only serialize requests for the same asset. A failed external image must
    # not block requests for the other characters.
    with REFERENCE_KEY_LOCKS[key]:
        with REFERENCE_LOCK:cached=REFERENCE_CACHE.get(key)
        if cached and cached[0]>time.monotonic():return cached[1]
        url,mime=REFERENCE_ASSETS[key]
        try:
            req=Request(url,headers={"User-Agent":"PRIVI-Cinema-Reference/32 (https://privi-cinema-demo.onrender.com)","Accept":mime})
            with urlopen(req,timeout=6) as response:
                if urlsplit(response.geturl()).hostname!="upload.wikimedia.org" or response.headers.get_content_type()!=mime:raise ValueError("Invalid media response")
                data=response.read(4*1024*1024+1)
                if not data or len(data)>4*1024*1024:raise ValueError("Reference too large")
            result=(data,mime)
            with REFERENCE_LOCK:REFERENCE_CACHE[key]=(time.monotonic()+3600,result)
            return result
        except (OSError,ValueError,TimeoutError):
            with REFERENCE_LOCK:REFERENCE_CACHE[key]=(time.monotonic()+60,None)
            return None
class AccountError(Exception):
    def __init__(self,status,message):
        super().__init__(message);self.status=status
def normalize_account_email(value):
    if not isinstance(value,str):raise AccountError(400,"Enter a valid email address.")
    value=value.strip()
    if not 3<=len(value)<=254 or not re.fullmatch(r"[^\s@\x00-\x1f\x7f]+@[^\s@\x00-\x1f\x7f]+",value):
        raise AccountError(400,"Enter a valid email address.")
    return value
def supa(path,method="GET",data=None,jwt=None):
    if not SUPABASE.startswith("https://") or not PUBLISHABLE:
        raise AccountError(503,"Account database is not configured.")
    headers={"apikey":PUBLISHABLE,"Content-Type":"application/json","Accept":"application/json"}
    if jwt:headers["Authorization"]="Bearer "+jwt
    req=Request(SUPABASE+path,data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
    try:
        with urlopen(req,timeout=15) as resp:
            raw=resp.read(1024*1024+1)
            if len(raw)>1024*1024:raise AccountError(502,"Database response too large.")
            return json.loads(raw) if raw else None
    except HTTPError as exc:
        code=exc.code
        if code==429:raise AccountError(429,"Too many attempts. Try again later.")
        if path.startswith("/auth/v1/"):
            if path.startswith("/auth/v1/signup"):
                if code>=500:raise AccountError(502,"Registration email service failed. Check SMTP settings and try again.")
                raise AccountError(400,"Registration rejected. Check email, password requirements, or use Forgot password if already registered.")
            raise AccountError(401 if code in (400,401,403,422) else 502,"Sign-in failed. Create an account and verify your email first, or check your password.")
        raise AccountError(403 if code in (400,401,403,409,422) else 502,"Database request rejected. Check account permissions or payment reference.")
    except (URLError,TimeoutError,ValueError):
        raise AccountError(503,"Account database temporarily unavailable.")
KEY=hmac.new(TOKEN.encode(),b"privi-session-v1",hashlib.sha256).digest()
LOCK=threading.Lock()
attempts={}
RATE_WINDOW=300
RATE_LIMITS={"owner":(12,12),"login":(12,180),"signup":(5,60),"recover":(5,60)}
def signature(payload): return hmac.new(KEY,payload.encode(),hashlib.sha256).hexdigest()
def new_session():
    p=str(int(time.time())+8*3600)+"."+secrets.token_hex(24)
    return p+"."+signature(p)
def allow_attempt(scope="owner",subject=""):
    per_subject,global_limit=RATE_LIMITS[scope]
    key=(scope,hashlib.sha256(subject.strip().casefold().encode()).hexdigest())
    overall=(scope,"*")
    with LOCK:
        now=time.monotonic()
        for k,events in list(attempts.items()):
            recent=[t for t in events if now-t<RATE_WINDOW]
            if recent:attempts[k]=recent
            else:del attempts[k]
        if len(attempts.get(key,[]))>=per_subject or len(attempts.get(overall,[]))>=global_limit:return False
        attempts.setdefault(key,[]).append(now)
        attempts.setdefault(overall,[]).append(now)
        return True
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,directory=str(ROOT),**kwargs)
    def setup(self):
        self.request.settimeout(20)
        super().setup()
    def log_request(self,code="-",size="-"):
        # Do not log query strings, credentials, cookies or request bodies.
        path=urlsplit(self.path).path if self.path else "/"
        safe=re.sub(r"[^A-Za-z0-9/_\\.-]","_",path)[:120]
        LOG.info("method=%s path=%s status=%s",self.command,safe,code)
    def end_headers(self):
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Strict-Transport-Security","max-age=31536000")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Permissions-Policy","camera=(), microphone=(self), geolocation=()" if urlsplit(self.path).path in ("/film-studio.html","/classic-studio.html") else "camera=(), microphone=(), geolocation=()")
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
    def customer_body(self,max_size=4096):
        try:
            lengths=self.headers.get_all("Content-Length") or []
            if self.headers.get("Transfer-Encoding") is not None or len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,9}",lengths[0]):raise ValueError()
            n=int(lengths[0])
            if not 0<n<=max_size:raise ValueError()
            if self.headers.get_content_type()!="application/json":raise ValueError()
            raw=self.rfile.read(n)
            if len(raw)!=n:raise ValueError()
            body=json.loads(raw)
            if not isinstance(body,dict):raise ValueError()
            return body
        except (ValueError,TypeError,OverflowError,socket.timeout):
            self.close_connection=True
            raise AccountError(400,"Invalid request.")
    def customer_jwt(self):
        token=self.headers.get("Authorization","")
        if not token:
            try:
                c=SimpleCookie(self.headers.get("Cookie",""))
                if "privi_customer" in c:token="Bearer "+c["privi_customer"].value
            except Exception:pass
        if not token.startswith("Bearer ") or not 20<len(token)<8192 or not re.fullmatch(r"[A-Za-z0-9_.-]+",token[7:]):
            raise AccountError(401,"Sign in first.")
        return token[7:]
    def native_film(self,path,method,uid,owner):
        origin=urlsplit(FILM_ORIGIN)
        if not FILM_ENABLED or not owner or len(FILM_TOKEN)<32 or origin.scheme!="https" or not origin.hostname or origin.username or origin.password or origin.path or origin.query or origin.fragment:
            if path=="capabilities" and method=="GET":return self.response_json(200,{"available":False})
            raise AccountError(403,"Native film engine is closed.")
        uuid=r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
        asset=r"(?:cast/[a-f0-9]{20}-[a-f0-9]{8}-full-body-neutral-[0-9]+\.png|scenes/scene-[0-9]{4}\.png|video/clip-[0-9]{4}\.mp4|movie\.mp4)"
        if method=="GET":allowed=path in ("capabilities","projects") or re.fullmatch("projects/"+uuid+"(?:/assets/"+asset+")?",path)
        else:allowed=path=="projects" or re.fullmatch("projects/"+uuid+"/(?:cast|approve-cast|scenes|approve-scenes|video|render)",path)
        if not allowed:raise AccountError(404,"Unknown film operation.")
        headers={"Authorization":"Bearer "+FILM_TOKEN,"X-Privi-User":uid,"Content-Type":"application/json","Accept-Encoding":"identity"}
        range_header=self.headers.get("Range")
        if range_header and method=="GET" and "/assets/" in path:
            if not re.fullmatch(r"bytes=[0-9]{1,12}-[0-9]{0,12}",range_header):raise AccountError(416,"Invalid media range.")
            headers["Range"]=range_header
        data=json.dumps(self.customer_body(260000)).encode() if method=="POST" else None
        req=Request(FILM_ORIGIN+"/"+path,headers=headers,data=data,method=method)
        try:response=FILM_OPENER.open(req,timeout=20)
        except HTTPError as exc:
            if exc.code not in (400,403,404,409,416,429,503):raise AccountError(502,"Film service rejected request.")
            response=exc
        except (URLError,TimeoutError):raise AccountError(503,"Film service unavailable.")
        with response:
            kind=response.headers.get_content_type();code=response.code
            if kind=="application/json":
                raw=response.read(1024*1024+1)
                if len(raw)>1024*1024:raise AccountError(502,"Film response too large.")
                return self.response(code,raw,kind)
            if method!="GET" or "/assets/" not in path or kind not in ("image/png","video/mp4") or code not in (200,206):raise AccountError(502,"Invalid film media.")
            try:size=int(response.headers.get("Content-Length",""))
            except ValueError:raise AccountError(502,"Invalid media length.")
            if not 0<size<=250*1024*1024:raise AccountError(502,"Media exceeds delivery limit.")
            cr=response.headers.get("Content-Range","")
            if code==206 and not re.fullmatch(r"bytes [0-9]+-[0-9]+/[0-9]+",cr):raise AccountError(502,"Invalid media range.")
            self.send_response(code);self.send_header("Content-Type",kind);self.send_header("Content-Length",str(size));self.send_header("Cache-Control","private, no-store");self.send_header("Accept-Ranges","bytes")
            if code==206:self.send_header("Content-Range",cr)
            if path.endswith("/movie.mp4") and urlsplit(self.path).query=="download=1":self.send_header("Content-Disposition",'attachment; filename="privi-movie.mp4"')
            self.end_headers()
            try:
                remaining=size
                while remaining:
                    block=response.read(min(65536,remaining))
                    if not block:break
                    self.wfile.write(block);remaining-=len(block)
            except (OSError,TimeoutError):pass
            finally:self.close_connection=True
    def customer(self,path,method):
        try:
            if method=="POST" and path=="recover":
                body=self.customer_body();email=normalize_account_email(body.get("email",""))
                if not allow_attempt("recover",email):raise AccountError(429,"Too many recovery attempts. Try again later.")
                try:supa("/auth/v1/recover?"+urlencode({"redirect_to":"https://privi-cinema-demo.onrender.com/account.html"}),"POST",{"email":email.strip()})
                except AccountError as e:
                    if e.status==429 or e.status>=500:raise
                return self.response_json(200,{"ok":True})
            if method=="POST" and path=="reset-password":
                if not self.headers.get("Authorization","").startswith("Bearer "):raise AccountError(401,"Open your password reset email first.")
                jwt=self.customer_jwt();body=self.customer_body();password=body.get("password","")
                if not isinstance(password,str) or not 10<=len(password.encode("utf-8"))<=72:raise AccountError(400,"Use a password of 10 to 72 UTF-8 bytes.")
                u=supa("/auth/v1/user",jwt=jwt)
                if not u or not u.get("id") or not u.get("email_confirmed_at"):raise AccountError(401,"Invalid or expired recovery session.")
                supa("/auth/v1/user","PUT",{"password":password},jwt)
                try:supa("/auth/v1/logout","POST",{},jwt)
                except AccountError:pass
                return self.response_json(200,{"ok":True},"privi_customer=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict")
            if method=="POST" and path in ("login","signup"):
                body=self.customer_body()
                email=normalize_account_email(body.get("email",""));password=body.get("password","")
                if not isinstance(password,str) or not 8<=len(password.encode("utf-8"))<=72:
                    raise AccountError(400,"Enter a password of 8 to 72 UTF-8 bytes. Do not use an SMTP key.")
                if not allow_attempt(path,email):raise AccountError(429,"Too many attempts. Try again later.")
                if path=="signup":
                    supa("/auth/v1/signup?"+urlencode({"redirect_to":"https://privi-cinema-demo.onrender.com/account.html"}),"POST",{"email":email.strip(),"password":password})
                    return self.response_json(200,{"ok":True})
                j=supa("/auth/v1/token?grant_type=password","POST",{"email":email,"password":password})
                if not isinstance(j,dict) or not isinstance(j.get("user"),dict):
                    raise AccountError(502,"Unexpected sign-in response. Try again later.")
                account=j["user"];token=j.get("access_token")
                if not account.get("email_confirmed_at"):
                    raise AccountError(401,"Verify your email before signing in.")
                if not account.get("id") or not isinstance(token,str) or not 20<len(token)<8185 or not re.fullmatch(r"[A-Za-z0-9_.-]+",token):
                    raise AccountError(502,"Unexpected sign-in response. Try again later.")
                try:ttl=min(int(j.get("expires_in",3600)),3600)
                except (TypeError,ValueError,OverflowError):raise AccountError(502,"Unexpected session expiry. Try again later.")
                if ttl<=0:raise AccountError(502,"Session expired. Try again.")
                return self.response_json(200,{"user":{"id":account["id"]}},"privi_customer="+token+"; Path=/; Max-Age="+str(ttl)+"; Secure; HttpOnly; SameSite=Strict")
            if method=="POST" and path=="logout":
                try:supa("/auth/v1/logout","POST",{},self.customer_jwt())
                except AccountError:pass
                return self.response_json(200,{"ok":True},"privi_customer=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict")
            jwt=self.customer_jwt()
            u=supa("/auth/v1/user",jwt=jwt)
            if not u or not u.get("id") or not u.get("email_confirmed_at"):raise AccountError(401,"Verified account required.")
            uid=u["id"]
            def rpc(name,data=None):
                return supa("/rest/v1/rpc/"+name,"POST",data or {},jwt)
            # Claim only the pre-authorized, verified founder account; no client-supplied email or role.
            if method=="GET" and path=="status" and u.get("email","").strip().lower()==EMAIL:
                rpc("privi_claim_founder")
            owner=rpc("privi_owner_status") is True
            sales=SALES and bool(UPI) and rpc("privi_sales_status") is True
            if method=="GET" and path=="status":
                member=supa("/rest/v1/privi_memberships?"+urlencode({"select":"valid_until","customer_id":"eq."+uid,"limit":"1"}),jwt=jwt) or []
                active=bool(member and datetime.datetime.fromisoformat(member[0]["valid_until"])>datetime.datetime.now(datetime.timezone.utc))
                request_filter={"select":"id,utr,status,submitted_at","customer_id":"eq."+uid,"order":"submitted_at.desc","limit":"50"}
                requests=supa("/rest/v1/privi_payment_requests?"+urlencode(request_filter),jwt=jwt) or []
                queue=supa("/rest/v1/privi_payment_requests?"+urlencode({"select":"id,utr,status,submitted_at","status":"eq.pending","order":"submitted_at.asc","limit":"50"}),jwt=jwt) if owner else []
                return self.response_json(200,{"email":u.get("email"),"owner":owner,"active":active or owner,"valid_until":member[0]["valid_until"] if member else None,"sales_open":sales,"upi_id":UPI if sales else None,"requests":requests,"queue":queue})
            if method=="GET" and path=="drafts":
                return self.response_json(200,{"drafts":supa("/rest/v1/privi_movie_plans?"+urlencode({"select":"id,title,genre,duration_minutes,created_at","customer_id":"eq."+uid,"order":"created_at.desc","limit":"20"}),jwt=jwt) or []})
            if method=="POST" and path=="save-draft":
                body=self.customer_body(260000);p=body.get("plan")
                if not isinstance(p,dict) or p.get("version")!=2 or not isinstance(p.get("story"),str) or not p["story"].strip() or len(p["story"])>35000 or not isinstance(p.get("title"),str) or not 1<=len(p["title"].strip())<=100 or not isinstance(p.get("genre"),str) or not 1<=len(p["genre"])<=40 or type(p.get("length")) is not int or not 1<=p["length"]<=30 or not isinstance(p.get("characters"),list) or not 1<=len(p["characters"])<=20 or not isinstance(p.get("scenes"),list) or not 1<=len(p["scenes"])<=3000:
                    raise AccountError(400,"Invalid movie plan.")
                supa("/rest/v1/privi_movie_plans","POST",{"customer_id":uid,"title":p["title"],"genre":p["genre"],"duration_minutes":p["length"],"plan":p},jwt)
                return self.response_json(200,{"ok":True})
            if method=="POST" and path in ("open-draft","delete-draft"):
                body=self.customer_body();fid=body.get("id","")
                if not isinstance(fid,str) or not re.fullmatch(r"[0-9a-fA-F-]{36}",fid):raise AccountError(400,"Invalid draft.")
                target="/rest/v1/privi_movie_plans?"+urlencode({"id":"eq."+fid,"customer_id":"eq."+uid})
                rows=supa(target+"&select=plan",jwt=jwt) or []
                if not rows:raise AccountError(404,"Draft unavailable.")
                if path=="delete-draft":
                    supa(target,"DELETE",jwt=jwt)
                    return self.response_json(200,{"ok":True})
                return self.response_json(200,{"plan":rows[0]["plan"]})
            if path=="cloud-clip-status" and method=="GET":return self.response_json(200,{"available":bool(owner and cloud_clip.available()),"renderer":bool(cloud_clip.FFMPEG and cloud_clip.FFPROBE),"privateLibrary":bool(owner)})
            if path.startswith("cloud-clip-") and path in ("cloud-clip-library","cloud-clip-archive","cloud-clip-restore","cloud-clip-delete","cloud-clip-reel","cloud-clip-submit","cloud-clip-job"):
                if not owner:raise AccountError(403,"Verified founder required.")
                bucket="privi-reel-library"
                prefix=uid+"/"
                def saved_objects():
                    rows=supa("/storage/v1/object/list/"+bucket,"POST",{"prefix":uid,"limit":100,"offset":0,"sortBy":{"column":"created_at","order":"desc"}},jwt)
                    if not isinstance(rows,list):raise AccountError(502,"Private video library unavailable.")
                    return [x for x in rows if isinstance(x,dict) and isinstance(x.get("name"),str) and re.fullmatch(r"(shot|reel)-[0-9a-f-]{36}\.mp4",x["name"])]
                def object_name(name):
                    if not isinstance(name,str) or not re.fullmatch(r"(shot|reel)-[0-9a-f-]{36}\.mp4",name) or not cloud_clip.UUID.fullmatch(name.split("-",1)[1][:-4]):
                        raise AccountError(400,"Invalid saved video name.")
                    return name
                def storage_request(name,method="GET",data=None):
                    name=object_name(name)
                    if not SUPABASE.startswith("https://") or not PUBLISHABLE:raise AccountError(503,"Private library unavailable.")
                    base="/storage/v1/object/"+("authenticated/" if method=="GET" else "")+bucket+"/"+quote(prefix+name,safe="/")
                    headers={"apikey":PUBLISHABLE,"Authorization":"Bearer "+jwt,"Accept-Encoding":"identity"}
                    if method=="POST":headers.update({"Content-Type":"video/mp4","x-upsert":"false"})
                    try:return FILM_OPENER.open(Request(SUPABASE+base,data=data,headers=headers,method=method),timeout=25)
                    except HTTPError as e:raise AccountError(404 if e.code==404 else 409 if e.code==409 else 403 if e.code in (401,403) else 502,"Private video library request failed (HTTP %d)."%e.code)
                    except (OSError,ValueError):raise AccountError(503,"Private video library unavailable.")
                def restore_saved(name):
                    name=object_name(name)
                    with storage_request(name) as resp:
                        return cloud_clip.restore_archive(uid,name,resp)
                if path=="cloud-clip-library" and method=="GET":
                    return self.response_json(200,{"videos":[{"name":x["name"],"kind":x["name"].split("-",1)[0],"created_at":x.get("created_at")} for x in saved_objects()]})
                if method!="POST":raise AccountError(405,"Use POST.")
                body=self.customer_body(4096)
                try:
                    if path=="cloud-clip-archive":
                        name,source=cloud_clip.archive_source(uid,body.get("receipt"))
                        rows=saved_objects()
                        if not any(x["name"]==name for x in rows):
                            if len(rows)>=10:raise AccountError(429,"Private library limit: 10 videos. Download and delete older clips first.")
                            if not 0<source.stat().st_size<=50*1024*1024:raise AccountError(413,"Video exceeds library size limit.")
                            with storage_request(name,"POST",source.read_bytes()) as resp:resp.read(65536)
                        result={"name":name,"kind":name.split("-",1)[0]}
                    elif path=="cloud-clip-restore":result=restore_saved(body.get("name"))
                    elif path=="cloud-clip-delete":
                        name=object_name(body.get("name"))
                        supa("/storage/v1/object/"+bucket,"DELETE",{"prefixes":[prefix+name]},jwt)
                        result={"deleted":True}
                    elif path=="cloud-clip-reel":
                        names=body.get("names")
                        if names is not None:
                            if not isinstance(names,list) or not 2<=len(names)<=3 or any(not isinstance(n,str) or not n.startswith("shot-") for n in names) or len(set(names))!=len(names):raise AccountError(400,"Choose two or three distinct saved shots.")
                            body={"receipts":[restore_saved(name)["receipt"] for name in names]}
                        result=cloud_clip.assemble(uid,body)
                    elif path=="cloud-clip-submit":result=cloud_clip.submit(uid,body,ROOT)
                    else:result=cloud_clip.job(uid,body.get("receipt"))
                except cloud_clip.Error as e:raise AccountError(e.status,str(e))
                return self.response_json(202 if path in ("cloud-clip-submit","cloud-clip-reel") else 200,result)
            if path=="cloud-clip-media" and method=="GET":
                if not owner:raise AccountError(403,"Verified founder required.")
                params=parse_qs(urlsplit(self.path).query);receipt=params.get("receipt",[""])[0]
                try:r=cloud_clip.job(uid,receipt)
                except cloud_clip.Error as e:raise AccountError(e.status,str(e))
                if r.get("status")!="completed":raise AccountError(409,"Movie is not ready.")
                try:local=cloud_clip.local_media(uid,receipt)
                except cloud_clip.Error as e:raise AccountError(e.status,str(e))
                if local:
                    try:source=local.open("rb")
                    except OSError:raise AccountError(404,"Video expired")
                    with source:
                        size=os.fstat(source.fileno()).st_size
                        if not 0<size<=50*1024*1024:raise AccountError(502,"Invalid video size")
                        rh=self.headers.get("Range");start=0;end=size-1
                        if rh:
                            match=re.fullmatch(r"bytes=([0-9]{1,12})-([0-9]{0,12})",rh)
                            if not match:raise AccountError(416,"Invalid media range")
                            start=int(match.group(1));end=min(size-1,int(match.group(2))) if match.group(2) else size-1
                            if start>end:raise AccountError(416,"Invalid media range")
                        remaining=end-start+1
                        self.send_response(206 if rh else 200)
                        self.send_header("Content-Type","video/mp4");self.send_header("Content-Length",str(remaining))
                        self.send_header("Cache-Control","private, no-store");self.send_header("Accept-Ranges","bytes")
                        if rh:self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
                        if params.get("download")==["1"]:self.send_header("Content-Disposition",'attachment; filename="privi-reel.mp4"')
                        self.end_headers();source.seek(start)
                        try:
                            while remaining:
                                block=source.read(min(remaining,65536))
                                if not block:break
                                self.wfile.write(block);remaining-=len(block)
                        except (OSError,TimeoutError):pass
                        finally:self.close_connection=True
                    return
                if not r.get("url"):raise AccountError(404,"Video expired")
                headers={"Accept-Encoding":"identity"};rh=self.headers.get("Range")
                if rh:
                    if not re.fullmatch(r"bytes=[0-9]{1,12}-[0-9]{0,12}",rh):raise AccountError(416,"Invalid media range.")
                    headers["Range"]=rh
                try:resp=FILM_OPENER.open(Request(r["url"],headers=headers),timeout=20)
                except (HTTPError,URLError,TimeoutError):raise AccountError(502,"Video delivery unavailable.")
                with resp:
                    if resp.code not in (200,206) or resp.headers.get_content_type() not in ("video/mp4","application/octet-stream"):raise AccountError(502,"Provider returned invalid media.")
                    try:n=int(resp.headers.get("Content-Length",""))
                    except ValueError:raise AccountError(502,"Invalid video length.")
                    if not 0<n<=50*1024*1024:raise AccountError(502,"Video exceeds pilot limit.")
                    cr=resp.headers.get("Content-Range","")
                    if resp.code==206 and not re.fullmatch(r"bytes [0-9]+-[0-9]+/[0-9]+",cr):raise AccountError(502,"Invalid media range.")
                    self.send_response(resp.code);self.send_header("Content-Type","video/mp4");self.send_header("Content-Length",str(n));self.send_header("Cache-Control","private, no-store");self.send_header("Accept-Ranges","bytes")
                    if resp.code==206:self.send_header("Content-Range",cr)
                    if params.get("download")==["1"]:self.send_header("Content-Disposition",'attachment; filename="privi-ai-clip.mp4"')
                    self.end_headers()
                    try:
                        while n:
                            block=resp.read(min(n,65536))
                            if not block:break
                            self.wfile.write(block);n-=len(block)
                    except (OSError,TimeoutError):pass
                    finally:self.close_connection=True
                return
            if path=="personal-gpu-status" and method=="GET":
                details=kaggle_personal.owner_diagnostics() if owner else {}
                ready=bool(owner and kaggle_personal.available())
                if owner:
                    details.update(active=kaggle_personal.active_job(uid),modes=["silent","dialogue"],dialogue_experimental=True)
                return self.response_json(200,{"available":ready,"owner":bool(owner),"provider":"kaggle","scope":"personal-test","audio":ready,**details})
            if path in ("personal-gpu-submit","personal-gpu-job","personal-gpu-media"):
                if not owner:raise AccountError(403,"Verified founder required.")
                try:
                    if path=="personal-gpu-submit" and method=="POST":
                        return self.response_json(202,kaggle_personal.submit(uid,self.customer_body(10600000)))
                    if path=="personal-gpu-job" and method=="POST":
                        body=self.customer_body()
                        return self.response_json(200,kaggle_personal.status(uid,body.get("receipt"),body.get("retry") is True))
                    if path=="personal-gpu-media" and method=="GET":
                        params=parse_qs(urlsplit(self.path).query)
                        file=kaggle_personal.media(uid,params.get("receipt",[""])[0])
                        with file.open("rb") as source:
                            size=os.fstat(source.fileno()).st_size
                            rh=self.headers.get("Range");start=0;end=size-1
                            if rh:
                                match=re.fullmatch(r"bytes=([0-9]{1,12})-([0-9]{0,12})",rh)
                                if not match:raise AccountError(416,"Invalid media range.")
                                start=int(match.group(1));end=min(size-1,int(match.group(2))) if match.group(2) else size-1
                                if start>end:raise AccountError(416,"Invalid media range.")
                            n=end-start+1
                            self.send_response(206 if rh else 200);self.send_header("Content-Type","video/mp4");self.send_header("Content-Length",str(n));self.send_header("Cache-Control","private, no-store");self.send_header("Accept-Ranges","bytes")
                            if rh:self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
                            if params.get("download")==["1"]:self.send_header("Content-Disposition",'attachment; filename="privi-personal-test.mp4"')
                            self.end_headers();source.seek(start)
                            try:
                                while n:
                                    chunk=source.read(min(n,65536))
                                    if not chunk:break
                                    self.wfile.write(chunk);n-=len(chunk)
                            except (OSError,TimeoutError):pass
                            finally:self.close_connection=True
                        return
                    raise AccountError(405,"Unsupported method.")
                except kaggle_personal.Error as exc:raise AccountError(exc.status,str(exc))
            if path.startswith("native-film/"):return self.native_film(path.removeprefix("native-film/"),method,uid,owner)
            if method=="GET" and path=="native-video-status":
                return self.response_json(200,{"available":bool(NATIVE_VIDEO and owner and rpc("privi_native_video_status") is True)})
            if method=="POST" and path=="native-video-submit":
                if not NATIVE_VIDEO or not owner:raise AccountError(403,"Native video pilot is closed.")
                body=self.customer_body(260000);p=body.get("plan");request_id=body.get("request_id","")
                if not isinstance(p,dict) or not isinstance(request_id,str) or not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",request_id,re.I):raise AccountError(400,"Invalid movie request.")
                j=rpc("privi_submit_native_video",{"p_plan":p,"p_request":request_id})
                if not isinstance(j,str) or not re.fullmatch(r"[0-9a-f-]{36}",j,re.I):raise AccountError(502,"Invalid render receipt.")
                return self.response_json(202,{"job_id":j})
            if method=="POST" and path=="native-video-job":
                if not NATIVE_VIDEO or not owner:raise AccountError(403,"Native video pilot is closed.")
                body=self.customer_body();j=body.get("job_id","")
                if not isinstance(j,str) or not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",j,re.I):raise AccountError(400,"Invalid job.")
                rows=supa("/rest/v1/privi_render_jobs?"+urlencode({"select":"id,status,progress","id":"eq."+j,"customer_id":"eq."+uid,"limit":"1"}),jwt=jwt) or []
                if not rows:raise AccountError(404,"Movie job unavailable.")
                result=rows[0]
                if result["status"]=="completed":
                    key=rpc("privi_native_video_result",{"p_job":j})
                    if not isinstance(key,str) or not re.fullmatch(re.escape(uid)+"/"+re.escape(j)+r"/[0-9a-f-]{36}\.mp4",key,re.I):raise AccountError(404,"Native movie unavailable.")
                    signed=supa("/storage/v1/object/sign/privi-native-renders/"+quote(key,safe="/"),"POST",{"expiresIn":900},jwt)
                    rel=(signed or {}).get("signedURL","")
                    if rel.startswith("/object/sign/privi-native-renders/"):url=SUPABASE+"/storage/v1"+rel
                    elif rel.startswith("/storage/v1/object/sign/privi-native-renders/"):url=SUPABASE+rel
                    else:raise AccountError(502,"Could not authorize movie playback.")
                    result.update(url=url,expires_in=900)
                return self.response_json(200,result)
            if method=="GET" and path=="render-history":
                params={"select":"id,title,duration_minutes,status,progress,created_at,finished_at,refunded","customer_id":"eq."+uid,"order":"created_at.desc","limit":"50"}
                jobs=supa("/rest/v1/privi_render_jobs?"+urlencode(params),jwt=jwt) or []
                return self.response_json(200,{"jobs":jobs,"renderer_online":False})
            if method=="GET" and path=="order-history":
                params={"select":"id,mode_code,amount_paise,status,created_at,reviewed_at","customer_id":"eq."+uid,"order":"created_at.desc","limit":"50"}
                orders=supa("/rest/v1/privi_mode_orders?"+urlencode(params),jwt=jwt) or []
                return self.response_json(200,{"orders":orders,"checkout_open":False})
            if method=="GET" and path=="entitlements":
                return self.response_json(200,{"grants":supa("/rest/v1/privi_plan_grants?"+urlencode({"select":"mode_code,movies_remaining,valid_until","customer_id":"eq."+uid}),jwt=jwt) or [],"sales_open":False,"generation_available":False})
            if method=="GET" and path=="owner-overview":
                if not owner:raise AccountError(403,"Founder account required.")
                return self.response_json(200,rpc("privi_owner_overview"))
            if method=="GET" and path=="upload-config":
                if not owner:raise AccountError(403,"Founder account required.")
                return self.response_json(200,{"url":SUPABASE,"publishable_key":PUBLISHABLE,"user_id":uid,"max_bytes":52428800,"upload_token":jwt})
            if method=="POST" and path=="register-film":
                if not owner:raise AccountError(403,"Founder account required.")
                body=self.customer_body()
                name=body.get("path","");title=body.get("title","");description=body.get("description","")
                if not isinstance(name,str) or not isinstance(title,str) or not isinstance(description,str) or not 1<=len(title.strip())<=150 or len(description)>1000:
                    raise AccountError(400,"Invalid film details.")
                result=rpc("privi_register_film",{"p_path":name,"p_title":title,"p_description":description})
                return self.response_json(200,{"id":result})
            if method=="POST" and path=="publish-film":
                if not owner:raise AccountError(403,"Founder account required.")
                body=self.customer_body()
                if not isinstance(body.get("id"),str) or not re.fullmatch(r"[0-9a-fA-F-]{36}",body["id"]) or type(body.get("published")) is not bool:
                    raise AccountError(400,"Invalid publication decision.")
                result=rpc("privi_set_film_published",{"p_id":body["id"],"p_published":body["published"]})
                return self.response_json(200,{"published":result})
            if method=="GET" and path=="films":
                if not STREAMING:raise AccountError(503,"Private catalogue is not enabled.")
                films=supa("/rest/v1/privi_films?"+urlencode({"select":"id,title,description,published","order":"created_at.desc","limit":"50"}),jwt=jwt) or []
                return self.response_json(200,{"films":films})
            if method=="POST" and path=="watch":
                if not STREAMING:raise AccountError(503,"Private playback is not enabled.")
                body=self.customer_body();fid=body.get("id","")
                if not isinstance(fid,str) or not re.fullmatch(r"[0-9a-fA-F-]{36}",fid):raise AccountError(400,"Invalid film.")
                films=supa("/rest/v1/privi_films?"+urlencode({"select":"object_path","id":"eq."+fid,"limit":"1"}),jwt=jwt) or []
                if not films:raise AccountError(403,"Film unavailable for your membership.")
                obj=quote(films[0]["object_path"],safe="/")
                signed=supa("/storage/v1/object/sign/privi-premium/"+obj,"POST",{"expiresIn":300},jwt)
                rel=(signed or {}).get("signedURL","")
                if rel.startswith("/object/sign/privi-premium/"):url=SUPABASE+"/storage/v1"+rel
                elif rel.startswith("/storage/v1/object/sign/privi-premium/"):url=SUPABASE+rel
                else:raise AccountError(502,"Could not create a private viewing link.")
                return self.response_json(200,{"url":url,"expires_in":300})
            if method=="POST" and path=="logout":
                self.customer_body()
                supa("/auth/v1/logout","POST",{},jwt)
                return self.response_json(200,{"ok":True})
            if method=="POST" and path=="submit":
                if not sales or owner:raise AccountError(403,"Membership payments are not open.")
                body=self.customer_body();utr=body.get("utr","")
                if not isinstance(utr,str) or not re.fullmatch(r"[A-Z0-9]{10,35}",utr.strip().upper()):raise AccountError(400,"Invalid transaction reference.")
                result=rpc("privi_customer_submit",{"p_utr":utr.strip().upper()})
                return self.response_json(200,{"id":result})
            if method=="POST" and path=="review":
                if not owner:raise AccountError(403,"Founder account required.")
                body=self.customer_body()
                if not isinstance(body.get("id"),str) or not re.fullmatch(r"[0-9a-fA-F-]{36}",body["id"]) or type(body.get("approve")) is not bool:raise AccountError(400,"Invalid review.")
                result=rpc("privi_owner_review",{"p_id":body["id"],"p_approve":body["approve"]})
                return self.response_json(200,{"valid_until":result})
            return self.response_json(404,{"error":"Unknown account action."})
        except AccountError as e:return self.response_json(e.status,{"error":str(e)})
        except Exception:return self.response_json(503,{"error":"Account service unavailable."})
    def do_HEAD(self):
        path=urlsplit(self.path).path
        if path in ("/film-studio.html","/classic-studio.html") and not CREATOR:return self.send_error(503,"Creator not yet enabled")
        if path in STATIC_PATHS:return super().do_HEAD()
        if path in ("/","/membership.html","/icon.webp","/api/health"):return self.do_GET()
        return self.response_json(405,{"error":"HEAD not supported for this resource."})
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=="/":
            self.send_response(302);self.send_header("Location","/account.html");self.send_header("Cache-Control","no-store");self.end_headers();return
        if path=="/membership.html":
            self.send_response(302);self.send_header("Location","/account.html#plans");self.send_header("Cache-Control","no-store");self.end_headers();return
        if path.startswith("/api/customer/"):return self.customer(path.removeprefix("/api/customer/"),"GET")
        if path.startswith("/api/reference/"):
            asset=reference_asset(path.removeprefix("/api/reference/"))
            if asset:return self.response(200,asset[0],asset[1])
            return self.response_json(503,{"error":"Reference temporarily unavailable."})
        if path=="/api/health":
            return self.response_json(200,{"status":"ok","version":"short-drama-40","mode":"cinematic-video-only","payments":False,"ai":False,"ownerLogin":bool(len(TOKEN)>=24 and EMAIL),"creatorEnabled":CREATOR,"accountsConfigured":bool(SUPABASE and PUBLISHABLE),"streamingConfigured":STREAMING})
        if path in ("/film-studio.html","/classic-studio.html") and not CREATOR:return self.send_error(503,"Creator not yet enabled")
        if path=="/api/session":return self.response_json(200,self.session())
        if path=="/api/catalog":return self.response_json(200,[])
        if path=="/api/jobs":
            return self.response_json(200,[]) if self.owner() else self.response_json(403,{"error":"Owner login required."})
        if path=="/icon.webp":
            self.send_response(302);self.send_header("Location","/brand.svg");self.send_header("Cache-Control","no-store");self.end_headers();return
        if path.startswith("/api/"):return self.response_json(503,{"error":"This feature is not available on the free pilot."})
        if path not in STATIC_PATHS:
            self.send_error(404);return
        super().do_GET()
    def do_POST(self):
        path=urlsplit(self.path).path
        if self.headers.get("X-Privi-Request")!="1" or self.headers.get("Sec-Fetch-Site") not in (None,"same-origin","none") or self.headers.get("Origin") not in (None,PUBLIC_ORIGIN):
            return self.response_json(403,{"error":"Invalid request origin."})
        if path.startswith("/api/customer/"):return self.customer(path.removeprefix("/api/customer/"),"POST")
        if path=="/api/logout":
            return self.response_json(200,{"ok":True},"privi_owner=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict")
        if path!="/api/login":
            return self.response_json(403,{"error":"Server rendering, uploads, publishing and payments are disabled on the free pilot."})
        if not EMAIL or len(TOKEN)<24:return self.response_json(503,{"error":"Owner login not configured."})
        if not allow_attempt():return self.response_json(429,{"error":"Too many sign-in attempts. Try again later."})
        try:
            data=self.customer_body()
            email=str(data.get("email","")).strip().lower()
            supplied=str(data.get("token",""))
            good=hmac.compare_digest(email.encode(),EMAIL.encode()) and hmac.compare_digest(supplied.encode(),TOKEN.encode())
        except Exception:good=False
        if not good:return self.response_json(401,{"error":"Invalid owner sign-in."})
        self.response_json(200,{"ok":True},"privi_owner="+new_session()+"; Path=/; Max-Age=28800; Secure; HttpOnly; SameSite=Strict")
def check_account_endpoint():
    # Health only, never credentials or a test login. Do not delay HTTP startup.
    if not SUPABASE or not PUBLISHABLE:return
    try:
        health=supa("/auth/v1/health")
        LOG.info("PRIVI auth endpoint reachable=%s",isinstance(health,dict))
    except AccountError as error:
        LOG.warning("PRIVI auth endpoint unavailable status=%s",error.status)

if __name__=="__main__":
    port=int(os.environ.get("PORT") or "10000")
    server=ThreadingHTTPServer(("0.0.0.0",port),Handler)
    print(f"PRIVI listening on 0.0.0.0:{port}",flush=True)
    threading.Thread(target=kaggle_personal.startup_check,daemon=True).start()
    threading.Thread(target=check_account_endpoint,daemon=True).start()
    server.serve_forever()
