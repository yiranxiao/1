# -*- coding: utf-8 -*-
"""正式版业务核心：订单 BOM 快照、共享库存需求计算、采购入库和生产队列。"""
from __future__ import annotations
import sqlite3
from datetime import datetime
import math
from pathlib import Path

SCHEMA = r"""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS materials (
 id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
 spec TEXT DEFAULT '', unit TEXT NOT NULL, stock REAL NOT NULL DEFAULT 0 CHECK(stock>=0),
 min_stock REAL NOT NULL DEFAULT 0 CHECK(min_stock>=0), supplier TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
 note TEXT DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS products (
 id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, spec TEXT DEFAULT '',
 active INTEGER NOT NULL DEFAULT 1, note TEXT DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS bom_items (
 id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(id),
 material_id INTEGER NOT NULL REFERENCES materials(id), qty_per_unit REAL NOT NULL CHECK(qty_per_unit>0),
 UNIQUE(product_id,material_id));
CREATE TABLE IF NOT EXISTS orders (
 id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, customer TEXT DEFAULT '', due_date TEXT DEFAULT '',
 status TEXT NOT NULL DEFAULT '待生产' CHECK(status IN ('待生产','生产中','生产完成','已完成')),
 priority INTEGER NOT NULL DEFAULT 100, note TEXT DEFAULT '', invoice_confirmed INTEGER NOT NULL DEFAULT 0 CHECK(invoice_confirmed IN (0,1)), created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS order_lines (
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
 product_id INTEGER NOT NULL REFERENCES products(id), product_code_snapshot TEXT NOT NULL,
 product_name_snapshot TEXT NOT NULL, quantity REAL NOT NULL CHECK(quantity>0));
CREATE TABLE IF NOT EXISTS order_bom_snapshot (
 id INTEGER PRIMARY KEY, order_line_id INTEGER NOT NULL REFERENCES order_lines(id) ON DELETE CASCADE,
 material_id INTEGER NOT NULL REFERENCES materials(id), material_code_snapshot TEXT NOT NULL,
 material_name_snapshot TEXT NOT NULL, spec_snapshot TEXT DEFAULT '', unit_snapshot TEXT NOT NULL,
 qty_per_unit REAL NOT NULL CHECK(qty_per_unit>0));
CREATE TABLE IF NOT EXISTS purchases (
 id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, supplier TEXT DEFAULT '', status TEXT NOT NULL DEFAULT '待到货'
 CHECK(status IN ('待采购','部分到货','待到货','已完成','已取消')),
 expected_date TEXT DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, note TEXT DEFAULT '', purchase_date TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS purchase_lines (
 id INTEGER PRIMARY KEY, purchase_id INTEGER NOT NULL REFERENCES purchases(id) ON DELETE CASCADE,
 material_id INTEGER NOT NULL REFERENCES materials(id), qty_ordered REAL NOT NULL CHECK(qty_ordered>0),
 qty_received REAL NOT NULL DEFAULT 0 CHECK(qty_received>=0 AND qty_received<=qty_ordered), unit_price REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS shipments (
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id), shipped_at TEXT NOT NULL,
 note TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS shipment_lines (
 id INTEGER PRIMARY KEY, shipment_id INTEGER NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
 order_line_id INTEGER NOT NULL REFERENCES order_lines(id), quantity REAL NOT NULL CHECK(quantity>0));
CREATE TABLE IF NOT EXISTS invoices (
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id), invoice_no TEXT DEFAULT '',
 invoice_date TEXT DEFAULT '', amount REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT '待开票'
 CHECK(status IN ('待开票','已开票')), note TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS idx_orders_status_priority ON orders(status,priority,created_at);
CREATE INDEX IF NOT EXISTS idx_snapshot_line ON order_bom_snapshot(order_line_id);
CREATE INDEX IF NOT EXISTS idx_purchase_line_material ON purchase_lines(material_id);
CREATE TABLE IF NOT EXISTS production_consumption (
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
 material_id INTEGER NOT NULL REFERENCES materials(id),
 quantity REAL NOT NULL CHECK(quantity>0), consumed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(order_id,material_id));

"""


