# -*- coding: utf-8 -*-
"""格物生产库存管理系统 - 第二阶段桌面操作界面"""
import os, sys, shutil, logging, traceback, tkinter as tk, math
from tkinter import ttk, messagebox, simpledialog, filedialog
from datetime import datetime
from production_core import initialize, connect, create_order, update_order, material_requirements, set_production_order, complete_production, receive_purchase, shipment_progress, create_shipment, create_invoice, mark_order_invoiced, backup_database, restore_database

# 正式 EXE 将业务数据和运行日志放在用户可写目录，不写入程序安装目录。
if getattr(sys, 'frozen', False):
    USER_ROOT = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    DATA = os.path.join(USER_ROOT, '格物生产库存管理系统')
    LEGACY_DATA = os.path.join(USER_ROOT, '企业生产库存管理系统')
    # 首次升级时迁移旧版本地数据，避免改名后员工看不到历史库存和订单。
    if not os.path.exists(DATA) and os.path.isdir(LEGACY_DATA):
        shutil.copytree(LEGACY_DATA, DATA)
else:
    DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data_v2')
os.makedirs(DATA, exist_ok=True)
DB = os.path.join(DATA, 'business_v2.db')
LOG_FILE = os.path.join(DATA, '运行日志.log')
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    encoding='utf-8',
)

try:
    initialize(DB)
    logging.info('软件启动，数据库位置：%s', DB)
except Exception:
    logging.exception('数据库初始化失败')
    # 初始化失败时也给普通 Windows 用户一个可读提示。
    try:
        _err_root = tk.Tk()
        _err_root.withdraw()
        messagebox.showerror(
            '软件启动失败',
            '系统数据库初始化失败，软件无法启动。\n\n'
            f'错误日志位置：{LOG_FILE}\n'
            '请保留日志文件并联系软件维护人员。'
        )
        _err_root.destroy()
    except Exception:
        pass
    raise

