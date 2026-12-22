"""Loopback-only dashboard. Explicit local configuration for discovery."""
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from .dashboard import dashboard, local_state
from .scheduler import Scheduler

def build_server(port=8765,scheduler=None,profile="private/profile.json",audits="data/audits"):
    scheduler=scheduler or Scheduler()
    token=secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def send(self,status,body,content_type):
            data=body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers();self.wfile.write(data)
        def json(self,status,value):
            self.send(status,json.dumps(value),"application/json; charset=utf-8")
        def host_ok(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
        def state(self):
            return local_state(scheduler.database,scheduler.jobs,audits,profile,scheduler.snapshot())
        def do_GET(self):
            if not self.host_ok():return self.json(403,{"error":"Loopback host required"})
            if self.path=="/":
                return self.send(200,dashboard(state=self.state(),live=True,token=token),"text/html; charset=utf-8")
            if self.path=="/api/state":return self.json(200,self.state())
            return self.json(404,{"error":"Not found"})
        def do_POST(self):
            if not self.host_ok() or self.headers.get("Origin")!=f"http://127.0.0.1:{self.server.server_port}" or not secrets.compare_digest(self.headers.get("X-Job-Agent-Token",""),token):
                return self.json(403,{"error":"Local dashboard authorization required"})
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=4096:raise ValueError("Invalid request length")
                body=json.loads(self.rfile.read(size))
                if not isinstance(body,dict):raise ValueError("Invalid request")
                if self.path=="/api/discover":
                    scheduler.start();return self.json(202,{"started":True})
                if self.path=="/api/schedule":
                    scheduler.update(body["enabled"],body["time"]);return self.json(200,{"saved":True})
                return self.json(404,{"error":"Not found"})
            except (ValueError,KeyError,TypeError,OSError) as exc:
                return self.json(400,{"error":str(exc)[:160]})
    return ThreadingHTTPServer(("127.0.0.1",port),Handler),scheduler

def serve(port=8765):
    server,scheduler=build_server(port)
    worker=threading.Thread(target=scheduler.loop,daemon=True);worker.start()
    print(f"CareerFlow: http://127.0.0.1:{server.server_port} — Ctrl+C to stop")
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:scheduler.stop.set();server.server_close()
