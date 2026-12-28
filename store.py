"""Transactional local wholesale inventory and accounts, storing money in pennies."""
import csv, sqlite3, datetime as dt, json, os, re, calendar
from pathlib import Path
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from contextlib import contextmanager

ROOT=Path(__file__).resolve().parent
TODAY=lambda: dt.date.today().isoformat()
NOW=lambda: dt.datetime.now().astimezone().isoformat(timespec='microseconds')
class RuleError(ValueError): pass

def dec(value):
    try:
        d=Decimal(str(value))
        if not d.is_finite(): raise ValueError()
        return d
    except (InvalidOperation,ValueError,TypeError): 
        raise RuleError('Enter a valid number.')

def penny(value):
    d=dec(value)
    if d<0 or d>1000000 or d!=d.quantize(Decimal('.01')):
        raise RuleError('Enter a price between 0 and 1,000,000 with at most two decimals.')
    return int(d*100)

def pct(value):
    d=dec(value)
    if d<0 or d>100 or d!=d.quantize(Decimal('.01')):
        raise RuleError('Percentage must be 0–100, at most two decimals.')
    return int(d*100)

def qty(value):
    d=dec(value)
    if d<1 or d>1000000 or d!=d.to_integral_value(): 
        raise RuleError('Enter a positive whole number of packs (max 1,000,000).')
    return int(d)

