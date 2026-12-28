import csv, tempfile, unittest, datetime as dt, sys, threading, urllib.request, urllib.error, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from store import Store, RuleError, TODAY, normal_postcode
from statement_export import statement_pdf, statement_email
from email import policy
from email.parser import BytesParser
from app import handler_for
from http.server import ThreadingHTTPServer

class WholesaleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.base=Path(self.tmp.name)
        self.s=Store(self.base/'test.sqlite3')
        self.pid=self.s.products()[0]['id']
        self.s.save_settings({'name':'Test Wholesale','address':'Test address','vat_registered':True,'vat_number':'TEST-ONLY','expiry_warn':90})
        self.cust=self.customer('Example Customer','Example address')
        self.s.price({'id':self.pid,'sell':'10.00','promo':'10','vat':'20','reorder':5})
        self.exp=(dt.date.today()+dt.timedelta(days=180)).isoformat()
    
    def customer(self,name,address,**extra):
        data={'name':name,'address':address,'postcode':'SW1A 1AA','business_type':'limited_company','company_number':'01234567','registered_address':'Example registered office','contact_name':'Test contact','email':'orders@example.test','accounts_email':'accounts@example.test','licence':'Test qualification','authorisation_type':'pharmacy_premises','verified_by':'Test reviewer','verified_on':TODAY(),'review_due':(dt.date.today()+dt.timedelta(days=90)).isoformat(),'verification_reference':'TEST recorded check','qualified':True,'credit_days':30}
        data.update(extra)
        return self.s.save_customer(data)['id']
    
    def tearDown(self): self.tmp.cleanup()
    
    def receipt(self,cost='6.00',batch='B001',expiry=None,n=10,quarantine=False):
        return self.s.receive({'product_id':self.pid,'batch':batch,'expiry':expiry or self.exp,'cost':cost,'quantity':n,'supplier':'Test supplier','reference':'DN-1','quarantine':quarantine})['id']
    
    def sale(self,lot,n,customer=None,**kw):
        p=next(p for p in self.s.products() if p['id']==self.pid); line={'lot_id':lot,'quantity':n,'sell':p['sell'],'promo':p['promo'],'vat':p['vat']};line.update(kw)
        return self.s.invoice({'customer_id':customer or self.cust,'lines':[line]})['id']
    
    def test_catalogue(self):
        self.assertEqual(len(self.s.products()),1955)
        self.assertTrue(all(p['stock']==0 for p in self.s.products()))
    
    def test_lots_different_costs_and_profit(self):
        l1=self.receipt();l2=self.receipt('8.00');l3=self.receipt('9.00','B002')
        self.assertEqual(len({l1,l2,l3}),3)
        inv=self.sale(l1,2);d=self.s.document(inv)
        self.assertEqual((d['net'],d['vat'],d['gross']),(1800,360,2160))
        self.s.price({'id':self.pid,'sell':'7.00','promo':'0','vat':'20','reorder':5})
        self.sale(l2,3,allow_loss=True,loss_reason="Approved clearance")
        r=self.s.profit()[0]
        self.assertEqual((r['revenue'],r['cogs'],r['profit']),(3900,3600,300))
        self.assertEqual(self.s.document(inv)['gross'],2160)
        self.assertEqual(self.s.statement(self.cust)['balance'],4680)
    
    def test_credit_and_quarantine(self):
        lot=self.receipt(); i=self.sale(lot,3)
        line=self.s.document(i)['lines'][0]
        c1=self.s.credit({'invoice_id':i,'reason':'Return','lines':[{'line_id':line['id'],'quantity':1,'physical':True}]})['id']
        self.assertEqual(self.s.document(c1)['gross'],1080)
        self.assertEqual((self.s.lots()[0]['available'],self.s.lots()[0]['quarantine']),(7,1))
        self.assertEqual(self.s.statement(self.cust)['balance'],2160)
        self.assertEqual(self.s.profit()[0]['profit'],600)
        self.s.credit({'invoice_id':i,'reason':'Return rest','lines':[{'line_id':line['id'],'quantity':2,'physical':True}]})
        self.assertEqual(self.s.statement(self.cust)['balance'],0)
        with self.assertRaises(RuleError): self.s.credit({'invoice_id':i,'reason':'Extra','lines':[{'line_id':line['id'],'quantity':1,'physical':True}]})
        self.s.lot_action({'id':lot,'action':'release','quantity':3,'reason':'Authorised test review'})
        self.assertEqual(self.s.lots()[0]['available'],10)
    
    def test_credit_only_does_not_reverse_cost(self):
        lot=self.receipt();i=self.sale(lot,1);line=self.s.document(i)['lines'][0]
        self.s.credit({'invoice_id':i,'reason':'Commercial credit','lines':[{'line_id':line['id'],'quantity':1,'physical':False}]})
        self.assertEqual(self.s.profit()[0]['profit'],-600)
        self.assertEqual(self.s.lots()[0]['quarantine'],0)
    
    def test_oversell_and_stale_price_rollback(self):
        lot=self.receipt(n=2)
        with self.assertRaises(RuleError): self.sale(lot,3)
        with self.assertRaises(RuleError): self.sale(lot,1,sell=999)
        self.assertEqual(self.s.lots()[0]['available'],2);self.assertEqual(self.s.documents(),[])
    
    def test_registration_and_approval(self):
        lot=self.receipt()
        u=self.customer('Pending','Somewhere',qualified=False)
        with self.assertRaises(RuleError): self.sale(lot,1,u)
        self.s.save_settings({'name':'Test','address':'Test','expiry_warn':90})
        with self.assertRaises(RuleError): self.sale(lot,1)
        self.assertEqual(self.s.lots()[0]['available'],10)
    
    def test_rounding_partial_credits(self):
        self.s.price({'id':self.pid,'sell':'0.03','promo':'33.33','vat':'20','reorder':5})
        lot=self.receipt('0.01');i=self.sale(lot,3);d=self.s.document(i);line=d['lines'][0]
        totals=[]
        for _ in range(3):
            k=self.s.credit({'invoice_id':i,'reason':'Partial','lines':[{'line_id':line['id'],'quantity':1,'physical':True}]})['id'];totals.append(self.s.document(k))
        for key in ('net','vat','gross'): self.assertEqual(sum(x[key] for x in totals),d[key])
    
    def test_payments_and_backup(self):
        lot=self.receipt();i=self.sale(lot,1)
        self.s.payment({'customer_id':self.cust,'kind':'payment','amount':'10.80','reference':'Bank'})
        self.assertEqual(self.s.statement(self.cust)['balance'],0)
        line=self.s.document(i)['lines'][0];self.s.credit({'invoice_id':i,'reason':'Return','lines':[{'line_id':line['id'],'quantity':1,'physical':True}]})
        self.assertEqual(self.s.statement(self.cust)['balance'],-1080)
        self.s.payment({'customer_id':self.cust,'kind':'refund','amount':'10.80','reference':'Bank refund'})
        self.assertEqual(self.s.statement(self.cust)['balance'],0)
        backup=self.base/'backup.sqlite3';self.s.backup(backup);self.assertEqual(Store(backup).documents(),self.s.documents())
    
    def test_expiry_and_quarantine(self):
        with self.assertRaises(RuleError):self.receipt(expiry=TODAY())
        l=self.receipt(quarantine=True)
        with self.assertRaises(RuleError):self.sale(l,1)
    
    def test_parallel_sales(self):
        l=self.receipt(n=1); outcomes=[]
        def worker():
            try:self.sale(l,1);outcomes.append('ok')
            except RuleError:outcomes.append('rejected')
        threads=[threading.Thread(target=worker) for _ in range(2)]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertCountEqual(outcomes,['ok','rejected']);self.assertEqual(self.s.lots()[0]['available'],0)
    
    def test_existing_customer_reused(self):
        with self.assertRaises(RuleError):
            self.customer('example customer','Example address',qualified=False)
        lot=self.receipt(); first=self.sale(lot,1); second=self.sale(lot,1)
        self.assertNotEqual(first,second)
        self.assertEqual(self.s.document(first)['customer_id'],self.s.document(second)['customer_id'])
    
    def test_http_api_transaction(self):
        lot=self.receipt()
        server=ThreadingHTTPServer(('127.0.0.1',0),handler_for(self.s)); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        base='http://127.0.0.1:'+str(server.server_port)
        def post(path,data):
            req=urllib.request.Request(base+'/api/'+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json','X-Wholesale-Request':'1'})
            return json.load(urllib.request.urlopen(req))
        try:
            i=post('invoice',{'customer_id':self.cust,'lines':[{'lot_id':lot,'quantity':2,'sell':1000,'promo':1000,'vat':2000}]})
            d=json.load(urllib.request.urlopen(base+'/api/document/'+str(i['id'])))
            self.assertEqual(d['gross'],2160)
            public=json.load(urllib.request.urlopen(base+'/api/customer-document/'+str(i['id'])))
            self.assertNotIn('unit_cost',public['lines'][0]);self.assertNotIn('cogs',public['lines'][0]);self.assertNotIn('loss_reason',public['lines'][0])
            self.assertEqual(json.load(urllib.request.urlopen(base+'/api/lot-profit'))[0]['profit'],600)
            cn=post('credit',{'invoice_id':i['id'],'reason':'Test return','lines':[{'line_id':d['lines'][0]['id'],'quantity':1,'physical':True}]})
            self.assertTrue(cn['number'].startswith('CN-'))
            stat=json.load(urllib.request.urlopen(base+'/api/statement/'+str(self.cust)))
            self.assertEqual(stat['balance'],1080)
            month=dt.date.today().strftime('%Y-%m')
            endpoint=base+'/api/monthly-statement/'+str(self.cust)
            monthly=json.load(urllib.request.urlopen(endpoint+'?month='+month))
            self.assertEqual(monthly['balance'],1080);self.assertEqual(monthly['entries'][1]['original_invoice'],'INV-000001')
            pdf=urllib.request.urlopen(endpoint+'/pdf?month='+month).read()
            self.assertTrue(pdf.startswith(b'%PDF-1.4'))
            email=BytesParser(policy=policy.default).parsebytes(urllib.request.urlopen(endpoint+'/email?month='+month).read())
            self.assertEqual(list(email.iter_attachments())[0].get_payload(decode=True),pdf)
            report=json.load(urllib.request.urlopen(base+'/api/customer-sales?month='+month))
            self.assertEqual(report['rows'][0]['profit'],300)
            self.assertTrue(urllib.request.urlopen(base+'/api/backup').read().startswith(b'SQLite format 3'))
        finally: server.shutdown(); server.server_close(); t.join()
    
    def test_same_selling_price_actual_cost_per_lot(self):
        a=self.receipt('6.00','A001'); b=self.receipt('8.00','B002')
        self.s.price({'id':self.pid,'sell':'10','promo':'0','vat':'20','reorder':5})
        i=self.s.invoice({'customer_id':self.cust,'lines':[{'lot_id':x,'quantity':5,'sell':1000,'promo':0,'vat':2000} for x in (a,b)]})['id']
        d=self.s.document(i)
        self.assertEqual([x['unit_sell'] for x in d['lines']],[1000,1000])
        self.assertEqual([x['unit_cost'] for x in d['lines']],[600,800])
        self.assertEqual([x['net']-x['cogs'] for x in d['lines']],[2000,1000])
        self.assertEqual(self.s.profit()[0]['profit'],3000)
        self.assertEqual([x['profit'] for x in self.s.lot_profit()],[2000,1000])
        self.assertEqual(d['gross'],12000)
    
    def test_loss_confirmation_and_manual_line_discount(self):
        a=self.receipt('8.00','SHORT')
        p=next(p for p in self.s.products() if p['id']==self.pid)
        line={'lot_id':a,'quantity':2,'sell':p['sell'],'promo':p['promo'],'vat':p['vat'],'promo_override':'30'}
        with self.assertRaisesRegex(RuleError,'Below-cost'):
            self.s.invoice({'customer_id':self.cust,'lines':[line]})
        with self.assertRaises(RuleError):
            self.s.invoice({'customer_id':self.cust,'lines':[{**line,'allow_loss':True,'loss_reason':' '}]})
        self.assertEqual(self.s.lots()[0]['available'],10);self.assertEqual(self.s.documents(),[])
        invoice=self.s.invoice({'customer_id':self.cust,'lines':[{**line,'allow_loss':True,'loss_reason':'Short-dated clearance'}]})['id']
        internal=self.s.document(invoice); sold=internal['lines'][0]
        self.assertEqual((sold['promo'],sold['net'],sold['vat'],sold['cogs'],sold['net']-sold['cogs']),(3000,1400,280,1600,-200))
        self.assertEqual(sold['loss_reason'],'Short-dated clearance')
        self.assertEqual(next(p for p in self.s.products() if p['id']==self.pid)['promo'],1000)
        self.assertTrue(any(x['action']=='below_cost_sale' for x in self.s.audits()))
        public=self.s.customer_document(invoice)
        self.assertEqual(public['gross'],1680)
        self.assertEqual(public['lines'][0]['promo'],3000)
        self.assertNotIn('unit_cost',public['lines'][0]);self.assertNotIn('cogs',public['lines'][0]);self.assertNotIn('loss_reason',public['lines'][0])
        self.assertNotIn('Short-dated clearance',json.dumps(public))
        cn=self.s.credit({'invoice_id':invoice,'reason':'Returned','lines':[{'line_id':sold['id'],'quantity':1,'physical':True}]})['id']
        self.assertEqual(self.s.customer_document(cn)['gross'],840)
        self.assertEqual(self.s.lot_profit()[0]['profit'],-100)
    
    def test_loss_guard_ignores_fake_client_cost_and_stale_discount(self):
        lot=self.receipt('12.00')
        with self.assertRaisesRegex(RuleError,'Below-cost'):
            self.sale(lot,1,cost=0)
        with self.assertRaises(RuleError):
            self.sale(lot,1,promo_override='101',allow_loss=True,loss_reason='test')
        with self.assertRaisesRegex(RuleError,'price changed'):
            self.sale(lot,1,promo=0,allow_loss=True,loss_reason='test')
        self.assertEqual(self.s.lots()[0]['available'],10)
    
    def test_mixed_product_vat_rates(self):
        a=self.receipt('6.00')
        pid2=self.s.products()[1]['id']
        self.s.price({'id':pid2,'sell':'5','promo':'0','vat':'5','reorder':5})
        b=self.s.receive({'product_id':pid2,'batch':'V5','expiry':self.exp,'cost':'2','quantity':4,'supplier':'Test','reference':'R'})['id']
        i=self.s.invoice({'customer_id':self.cust,'lines':[{'lot_id':a,'quantity':1,'sell':1000,'promo':1000,'vat':2000},{'lot_id':b,'quantity':2,'sell':500,'promo':0,'vat':500}]})['id']
        d=self.s.customer_document(i)
        self.assertEqual([l['vat_rate'] for l in d['lines']],[2000,500])
        self.assertEqual((d['net'],d['vat'],d['gross']),(1900,230,2130))
    
    def test_additive_migration_keeps_existing_invoice(self):
        lot=self.receipt();i=self.sale(lot,1)
        with self.s.connect() as c:c.execute('ALTER TABLE lines DROP COLUMN loss_reason')
        upgraded=Store(self.s.db)
        d=upgraded.document(i)
        self.assertEqual(d['number'],'INV-000001');self.assertEqual(d['gross'],1080)
        self.assertEqual(d['lines'][0]['unit_cost'],600)
        self.assertEqual(d['lines'][0]['loss_reason'],'')
        self.assertEqual(upgraded.lots()[0]['available'],9)
    
    def test_customer_trade_profile_and_hold(self):
        self.assertEqual(normal_postcode(' sw1a1aa '),'SW1A 1AA')
        u=self.customer('Second customer','Same postcode address',postcode='sw1a1aa')
        self.assertNotEqual(u,self.cust)
        self.assertTrue(next(r for r in self.s.customers() if r['id']==u)['ready'])
        self.assertEqual(next(r for r in self.s.customers() if r['id']==u)['postcode'],'SW1A 1AA')
        lot=self.receipt()
        self.customer('Second customer','Same postcode address',id=u,status='on_hold')
        with self.assertRaisesRegex(RuleError,'customer account'):
            self.sale(lot,1,customer=u)
        with self.assertRaises(RuleError):
            self.customer('Incomplete','New address',company_number='')
        with self.assertRaises(RuleError):
            self.customer('Unchecked','New address',verification_reference='')
    
    def test_monthly_statement_reconciles_prior_balance_credits_and_payments(self):
        lot=self.receipt(n=30)
        current=dt.date.today(); month=current.strftime('%Y-%m')
        prev=(current.replace(day=1)-dt.timedelta(days=1)).isoformat()
        previous=self.sale(lot,1)
        with self.s.connect() as c:c.execute('UPDATE documents SET created_at=? WHERE id=?',(prev+'T12:00:00',previous))
        i1=self.sale(lot,2);i2=self.sale(lot,3)
        line=self.s.document(i1)['lines'][0]
        cn=self.s.credit({'invoice_id':i1,'reason':'Returned','lines':[{'line_id':line['id'],'quantity':1,'physical':True}]})['id']
        self.s.payment({'customer_id':self.cust,'kind':'payment','amount':'20.00','reference':'BANK-01'})
        self.s.payment({'customer_id':self.cust,'kind':'refund','amount':'2.00','reference':'REF-01'})
        st=self.s.monthly_statement(self.cust,month)
        self.assertEqual(st['opening'],1080)
        self.assertEqual(st['totals'],{'invoice':5400,'credit':1080,'payment':2000,'refund':200})
        self.assertEqual(st['balance'],3600)
        self.assertEqual(st['amount_due'],3600)
        self.assertEqual(st['entries'][-1]['balance'],3600)
        credits=[r for r in st['entries'] if r['kind']=='credit']
        self.assertEqual(credits[0]['reference'],self.s.document(cn)['number'])
        self.assertEqual(credits[0]['original_invoice'],self.s.document(i1)['number'])
        self.assertEqual(st['balance'],self.s.statement(self.cust)['balance'])
        previous_statement=self.s.monthly_statement(self.cust,prev[:7])
        self.assertEqual(previous_statement['balance'],1080)
    
    def test_monthly_customer_product_profit_and_credit(self):
        a=self.receipt('6.00','A1',n=30);b=self.receipt('8.00','B2',n=30)
        u=self.customer('Another business','Different address',postcode='E1 6AN')
        self.s.price({'id':self.pid,'sell':'10','promo':'0','vat':'20','reorder':5})
        i1=self.sale(a,5);i2=self.sale(b,5,customer=u)
        line1=self.s.document(i1)['lines'][0]
        self.s.credit({'invoice_id':i1,'reason':'Return','lines':[{'line_id':line1['id'],'quantity':1,'physical':True}]})
        rows=self.s.customer_sales(dt.date.today().strftime('%Y-%m'))['rows']
        self.assertEqual(len(rows),2)
        r=next(x for x in rows if x['customer_id']==self.cust)
        self.assertEqual((r['sold_packs'],r['credited_packs'],r['returned_packs'],r['revenue'],r['vat'],r['cogs'],r['profit']),(5,1,1,4000,800,2400,1600))
        other=next(x for x in rows if x['customer_id']==u)
        self.assertEqual((other['revenue'],other['cogs'],other['profit']),(5000,4000,1000))
        self.assertEqual(sum(r['profit'] for r in rows),self.s.profit()[0]['profit'])
        self.assertEqual(sum(r['gross'] for r in rows),10800)
    
    def test_statement_pdf_and_email_draft(self):
        lot=self.receipt();self.sale(lot,2)
        s=self.s.monthly_statement(self.cust,dt.date.today().strftime('%Y-%m'))
        pdf=statement_pdf(s)
        self.assertTrue(pdf.startswith(b'%PDF-1.4'))
        self.assertIn(b'INV-000001',pdf);self.assertNotIn(b'unit_cost',pdf);self.assertNotIn(b'loss_reason',pdf)
        message=BytesParser(policy=policy.default).parsebytes(statement_email(s))
        self.assertEqual(str(message['To']),'accounts@example.test')
        self.assertEqual(str(message['X-Unsent']),'1')
        attachment=list(message.iter_attachments())[0]
        self.assertEqual(attachment.get_content_type(),'application/pdf')
        self.assertEqual(attachment.get_payload(decode=True),pdf)
    
    def test_customer_schema_upgrade_retains_invoices(self):
        lot=self.receipt();i=self.sale(lot,1)
        from store import CUSTOMER_FIELDS
        with self.s.connect() as c:
            for key in CUSTOMER_FIELDS:c.execute('ALTER TABLE customers DROP COLUMN '+key)
        restored=Store(self.s.db);c=restored.customers()[0]
        self.assertFalse(c['ready'])
        self.assertEqual(c['id'],self.cust);self.assertEqual(c['balance'],1080)
        self.assertEqual(restored.customer_document(i)['number'],'INV-000001')
    
    def test_http(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),handler_for(self.s));t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        base='http://127.0.0.1:'+str(server.server_port)
        try:
            self.assertIn(b'WholesaleStock',urllib.request.urlopen(base).read())
            self.assertEqual(len(json.load(urllib.request.urlopen(base+'/api/products'))),1955)
            request=urllib.request.Request(base+'/api/receive',data=b'{}',headers={'Content-Type':'application/json'})
            with self.assertRaises(urllib.error.HTTPError) as ex:urllib.request.urlopen(request)
            self.assertEqual(ex.exception.code,403)
        finally:server.shutdown();server.server_close();t.join()

if __name__=='__main__': unittest.main()
