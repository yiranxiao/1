# Windows build trigger; test logic unchanged.
# -*- coding: utf-8 -*-
import sqlite3, tempfile, unittest
from pathlib import Path
from production_core import (initialize, connect, create_order, material_requirements,
    set_production_order, complete_production, update_order, receive_purchase, shipment_progress, create_shipment,
    create_invoice, mark_order_invoiced, backup_database, restore_database)

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=str(Path(self.tmp.name)/'data'/'app.db'); initialize(self.db)
        with connect(self.db) as c:
            c.execute("insert into materials(code,name,spec,unit,stock,min_stock,supplier) values('M1','钢材','板材','kg',10,2,'供应商A')")
            c.execute("insert into products(code,name) values('P1','产品一')")
            c.execute('insert into bom_items(product_id,material_id,qty_per_unit) values(1,1,2)')
    def tearDown(self): self.tmp.cleanup()
    def test_snapshot_and_order_demand(self):
        oid=create_order(self.db,'O1',[{'product_id':1,'quantity':3}])
        with connect(self.db) as c: c.execute('update bom_items set qty_per_unit=9 where product_id=1')
        data=material_requirements(self.db)['aggregate'][0]
        self.assertEqual(data['total_required'],6)
        self.assertEqual(data['purchase_suggestion'],0) # 10 stock covers demand; min stock buffer remains satisfied
        with connect(self.db) as c: self.assertEqual(c.execute('select qty_per_unit from order_bom_snapshot').fetchone()[0],2)
    def test_special_bom_and_queue(self):
        with connect(self.db) as c: c.execute("insert into materials(code,name,unit) values('M2','辅料','个')")
        a=create_order(self.db,'O2',[{'product_id':1,'quantity':1,'bom_override':{2:4}}])
        b=create_order(self.db,'O3',[{'product_id':1,'quantity':1}])
        set_production_order(self.db,a); set_production_order(self.db,b)
        with connect(self.db) as c: self.assertEqual(c.execute("select count(*) from orders where status='生产中'").fetchone()[0],1)
    def test_partial_receipt_shipment_invoice_backup(self):
        oid=create_order(self.db,'O4',[{'product_id':1,'quantity':5}])
        with connect(self.db) as c:
            p=c.execute("insert into purchases(code) values('PO1')").lastrowid
            line=c.execute('insert into purchase_lines(purchase_id,material_id,qty_ordered) values(?,?,?)',(p,1,6)).lastrowid
        receive_purchase(self.db,line,2)
        with connect(self.db) as c: self.assertEqual(c.execute('select stock from materials where id=1').fetchone()[0],12) # 收货后库存
        progress=shipment_progress(self.db,oid); lid=progress[0]['order_line_id']
        with self.assertRaises(ValueError): create_shipment(self.db,oid,{lid:1})
        set_production_order(self.db,oid); complete_production(self.db,oid)
        create_shipment(self.db,oid,{lid:2})
        self.assertEqual(shipment_progress(self.db,oid)[0]['remaining'],3)
        with self.assertRaises(ValueError): create_shipment(self.db,oid,{lid:4})
        create_shipment(self.db,oid,{lid:3})
        with connect(self.db) as c: self.assertEqual(c.execute('select status from orders where id=?',(oid,)).fetchone()[0],'已完成')
        with connect(self.db) as c: self.assertEqual(c.execute('select stock from materials where id=1').fetchone()[0],2) # 生产完成扣除 5*2 kg
        create_invoice(self.db,oid,'INV-1','2026-12-27',100)
        backup=str(Path(self.tmp.name)/'backup.db'); backup_database(self.db,backup)
        with connect(self.db) as c: c.execute("update materials set stock=0 where id=1")
        restore_database(self.db,backup)
        with connect(self.db) as c: self.assertEqual(c.execute('select stock from materials where id=1').fetchone()[0],2)

    def test_manual_invoice_status_requires_shipment(self):
        oid=create_order(self.db,'INV-MANUAL',[{'product_id':1,'quantity':2}])
        with connect(self.db) as c:
            created=c.execute('select created_at from orders where id=?',(oid,)).fetchone()[0]
            self.assertTrue(created)
            self.assertEqual(c.execute('select count(*) from invoices where order_id=?',(oid,)).fetchone()[0],0)
        with self.assertRaises(ValueError): mark_order_invoiced(self.db,oid)
        set_production_order(self.db,oid); complete_production(self.db,oid)
        lid=shipment_progress(self.db,oid)[0]['order_line_id']
        create_shipment(self.db,oid,{lid:1})
        self.assertTrue(mark_order_invoiced(self.db,oid))
        self.assertFalse(mark_order_invoiced(self.db,oid))
        with connect(self.db) as c:
            row=c.execute('select invoice_confirmed from orders where id=?',(oid,)).fetchone()
            self.assertEqual(row['invoice_confirmed'],1)
            self.assertEqual(c.execute('select count(*) from invoices where order_id=?',(oid,)).fetchone()[0],0)

    def test_validation_and_production_transition(self):
        with self.assertRaises(ValueError): create_order(self.db,'EMPTY',[])
        with self.assertRaises(ValueError): create_order(self.db,'BAD',[{'product_id':1,'quantity':float('nan')}])
        oid=create_order(self.db,'FLOW',[{'product_id':1,'quantity':1}])
        with self.assertRaises(ValueError): complete_production(self.db,oid)
        set_production_order(self.db,oid)
        complete_production(self.db,oid)
        with connect(self.db) as c:
            self.assertEqual(c.execute('select status from orders where id=?',(oid,)).fetchone()[0],'生产完成')
        with self.assertRaises(ValueError): set_production_order(self.db,oid)

    def test_special_bom_isolated_from_standard_bom(self):
        with connect(self.db) as c:
            c.execute("insert into materials(code,name,unit) values('M2','辅料','个')")
        special=create_order(self.db,'SPECIAL',[{'product_id':1,'quantity':2,'bom_override':{2:3}}])
        standard=create_order(self.db,'STANDARD',[{'product_id':1,'quantity':2}])
        with connect(self.db) as c:
            special_rows=c.execute("select material_id,qty_per_unit from order_bom_snapshot where order_line_id=(select id from order_lines where order_id=?)",(special,)).fetchall()
            standard_rows=c.execute("select material_id,qty_per_unit from order_bom_snapshot where order_line_id=(select id from order_lines where order_id=?)",(standard,)).fetchall()
            self.assertEqual([(r['material_id'],r['qty_per_unit']) for r in special_rows],[(2,3.0)])
            self.assertEqual([(r['material_id'],r['qty_per_unit']) for r in standard_rows],[(1,2.0)])
            self.assertEqual(c.execute("select qty_per_unit from bom_items where product_id=1").fetchone()[0],2)

    def test_invoice_requires_shipment_and_allows_multiple_partial_records(self):
        oid=create_order(self.db,'INV-PARTIAL',[{'product_id':1,'quantity':2}])
        with self.assertRaises(ValueError):
            create_invoice(self.db,oid,'INV-PRE','2026-12-27',20)
        set_production_order(self.db,oid); complete_production(self.db,oid)
        lid=shipment_progress(self.db,oid)[0]['order_line_id']
        create_shipment(self.db,oid,{lid:1})
        create_invoice(self.db,oid,'INV-A','2026-12-27',20)
        create_invoice(self.db,oid,'INV-B','2026-12-27',30)
        with connect(self.db) as c:
            self.assertEqual(c.execute('select count(*) from invoices where order_id=?',(oid,)).fetchone()[0],2)
            self.assertEqual(c.execute('select invoice_confirmed from orders where id=?',(oid,)).fetchone()[0],0)
        self.assertTrue(mark_order_invoiced(self.db,oid))
        with connect(self.db) as c:
            self.assertEqual(c.execute('select invoice_confirmed from orders where id=?',(oid,)).fetchone()[0],1)

    def test_legacy_invoice_confirmation_migration(self):
        legacy=str(Path(self.tmp.name)/'legacy.db')
        c=sqlite3.connect(legacy)
        c.executescript('''
            CREATE TABLE orders (id INTEGER PRIMARY KEY, code TEXT, customer TEXT, due_date TEXT,
                status TEXT, priority INTEGER, note TEXT, created_at TEXT);
            CREATE TABLE invoices (id INTEGER PRIMARY KEY, order_id INTEGER, invoice_no TEXT,
                invoice_date TEXT, amount REAL, status TEXT, note TEXT);
            INSERT INTO orders VALUES(1,'OLD-1','','','已完成',100,'','2026-01-01');
            INSERT INTO invoices VALUES(1,1,'','2026-01-01',0,'已开票','用户手动标记已开票');
        ''')
        c.commit(); c.close()
        initialize(legacy)
        with connect(legacy) as db:
            self.assertEqual(db.execute('select invoice_confirmed from orders where id=1').fetchone()[0],1)
            self.assertEqual(db.execute('select count(*) from invoices where order_id=1').fetchone()[0],1)

    def test_aggregated_orders_share_stock_and_pending_purchase(self):
        create_order(self.db,'QUEUE-A',[{'product_id':1,'quantity':4}],priority=1)
        create_order(self.db,'QUEUE-B',[{'product_id':1,'quantity':4}],priority=2)
        with connect(self.db) as c:
            purchase=c.execute("insert into purchases(code,status) values('PO-TRANSIT','待到货')").lastrowid
            line=c.execute('insert into purchase_lines(purchase_id,material_id,qty_ordered,qty_received) values(?,?,?,?)',(purchase,1,5,0)).lastrowid
        receive_purchase(self.db,line,2)
        data=material_requirements(self.db)
        aggregate=data['aggregate'][0]
        self.assertEqual(aggregate['total_required'],16)
        self.assertEqual(aggregate['stock'],12)
        self.assertEqual(aggregate['inbound'],3)
        self.assertEqual(aggregate['purchase_suggestion'],3)
        self.assertEqual(data['orders'][0]['order_code'],'QUEUE-A')
        self.assertEqual(data['orders'][0]['materials'][0]['covered_by_stock'],8)
        self.assertEqual(data['orders'][1]['materials'][0]['covered_by_stock'],4)
        self.assertEqual(data['orders'][1]['materials'][0]['shortage'],4)

    def test_connection_context_closes_database(self):
        connection=connect(self.db)
        with connection as c:
            self.assertEqual(c.execute('select 1').fetchone()[0],1)
        with self.assertRaises(Exception):
            connection.execute('select 1')

    def test_production_completion_deducts_materials_once(self):
        oid=create_order(self.db,'CONSUME',[{'product_id':1,'quantity':3}])
        set_production_order(self.db,oid)
        complete_production(self.db,oid)
        with connect(self.db) as c:
            self.assertEqual(c.execute('select stock from materials where id=1').fetchone()[0],4)
            self.assertEqual(c.execute('select quantity from production_consumption where order_id=?',(oid,)).fetchone()[0],6)
        with self.assertRaises(ValueError): complete_production(self.db,oid)
        with connect(self.db) as c:
            self.assertEqual(c.execute('select stock from materials where id=1').fetchone()[0],4)

    def test_production_completion_shortage_is_atomic(self):
        oid=create_order(self.db,'SHORT',[{'product_id':1,'quantity':6}])
        set_production_order(self.db,oid)
        with self.assertRaisesRegex(ValueError,'库存不足'): complete_production(self.db,oid)
        with connect(self.db) as c:
            self.assertEqual(c.execute('select stock from materials where id=1').fetchone()[0],10)
            self.assertEqual(c.execute('select status from orders where id=?',(oid,)).fetchone()[0],'生产中')
            self.assertEqual(c.execute('select count(*) from production_consumption where order_id=?',(oid,)).fetchone()[0],0)

    def test_update_order_refreshes_bom_snapshot_and_preserves_created_at(self):
        oid=create_order(self.db,'EDIT',[{'product_id':1,'quantity':2}])
        with connect(self.db) as c:
            created=c.execute('select created_at from orders where id=?',(oid,)).fetchone()[0]
        update_order(self.db,oid,'EDIT-2',[{'product_id':1,'quantity':4}],customer='客户B',priority=3)
        with connect(self.db) as c:
            row=c.execute('select code,customer,priority,created_at from orders where id=?',(oid,)).fetchone()
            self.assertEqual((row['code'],row['customer'],row['priority'],row['created_at']),('EDIT-2','客户B',3,created))
            self.assertEqual(c.execute('select quantity from order_lines where order_id=?',(oid,)).fetchone()[0],4)
        self.assertEqual(material_requirements(self.db)['aggregate'][0]['total_required'],8)
        set_production_order(self.db,oid);complete_production(self.db,oid)
        with self.assertRaisesRegex(ValueError,'生产完成'): update_order(self.db,oid,'BAD',[{'product_id':1,'quantity':1}])

    def test_purchase_over_receipt_and_bad_restore(self):
        with connect(self.db) as c:
            p=c.execute("insert into purchases(code) values('PO-X')").lastrowid
            line=c.execute('insert into purchase_lines(purchase_id,material_id,qty_ordered) values(?,?,?)',(p,1,1)).lastrowid
        with self.assertRaises(ValueError): receive_purchase(self.db,line,2)
        bad=str(Path(self.tmp.name)/'bad.db')
        Path(bad).write_text('not a database',encoding='utf-8')
        with self.assertRaises(Exception): restore_database(self.db,bad)

if __name__=='__main__': unittest.main(verbosity=2)