class ClosingConnection(sqlite3.Connection):
    """sqlite3 connection that commits/rolls back and always closes on context exit."""
    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


def connect(path):
    c = sqlite3.connect(str(path), factory=ClosingConnection)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as c:
        c.executescript(SCHEMA)
        # 兼容此前版本数据库：为采购记录补充用户填写的采购日期。
        cols={r['name'] for r in c.execute('PRAGMA table_info(purchases)')}
        if 'purchase_date' not in cols:
            c.execute("ALTER TABLE purchases ADD COLUMN purchase_date TEXT DEFAULT ''")
        order_cols={r['name'] for r in c.execute('PRAGMA table_info(orders)')}
        if 'invoice_confirmed' not in order_cols:
            c.execute('ALTER TABLE orders ADD COLUMN invoice_confirmed INTEGER NOT NULL DEFAULT 0')
            # 兼容旧版：旧版“手动标记已开票”会写入一条零金额占位记录。
            c.execute("UPDATE orders SET invoice_confirmed=1 WHERE id IN (SELECT order_id FROM invoices WHERE invoice_no='' AND amount=0 AND note='用户手动标记已开票')")


def create_order(path, code, lines, customer='', due_date='', priority=100, note=''):
    """lines=[{'product_id': int, 'quantity': number, 'bom_override': {material_id: qty_per_unit}}]."""
    if not str(code).strip(): raise ValueError('订单编号不能为空')
    if not lines: raise ValueError('订单至少需要一个产品')
    with connect(path) as c:
        cur = c.execute('INSERT INTO orders(code,customer,due_date,priority,note) VALUES(?,?,?,?,?)',
                        (code,customer,due_date,priority,note))
        oid = cur.lastrowid
        for line in lines:
            p = c.execute('SELECT code,name FROM products WHERE id=? AND active=1',(line['product_id'],)).fetchone()
            if not p: raise ValueError(f"产品不存在或已停用：{line['product_id']}")
            qty=float(line['quantity'])
            if not math.isfinite(qty) or qty<=0: raise ValueError('产品数量必须是大于 0 的有效数字')
            cur=c.execute('INSERT INTO order_lines(order_id,product_id,product_code_snapshot,product_name_snapshot,quantity) VALUES(?,?,?,?,?)',
                          (oid,line['product_id'],p['code'],p['name'],qty))
            lid=cur.lastrowid
            override=line.get('bom_override')
            if override is None:
                rows=c.execute('SELECT b.material_id,b.qty_per_unit,m.code,m.name,m.spec,m.unit FROM bom_items b JOIN materials m ON m.id=b.material_id WHERE b.product_id=? AND m.active=1',(line['product_id'],)).fetchall()
                bom=[(r['material_id'],r['code'],r['name'],r['spec'],r['unit'],r['qty_per_unit']) for r in rows]
            else:
                bom=[]
                for mid, per in override.items():
                    m=c.execute('SELECT code,name,spec,unit FROM materials WHERE id=? AND active=1',(int(mid),)).fetchone()
                    if not m: raise ValueError(f'特殊 BOM 中的原材料不存在或已停用：{mid}')
                    per=float(per)
                    if not math.isfinite(per) or per<=0: raise ValueError('BOM 单件用量必须是大于 0 的有效数字')
                    bom.append((int(mid),m['code'],m['name'],m['spec'],m['unit'],per))
            if not bom: raise ValueError(f"产品 {p['name']} 没有 BOM，请先维护标准 BOM 或填写订单特殊用料")
            c.executemany('INSERT INTO order_bom_snapshot(order_line_id,material_id,material_code_snapshot,material_name_snapshot,spec_snapshot,unit_snapshot,qty_per_unit) VALUES(?,?,?,?,?,?,?)',
                          [(lid,*b) for b in bom])
        return oid