def rounded(num,den): 
    return int((Decimal(num)/Decimal(den)).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
def text(v, label, required=True, limit=500):
    s=str(v or '').strip()
    if required and not s: 
        raise RuleError(label+' is required.')
    if len(s)>limit:
        raise RuleError(label+' is too long.')
    return s
def date(v):
    try: return dt.date.fromisoformat(str(v)).isoformat()
    except (ValueError,TypeError): 
        raise RuleError('Enter a valid date.')
def rowdict(row): 
    return dict(row) if row else None


SCHEMA="""
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,name TEXT NOT NULL,pack TEXT NOT NULL,code TEXT NOT NULL,sell INTEGER,promo INTEGER NOT NULL DEFAULT 0,vat INTEGER NOT NULL DEFAULT 2000,reorder INTEGER NOT NULL DEFAULT 5,UNIQUE(name,pack,code));
CREATE TABLE IF NOT EXISTS lots(id INTEGER PRIMARY KEY,product_id INTEGER NOT NULL REFERENCES products(id),batch TEXT NOT NULL,expiry TEXT NOT NULL,cost INTEGER NOT NULL CHECK(cost>=0),received INTEGER NOT NULL CHECK(received>0),available INTEGER NOT NULL CHECK(available>=0),quarantine INTEGER NOT NULL DEFAULT 0 CHECK(quarantine>=0),received_at TEXT NOT NULL,supplier TEXT NOT NULL,reference TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY,name TEXT NOT NULL,address TEXT NOT NULL,email TEXT NOT NULL,phone TEXT NOT NULL,licence TEXT NOT NULL,qualified INTEGER NOT NULL DEFAULT 0,credit_days INTEGER NOT NULL DEFAULT 30);
CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY,number TEXT UNIQUE,kind TEXT NOT NULL CHECK(kind IN ('invoice','credit')),customer_id INTEGER NOT NULL REFERENCES customers(id),original_id INTEGER REFERENCES documents(id),created_at TEXT NOT NULL,due TEXT NOT NULL,customer_snapshot TEXT NOT NULL,company_snapshot TEXT NOT NULL,reference TEXT NOT NULL,net INTEGER NOT NULL DEFAULT 0,vat INTEGER NOT NULL DEFAULT 0,gross INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS lines(id INTEGER PRIMARY KEY,doc_id INTEGER NOT NULL REFERENCES documents(id),lot_id INTEGER NOT NULL REFERENCES lots(id),product_id INTEGER NOT NULL REFERENCES products(id),original_line_id INTEGER REFERENCES lines(id),name TEXT NOT NULL,pack TEXT NOT NULL,code TEXT NOT NULL,batch TEXT NOT NULL,expiry TEXT NOT NULL,quantity INTEGER NOT NULL,unit_sell INTEGER NOT NULL,promo INTEGER NOT NULL,vat_rate INTEGER NOT NULL,unit_cost INTEGER NOT NULL,net INTEGER NOT NULL,vat INTEGER NOT NULL,gross INTEGER NOT NULL,cogs INTEGER NOT NULL,returned_to_stock INTEGER NOT NULL DEFAULT 0,loss_reason TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL REFERENCES customers(id),kind TEXT NOT NULL CHECK(kind IN ('payment','refund')),amount INTEGER NOT NULL CHECK(amount>0),reference TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS movements(id INTEGER PRIMARY KEY,lot_id INTEGER NOT NULL REFERENCES lots(id),kind TEXT NOT NULL,available_delta INTEGER NOT NULL,quarantine_delta INTEGER NOT NULL,reference TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,action TEXT NOT NULL,detail TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS lots_product ON lots(product_id,expiry);
CREATE INDEX IF NOT EXISTS lines_doc ON lines(doc_id);
CREATE INDEX IF NOT EXISTS lines_original ON lines(original_line_id);
CREATE INDEX IF NOT EXISTS docs_customer ON documents(customer_id);
"""

CUSTOMER_FIELDS={
    'trading_name':"TEXT NOT NULL DEFAULT ''",'business_type':"TEXT NOT NULL DEFAULT ''",
    'company_number':"TEXT NOT NULL DEFAULT ''",'vat_number':"TEXT NOT NULL DEFAULT ''",
    'registered_address':"TEXT NOT NULL DEFAULT ''",'postcode':"TEXT NOT NULL DEFAULT ''",
    'delivery_address':"TEXT NOT NULL DEFAULT ''",'delivery_postcode':"TEXT NOT NULL DEFAULT ''",
    'contact_name':"TEXT NOT NULL DEFAULT ''",'accounts_email':"TEXT NOT NULL DEFAULT ''",
    'authorisation_type':"TEXT NOT NULL DEFAULT ''",'verified_by':"TEXT NOT NULL DEFAULT ''",
    'verified_on':"TEXT NOT NULL DEFAULT ''",'review_due':"TEXT NOT NULL DEFAULT ''",
    'verification_reference':"TEXT NOT NULL DEFAULT ''",'status':"TEXT NOT NULL DEFAULT 'active'"
}

BUSINESS_TYPES=('limited_company','llp','sole_trader','partnership','public_body','other')
AUTH_TYPES=('pharmacy_premises','wholesale_authorisation','hospital_or_clinic','other_authorised_route')

def normal_postcode(value,required=True):
    raw=re.sub(r'\s+','',str(value or '').upper())
    if not raw and not required:return ''
    if not re.fullmatch(r'(?:GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})',raw):
        raise RuleError('Enter a UK postcode, e.g. SW1A 1AA.')
    return raw[:-3]+' '+raw[-3:]

def check_email(value,label,required=False):
    v=text(value,label,required,254)
    if v and not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+',v):
        raise RuleError('Enter a valid '+label+'.')
    return v

def full_address(address,postcode):
    a=str(address or '').strip(); pc=str(postcode or '').strip()
    if pc and re.sub(r'\s+','',pc.upper()) not in re.sub(r'\s+','',a.upper()):
        return a+'\n'+pc
    return a

def month_period(month):
    if not re.fullmatch(r'\d{4}-\d{2}',str(month)):
        raise RuleError('Choose a calendar month.')
    try:
        start=dt.date.fromisoformat(month+'-01')
        end=start.replace(day=calendar.monthrange(start.year,start.month)[1])
    except (ValueError,OverflowError):raise RuleError('Choose a valid calendar month.')
    now=dt.date.today()
    if start>now:raise RuleError('Future months do not have a statement.')
    return start.isoformat(),min(end,now).isoformat(),end<now

def account_ready(u):
    return bool(u['qualified'] and u['status']=='active' and u['business_type'] in BUSINESS_TYPES and u['postcode'] and u['contact_name'] and (u['email'] or u['phone']) and (u['business_type'] not in ('limited_company','llp') or (u['company_number'] and u['registered_address'])) and u['licence'] and u['authorisation_type'] in AUTH_TYPES and u['verified_by'] and u['verified_on'] and u['verified_on']<=TODAY() and u['review_due']>=TODAY() and u['verification_reference'])

DEFAULTS={'name':'','address':'','vat_number':'','vat_registered':'0','email':'','phone':'','licence':'','terms':'Payment due by the date shown.','expiry_warn':'90'}

class Store:
    def __init__(self,db, catalogue=ROOT/'data/medicines.csv'):
        self.db=Path(db); self.db.parent.mkdir(parents=True,exist_ok=True)
        self.catalogue=Path(catalogue)
        with self.connect() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.executescript(SCHEMA)
            # Additive upgrade: retain all prior invoice lines, identifiers and balances.
            c.execute('BEGIN IMMEDIATE')
            
            if 'loss_reason' not in {r['name'] for r in c.execute('PRAGMA table_info(lines)')}:
                c.execute("ALTER TABLE lines ADD COLUMN loss_reason TEXT NOT NULL DEFAULT ''")
            customer_columns={r['name'] for r in c.execute('PRAGMA table_info(customers)')}
            for field,definition in CUSTOMER_FIELDS.items():
                if field not in customer_columns:c.execute(f'ALTER TABLE customers ADD COLUMN {field} {definition}')
            for k,v in DEFAULTS.items(): c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(k,v))
            
            if not c.execute('SELECT 1 FROM products LIMIT 1').fetchone():
                with self.catalogue.open(encoding='utf-8-sig',newline='') as f:
                    data=[(r['Drug Name'].strip(),r['Pack'].strip(),r['Order Code'].strip()) for r in csv.DictReader(f) if r['Drug Name'].strip()]
                c.executemany('INSERT OR IGNORE INTO products(name,pack,code) VALUES(?,?,?)',data)
    
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.db,timeout=15)
        c.row_factory=sqlite3.Row; 
        c.execute('PRAGMA foreign_keys=ON')
        try:
            yield c; c.commit()
        except:
            c.rollback(); raise
        finally:
            c.close()
    
    def audit(self,c,action,detail):
        c.execute('INSERT INTO audit(action,detail,created_at) VALUES(?,?,?)',(action,detail,NOW()))
    
    def move(self,c,lot,kind,avail,quar,ref):
        c.execute('INSERT INTO movements(lot_id,kind,available_delta,quarantine_delta,reference,created_at) VALUES(?,?,?,?,?,?)',(lot,kind,avail,quar,ref,NOW()))
    
    def get(self,c,table,id):
        r=c.execute(f'SELECT * FROM {table} WHERE id=?',(id,)).fetchone()
        if not r:
            raise RuleError('Record not found.')
        return r
    
    def settings(self,c=None):
        if c is None:
            with self.connect() as db: return self.settings(db)
        return {r['key']:r['value'] for r in c.execute('SELECT * FROM settings')}
    
    def save_settings(self,d):
        vals={k:text(d.get(k),k,False,1500) for k in DEFAULTS}
        vals['vat_registered']='1' if d.get('vat_registered') in (True,1,'1') else '0'
        if vals['vat_registered']=='1' and not vals['vat_number']:
            raise RuleError('Enter the business VAT registration number.')
        vals['expiry_warn']=str(qty(vals['expiry_warn']))
        with self.connect() as c:
            c.executemany('UPDATE settings SET value=? WHERE key=?',[(v,k) for k,v in vals.items()])
            self.audit(c,'settings','Company settings updated')
        return vals
    
    def products(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute("""SELECT p.*,COALESCE(SUM(CASE WHEN l.expiry>? THEN l.available ELSE 0 END),0) stock,COALESCE(SUM(l.quarantine),0) quarantine,COALESCE(SUM(CASE WHEN l.expiry<=? THEN l.available ELSE 0 END),0) expired FROM products p LEFT JOIN lots l ON l.product_id=p.id GROUP BY p.id ORDER BY p.name,p.code""",(TODAY(),TODAY()))]
    
    def price(self,d):
        sell=penny(d['sell']); promo=pct(d['promo']); vat=pct(d['vat']); reorder=int(dec(d.get('reorder',5)))
        if vat not in (0,500,2000): raise RuleError('Select a supported VAT rate: 0%, 5% or 20%.')
        if reorder<0 or reorder>1000000 or dec(d.get('reorder',5))!=reorder: raise RuleError('Invalid reorder level.')
        with self.connect() as c:
            p=self.get(c,'products',d['id']); c.execute('UPDATE products SET sell=?,promo=?,vat=?,reorder=? WHERE id=?',(sell,promo,vat,reorder,p['id']))
            self.audit(c,'price',f"{p['name']} | price {sell}p, promo {promo/100}%, VAT {vat/100}%")
        return {'ok':True}
    
    def add_product(self,d):
        name=text(d['name'],'Medicine name'); pack=text(d['pack'],'Pack',True,80); code=text(d.get('code'),'Order code',False,80)
        with self.connect() as c:
            try:
                p=c.execute('INSERT INTO products(name,pack,code) VALUES(?,?,?)',(name,pack,code)).lastrowid
            except sqlite3.IntegrityError: 
                raise RuleError('This medicine, pack and order code already exists.')
            self.audit(c,'product',f'Added {name}'); 
            return {'id':p}
    
    def lots(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute('SELECT l.*,p.name,p.pack,p.code,p.sell,p.promo,p.vat FROM lots l JOIN products p ON p.id=l.product_id ORDER BY l.expiry,l.id')]
    
    def receive(self,d):
        batch=text(d['batch'],'Batch number',True,100); expiry=date(d['expiry']); cost=penny(d['cost']); n=qty(d['quantity'])
        supplier=text(d.get('supplier'),'Supplier/source',True); ref=text(d.get('reference'),'Delivery reference',True)
        
        if expiry<=TODAY(): raise RuleError('Expired or expiring-today deliveries must not enter saleable stock.')
        hold=bool(d.get('quarantine')); available=0 if hold else n
        
        with self.connect() as c:
            p=self.get(c,'products',d['product_id'])
            lid=c.execute('INSERT INTO lots(product_id,batch,expiry,cost,received,available,quarantine,received_at,supplier,reference) VALUES(?,?,?,?,?,?,?,?,?,?)',(p['id'],batch,expiry,cost,n,available,n-available,NOW(),supplier,ref)).lastrowid
            self.move(c,lid,'receipt',available,n-available,ref); self.audit(c,'receipt',f"Lot {lid} | {p['name']} | {batch} | {n} packs")
            return {'id':lid}
    
    def lot_action(self,d):
        n=qty(d['quantity']); reason=text(d['reason'],'Reason'); action=d['action']
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE'); l=self.get(c,'lots',d['id'])
            if action=='hold': a,q=-n,n
            elif action=='release':
                if l['expiry']<=TODAY(): 
                    raise RuleError('Expired stock cannot be released.')
                a,q=n,-n
            elif action=='dispose_hold': a,q=0,-n
            elif action=='dispose_available': a,q=-n,0
            else: raise RuleError('Unknown stock action.')
            if l['available']+a<0 or l['quarantine']+q<0: 
                raise RuleError('Insufficient quantity in the selected stock status.')
            c.execute('UPDATE lots SET available=available+?,quarantine=quarantine+? WHERE id=?',(a,q,l['id']))
            self.move(c,l['id'],action,a,q,reason); self.audit(c,action,f"Lot {l['id']} | {n} packs | {reason}")
        return {'ok':True}
    
    def customers(self):
        with self.connect() as c:
            rows=[dict(r) for r in c.execute("""SELECT u.*,COALESCE((SELECT SUM(CASE WHEN kind='invoice' THEN gross ELSE -gross END) FROM documents WHERE customer_id=u.id),0)-COALESCE((SELECT SUM(CASE WHEN kind='payment' THEN amount ELSE -amount END) FROM payments WHERE customer_id=u.id),0) balance FROM customers u ORDER BY u.name,u.id""")]
            for r in rows:r['ready']=account_ready(r)
            return rows
    
    def save_customer(self,d):
        name=text(d['name'],'Legal business name'); address=text(d['address'],'Billing address')
        licence=text(d.get('licence'),'Authorisation reference',False)
        qualified=1 if d.get('qualified') is True else 0
        business_type=text(d.get('business_type'),'Business type')
        
        if business_type not in BUSINESS_TYPES:raise RuleError('Choose a business type.')
        company_number=re.sub(r'\s+','',text(d.get('company_number'),'Company number',False).upper())
        registered_address=text(d.get('registered_address'),'Registered office address',False)
        
        if business_type in ('limited_company','llp') and (not re.fullmatch(r'[A-Z0-9]{8}',company_number) or not registered_address):
            raise RuleError('For incorporated companies/LLPs enter the 8-character Companies House number and registered office address.')
        
        if company_number and not re.fullmatch(r'[A-Z0-9]{8}',company_number):raise RuleError('Company number must contain 8 letters or digits.')
        pc=normal_postcode(d.get('postcode'))
        delivery=text(d.get('delivery_address'),'Delivery address',False)
        delivery_pc=normal_postcode(d.get('delivery_postcode'),bool(delivery))
        
        if delivery_pc and not delivery:raise RuleError('Enter the delivery address or leave both delivery fields blank to use the billing address.')
        contact=text(d.get('contact_name'),'Business contact name')
        email=check_email(d.get('email'),'business email')
        phone=text(d.get('phone'),'Telephone',False,50)
        
        if not (email or phone):raise RuleError('Enter a business email address or telephone number.')
        accounts_email=check_email(d.get('accounts_email'),'accounts email')
        auth=text(d.get('authorisation_type'),'Authorisation type',False)
        
        if auth and auth not in AUTH_TYPES:raise RuleError('Choose a valid authorisation type.')
        verified_by=text(d.get('verified_by'),'Verified by',False)
        verified_on=date(d['verified_on']) if d.get('verified_on') else ''
        review_due=date(d['review_due']) if d.get('review_due') else ''
        verification_reference=text(d.get('verification_reference'),'Verification evidence/reference',False)
        status=text(d.get('status','active'),'Account status')
        
        if status not in ('active','on_hold'):raise RuleError('Invalid account status.')
        
        if qualified:
            if not all((licence,auth,verified_by,verified_on,review_due,verification_reference)):
                raise RuleError('Complete authorisation type/reference, verification evidence, reviewer and review dates before approval.')
            if verified_on>TODAY() or review_due<verified_on:
                raise RuleError('Check the qualification and review dates.')
        days=dec(d.get('credit_days',30))
       
        if days<0 or days>365 or days!=days.to_integral_value():
            raise RuleError('Credit days must be a whole number from 0 to 365.')
        fields=dict(name=name,address=address,email=email,phone=phone,licence=licence,qualified=qualified,credit_days=int(days),
            trading_name=text(d.get('trading_name'),'Trading name',False),business_type=business_type,company_number=company_number,
            vat_number=text(d.get('vat_number'),'VAT registration number',False,30),registered_address=registered_address,postcode=pc,
            delivery_address=delivery,delivery_postcode=delivery_pc,contact_name=contact,accounts_email=accounts_email,
            authorisation_type=auth,verified_by=verified_by,verified_on=verified_on,review_due=review_due,verification_reference=verification_reference,status=status)
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            existing=int(d.get('id') or 0)
            duplicate=c.execute('SELECT id FROM customers WHERE name=? COLLATE NOCASE AND address=? COLLATE NOCASE AND id<>?',(name,address,existing)).fetchone()
            if duplicate:raise RuleError(f"Existing account CUST-{duplicate['id']:05d} matches this business and address. Use that account for repeat orders.")
            if existing:
                uid=self.get(c,'customers',existing)['id']
                c.execute('UPDATE customers SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',(*fields.values(),uid))
            else:
                uid=c.execute('INSERT INTO customers('+','.join(fields)+') VALUES('+','.join('?' for _ in fields)+')',tuple(fields.values())).lastrowid
            self.audit(c,'customer',f'Account CUST-{uid:05d} saved; qualification {"recorded" if qualified else "pending"}; status {status}')
            return {'id':uid,'account':f'CUST-{uid:05d}'}
    
    def make_doc(self,c,kind,customer,company,reference,original=None):
        now=NOW(); due=(dt.date.today()+dt.timedelta(days=customer['credit_days'])).isoformat() if kind=='invoice' else TODAY()
        did=c.execute('INSERT INTO documents(kind,customer_id,original_id,created_at,due,customer_snapshot,company_snapshot,reference) VALUES(?,?,?,?,?,?,?,?)',(kind,customer['id'],original,now,due,json.dumps(dict(customer)),json.dumps(company),reference)).lastrowid
        number=('INV-' if kind=='invoice' else 'CN-')+f'{did:06d}'
        c.execute('UPDATE documents SET number=? WHERE id=?',(number,did)); 
        return did,number
    
    def finish_doc(self,c,did):
        c.execute('UPDATE documents SET net=(SELECT SUM(net) FROM lines WHERE doc_id=?),vat=(SELECT SUM(vat) FROM lines WHERE doc_id=?),gross=(SELECT SUM(gross) FROM lines WHERE doc_id=?) WHERE id=?',(did,did,did,did))
    
    def invoice(self,d):
        lines=d.get('lines',[])
        if not isinstance(lines,list) or not 1<=len(lines)<=200: 
            raise RuleError('Add 1–200 invoice lines.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            u=self.get(c,'customers',d['customer_id']); company=self.settings(c)
            if not company['name'] or not company['address']: 
                raise RuleError('Complete company name and address in Settings before invoicing.')
            if not account_ready(u): 
                raise RuleError('Complete and verify the customer account; confirm that it is active and qualification review is current before invoicing.')
            did,num=self.make_doc(c,'invoice',u,company,text(d.get('reference'),'Order reference',False))
            for line in lines:
                l=self.get(c,'lots',line['lot_id']); p=self.get(c,'products',l['product_id']); n=qty(line['quantity'])
                if l['expiry']<=TODAY(): 
                    raise RuleError('Expired or expiring-today stock cannot be sold.')
                if n>l['available']: 
                    raise RuleError(f"Only {l['available']} saleable packs remain in lot {l['id']}.")
                if p['sell'] is None: 
                    raise RuleError('Set a selling price for '+p['name'])
                # Protect against a price change while an invoice basket is open.
                if [p['sell'],p['promo'],p['vat']] != [line.get('sell'),line.get('promo'),line.get('vat')]: 
                    raise RuleError('A product price changed. Refresh the invoice basket and try again.')
                if company['vat_registered']!='1' and p['vat']!=0: 
                    raise RuleError('VAT cannot be charged without VAT registration. Review company settings and product VAT treatment.')
                # The catalogue promo is the default; a line-specific override is scoped
                # to this sale and must never mutate the catalogue price.
                promo=p['promo'] if line.get('promo_override') is None else pct(line['promo_override'])
                net=rounded(n*p['sell']*(10000-promo),10000)
                vat=rounded(net*p['vat'],10000); gross=net+vat
                cost=n*l['cost']; loss_reason=''
                if net<cost:
                    if line.get('allow_loss') is not True:
                        raise RuleError(f"Below-cost sale for {p['name']} (batch {l['batch']}). Confirm the loss and enter a reason.")
                    loss_reason=text(line.get('loss_reason'),'Internal below-cost sale reason',True,500)
                c.execute("""INSERT INTO lines(doc_id,lot_id,product_id,name,pack,code,batch,expiry,quantity,unit_sell,promo,vat_rate,unit_cost,net,vat,gross,cogs,loss_reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(did,l['id'],p['id'],p['name'],p['pack'],p['code'],l['batch'],l['expiry'],n,p['sell'],promo,p['vat'],l['cost'],net,vat,gross,cost,loss_reason))
                
                if loss_reason: self.audit(c,'below_cost_sale',f"{num} | {p['name']} | batch {l['batch']} | gross loss {(cost-net)/100:.2f} GBP | {loss_reason}")
                c.execute('UPDATE lots SET available=available-? WHERE id=?',(n,l['id'])); self.move(c,l['id'],'sale',-n,0,num)
            
            self.finish_doc(c,did); self.audit(c,'invoice',num); return {'id':did,'number':num}
    
    def credit(self,d):
        reason=text(d.get('reason'),'Return/credit reason'); items=d.get('lines',[])
        if not isinstance(items,list) or not 1<=len(items)<=200: 
            raise RuleError('Select at least one original invoice line.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE'); original=self.get(c,'documents',d['invoice_id'])
            if original['kind']!='invoice': 
                raise RuleError('Credit notes must reference an invoice.')
            u=self.get(c,'customers',original['customer_id'])
            did,num=self.make_doc(c,'credit',u,json.loads(original['company_snapshot']),reason,original['id'])
            c.execute('UPDATE documents SET customer_snapshot=? WHERE id=?',(original['customer_snapshot'],did))
            for item in items:
                line=self.get(c,'lines',item['line_id']); n=qty(item['quantity'])
                if line['doc_id']!=original['id']: 
                    raise RuleError('Line does not belong to this invoice.')
                prior=c.execute('SELECT COALESCE(SUM(quantity),0) q,COALESCE(SUM(net),0) n,COALESCE(SUM(vat),0) v FROM lines WHERE original_line_id=?',(line['id'],)).fetchone()
                if prior['q']+n>line['quantity']: 
                    raise RuleError('Credit quantity exceeds uncredited invoice quantity.')
                # Cumulative proration ensures full credit exactly matches original rounded amounts.
                net=rounded(line['net']*(prior['q']+n),line['quantity'])-prior['n']
                vat=rounded(line['vat']*(prior['q']+n),line['quantity'])-prior['v']
                returned=n if item.get('physical') else 0
                c.execute("""INSERT INTO lines(doc_id,lot_id,product_id,original_line_id,name,pack,code,batch,expiry,quantity,unit_sell,promo,vat_rate,unit_cost,net,vat,gross,cogs,returned_to_stock) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(did,line['lot_id'],line['product_id'],line['id'],line['name'],line['pack'],line['code'],line['batch'],line['expiry'],n,line['unit_sell'],line['promo'],line['vat_rate'],line['unit_cost'],net,vat,net+vat,returned*line['unit_cost'],returned))
                if returned:
                    c.execute('UPDATE lots SET quarantine=quarantine+? WHERE id=?',(returned,line['lot_id'])); self.move(c,line['lot_id'],'return_quarantine',0,returned,num)
            self.finish_doc(c,did); self.audit(c,'credit',f"{num} against {original['number']}"); return {'id':did,'number':num}
    
    def payment(self,d):
        kind=d['kind']; amount=penny(d['amount']); ref=text(d['reference'],'Payment reference')
        if kind not in ('payment','refund') or amount<=0: 
            raise RuleError('Enter a valid payment or refund amount.')
        with self.connect() as c:
            u=self.get(c,'customers',d['customer_id']); c.execute('INSERT INTO payments(customer_id,kind,amount,reference,created_at) VALUES(?,?,?,?,?)',(u['id'],kind,amount,ref,NOW())); self.audit(c,kind,f"CUST-{u['id']:05d} | {amount}p | {ref}")
        return {'ok':True}
    
    def documents(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute('SELECT d.*,u.name customer_name,o.number original_number FROM documents d JOIN customers u ON u.id=d.customer_id LEFT JOIN documents o ON o.id=d.original_id ORDER BY d.id DESC')]
    
    def document(self,id):
        with self.connect() as c:
            d=dict(self.get(c,'documents',id))
            d['customer']=json.loads(d.pop('customer_snapshot')); d['company']=json.loads(d.pop('company_snapshot'))
            d['original_number']=self.get(c,'documents',d['original_id'])['number'] if d['original_id'] else None
            d['lines']=[dict(r) for r in c.execute('SELECT l.*,COALESCE((SELECT SUM(quantity) FROM lines WHERE original_line_id=l.id),0) credited FROM lines l WHERE doc_id=? ORDER BY id',(id,))]
            return d
    
    def customer_document(self,id):
        # Explicit allowlists: never expose margin, purchase cost, lot IDs, internal
        # loss reason, or internal qualification metadata in the customer payload.
        d=self.document(id)
        keys=('id','number','kind','customer_id','created_at','due','original_number','reference','net','vat','gross')
        out={k:d[k] for k in keys}
        out['customer']={'name':d['customer']['name'],'address':full_address(d['customer']['address'],d['customer'].get('postcode',''))}
        out['company']={k:d['company'].get(k,'') for k in ('name','address','email','phone','vat_registered','vat_number','terms')}
        public_line=('name','pack','code','batch','expiry','quantity','unit_sell','promo','vat_rate','net','vat','gross')
        out['lines']=[{k:l[k] for k in public_line} for l in d['lines']]
        return out
    
    def lot_profit(self,start='',end=''):
        start=date(start) if start else '0001-01-01'; end=date(end) if end else '9999-12-31'
        if start>end:
            raise RuleError('Start date must not follow end date.')
        with self.connect() as c:
            rows=[dict(r) for r in c.execute("""SELECT l.lot_id id,l.product_id,l.name,l.pack,l.code,l.batch,l.expiry,l.unit_cost,
                SUM(CASE WHEN d.kind='invoice' THEN l.quantity ELSE -l.quantity END) packs,
                SUM(CASE WHEN d.kind='invoice' THEN l.net ELSE -l.net END) revenue,
                SUM(CASE WHEN d.kind='invoice' THEN l.cogs ELSE -l.cogs END) cogs
                FROM lines l JOIN documents d ON d.id=l.doc_id
                WHERE substr(d.created_at,1,10) BETWEEN ? AND ?
                GROUP BY l.lot_id,l.product_id,l.name,l.pack,l.code,l.batch,l.expiry,l.unit_cost
                ORDER BY l.name,l.expiry,l.lot_id""",(start,end))]
            for r in rows: r['profit']=r['revenue']-r['cogs']
            return rows
    
    def statement(self,id):
        with self.connect() as c:
            u=dict(self.get(c,'customers',id))
            docs=[dict(r) for r in c.execute("SELECT created_at,number reference,kind,gross amount,CASE WHEN kind='invoice' THEN gross ELSE -gross END delta FROM documents WHERE customer_id=?",(id,))]
            pays=[dict(r) for r in c.execute("SELECT created_at,reference,kind,amount,CASE WHEN kind='payment' THEN -amount ELSE amount END delta FROM payments WHERE customer_id=?",(id,))]
            entries=sorted(docs+pays,key=lambda r:r['created_at']); b=0
            for r in entries: b+=r['delta']; r['balance']=b
            return {'customer':u,'entries':entries,'balance':b}
    
    def monthly_statement(self,id,month):
        start,end,complete=month_period(month)
        with self.connect() as c:
            u=dict(self.get(c,'customers',id));company=self.settings(c)
            entries=[dict(r) for r in c.execute("""
              SELECT d.created_at,d.number reference,d.kind,d.gross amount,
                     CASE WHEN d.kind='invoice' THEN d.gross ELSE -d.gross END delta,
                     COALESCE(o.number,'') original_invoice,d.id row_id,d.due
              FROM documents d LEFT JOIN documents o ON o.id=d.original_id WHERE d.customer_id=?
              UNION ALL SELECT created_at,reference,kind,amount,CASE WHEN kind='payment' THEN -amount ELSE amount END,'',id,''
              FROM payments WHERE customer_id=? ORDER BY created_at,row_id
            """,(id,id))]
            
            opening=sum(r['delta'] for r in entries if r['created_at'][:10]<start)
            month_entries=[r for r in entries if start<=r['created_at'][:10]<=end]
            balance=opening
            totals={k:0 for k in ('invoice','credit','payment','refund')}
            for r in month_entries:
                totals[r['kind']]+=r['amount'];balance+=r['delta'];r['balance']=balance
            return {'customer':{'id':u['id'],'name':u['name'],'address':full_address(u['address'],u['postcode']),
                    'email':u['accounts_email'] or u['email']},'company':{k:company.get(k,'') for k in ('name','address','email','phone')},
                    'month':month,'start':start,'end':end,'complete':complete,'opening':opening,'entries':month_entries,'totals':totals,
                    'balance':balance,'amount_due':max(balance,0),'customer_credit':max(-balance,0)}
    
    def customer_sales(self,month):
        start,end,complete=month_period(month)
        
        with self.connect() as c:
            rows=[dict(r) for r in c.execute("""
                SELECT d.customer_id,u.name customer_name,u.postcode,l.product_id,l.name,l.pack,l.code,
                  SUM(CASE WHEN d.kind='invoice' THEN l.quantity ELSE 0 END) sold_packs,
                  SUM(CASE WHEN d.kind='credit' THEN l.quantity ELSE 0 END) credited_packs,
                  SUM(CASE WHEN d.kind='credit' THEN l.returned_to_stock ELSE 0 END) returned_packs,
                  SUM(CASE WHEN d.kind='invoice' THEN l.net ELSE 0 END) sales_net,
                  SUM(CASE WHEN d.kind='credit' THEN l.net ELSE 0 END) credits_net,
                  SUM(CASE WHEN d.kind='invoice' THEN l.net ELSE -l.net END) revenue,
                  SUM(CASE WHEN d.kind='invoice' THEN l.vat ELSE -l.vat END) vat,
                  SUM(CASE WHEN d.kind='invoice' THEN l.gross ELSE -l.gross END) gross,
                  SUM(CASE WHEN d.kind='invoice' THEN l.cogs ELSE -l.cogs END) cogs,
                  COUNT(DISTINCT CASE WHEN d.kind='invoice' THEN d.id END) invoice_count,
                  COUNT(DISTINCT CASE WHEN d.kind='credit' THEN d.id END) credit_count
                 FROM lines l JOIN documents d ON d.id=l.doc_id JOIN customers u ON u.id=d.customer_id
                 WHERE substr(d.created_at,1,10) BETWEEN ? AND ?
                 GROUP BY d.customer_id,l.product_id,l.name,l.pack,l.code ORDER BY u.name,l.name
            """,(start,end))]
            
            for r in rows:
                r['account']=f"CUST-{r['customer_id']:05d}"
                r['net_packs']=r['sold_packs']-r['credited_packs']
                r['profit']=r['revenue']-r['cogs']
            return {'month':month,'start':start,'end':end,'complete':complete,'rows':rows}
    
    def profit(self,start='',end=''):
        start=date(start) if start else '0001-01-01'; end=date(end) if end else '9999-12-31'
        if start>end: 
            raise RuleError('Start date must not follow end date.')
        with self.connect() as c:
            rows=[dict(r) for r in c.execute("""SELECT p.id,p.name,p.pack,p.code,SUM(CASE WHEN d.kind='invoice' THEN l.quantity ELSE -l.quantity END) packs,SUM(CASE WHEN d.kind='invoice' THEN l.net ELSE -l.net END) revenue,SUM(CASE WHEN d.kind='invoice' THEN l.cogs ELSE -l.cogs END) cogs FROM lines l JOIN documents d ON d.id=l.doc_id JOIN products p ON p.id=l.product_id WHERE substr(d.created_at,1,10) BETWEEN ? AND ? GROUP BY p.id ORDER BY p.name""",(start,end))]
            for r in rows: r['profit']=r['revenue']-r['cogs']
            return rows
    
    def movements(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute('SELECT m.*,l.batch,l.expiry,p.name,p.pack,l.cost FROM movements m JOIN lots l ON l.id=m.lot_id JOIN products p ON p.id=l.product_id ORDER BY m.id DESC')]
    
    def audits(self):
        with self.connect() as c: return [dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC')]
    
    def backup(self,destination):
        with self.connect() as c:
            dest=sqlite3.connect(destination)
            try: c.backup(dest)
            finally: dest.close()
