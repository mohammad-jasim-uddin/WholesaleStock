"""Print-ready monthly account statement and manually sendable email draft.
Dependency-free PDF (standard Helvetica/WinAnsi; browser printing supports other scripts).
"""
import textwrap
from email.message import EmailMessage
from email.policy import SMTP
from store import RuleError, check_email

def money(n):return f"{'-' if n<0 else ''}£{abs(n)/100:,.2f}"
def account(id):return f"CUST-{id:05d}"
def filename(s):return f"Statement-{account(s['customer']['id'])}-{s['month']}"
def wrap(value,width):
    return [line for para in str(value or '—').splitlines() for line in (textwrap.wrap(para,width,break_long_words=True,break_on_hyphens=False) or [''])]

def pdf_literal(value):
    # Encode using the standard PDF West European font encoding. Escape all syntax characters.
    data=str(value).encode('cp1252','replace')
    result=[]
    for b in data:
        if b in (40,41,92):result.append('\\'+chr(b))
        elif b<32 or b>126:result.append('\\%03o'%b)
        else:result.append(chr(b))
    return '('+''.join(result)+')'

def statement_pdf(s):
    if not s['company']['name'] or not s['company']['address']:raise RuleError('Complete company name and address in Settings before exporting a statement.')
    pages=[];commands=[];y=0
    
    def text(x,y,txt,size=10,bold=False,color='0.08 0.18 0.21'):
        commands.append(f'BT /{"F2" if bold else "F1"} {size} Tf {color} rg 1 0 0 1 {x:.1f} {y:.1f} Tm {pdf_literal(txt)} Tj ET')
    
    def rule(y):commands.append(f'0.76 0.83 0.84 RG 0.7 w 40 {y} m 555 {y} l S')
    
    def right(x,y,value,size=9,bold=False):
        # Helvetica digits and currency symbol are approximately 0.56 em.
        text(x-len(str(value))*size*.57,y,value,size,bold)
    
    def begin(first=False):
        nonlocal commands,y
        if commands:pages.append('\n'.join(commands).encode('ascii'));commands=[]
        text(40,800,'ACCOUNT STATEMENT',20,True,'0.03 0.42 0.39')
        text(40,778,filename(s),10,True)
        text(40,762,f"{'Month ended' if s['complete'] else 'Period to date'}: {s['start']} to {s['end']}",10)
        text(40,743,'FROM',9,True);text(303,743,'BILL TO',9,True)
        left=wrap(s['company']['name'],40)+wrap(s['company']['address'],43)+wrap(s['company'].get('email',''),43)
        rightlines=wrap(s['customer']['name'],40)+wrap(s['customer']['address'],43)+[account(s['customer']['id'])]
        yy=728
        for i in range(max(len(left),len(rightlines))):
            if i<len(left):text(40,yy,left[i],9)
            if i<len(rightlines):text(303,yy,rightlines[i],9)
            yy-=12
        y=yy-12
        rule(y+8)
        for x,h in [(40,'Date'),(111,'Transaction / reference'),(329,'Debit'),(408,'Credit'),(491,'Balance')]:text(x,y-6,h,9,True)
        y-=20
        rule(y+10)
        if first:
            text(111,y-8,'Opening balance',9,True);right(555,y-8,money(s['opening']),9,True);y-=24
    begin(True)
    
    for r in s['entries']:
        label={'invoice':'Invoice','credit':'Credit note','payment':'Payment received','refund':'Refund paid'}[r['kind']]
        refs=wrap(label+' '+r['reference'],36)
        if r.get('original_invoice'):refs+=wrap('Against '+r['original_invoice'],36)
        if r['kind']=='invoice' and r.get('due'):refs+=['Due '+r['due']]
        # Split a long manually entered reference across pages if necessary.
        chunks=[refs[i:i+18] for i in range(0,len(refs),18)]
        for j,part in enumerate(chunks):
            height=max(18,len(part)*12+6)
            if y-height<95:begin()
            if j==0:
                text(40,y,r['created_at'][:10],9)
                if r['delta']>=0:right(393,y,money(r['delta']))
                else:right(470,y,money(-r['delta']))
                right(555,y,money(r['balance']))
            for k,line in enumerate(part):text(111,y-k*12,line,9)
            y-=height
            rule(y+10)
    
    if y<245:begin()
    y-=14;text(40,y,'MONTHLY RECONCILIATION',11,True);y-=18
    totals=s['totals']
    for label,amt in [('Opening balance',s['opening']),('Invoices',totals['invoice']),('Credit notes',-totals['credit']),('Payments received',-totals['payment']),('Refunds paid',totals['refund']),('Closing balance',s['balance'])]:
        text(40,y,label,10,label=='Closing balance');right(555,y,money(amt),10,label=='Closing balance');y-=17
    rule(y+8);text(40,y-8,'ACCOUNT AMOUNT OUTSTANDING' if s['balance']>=0 else 'CUSTOMER CREDIT BALANCE',12,True,'0.03 0.42 0.39')
    right(555,y-8,money(s['amount_due'] if s['balance']>=0 else s['customer_credit']),12,True)
    text(40,56,'Account statement only - not a VAT invoice. Amounts include VAT where charged.',8)
    text(40,43,'Due dates are invoice-specific; payments are applied to the account balance.',8)
    pages.append('\n'.join(commands).encode('ascii'))
    # Create a standard multipage PDF, with a page footer on every page.
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>']
    kids=[]
    for i,stream in enumerate(pages):
        page_no=len(objects)+1;stream_no=page_no+1;kids.append(f'{page_no} 0 R')
        footer=f"\nBT /F1 8 Tf 0.3 0.4 0.4 rg 1 0 0 1 493 27 Tm {pdf_literal(f'Page {i+1} of {len(pages)}')} Tj ET".encode('ascii')
        stream+=footer
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {stream_no} 0 R >>'.encode())
        objects.append(f'<< /Length {len(stream)} >>\nstream\n'.encode()+stream+b'\nendstream')
    objects[1]=f'<< /Type /Pages /Count {len(kids)} /Kids [{" ".join(kids)}] >>'.encode()
    out=bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n');offsets=[0]
    for idx,obj in enumerate(objects,1):
        offsets.append(len(out));out+=f'{idx} 0 obj\n'.encode()+obj+b'\nendobj\n'
    xref=len(out);out+=f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode()
    for offset in offsets[1:]:out+=f'{offset:010d} 00000 n \n'.encode()
    out+=f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()
    return bytes(out)

def statement_email(s):
    email=check_email(s['customer']['email'],'customer accounts email',True)
    m=EmailMessage(policy=SMTP);m['To']=email;m['Subject']=f"Account statement {account(s['customer']['id'])} - {s['month']}";m['X-Unsent']='1'
    m.set_content(f"Dear {s['customer']['name']},\n\nPlease find attached your account statement for {s['start']} to {s['end']}.\nClosing balance: {money(s['balance'])}.\nAmount outstanding: {money(s['amount_due'])}.\nCustomer credit: {money(s['customer_credit'])}.\nPlease quote your account number {account(s['customer']['id'])} when contacting us.\n\nKind regards,\n{s['company']['name']}\n")
    m.add_attachment(statement_pdf(s),maintype='application',subtype='pdf',filename=filename(s)+'.pdf')
    return m.as_bytes()