class App(tk.Tk):
 def __init__(self):
  super().__init__()
  self.report_callback_exception = self._report_callback_exception
  self.title('格物生产库存管理系统'); self.geometry('1180x760'); self.minsize(980,620)
  s=ttk.Style(self); s.theme_use('clam'); s.configure('Treeview',rowheight=27,font=('Microsoft YaHei UI',9)); s.configure('Treeview.Heading',font=('Microsoft YaHei UI',9,'bold'))
  head=tk.Frame(self,bg='#17243a',height=62); head.pack(fill='x'); tk.Label(head,text='格物生产库存管理系统',bg='#17243a',fg='white',font=('Microsoft YaHei UI',17,'bold')).pack(side='left',padx=22,pady=14)
  self.nb=ttk.Notebook(self); self.nb.pack(fill='both',expand=True,padx=12,pady=10)
  self.tabs={}
  for name,fn in [('经营总览',self.dashboard),('原材料',self.materials),('产品与BOM',self.products),('生产订单',self.orders),('物料需求',self.requirements),('采购管理',self.purchases),('发货与开票',self.shipping),('数据备份',self.backups)]:
   f=ttk.Frame(self.nb); self.nb.add(f,text=name); self.tabs[name]=f; setattr(self,'tab_'+str(len(self.tabs)),f)
  self.nb.bind('<<NotebookTabChanged>>', self.on_tab_changed)
  self.dashboard()
 def _report_callback_exception(self, exc, value, tb):
  # 捕获按钮回调等界面事件中的未处理异常，写入日志并提示用户。
  logging.error('界面操作发生未处理异常：%s', ''.join(traceback.format_exception(exc, value, tb)))
  messagebox.showerror(
   '操作遇到问题',
   '刚才的操作没有正常完成。\n'
   '请查看软件数据目录中的“运行日志.log”，并联系软件维护人员。'
  )
 def on_tab_changed(self, event=None):
  # 切换页面时加载对应数据，避免首次打开非首页时页面空白。
  selected = self.nb.tab(self.nb.select(), 'text')
  loaders = {
   '经营总览': self.dashboard,
   '原材料': self.materials,
   '产品与BOM': self.products,
   '生产订单': self.orders,
   '物料需求': self.requirements,
   '采购管理': self.purchases,
   '发货与开票': self.shipping,
   '数据备份': self.backups,
  }
  loader = loaders.get(selected)
  if loader:
   loader()
 def clear(self,tab):
  f=self.tabs[tab]
  for w in f.winfo_children(): w.destroy()
  return f
 def table(self,tab,cols,heads,widths=None):
  f=self.clear(tab); bar=ttk.Frame(f); bar.pack(fill='x',padx=10,pady=8)
  t=ttk.Treeview(f,columns=cols,show='headings');
  for i,c in enumerate(cols): t.heading(c,text=heads[i]); t.column(c,width=(widths or [130]*len(cols))[i],anchor='center')
  sy=ttk.Scrollbar(f,orient='vertical',command=t.yview); t.configure(yscrollcommand=sy.set); t.pack(side='left',fill='both',expand=True,padx=(10,0),pady=(0,10)); sy.pack(side='right',fill='y',pady=(0,10),padx=(0,10))
  return bar,t
 def buttons(self,bar,items):
  for label,fn in items: ttk.Button(bar,text=label,command=fn).pack(side='left',padx=4)
 def dialog(self,title,fields,defaults=None):
  d=tk.Toplevel(self); d.title(title); d.geometry('430x'+str(100+len(fields)*62)); d.transient(self); d.grab_set(); es={}
  for i,(label,key) in enumerate(fields):
   ttk.Label(d,text=label).pack(anchor='w',padx=16,pady=(8,1)); e=ttk.Entry(d); e.pack(fill='x',padx=16); e.insert(0,str((defaults or {}).get(key,''))); es[key]=e
  return d,es
 def dashboard(self):
  f=self.clear('经营总览'); ttk.Label(f,text='经营总览',font=('Microsoft YaHei UI',18,'bold')).pack(anchor='w',padx=18,pady=16)
  with connect(DB) as c:
   stats=[('原材料',c.execute('select count(*) from materials where active=1').fetchone()[0]),('产品',c.execute('select count(*) from products where active=1').fetchone()[0]),('未完成订单',c.execute("select count(*) from orders where status in ('待生产','生产中')").fetchone()[0]),('低库存',c.execute('select count(*) from materials where active=1 and stock<min_stock').fetchone()[0]),('待开票订单',c.execute("select count(*) from orders o where exists(select 1 from shipments s where s.order_id=o.id) and o.invoice_confirmed=0").fetchone()[0])]
  row=ttk.Frame(f); row.pack(fill='x',padx=12)
  for k,v in stats:
   box=ttk.LabelFrame(row,text=k); box.pack(side='left',expand=True,fill='x',padx=5,pady=10); ttk.Label(box,text=str(v),font=('Microsoft YaHei UI',22,'bold')).pack(pady=18)
  ttk.Label(f,text='操作提示：先维护原材料，再维护产品 BOM，然后建立生产订单。物料需求会自动汇总所有待生产订单，并扣除在途采购。',wraplength=900).pack(anchor='w',padx=22,pady=25)
 def materials(self):
  bar,t=self.table('原材料',('code','name','spec','stock','min','unit','supplier'),('编号','名称','规格','库存','最低库存','单位','供应商'),[100,150,140,90,90,70,150])
  with connect(DB) as c:
   for r in c.execute('select * from materials where active=1 order by code'): t.insert('','end',iid=str(r['id']),values=(r['code'],r['name'],r['spec'],r['stock'],r['min_stock'],r['unit'],r['supplier']))
  self.buttons(bar,[('新增原材料',lambda:self.material_edit()),('编辑选中',lambda:self.material_edit(t)),('库存调整',lambda:self.stock_edit(t)),('停用选中',lambda:self.deactivate(t,'materials'))])
 def material_edit(self,t=None):
  row=None
  if t and t.selection():
   with connect(DB) as c: row=dict(c.execute('select * from materials where id=?',(int(t.selection()[0]),)).fetchone())
  d,e=self.dialog('原材料资料',[('材料编号','code'),('材料名称','name'),('规格','spec'),('单位','unit'),('当前库存','stock'),('最低库存','min_stock'),('供应商','supplier'),('备注','note')],row)
  def save():
   try:
    v=[e[k].get().strip() for k in ('code','name','spec','unit','stock','min_stock','supplier','note')]
    if not v[0] or not v[1] or not v[3]: raise ValueError('编号、名称、单位不能为空')
    with connect(DB) as c:
     if row: c.execute('update materials set code=?,name=?,spec=?,unit=?,stock=?,min_stock=?,supplier=?,note=? where id=?',(*v[:4],float(v[4]),float(v[5]),v[6],v[7],row['id']))
     else: c.execute('insert into materials(code,name,spec,unit,stock,min_stock,supplier,note) values(?,?,?,?,?,?,?,?)',(*v[:4],float(v[4]),float(v[5]),v[6],v[7]))
    d.destroy(); self.materials()
   except Exception as x: messagebox.showerror('保存失败',str(x),parent=d)
  ttk.Button(d,text='保存',command=save).pack(pady=12)
 def stock_edit(self,t):
  if not t.selection(): return messagebox.showinfo('提示','请先选择材料')
  mid=int(t.selection()[0]); current=t.item(t.selection()[0])['values'][3]; val=simpledialog.askfloat('库存调整','输入调整后的实际库存：',initialvalue=float(current),parent=self)
  if val is not None and val>=0:
   with connect(DB) as c:c.execute('update materials set stock=? where id=?',(val,mid))
   self.materials()
 def products(self):
  bar,t=self.table('产品与BOM',('code','name','spec','note'),('产品编号','产品名称','规格','备注'),[140,220,180,300])
  with connect(DB) as c:
   for r in c.execute('select * from products where active=1 order by code'): t.insert('','end',iid=str(r['id']),values=(r['code'],r['name'],r['spec'],r['note']))
  self.buttons(bar,[('新增产品',lambda:self.product_edit()),('编辑产品',lambda:self.product_edit(t)),('设置 BOM',lambda:self.bom_edit(t)),('停用产品',lambda:self.deactivate(t,'products'))])
 def product_edit(self,t=None):
  row=None
  if t and t.selection():
   with connect(DB) as c:row=dict(c.execute('select * from products where id=?',(int(t.selection()[0]),)).fetchone())
  d,e=self.dialog('产品资料',[('产品编号','code'),('产品名称','name'),('规格','spec'),('备注','note')],row)
  def save():
   try:
    v=[e[k].get().strip() for k in ('code','name','spec','note')]
    if not v[0] or not v[1]: raise ValueError('编号和名称必填')
    with connect(DB) as c:
     if row:c.execute('update products set code=?,name=?,spec=?,note=? where id=?',(*v,row['id']))
     else:c.execute('insert into products(code,name,spec,note) values(?,?,?,?)',v)
    d.destroy();self.products()
   except Exception as x:messagebox.showerror('保存失败',str(x),parent=d)
  ttk.Button(d,text='保存',command=save).pack(pady=12)
 def bom_edit(self,t):
  if not t.selection():return messagebox.showinfo('提示','请先选择产品')
  pid=int(t.selection()[0])
  with connect(DB) as c:
   mats=c.execute('select * from materials where active=1 order by code').fetchall()
   existing=c.execute('select * from bom_items where product_id=? order by id',(pid,)).fetchall()
  if not mats:return messagebox.showwarning('提示','请先新增原材料')
  d=tk.Toplevel(self);d.title('设置标准 BOM');d.geometry('760x560');d.transient(self);d.grab_set()
  ttk.Label(d,text='从原材料资料库选择材料，系统自动带出编号、规格和单位；填写单件用量。').pack(anchor='w',padx=14,pady=10)
  canvas=tk.Canvas(d);inner=ttk.Frame(canvas);sb=ttk.Scrollbar(d,command=canvas.yview);canvas.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');canvas.pack(fill='both',expand=True);canvas.create_window((0,0),window=inner,anchor='nw')
  material_opts=[f"{m['code']} | {m['name']} | {m['spec'] or '无规格'} | {m['unit']}" for m in mats]
  by_opt={v:m for v,m in zip(material_opts,mats)}
  rows=[]
  def add_row(mid=None,qty=''):
   r=ttk.Frame(inner);r.pack(fill='x',padx=12,pady=5)
   cb=ttk.Combobox(r,state='readonly',values=material_opts,width=58);cb.pack(side='left',padx=(0,8))
   unit=ttk.Label(r,text='单位：-');unit.pack(side='left',padx=5)
   e=ttk.Entry(r,width=12);e.pack(side='left',padx=8)
   if mid is not None:
    m=next((x for x in mats if int(x['id'])==int(mid)),None)
    if m:
     opt=next(v for v,x in by_opt.items() if int(x['id'])==int(mid));cb.set(opt);unit.config(text='单位：'+m['unit'])
   if qty!='':e.insert(0,str(qty))
   def selected(_=None):
    m=by_opt.get(cb.get());unit.config(text='单位：'+m['unit'] if m else '单位：-')
   cb.bind('<<ComboboxSelected>>',selected)
   def remove():
    r.destroy()
    if (cb,e) in rows:rows.remove((cb,e))
   ttk.Button(r,text='删除',command=remove).pack(side='left')
   rows.append((cb,e))
  for item in existing:add_row(item['material_id'],item['qty_per_unit'])
  if not rows:add_row()
  inner.bind('<Configure>',lambda ev:canvas.configure(scrollregion=canvas.bbox('all')))
  def save():
   try:
    chosen={}
    for cb,e in rows:
     if not cb.winfo_exists():continue
     m=by_opt.get(cb.get())
     if not m:raise ValueError('每一行都必须从下拉列表选择原材料')
     q=float(e.get())
     if not math.isfinite(q) or q<=0:raise ValueError('单件用量必须是大于 0 的有效数字')
     mid=int(m['id'])
     if mid in chosen:raise ValueError(f"原材料 {m['code']} 重复选择，请合并用量")
     chosen[mid]=q
    if not chosen:raise ValueError('标准 BOM 至少需要一种原材料')
    with connect(DB) as c:
     c.execute('delete from bom_items where product_id=?',(pid,))
     c.executemany('insert into bom_items(product_id,material_id,qty_per_unit) values(?,?,?)',[(pid,mid,q) for mid,q in chosen.items()])
    d.destroy();messagebox.showinfo('完成','标准 BOM 已保存');self.products()
   except Exception as x:messagebox.showerror('保存失败',str(x),parent=d)
  actions=ttk.Frame(d);actions.pack(fill='x',pady=10)
  ttk.Button(actions,text='添加原材料',command=add_row).pack(side='left',padx=14)
  ttk.Button(actions,text='保存 BOM',command=save).pack(side='right',padx=14)
 def orders(self):
  bar,t=self.table('生产订单',('code','created','customer','due_date','status','priority'),('订单编号','创建时间','客户','交期','生产状态','优先级'),[165,155,150,115,120,85])
  with connect(DB) as c:
   for r in c.execute('select * from orders order by case status when \'生产中\' then 0 else 1 end,priority,created_at'):t.insert('','end',iid=str(r['id']),values=(r['code'],r['created_at'],r['customer'],r['due_date'],r['status'],r['priority']))
  self.buttons(bar,[('新建订单',self.order_new),('修改订单',lambda:self.order_new(t.selection()[0] if t.selection() else None)),('设为正在生产',lambda:self.order_start(t)),('标记生产完成',lambda:self.order_complete(t)),('刷新',self.orders)])
 def order_new(self,order_id=None):
  existing=None; old_lines=[]
  with connect(DB) as c:
   if order_id is not None:
    existing=c.execute('select * from orders where id=?',(int(order_id),)).fetchone()
    if not existing:return messagebox.showerror('错误','订单不存在')
    if existing['status'] not in ('待生产','生产中'):
     return messagebox.showwarning('不能修改','已生产完成或已结束的订单不能直接修改。')
    if c.execute('select 1 from shipments where order_id=?',(int(order_id),)).fetchone() or c.execute('select 1 from production_consumption where order_id=?',(int(order_id),)).fetchone():
     return messagebox.showwarning('不能修改','该订单已有发货或原材料扣料记录，不能直接修改。')
    old_lines=c.execute('''select l.*,s.material_id,s.qty_per_unit,s.material_code_snapshot,s.material_name_snapshot,s.spec_snapshot,s.unit_snapshot
      from order_lines l left join order_bom_snapshot s on s.order_line_id=l.id
      where l.order_id=? order by l.id,s.id''',(int(order_id),)).fetchall()
   products=c.execute('select * from products where active=1 OR id IN (SELECT product_id FROM order_lines WHERE order_id=?) order by code',(int(order_id) if order_id is not None else -1,)).fetchall()
   mats=c.execute('select * from materials where active=1 order by code').fetchall()
  if not products:return messagebox.showwarning('提示','请先建立产品')
  d=tk.Toplevel(self);d.title('修改生产订单' if existing else '新建生产订单');d.geometry('900x760');d.transient(self);d.grab_set()
  fields={}
  defaults={'code':existing['code'] if existing else 'ORD-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'),
   'customer':existing['customer'] if existing else '', 'due_date':existing['due_date'] if existing else '',
   'priority':str(existing['priority']) if existing else '100','note':existing['note'] if existing else ''}
  for lab,key in [('订单编号','code'),('客户','customer'),('交货日期','due_date'),('优先级（数字越小越优先）','priority'),('备注','note')]:
   ttk.Label(d,text=lab).pack(anchor='w',padx=16,pady=(7,1));e=ttk.Entry(d);e.pack(fill='x',padx=16);e.insert(0,defaults[key]);fields[key]=e
  ttk.Label(d,text='填写产品数量。特殊订单可添加专属材料及单件用量；不添加时自动采用标准 BOM。').pack(anchor='w',padx=16,pady=10)
  canvas=tk.Canvas(d);inner=ttk.Frame(canvas);sb=ttk.Scrollbar(d,command=canvas.yview);canvas.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');canvas.pack(fill='both',expand=True);canvas.create_window((0,0),window=inner,anchor='nw')
  opts=[f"{m['code']} | {m['name']} | {m['spec'] or '无规格'} | {m['unit']}" for m in mats]
  by_opt={v:m for v,m in zip(opts,mats)}
  old_by_product={}; counted_lines=set()
  for r in old_lines:
   pid=int(r['product_id'])
   item=old_by_product.setdefault(pid,{'quantity':0.0,'bom':{}})
   if int(r['id']) not in counted_lines:
    item['quantity']+=float(r['quantity']);counted_lines.add(int(r['id']))
   if r['material_id'] is not None:item['bom'][int(r['material_id'])]=float(r['qty_per_unit'])
  rows=[]
  for p in products:
   box=ttk.LabelFrame(inner,text=p['code']+' '+p['name']);box.pack(fill='x',padx=12,pady=5)
   line=ttk.Frame(box);line.pack(fill='x',padx=8,pady=5);ttk.Label(line,text='产品数量').pack(side='left')
   q=ttk.Entry(line,width=12);q.insert(0,str(old_by_product.get(int(p['id']),{}).get('quantity',0)));q.pack(side='left',padx=5)
   bom_area=ttk.Frame(box);bom_area.pack(fill='x',padx=8,pady=4)
   special_rows=[]
   old_bom=old_by_product.get(int(p['id']),{}).get('bom')
   if old_bom:
    with connect(DB) as c:
     standard={int(x['material_id']):float(x['qty_per_unit']) for x in c.execute('select material_id,qty_per_unit from bom_items where product_id=?',(p['id'],)).fetchall()}
    if old_bom!=standard:
     def add_existing_special(mid,per,area=bom_area,bucket=special_rows):
      r=ttk.Frame(area);r.pack(fill='x',pady=3)
      cb=ttk.Combobox(r,state='readonly',values=opts,width=55);cb.pack(side='left',padx=4)
      unit=ttk.Label(r,text='单位：-');unit.pack(side='left',padx=5)
      amount=ttk.Entry(r,width=12);amount.insert(0,str(per));amount.pack(side='left',padx=5)
      ttk.Label(r,text='单件用量').pack(side='left')
      m=next((x for x in mats if int(x['id'])==mid),None)
      if m:
       cb.set(next((v for v,x in by_opt.items() if int(x['id'])==mid),''));unit.config(text='单位：'+m['unit'])
      def selected(_=None):
       chosen=by_opt.get(cb.get());unit.config(text='单位：'+chosen['unit'] if chosen else '单位：-')
      cb.bind('<<ComboboxSelected>>',selected)
      def remove():
       r.destroy()
       if (cb,amount) in bucket:bucket.remove((cb,amount))
      ttk.Button(r,text='删除',command=remove).pack(side='left',padx=5);bucket.append((cb,amount))
     for mid,per in old_bom.items():add_existing_special(mid,per)
   def add_special(area=bom_area,bucket=special_rows):
    if not opts:return messagebox.showwarning('提示','请先在原材料管理中新增原材料',parent=d)
    r=tk.Frame(area);r.pack(fill='x',pady=3)
    cb=ttk.Combobox(r,state='readonly',values=opts,width=55);cb.pack(side='left',padx=4)
    unit=ttk.Label(r,text='单位：-');unit.pack(side='left',padx=5)
    amount=ttk.Entry(r,width=12);amount.pack(side='left',padx=5);ttk.Label(r,text='单件用量').pack(side='left')
    def selected(_=None):
     m=by_opt.get(cb.get());unit.config(text='单位：'+m['unit'] if m else '单位：-')
    cb.bind('<<ComboboxSelected>>',selected)
    def remove():
     r.destroy()
     if (cb,amount) in bucket:bucket.remove((cb,amount))
    ttk.Button(r,text='删除',command=remove).pack(side='left',padx=5);bucket.append((cb,amount))
   ttk.Button(box,text='添加特殊订单材料（覆盖标准 BOM）',command=add_special).pack(anchor='w',padx=8,pady=3)
   rows.append((p['id'],q,special_rows))
  inner.bind('<Configure>',lambda ev:canvas.configure(scrollregion=canvas.bbox('all')))
  def save():
   try:
    lines=[]
    for pid,q,special_rows in rows:
     qty=float(q.get() or 0)
     if not math.isfinite(qty) or qty<0:raise ValueError('产品数量必须是有效的非负数字')
     if qty:
      override=None
      if special_rows:
       override={}
       for cb,amount in special_rows:
        if not cb.winfo_exists():continue
        m=by_opt.get(cb.get())
        if not m:raise ValueError('特殊 BOM 每一行都必须从下拉列表选择原材料')
        per=float(amount.get())
        if not math.isfinite(per) or per<=0:raise ValueError('特殊 BOM 单件用量必须是大于 0 的有效数字')
        mid=int(m['id'])
        if mid in override:raise ValueError(f"特殊 BOM 重复选择了原材料 {m['code']}")
        override[mid]=per
       if not override:raise ValueError('特殊 BOM 至少需要一种材料；如使用标准 BOM，请删除特殊材料行')
      lines.append({'product_id':pid,'quantity':qty,'bom_override':override})
    if not lines:raise ValueError('至少填写一种产品数量')
    args=(fields['code'].get().strip(),lines,fields['customer'].get().strip(),fields['due_date'].get().strip(),int(fields['priority'].get() or 100),fields['note'].get().strip())
    if existing:update_order(DB,int(order_id),*args)
    else:create_order(DB,*args)
    d.destroy();self.orders();messagebox.showinfo('完成','订单修改已保存，物料需求已按新订单重新计算。' if existing else '订单已创建，并保存了当时的 BOM 快照。')
   except Exception as x:messagebox.showerror('保存失败' if existing else '创建失败',str(x),parent=d)
  ttk.Button(d,text='保存修改' if existing else '创建订单',command=save).pack(pady=10)
 def order_start(self,t):
  if not t.selection():return messagebox.showinfo('提示','请选择订单')
  try:set_production_order(DB,int(t.selection()[0]));self.orders()
  except Exception as x:messagebox.showerror('操作失败',str(x))
 def order_complete(self,t):
  if not t.selection():return messagebox.showinfo('提示','请选择正在生产的订单')
  try:
   complete_production(DB,int(t.selection()[0]));self.orders();messagebox.showinfo('完成','订单已标记为生产完成，现在可以办理分批发货。')
  except Exception as x:messagebox.showerror('操作失败',str(x))
 def requirements(self):
  bar,t=self.table('物料需求',('code','name','spec','need','stock','inbound','buy','unit','supplier'),('材料编号','材料名称','规格','总需求','现有库存','在途数量','建议采购','单位','供应商'),[90,130,100,90,90,90,90,65,120])
  data=material_requirements(DB)
  for r in data['aggregate']:t.insert('','end',iid=str(r['material_id']),values=(r['code'],r['name'],r['spec'],f"{r['total_required']:g}",f"{r['stock']:g}",f"{r['inbound']:g}",f"{r['purchase_suggestion']:g}",r['unit'],r['supplier']))
  self.buttons(bar,[('生成采购单（选中材料）',lambda:self.purchase_new(t)),('查看各订单需求',lambda:self.order_needs(data))])
 def order_needs(self,data):
  d=tk.Toplevel(self);d.title('各订单物料需求分配');d.geometry('820x540');t=ttk.Treeview(d,columns=('order','material','required','stock','short'),show='headings')
  for c,h in [('order','订单'),('material','材料'),('required','需求'),('stock','由库存覆盖'),('short','缺口')]:t.heading(c,text=h);t.column(c,width=150,anchor='center')
  t.pack(fill='both',expand=True,padx=10,pady=10)
  for o in data['orders']:
   for m in o['materials']:t.insert('','end',values=(o['order_code'],m['code']+' '+m['name'],m['required'],m['covered_by_stock'],m['shortage']))
 def purchase_new(self,t):
  if not t.selection():return messagebox.showinfo('提示','请选择材料')
  v=t.item(t.selection()[0])['values'];mid=int(t.selection()[0]);qty=float(v[6])
  if qty<=0:return messagebox.showinfo('提示','当前无需采购')
  d,e=self.dialog('生成采购单',[('采购日期','purchase_date'),('采购数量','qty'),('供应商','supplier'),('预计到货日期','expected_date'),('单价','unit_price')],{'purchase_date':datetime.now().strftime('%Y-%m-%d'),'qty':qty,'supplier':v[8],'unit_price':'0'})
  def save():
   try:
    q=float(e['qty'].get());price=float(e['unit_price'].get() or 0);purchase_date=e['purchase_date'].get().strip()
    datetime.strptime(purchase_date,'%Y-%m-%d')
    if q<=0 or price<0:raise ValueError('数量需大于0，单价不能为负')
    with connect(DB) as c:
     cur=c.execute('insert into purchases(code,supplier,expected_date,purchase_date) values(?,?,?,?)',('PO-'+datetime.now().strftime('%Y%m%d%H%M%S%f'),e['supplier'].get(),e['expected_date'].get(),purchase_date))
     c.execute('insert into purchase_lines(purchase_id,material_id,qty_ordered,unit_price) values(?,?,?,?)',(cur.lastrowid,mid,q,price))
    d.destroy();self.requirements();messagebox.showinfo('完成','采购单已生成')
   except Exception as x:messagebox.showerror('错误',str(x),parent=d)
  ttk.Button(d,text='保存采购单',command=save).pack(pady=12)
 def purchases(self):
  bar,t=self.table('采购管理',('code','date','material','supplier','ordered','received','remaining','status'),('采购单号','采购日期','原材料','供应商','采购数量','已入库','未到货','状态'),[145,105,145,125,85,80,80,95])
  with connect(DB) as c:
   rows=c.execute('select p.id,p.code,p.supplier,p.purchase_date,p.expected_date,p.status,m.code material_code,m.name,pl.id line_id,pl.qty_ordered,pl.qty_received from purchases p join purchase_lines pl on p.id=pl.purchase_id join materials m on m.id=pl.material_id order by p.id desc').fetchall()
  for r in rows:t.insert('','end',iid=str(r['line_id']),values=(r['code'],r['purchase_date'] or '',r['material_code']+' - '+r['name'],r['supplier'],r['qty_ordered'],r['qty_received'],r['qty_ordered']-r['qty_received'],r['status']))
  self.buttons(bar,[('新增采购并入库',lambda:self.purchase_manual()),('选中采购明细办理入库',lambda:self.receive(t)),('刷新',self.purchases)])
 def purchase_manual(self):
  # 从原材料档案选择材料；录入采购日期和数量后立即登记到货并增加库存。
  with connect(DB) as c:
   mats=c.execute('select id,code,name,spec,unit,supplier from materials where active=1 order by code').fetchall()
  if not mats:return messagebox.showinfo('提示','请先到“原材料”页面新增原材料。')
  d=tk.Toplevel(self);d.title('新增采购并入库');d.geometry('480x470');d.transient(self);d.grab_set()
  ttk.Label(d,text='选择原材料档案，保存后自动增加实际库存。',font=('Microsoft YaHei UI',10,'bold')).pack(anchor='w',padx=18,pady=(16,8))
  opts=[f"{m['code']} — {m['name']}（{m['spec']}）" for m in mats]
  ttk.Label(d,text='原材料').pack(anchor='w',padx=18,pady=(8,2)); material=ttk.Combobox(d,state='readonly',values=opts);material.pack(fill='x',padx=18);material.current(0)
  ttk.Label(d,text='采购数量').pack(anchor='w',padx=18,pady=(10,2)); qty=ttk.Entry(d);qty.pack(fill='x',padx=18)
  ttk.Label(d,text='采购日期（YYYY-MM-DD）').pack(anchor='w',padx=18,pady=(10,2)); date=ttk.Entry(d);date.insert(0,datetime.now().strftime('%Y-%m-%d'));date.pack(fill='x',padx=18)
  ttk.Label(d,text='供应商').pack(anchor='w',padx=18,pady=(10,2)); supplier=ttk.Entry(d);supplier.insert(0,mats[0]['supplier'] or '');supplier.pack(fill='x',padx=18)
  ttk.Label(d,text='采购单价（可填 0）').pack(anchor='w',padx=18,pady=(10,2)); price=ttk.Entry(d);price.insert(0,'0');price.pack(fill='x',padx=18)
  def on_material(_=None):
   m=mats[material.current()];supplier.delete(0,'end');supplier.insert(0,m['supplier'] or '')
  material.bind('<<ComboboxSelected>>',on_material)
  def save():
   try:
    m=mats[material.current()]; q=float(qty.get()); pr=float(price.get() or 0); dt=date.get().strip()
    datetime.strptime(dt,'%Y-%m-%d')
    if q<=0 or pr<0: raise ValueError('采购数量必须大于 0，单价不能为负数。')
    code='PO-'+datetime.now().strftime('%Y%m%d%H%M%S%f')
    with connect(DB) as c:
     cur=c.execute("insert into purchases(code,supplier,status,purchase_date,expected_date) values(?,?,'待到货',?,?)",(code,supplier.get().strip(),dt,dt))
     line=c.execute('insert into purchase_lines(purchase_id,material_id,qty_ordered,unit_price) values(?,?,?,?)',(cur.lastrowid,m['id'],q,pr)).lastrowid
    receive_purchase(DB,line,q)
    d.destroy();self.purchases();messagebox.showinfo('采购完成',f"{m['name']} 已登记采购并入库。库存已增加 {q:g} {m['unit']}。")
   except Exception as x:messagebox.showerror('无法保存',str(x),parent=d)
  ttk.Button(d,text='保存采购并增加库存',command=save).pack(pady=18)
 def receive(self,t):
  if not t.selection():return messagebox.showinfo('提示','请选择采购明细')
  line=int(t.selection()[0]);rem=float(t.item(t.selection()[0])['values'][6]);q=simpledialog.askfloat('采购入库',f'本次到货数量（最多 {rem:g}）：',minvalue=0.000001,maxvalue=rem,parent=self)
  if q:
   try:receive_purchase(DB,line,q);self.purchases();messagebox.showinfo('完成','本次到货已入库，库存及在途数量已更新。')
   except Exception as x:messagebox.showerror('入库失败',str(x))
 def shipping(self):
  bar,t=self.table('发货与开票',('code','created','customer','status','invoice','invno','date','amount'),('订单编号','订单时间','客户','生产状态','开票状态','发票号码','开票日期','金额'),[145,145,130,105,90,120,105,85])
  with connect(DB) as c:
   rows=c.execute("""select o.id,o.code,o.created_at,o.customer,o.status,
      case when o.invoice_confirmed=1 then '已开票'
           when exists(select 1 from invoices i where i.order_id=o.id and i.status='已开票') then '部分开票'
           when exists(select 1 from shipments s where s.order_id=o.id) then '未开票' else '未发货' end inv,
      coalesce((select i.invoice_no from invoices i where i.order_id=o.id and i.invoice_no<>'' order by i.id desc limit 1),'') no,
      coalesce((select i.invoice_date from invoices i where i.order_id=o.id and i.invoice_date<>'' order by i.id desc limit 1),'') dt,
      coalesce((select sum(i.amount) from invoices i where i.order_id=o.id),0) amount
      from orders o order by o.id desc""").fetchall()
  for r in rows:t.insert('','end',iid=str(r['id']),values=(r['code'],r['created_at'],r['customer'],r['status'],r['inv'],r['no'],r['dt'],r['amount']))
  self.buttons(bar,[('记录一次发货',lambda:self.ship(t)),('手动标记为已开票',lambda:self.mark_invoiced(t)),('登记发票详情',lambda:self.invoice(t)),('刷新',self.shipping)])
 def ship(self,t):
  if not t.selection():return messagebox.showinfo('提示','请选择订单')
  oid=int(t.selection()[0]); progress=shipment_progress(DB,oid)
  if not progress:return messagebox.showinfo('提示','该订单没有产品明细')
  d=tk.Toplevel(self);d.title('分批发货');d.geometry('650x520');d.transient(self);d.grab_set()
  ttk.Label(d,text='填写本次每种产品的发货数量；剩余数量会自动计算。').pack(anchor='w',padx=14,pady=10)
  body=ttk.Frame(d);body.pack(fill='both',expand=True,padx=12)
  entries={}
  for r in progress:
   line=ttk.Frame(body);line.pack(fill='x',pady=5)
   ttk.Label(line,text=f"{r['product_code']} {r['product_name']}  应发 {r['ordered']:g}，已发 {r['shipped']:g}，剩余 {r['remaining']:g}",width=58).pack(side='left')
   e=ttk.Entry(line,width=12);e.insert(0,'0');e.pack(side='right');entries[r['order_line_id']]=e
  ttk.Label(d,text='发货备注').pack(anchor='w',padx=14)
  note=ttk.Entry(d);note.pack(fill='x',padx=14,pady=5)
  def save():
   try:
    create_shipment(DB,oid,{k:float(v.get() or 0) for k,v in entries.items()},note.get())
    d.destroy();self.shipping();messagebox.showinfo('完成','本次发货已记录，订单发货进度已更新。')
   except Exception as x:messagebox.showerror('发货失败',str(x),parent=d)
  ttk.Button(d,text='确认本次发货',command=save).pack(pady=12)
 def mark_invoiced(self,t):
  if not t.selection():return messagebox.showinfo('提示','请选择订单')
  oid=int(t.selection()[0])
  if not messagebox.askyesno('确认开票','确认这张订单已经开票？确认后状态将变为“已开票”。'):return
  try:
   changed=mark_order_invoiced(DB,oid);self.shipping()
   messagebox.showinfo('完成','订单已标记为已开票。' if changed else '该订单已经是已开票状态。')
  except Exception as x:messagebox.showerror('操作失败',str(x))
 def invoice(self,t):
  if not t.selection():return messagebox.showinfo('提示','请选择订单')
  oid=int(t.selection()[0]);d,e=self.dialog('发票登记',[('发票号码','invoice_no'),('开票日期','invoice_date'),('开票金额','amount'),('备注','note')],{'invoice_date':datetime.now().strftime('%Y-%m-%d'),'amount':'0'})
  def save():
   try:
    create_invoice(DB,oid,e['invoice_no'].get(),e['invoice_date'].get(),float(e['amount'].get()),e['note'].get())
    d.destroy();self.shipping();messagebox.showinfo('完成','发票记录已保存。')
   except Exception as x:messagebox.showerror('保存失败',str(x),parent=d)
  ttk.Button(d,text='保存发票',command=save).pack(pady=12)
 def backups(self):
  bar,t=self.table('数据备份',('item','detail'),('功能','说明'),[180,700])
  t.insert('','end',values=('数据库位置',DB))
  t.insert('','end',values=('备份方式','SQLite 在线备份，备份时可正常使用软件'))
  t.insert('','end',values=('恢复提醒','恢复会覆盖当前数据库，请先另存当前备份'))
  self.buttons(bar,[('立即备份',self.backup_now),('从备份恢复',self.restore_now)])
 def backup_now(self):
  dest=filedialog.asksaveasfilename(title='保存数据库备份',defaultextension='.db',filetypes=[('SQLite 数据库','*.db'),('所有文件','*.*')],initialfile='生产库存备份_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.db')
  if not dest:return
  try:
   size=backup_database(DB,dest);messagebox.showinfo('备份成功',f'备份已保存：\n{dest}\n文件大小：{size:,} 字节')
  except Exception as x:messagebox.showerror('备份失败',str(x))
 def restore_now(self):
  src=filedialog.askopenfilename(title='选择数据库备份',filetypes=[('SQLite 数据库','*.db'),('所有文件','*.*')])
  if not src:return
  if not messagebox.askyesno('确认恢复','恢复将覆盖当前系统数据。建议先执行一次备份。确定继续吗？'):return
  try:
   restore_database(DB,src);messagebox.showinfo('恢复成功','数据已恢复。软件将刷新当前页面。');self.dashboard()
  except Exception as x:messagebox.showerror('恢复失败',str(x))
 def deactivate(self,t,table):
  if not t.selection():return messagebox.showinfo('提示','请先选择记录')
  if not messagebox.askyesno('确认','确定停用所选记录？历史订单资料会保留。'):return
  with connect(DB) as c:c.execute(f'update {table} set active=0 where id=?',(int(t.selection()[0]),))
  (self.materials if table=='materials' else self.products)()

if __name__=='__main__':
 try:
  App().mainloop()
 except Exception:
  logging.exception('软件主窗口异常退出')
  raise
 finally:
  logging.info('软件关闭')