def update_order(path, order_id, code, lines, customer='', due_date='', priority=100, note=''):
    """修改尚未扣料、未发货的订单；重建订单行及 BOM 快照。"""
    if not str(code).strip(): raise ValueError('订单编号不能为空')
    if not lines: raise ValueError('订单至少需要一个产品')
    with connect(path) as c:
        order=c.execute('SELECT status FROM orders WHERE id=?',(order_id,)).fetchone()
        if not order: raise ValueError('订单不存在')
        if order['status'] not in ('待生产','生产中'): raise ValueError('订单已生产完成或已结束，不能直接修改；请先处理库存及发货记录')
        if c.execute('SELECT 1 FROM production_consumption WHERE order_id=?',(order_id,)).fetchone():
            raise ValueError('该订单已有原材料扣料记录，不能直接修改')
        if c.execute('SELECT 1 FROM shipments WHERE order_id=?',(order_id,)).fetchone():
            raise ValueError('该订单已有发货记录，不能直接修改')
        c.execute('UPDATE orders SET code=?,customer=?,due_date=?,priority=?,note=? WHERE id=?',
                  (code,customer,due_date,int(priority),note,order_id))
        c.execute('DELETE FROM order_lines WHERE order_id=?',(order_id,))
        for line in lines:
            p=c.execute('SELECT code,name FROM products WHERE id=? AND active=1',(line['product_id'],)).fetchone()
            if not p: raise ValueError(f"产品不存在或已停用：{line['product_id']}")
            qty=float(line['quantity'])
            if not math.isfinite(qty) or qty<=0: raise ValueError('产品数量必须是大于 0 的有效数字')
            cur=c.execute('INSERT INTO order_lines(order_id,product_id,product_code_snapshot,product_name_snapshot,quantity) VALUES(?,?,?,?,?)',
                          (order_id,line['product_id'],p['code'],p['name'],qty))
            lid=cur.lastrowid
            override=line.get('bom_override')
            if override is None:
                rows=c.execute('SELECT b.material_id,b.qty_per_unit,m.code,m.name,m.spec,m.unit FROM bom_items b JOIN materials m ON m.id=b.material_id WHERE b.product_id=? AND m.active=1',(line['product_id'],)).fetchall()
                bom=[(r['material_id'],r['code'],r['name'],r['spec'],r['unit'],r['qty_per_unit']) for r in rows]
            else:
                bom=[]
                for mid,per in override.items():
                    m=c.execute('SELECT code,name,spec,unit FROM materials WHERE id=? AND active=1',(int(mid),)).fetchone()
                    if not m: raise ValueError(f'特殊 BOM 中的原材料不存在或已停用：{mid}')
                    per=float(per)
                    if not math.isfinite(per) or per<=0: raise ValueError('BOM 单件用量必须是大于 0 的有效数字')
                    bom.append((int(mid),m['code'],m['name'],m['spec'],m['unit'],per))
            if not bom: raise ValueError(f"产品 {p['name']} 没有 BOM，请先维护标准 BOM 或填写订单特殊用料")
            c.executemany('INSERT INTO order_bom_snapshot(order_line_id,material_id,material_code_snapshot,material_name_snapshot,spec_snapshot,unit_snapshot,qty_per_unit) VALUES(?,?,?,?,?,?,?)',
                          [(lid,*b) for b in bom])
    return order_id


