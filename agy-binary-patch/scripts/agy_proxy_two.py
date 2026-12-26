import http.client, http.server, json, sys, re, threading, time

port=int(sys.argv[1]); upstream_host=sys.argv[2]; upstream_port=int(sys.argv[3]); logpath=sys.argv[4]
main_model=sys.argv[5] if len(sys.argv)>5 else 'deepseek-v4.1-flash'
flash_lite_models=("gemini-3.1-flash-lite","gemini-3.1-flash-lite-preview")
lock=threading.Lock()
SEQ=0
def log(rec):
    with lock:
        with open(logpath,'a') as f:
            f.write(json.dumps(rec, ensure_ascii=False)+'\n')

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self, fmt, *args): pass
    def _proxy(self):
        length=int(self.headers.get('Content-Length') or 0)
        body=self.rfile.read(length) if length else b''
        path=self.path
        m=re.search(r'/models/([^/:?]+)', path)
        req_model=m.group(1) if m else None
        obj=None
        if body and self.command not in ('GET','HEAD'):
            try:
                obj=json.loads(body)
                if req_model is None and isinstance(obj,dict): req_model=obj.get('model')
            except Exception: obj=None
        if req_model and req_model.startswith('gemini-4-carbon'):
            tgt = main_model + '-wb'
        else:
            tgt = main_model
        path=re.sub(r'/models/[^/:?]+:', '/models/'+tgt+':', path)
        if isinstance(obj,dict):
            changed=False
            if obj.get('model') not in (None, tgt):
                obj['model']=tgt; changed=True
            for c in obj.get('contents',[]):
                parts=c.get('parts',[]) if isinstance(c,dict) else []
                if c.get('role')!='user' and any(isinstance(p,dict) and 'functionResponse' in p for p in parts):
                    c['role']='user'; changed=True
            if changed:
                body=json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()
        # log a compact record
        txt = ''
        try:
            if obj is not None:
                txt = json.dumps(obj, ensure_ascii=False)[:1200]
        except Exception: pass
        global SEQ
        with lock:
            SEQ += 1
            n = SEQ
        fn = f'/tmp/agy_req_{n}.body'
        try:
            open(fn,'wb').write(body)
        except Exception: pass
        log({'t':time.time(),'n':n,'method':self.command,'path':path,'req_model':req_model,'len':len(body),'file':fn})
        skip={'host','connection','content-length'}
        headers={}
        for k,v in self.headers.items():
            if k.lower() not in skip: headers[k]=v
        headers['Host']=f'{upstream_host}:{upstream_port}'
        if body or self.command not in ('GET','HEAD'): headers['Content-Length']=str(len(body))
        try:
            conn=http.client.HTTPConnection(upstream_host,upstream_port,timeout=600)
            conn.request(self.command, path, body=body if body else None, headers=headers)
            resp=conn.getresponse()
        except Exception as e:
            self.send_error(502,'Bad Gateway: %s'%e); return
        self.send_response(resp.status, resp.reason)
        for k,v in resp.getheaders():
            if k.lower() in ('connection','transfer-encoding','content-length'): continue
            self.send_header(k,v)
        rd=getattr(resp,'read1',resp.read)
        cl=resp.getheader('Content-Length')
        if cl is not None:
            self.send_header('Content-Length',cl); self.end_headers()
            while True:
                chunk=rd(65536)
                if not chunk: break
                self.wfile.write(chunk)
        else:
            self.send_header('Transfer-Encoding','chunked'); self.end_headers()
            while True:
                chunk=rd(65536)
                if not chunk: break
                self.wfile.write(f'{len(chunk):x}\r\n'.encode()+chunk+b'\r\n')
            self.wfile.write(b'0\r\n\r\n')
        self.wfile.flush(); conn.close()
    do_GET=do_POST=do_PUT=do_PATCH=do_DELETE=do_OPTIONS=do_HEAD=_proxy

class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address=True; daemon_threads=True

Server(('127.0.0.1',port), Handler).serve_forever()
