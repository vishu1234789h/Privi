import http.client
import json
import pathlib
import sys
import threading
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import server

class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
    def request(self,method,path,headers=None,body=None):
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        try:
            conn.request(method,path,body=body,headers=headers or {})
            response=conn.getresponse()
            return response.status,dict(response.getheaders()),response.read()
        finally:conn.close()
    def test_health_and_headers(self):
        status,headers,body=self.request("GET","/api/health")
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)["status"],"ok")
        self.assertEqual(headers["Cache-Control"],"no-store")
        self.assertEqual(headers["X-Content-Type-Options"],"nosniff")
        self.assertIn("max-age=",headers["Strict-Transport-Security"])
        self.assertEqual(headers["X-Frame-Options"],"DENY")
    def test_head_static_and_health(self):
        for path in ["/account.html","/api/health"]:
            status,headers,body=self.request("HEAD",path)
            self.assertEqual(status,200)
            self.assertEqual(body,b"")
        self.assertEqual(self.request("HEAD","/")[0],302)
    def test_unsupported_paths(self):
        for path in ["/../server.py","/.env","/server.py","/unknown"]:
            self.assertEqual(self.request("GET",path)[0],404)
            self.assertEqual(self.request("HEAD",path)[0],405)
    def test_disabled_studio_applies_to_head(self):
        with patch.object(server,"CREATOR",False):
            for method in ["GET","HEAD"]:
                self.assertEqual(self.request(method,"/film-studio.html")[0],503)
    def test_csrf_and_origin(self):
        base={"Content-Type":"application/json","X-Privi-Request":"1"}
        for headers in [{},dict(base,Origin="https://untrusted.example"),dict(base,**{"Sec-Fetch-Site":"cross-site"})]:
            self.assertEqual(self.request("POST","/api/logout",headers,"{}")[0],403)
        self.assertEqual(self.request("POST","/api/logout",dict(base,Origin=server.PUBLIC_ORIGIN),"{}")[0],200)
    def test_bad_json_and_content_type(self):
        headers={"Content-Type":"application/json","X-Privi-Request":"1"}
        for body in ["{","null","[]","{}"]:
            self.assertEqual(self.request("POST","/api/customer/login",headers,body)[0],400)
        self.assertEqual(self.request("POST","/api/customer/login",dict(headers,**{"Content-Type":"text/plain"}),"{}")[0],400)
    def test_ambiguous_framing(self):
        for extra in [[("Content-Length","2"),("Content-Length","2")],[("Content-Length","2"),("Transfer-Encoding","chunked")]]:
            conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
            try:
                conn.putrequest("POST","/api/customer/login")
                conn.putheader("X-Privi-Request","1")
                conn.putheader("Content-Type","application/json")
                for k,v in extra:conn.putheader(k,v)
                conn.endheaders(b"{}")
                self.assertEqual(conn.getresponse().status,400)
            finally:conn.close()
    def test_unauthenticated_account_routes(self):
        for path in ["status","drafts","owner-overview","upload-config","render-history"]:
            self.assertEqual(self.request("GET","/api/customer/"+path)[0],401)
    def test_parallel_health_smoke(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _:self.request("GET","/api/health")[0],range(24)))
        self.assertEqual(results,[200]*24)
    def test_rate_limiting(self):
        with patch.object(server,"attempts",{}),patch.object(server.time,"monotonic",return_value=100):
            for _ in range(5):self.assertTrue(server.allow_attempt("signup","Example@example.org"))
            self.assertFalse(server.allow_attempt("signup"," example@example.org "))
            self.assertTrue(server.allow_attempt("recover","example@example.org"))
            self.assertTrue(server.allow_attempt("signup","another@example.org"))
            with patch.object(server.time,"monotonic",return_value=401):
                self.assertTrue(server.allow_attempt("signup","example@example.org"))

if __name__=="__main__":unittest.main(verbosity=2)