def material_requirements(path):
    """返回各未完成订单需求、优先级分配后的逐单缺口，以及全订单合并采购建议。"""
    with connect(path) as c:
        orders=c.execute("SELECT id,code,status,priority,created_at FROM orders WHERE status IN ('待生产','生产中') ORDER BY CASE status WHEN '生产中' THEN 0 ELSE 1 END,priority,created_at,id").fetchall()
        materials=c.execute('SELECT id,code,name,spec,unit,stock,min_stock,supplier FROM materials WHERE active=1 ORDER BY code').fetchall()
        inbound={r['material_id']:r['qty'] for r in c.execute("SELECT pl.material_id,SUM(pl.qty_ordered-pl.qty_received) qty FROM purchase_lines pl JOIN purchases p ON p.id=pl.purchase_id WHERE p.status IN ('待采购','部分到货','待到货') GROUP BY pl.material_id")}
        totals={}; per_order=[]; remaining={m['id']:float(m['stock']) for m in materials}
        for o in orders:
            req={}
            rows=c.execute('SELECT s.material_id,s.material_code_snapshot,s.material_name_snapshot,s.spec_snapshot,s.unit_snapshot,SUM(s.qty_per_unit*l.quantity) qty FROM order_lines l JOIN order_bom_snapshot s ON s.order_line_id=l.id WHERE l.order_id=? GROUP BY s.material_id,s.material_code_snapshot,s.material_name_snapshot,s.spec_snapshot,s.unit_snapshot',(o['id'],)).fetchall()
            for r in rows:
                mid=r['material_id']; q=float(r['qty']); req[mid]=req.get(mid,0)+q
                totals[mid]=totals.get(mid,0)+q
            gaps=[]
            for r in rows:
                mid=r['material_id']; q=float(r['qty']); allocated=min(remaining.get(mid,0),q); remaining[mid]=max(0,remaining.get(mid,0)-allocated)
                gaps.append({'material_id':mid,'code':r['material_code_snapshot'],'name':r['material_name_snapshot'],'unit':r['unit_snapshot'],'required':q,'covered_by_stock':allocated,'shortage':q-allocated})
            per_order.append({'order_code':o['code'],'status':o['status'],'materials':gaps})
        aggregate=[]
        for m in materials:
            mid=m['id']; need=totals.get(mid,0); stock=float(m['stock']); transit=float(inbound.get(mid,0))
            aggregate.append({'material_id':mid,'code':m['code'],'name':m['name'],'spec':m['spec'],'unit':m['unit'],'total_required':need,'stock':stock,'inbound':transit,'purchase_suggestion':max(0,need+float(m['min_stock'])-stock-transit),'min_stock':float(m['min_stock']),'supplier':m['supplier']})
        return {'orders':per_order,'aggregate':aggregate}


def set_production_order(path, order_id):
    with connect(path) as c:
        o=c.execute('SELECT status FROM orders WHERE id=?',(order_id,)).fetchone()
        if not o: raise ValueError('订单不存在')
        if o['status'] not in ('待生产','生产中'): raise ValueError('只有待生产或生产中的订单可以切换')
        c.execute("UPDATE orders SET status='待生产' WHERE status='生产中'")
        c.execute("UPDATE orders SET status='生产中' WHERE id=?",(order_id,))


def complete_production(path, order_id):
    """生产完成时按订单 BOM 快照一次性扣减原材料，并记录扣料流水。"""
    with connect(path) as c:
        row=c.execute('SELECT status FROM orders WHERE id=?',(order_id,)).fetchone()
        if not row: raise ValueError('订单不存在')
        if row['status']!='生产中': raise ValueError('只有正在生产的订单可以标记为生产完成')
        if c.execute('SELECT 1 FROM production_consumption WHERE order_id=?',(order_id,)).fetchone():
            raise ValueError('该订单已经扣过原材料，不能重复扣料')
        requirements=c.execute('''SELECT s.material_id,s.material_code_snapshot,s.material_name_snapshot,
            s.unit_snapshot,SUM(s.qty_per_unit*l.quantity) quantity
            FROM order_lines l JOIN order_bom_snapshot s ON s.order_line_id=l.id
            WHERE l.order_id=? GROUP BY s.material_id,s.material_code_snapshot,s.material_name_snapshot,s.unit_snapshot''',(order_id,)).fetchall()
        if not requirements: raise ValueError('订单没有有效的 BOM 用料，无法完成生产')
        shortages=[]
        for item in requirements:
            stock=c.execute('SELECT stock FROM materials WHERE id=?',(item['material_id'],)).fetchone()
            available=float(stock['stock']) if stock else 0
            if available+1e-9<float(item['quantity']):
                shortages.append(f"{item['material_name_snapshot']}（{item['material_code_snapshot']}）：需要 {item['quantity']:g} {item['unit_snapshot']}，库存 {available:g}")
        if shortages:
            raise ValueError('原材料库存不足，未扣减任何库存：\\n'+'\\n'.join(shortages))
        for item in requirements:
            q=float(item['quantity'])
            c.execute('UPDATE materials SET stock=stock-? WHERE id=?',(q,item['material_id']))
            c.execute('INSERT INTO production_consumption(order_id,material_id,quantity) VALUES(?,?,?)',(order_id,item['material_id'],q))
        c.execute("UPDATE orders SET status='生产完成' WHERE id=?",(order_id,))


