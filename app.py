"""Dependency-free web server for Python 3.11+; local by default."""

import argparse, base64, getpass, hmac, json, os, secrets, socket, sys, tempfile, threading, traceback, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from store import Store, RuleError, ROOT
from statement_export import statement_pdf, statement_email, filename

def default_db():
    if os.name=='nt':
        return Path(os.environ.get('LOCALAPPDATA',Path.home()))/'WholesaleStockPro'/'wholesale.sqlite3'
    return Path.home()/'.wholesalestockpro'/'wholesale.sqlite3'

def handler_for(store,password=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,fmt,*args): print('[HTTP]',fmt%args)
        
        def send(self,body,typ,status=200,extra=None):
            self.send_response(status); 
            self.send_header('Content-Type',typ); 
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store'); 
            self.send_header('X-Content-Type-Options','nosniff'); 
            self.send_header('X-Frame-Options','DENY')
            if extra:
                for k,v in extra.items(): self.send_header(k,v)
            self.end_headers(); self.wfile.write(body)
        
        def js(self,data,status=200): 
            self.send(json.dumps(data,ensure_ascii=False).encode(),'application/json; charset=utf-8',status)
        
        def auth(self):
            if not password:
                host=self.headers.get('Host','').split(':',1)[0].lower()
                if host in ('localhost','127.0.0.1'): 
                    return True
                self.send(b'Invalid local host','text/plain',403); 
                return False
            expected='Basic '+base64.b64encode(('staff:'+password).encode()).decode()
            
            if hmac.compare_digest(self.headers.get('Authorization','').encode(),expected.encode()): 
                return True
            self.send(b'Enter staff credentials','text/plain',401,{'WWW-Authenticate':'Basic realm="WholesaleStockPro"'}); return False
        
        def do_GET(self):
            if not self.auth(): 
                return
            url=urlsplit(self.path); path=url.path; q=parse_qs(url.query)
            try:
                static={'/':('index.html','text/html; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8'),'/app.js':('app.js','application/javascript; charset=utf-8')}
                if path in static:
                    name,typ=static[path]; self.send((ROOT/'static'/name).read_bytes(),typ); 
                    return
                lookup={'/api/products':store.products,'/api/lots':store.lots,'/api/customers':store.customers,'/api/documents':store.documents,'/api/movements':store.movements,'/api/audit':store.audits,'/api/settings':store.settings}
                if path in lookup: 
                    return self.js(lookup[path]())
                if path=='/api/profit': 
                    return self.js(store.profit(q.get('start',[''])[0],q.get('end',[''])[0]))
                if path=='/api/lot-profit':
                    return self.js(store.lot_profit(q.get('start',[''])[0],q.get('end',[''])[0]))
                if path.startswith('/api/customer-document/'): 
                    return self.js(store.customer_document(int(path.split('/')[-1])))
                if path.startswith('/api/document/'):
                    return self.js(store.document(int(path.split('/')[-1])))
                if path=='/api/customer-sales':
                    return self.js(store.customer_sales(q.get('month',[''])[0]))
                if path.startswith('/api/monthly-statement/'):
                    parts=path.split('/'); 
                    uid=int(parts[3]);
                    statement=store.monthly_statement(uid,q.get('month',[''])[0])
                    
                    if len(parts)==4:
                        return self.js(statement)
                    if parts[4]=='pdf':
                        return self.send(statement_pdf(statement),'application/pdf',extra={'Content-Disposition':f'attachment; filename="{filename(statement)}.pdf"'})
                    if parts[4]=='email':
                        return self.send(statement_email(statement),'message/rfc822',extra={'Content-Disposition':f'attachment; filename="{filename(statement)}.eml"'})
                    return self.js({'error':'Not found'},404)
                if path.startswith('/api/statement/'): 
                    return self.js(store.statement(int(path.split('/')[-1])))
                if path=='/api/backup':
                    with tempfile.TemporaryDirectory() as td:
                        dest=Path(td)/'backup.sqlite3'; store.backup(dest); self.send(dest.read_bytes(),'application/octet-stream',extra={'Content-Disposition':'attachment; filename="wholesale-backup.sqlite3"'})
                    return
                self.js({'error':'Not found'},404)
            except (RuleError,ValueError) as e: self.js({'error':str(e)},400)
            except Exception: traceback.print_exc(); self.js({'error':'Server error. Check the launcher log.'},500)
        
        def do_POST(self):
            if not self.auth(): 
                return
            # Browser requests must be same-origin JSON with our explicit header; no CORS.
            if self.headers.get('X-Wholesale-Request')!='1' or not self.headers.get('Content-Type','').startswith('application/json'):
                return self.js({'error':'Invalid request.'},403)
            try:
                size=int(self.headers.get('Content-Length',0))
                if not 0<size<=2000000: 
                    raise RuleError('Invalid request size.')
                data=json.loads(self.rfile.read(size))
                if not isinstance(data,dict):
                    raise RuleError('Invalid request.')
                actions={'/api/price':store.price,'/api/product':store.add_product,'/api/receive':store.receive,'/api/lot-action':store.lot_action,'/api/customer':store.save_customer,'/api/invoice':store.invoice,'/api/credit':store.credit,'/api/payment':store.payment,'/api/settings':store.save_settings}
                fn=actions.get(urlsplit(self.path).path)
                if not fn: 
                    return self.js({'error':'Not found'},404)
                return self.js(fn(data))
            except (RuleError,ValueError,KeyError,TypeError) as e: 
                return self.js({'error':str(e)},400)
            except Exception: traceback.print_exc(); 
            return self.js({'error':'Server error. Check the launcher log.'},500)
    return Handler

def main():
    p=argparse.ArgumentParser(); 
    p.add_argument('--lan',action='store_true'); 
    p.add_argument('--port',type=int,default=8765);
    p.add_argument('--db',type=Path,default=default_db()); 
    p.add_argument('--no-browser',action='store_true'); 
    args=p.parse_args()
    
    password=None
    if args.lan:
        print('Trusted private LAN only; HTTP is not encrypted. Do not expose to internet.')
        password=getpass.getpass('Set a staff access password for this session (12+ characters): ')
        if len(password)<12: 
            raise SystemExit('Password must be at least 12 characters.')
    store=Store(args.db)
    server=ThreadingHTTPServer(('0.0.0.0' if args.lan else '127.0.0.1',args.port),handler_for(store,password))
    print(f'WholesaleStock Pro | http://127.0.0.1:{args.port}\nDatabase: {args.db}\nKeep this window open. Ctrl+C to stop.')
    if args.lan:
        print('Username: staff. Use the password chosen above. Run ipconfig for this PC’s IPv4 address, then open http://<IPv4>:'+str(args.port)+' on other computers.')
    if not args.no_browser: 
        threading.Timer(0.8,lambda:webbrowser.open(f'http://127.0.0.1:{args.port}')).start()
    try: 
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally: 
        server.server_close()
        
if __name__=='__main__':
    main()
