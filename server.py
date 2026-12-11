"""Public PRIVI demo. No accounts, payments, or private data are collected."""
import os, json, pathlib
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlsplit
ROOT=pathlib.Path(__file__).resolve().parent/"public"
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,directory=str(ROOT),**kwargs)
    def end_headers(self):
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        super().end_headers()
    def response_json(self,status,value):
        payload=json.dumps(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=="/api/health":
            return self.response_json(200,{"status":"ok","version":"public-demo-1","mode":"illustrated-preview","payments":False,"ai":False})
        if path.startswith("/api/"):
            return self.response_json(503,{"error":"Private backend is not enabled in this public demo."})
        if path not in ("/","/index.html","/privacy.html","/manifest.json"):
            self.send_error(404)
            return
        super().do_GET()
    def do_POST(self):
        self.response_json(403,{"error":"No account or payment submissions accepted in this demo."})
if __name__=="__main__":
    ThreadingHTTPServer(("0.0.0.0",int(os.environ.get("PORT","10000"))),Handler).serve_forever()