def receive_purchase(path, purchase_line_id, quantity):
    quantity=float(quantity)
    if not math.isfinite(quantity) or quantity<=0: raise ValueError('入库数量必须是大于 0 的有效数字')
    with connect(path) as c:
        row=c.execute('SELECT pl.material_id,pl.qty_ordered,pl.qty_received,p.id purchase_id FROM purchase_lines pl JOIN purchases p ON p.id=pl.purchase_id WHERE pl.id=?',(purchase_line_id,)).fetchone()
        if not row: raise ValueError('采购明细不存在')
        if quantity>row['qty_ordered']-row['qty_received']+1e-9: raise ValueError('入库数量不能超过未到货数量')
        c.execute('UPDATE purchase_lines SET qty_received=qty_received+? WHERE id=?',(quantity,purchase_line_id))
        c.execute('UPDATE materials SET stock=stock+? WHERE id=?',(quantity,row['material_id']))
        left=c.execute('SELECT SUM(qty_ordered-qty_received) FROM purchase_lines WHERE purchase_id=?',(row['purchase_id'],)).fetchone()[0]
        total=c.execute('SELECT SUM(qty_ordered) FROM purchase_lines WHERE purchase_id=?',(row['purchase_id'],)).fetchone()[0]
        status='已完成' if (left or 0)<=1e-9 else ('部分到货' if c.execute('SELECT SUM(qty_received) FROM purchase_lines WHERE purchase_id=?',(row['purchase_id'],)).fetchone()[0]>0 else '待到货')
        c.execute('UPDATE purchases SET status=? WHERE id=?',(status,row['purchase_id']))


def shipment_progress(path, order_id=None):
    """按订单行统计应发、已发和剩余数量。"""
    with connect(path) as c:
        sql = '''SELECT l.id order_line_id,o.id order_id,o.code order_code,
                 l.product_code_snapshot product_code,l.product_name_snapshot product_name,
                 l.quantity ordered,COALESCE(SUM(sl.quantity),0) shipped,
                 l.quantity-COALESCE(SUM(sl.quantity),0) remaining
                 FROM order_lines l JOIN orders o ON o.id=l.order_id
                 LEFT JOIN shipment_lines sl ON sl.order_line_id=l.id'''
        args=()
        if order_id is not None:
            sql += ' WHERE o.id=?'; args=(order_id,)
        sql += ' GROUP BY l.id ORDER BY o.id,l.id'
        return [dict(r) for r in c.execute(sql,args).fetchall()]


def create_shipment(path, order_id, quantities, note=''):
    """创建分批发货。quantities 为 {order_line_id: 本次发货数量}。"""
    if not quantities: raise ValueError('至少填写一个产品的发货数量')
    with connect(path) as c:
        order=c.execute('SELECT status FROM orders WHERE id=?',(order_id,)).fetchone()
        if not order: raise ValueError('订单不存在')
        if order['status'] not in ('生产完成','已完成'): raise ValueError('订单生产完成后才能办理发货')
        progress={r['order_line_id']:r for r in shipment_progress(path,order_id)}
        clean=[]
        for line_id, raw in quantities.items():
            q=float(raw)
            if q<0: raise ValueError('发货数量不能为负数')
            if q==0: continue
            row=progress.get(int(line_id))
            if not row: raise ValueError('发货产品不属于当前订单')
            if q>row['remaining']+1e-9: raise ValueError(f"{row['product_name']} 本次发货超过剩余数量")
            clean.append((int(line_id),q))
        if not clean: raise ValueError('本次发货数量不能全部为零')
        cur=c.execute('INSERT INTO shipments(order_id,shipped_at,note) VALUES(?,?,?)',
                      (order_id,datetime.now().isoformat(timespec='seconds'),note))
        c.executemany('INSERT INTO shipment_lines(shipment_id,order_line_id,quantity) VALUES(?,?,?)',
                      [(cur.lastrowid,lid,q) for lid,q in clean])
        rows=c.execute('''SELECT l.quantity-COALESCE(SUM(sl.quantity),0) remaining
                          FROM order_lines l LEFT JOIN shipment_lines sl ON sl.order_line_id=l.id
                          WHERE l.order_id=? GROUP BY l.id''',(order_id,)).fetchall()
        if rows and all(r['remaining']<=1e-9 for r in rows):
            c.execute("UPDATE orders SET status='已完成' WHERE id=?",(order_id,))
        # 未全部发完时保留原订单状态；发货进度由明细独立展示。
        return cur.lastrowid


def mark_order_invoiced(path, order_id):
    """用户手动确认订单已开票；必须至少有一笔发货记录。"""
    with connect(path) as c:
        if not c.execute('SELECT 1 FROM orders WHERE id=?',(order_id,)).fetchone():
            raise ValueError('订单不存在')
        if not c.execute('SELECT 1 FROM shipments WHERE order_id=?',(order_id,)).fetchone():
            raise ValueError('该订单尚未发货，不能标记为已开票')
        current=c.execute('SELECT invoice_confirmed FROM orders WHERE id=?',(order_id,)).fetchone()[0]
        if current:
            return False
        c.execute('UPDATE orders SET invoice_confirmed=1 WHERE id=?',(order_id,))
        return True


def create_invoice(path, order_id, invoice_no, invoice_date, amount, note=''):
    amount=float(amount)
    if not math.isfinite(amount) or amount<=0: raise ValueError('开票金额必须是大于 0 的有效数字')
    try:
        datetime.strptime(invoice_date,'%Y-%m-%d')
    except (TypeError,ValueError):
        raise ValueError('开票日期必须使用 YYYY-MM-DD 格式')
    with connect(path) as c:
        if not c.execute('SELECT 1 FROM orders WHERE id=?',(order_id,)).fetchone():
            raise ValueError('订单不存在')
        if not c.execute('SELECT 1 FROM shipments WHERE order_id=?',(order_id,)).fetchone():
            raise ValueError('该订单尚未发货，不能登记发票')
        if not invoice_no.strip(): raise ValueError('发票号码不能为空')
        cur=c.execute("INSERT INTO invoices(order_id,invoice_no,invoice_date,amount,status,note) VALUES(?,?,?,?, '已开票',?)",
                      (order_id,invoice_no.strip(),invoice_date,amount,note))
        return cur.lastrowid


def backup_database(path, destination):
    """使用 SQLite 在线备份接口，避免直接复制正在使用的数据库文件。"""
    import os
    Path(destination).parent.mkdir(parents=True,exist_ok=True)
    source=connect(path)
    try:
        target=sqlite3.connect(str(destination))
        try: source.backup(target)
        finally: target.close()
    finally: source.close()
    return os.path.getsize(destination)


def restore_database(path, backup_path):
    """将备份恢复到活动数据库；调用前应先备份当前数据库。"""
    import os
    if not os.path.isfile(backup_path): raise FileNotFoundError(backup_path)
    test=connect(backup_path)
    try:
        tables={r[0] for r in test.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required={'materials','products','orders','order_lines','order_bom_snapshot'}
        if not required.issubset(tables): raise ValueError('所选文件不是有效的系统数据库备份')
        check=test.execute('PRAGMA integrity_check').fetchone()[0]
        if check!='ok': raise ValueError('备份数据库完整性检查失败：'+str(check))
    finally: test.close()
    source=connect(backup_path); target=connect(path)
    try: source.backup(target)
    finally: target.close(); source.close()
    initialize(path)
