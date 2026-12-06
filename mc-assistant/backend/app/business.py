"""Administración de empresas (v1): datos por importación de Excel + reporte Excel con dashboards.
Los cálculos son administrativos/estimados, no documentos contables ni fiscales oficiales."""
import io, random
from collections import defaultdict
from datetime import date, datetime, timedelta
from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from . import db

router = APIRouter(prefix="/api/business")
MAX_XLSX_MB, MAX_ROWS = 10, 50000
SPEC = {"Productos": ["SKU", "Nombre", "Categoría", "Existencias", "Mínimo", "Costo", "Precio"],
        "Ventas": ["Fecha", "SKU", "Cantidad", "Precio unitario", "Cliente"],
        "Gastos": ["Fecha", "Categoría", "Monto", "Nota"]}

def init():
    with db._c() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS biz_products(sku TEXT PRIMARY KEY, name TEXT, category TEXT, stock REAL,
            min_stock REAL, cost REAL, price REAL, demo INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS biz_sales(id INTEGER PRIMARY KEY, date TEXT, sku TEXT, qty REAL,
            unit_price REAL, customer TEXT, demo INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS biz_expenses(id INTEGER PRIMARY KEY, date TEXT, category TEXT, amount REAL,
            note TEXT, demo INTEGER DEFAULT 0);""")
init()

def _date(v):
    if isinstance(v, datetime): return v.date().isoformat()
    if isinstance(v, date): return v.isoformat()
    try: return date.fromisoformat(str(v).strip()[:10]).isoformat()
    except ValueError: raise ValueError(f"fecha inválida «{v}» (usa AAAA-MM-DD o formato fecha de Excel)")

def _num(v, name):
    try: n = float(v)
    except (TypeError, ValueError): raise ValueError(f"{name} debe ser un número")
    if n < 0: raise ValueError(f"{name} no puede ser negativo")
    return n

def _txt(v): return "" if v is None else str(v).strip()

# ---------- Plantilla e importación ----------
@router.get("/template")
def template():
    wb = Workbook(); wb.remove(wb.active)
    for name, cols in SPEC.items():
        ws = wb.create_sheet(name); ws.append(cols)
        for i, c in enumerate(ws[1], 1):
            c.font = Font(bold=True); ws.column_dimensions[c.column_letter].width = 18
    ws = wb.create_sheet("Instrucciones")
    for line in ["Llena las hojas Productos, Ventas y Gastos con datos reales (una fila por registro).",
                 "Fechas: AAAA-MM-DD o formato fecha de Excel. Cantidades y montos: números sin símbolos.",
                 "El SKU de Ventas debe existir en Productos. Si algo está mal, se rechaza el archivo y se indica la fila."]:
        ws.append([line])
    ws.column_dimensions["A"].width = 110
    return _send(wb, "plantilla_mc_assistant.xlsx")

@router.post("/import")
async def import_xlsx(file: UploadFile, mode: str = "append"):
    if not (file.filename or "").lower().endswith(".xlsx"): raise HTTPException(400, "Sube un archivo .xlsx")
    data = await file.read()
    if len(data) > MAX_XLSX_MB * 1e6: raise HTTPException(400, f"El archivo supera {MAX_XLSX_MB} MB")
    try: wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception: raise HTTPException(400, "No se pudo leer el Excel. ¿Está dañado o protegido con contraseña?")
    parsed, errors = {}, []
    for sheet, cols in SPEC.items():
        if sheet not in wb.sheetnames: continue
        rows = list(wb[sheet].iter_rows(values_only=True))
        if not rows: continue
        if [_txt(h) for h in rows[0][:len(cols)]] != cols:
            errors.append(f"{sheet}: los encabezados deben ser {', '.join(cols)}"); continue
        if len(rows) > MAX_ROWS: errors.append(f"{sheet}: máximo {MAX_ROWS} filas"); continue
        out = []
        for n, r in enumerate(rows[1:], 2):
            r = list(r[:len(cols)]) + [None] * (len(cols) - len(r))
            if all(v is None or _txt(v) == "" for v in r): continue
            try:
                if sheet == "Productos":
                    if not _txt(r[0]): raise ValueError("SKU vacío")
                    out.append((_txt(r[0]), _txt(r[1]), _txt(r[2]), _num(r[3], "Existencias"), _num(r[4], "Mínimo"), _num(r[5], "Costo"), _num(r[6], "Precio")))
                elif sheet == "Ventas":
                    out.append((_date(r[0]), _txt(r[1]), _num(r[2], "Cantidad"), _num(r[3], "Precio unitario"), _txt(r[4])))
                else:
                    out.append((_date(r[0]), _txt(r[1]) or "Sin categoría", _num(r[2], "Monto"), _txt(r[3])))
            except ValueError as e:
                errors.append(f"{sheet}, fila {n}: {e}")
        parsed[sheet] = out
    if errors: raise HTTPException(400, "Archivo rechazado, no se guardó nada. " + " | ".join(errors[:10]))
    if not parsed: raise HTTPException(400, "No se encontró ninguna hoja Productos, Ventas o Gastos")
    with db._c() as c:
        if mode == "replace":
            for sheet, t in (("Productos", "biz_products"), ("Ventas", "biz_sales"), ("Gastos", "biz_expenses")):
                if sheet in parsed: c.execute(f"DELETE FROM {t}")
        for r in parsed.get("Productos", []):
            c.execute("INSERT OR REPLACE INTO biz_products(sku,name,category,stock,min_stock,cost,price,demo) VALUES(?,?,?,?,?,?,?,0)", r)
        c.executemany("INSERT INTO biz_sales(date,sku,qty,unit_price,customer,demo) VALUES(?,?,?,?,?,0)", parsed.get("Ventas", []))
        c.executemany("INSERT INTO biz_expenses(date,category,amount,note,demo) VALUES(?,?,?,?,0)", parsed.get("Gastos", []))
    return {k: len(v) for k, v in parsed.items()}

# ---------- Datos de demostración (siempre marcados) ----------
@router.post("/demo")
def demo_on():
    with db._c() as c:
        if c.execute("SELECT 1 FROM biz_products WHERE demo=1").fetchone(): raise HTTPException(400, "Ya hay datos de demostración")
        rnd, today = random.Random(7), date.today()
        prods = [(f"DEMO-{i:02d}", n, cat, rnd.randint(2, 60), 15, round(co, 2), round(co * 1.6, 2), 1)
                 for i, (n, cat, co) in enumerate([("Pan de agua", "Panadería", 0.5), ("Pan sobao", "Panadería", 0.7), ("Pastel de vainilla", "Repostería", 6),
                 ("Galletas", "Repostería", 1.2), ("Jugo natural", "Bebidas", 1.1), ("Café", "Bebidas", 0.6), ("Sándwich", "Comida", 2.5), ("Empanada", "Comida", 1.0)], 1)]
        c.executemany("INSERT INTO biz_products VALUES(?,?,?,?,?,?,?,?)", prods)
        sales = [((today - timedelta(days=rnd.randint(0, 180))).isoformat(), p[0], rnd.randint(3, 25), p[6], f"Cliente {rnd.randint(1, 25)}", 1)
                 for p in prods for _ in range(60)]
        c.executemany("INSERT INTO biz_sales(date,sku,qty,unit_price,customer,demo) VALUES(?,?,?,?,?,?)", sales)
        exp = [((today.replace(day=1) - timedelta(days=30 * m)).isoformat(), cat, amt + rnd.randint(-10, 10), "", 1)
               for m in range(6) for cat, amt in (("Alquiler", 250), ("Nómina", 400), ("Servicios", 80), ("Marketing", 50))]
        c.executemany("INSERT INTO biz_expenses(date,category,amount,note,demo) VALUES(?,?,?,?,?)", exp)
    return {"ok": True}

@router.delete("/demo")
def demo_off():
    with db._c() as c:
        for t in ("biz_products", "biz_sales", "biz_expenses"): c.execute(f"DELETE FROM {t} WHERE demo=1")
    return {"ok": True}

# ---------- Métricas ----------
def _rows(frm, to):
    q, args = " WHERE 1=1", []
    if frm: q += " AND date>=?"; args.append(frm)
    if to: q += " AND date<=?"; args.append(to)
    with db._c() as c:
        prods = [dict(r) for r in c.execute("SELECT * FROM biz_products ORDER BY sku")]
        sales = [dict(r) for r in c.execute("SELECT * FROM biz_sales" + q + " ORDER BY date", args)]
        exps = [dict(r) for r in c.execute("SELECT * FROM biz_expenses" + q + " ORDER BY date", args)]
    return prods, sales, exps

def metrics(frm=None, to=None):
    prods, sales, exps = _rows(frm, to)
    pm = {p["sku"]: p for p in prods}
    rev = cogs = units = 0.0; monthly = defaultdict(lambda: [0.0, 0.0]); top = defaultdict(float); unknown = 0
    for s in sales:
        p = pm.get(s["sku"]); tot = s["qty"] * s["unit_price"]
        if not p: unknown += 1
        rev += tot; units += s["qty"]; cogs += s["qty"] * (p["cost"] if p else 0)
        monthly[s["date"][:7]][0] += tot; top[(p["name"] if p else s["sku"])] += tot
    by_cat = defaultdict(float); spent = 0.0
    for e in exps:
        spent += e["amount"]; by_cat[e["category"]] += e["amount"]; monthly[e["date"][:7]][1] += e["amount"]
    low = [p for p in prods if p["stock"] <= p["min_stock"]]
    return {"revenue": rev, "cogs": cogs, "expenses": spent, "profit": rev - cogs - spent, "units": units, "orders": len(sales),
            "inventory_value": sum(p["stock"] * p["cost"] for p in prods), "low_stock": len(low), "unknown_skus": unknown,
            "has_demo": any(p["demo"] for p in prods) or any(s["demo"] for s in sales) or any(e["demo"] for e in exps),
            "has_data": bool(prods or sales or exps),
            "_monthly": sorted(monthly.items()), "_top": sorted(top.items(), key=lambda x: -x[1])[:6],
            "_cats": sorted(by_cat.items(), key=lambda x: -x[1]), "_low": low, "_data": (prods, sales, exps, pm)}

@router.get("/summary")
def summary(frm: str | None = None, to: str | None = None):
    m = metrics(frm, to)
    return {k: v for k, v in m.items() if not k.startswith("_")}

# ---------- Reporte Excel ----------
HEAD = PatternFill("solid", fgColor="1F2A55")

def _send(wb, name):
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})

def _table(ws, name, headers, rows, widths):
    ws.append(headers)
    for r in rows: ws.append(r)
    for c in ws[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = HEAD
    for i, w in enumerate(widths): ws.column_dimensions[chr(65 + i)].width = w
    if rows:
        t = Table(displayName=name, ref=f"A1:{chr(64 + len(headers))}{len(rows) + 1}")
        t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True); ws.add_table(t)
    ws.freeze_panes = "A2"

@router.get("/report.xlsx")
def report(frm: str | None = None, to: str | None = None):
    m = metrics(frm, to)
    if not m["has_data"]: raise HTTPException(400, "No hay datos. Importa tu Excel o carga la demostración.")
    prods, sales, exps, pm = m["_data"]
    wb = Workbook(); rs = wb.active; rs.title = "Resumen"
    rs["A1"] = "Reporte empresarial"; rs["A1"].font = Font(size=18, bold=True)
    rs["A2"] = f"Período: {frm or 'inicio'} a {to or 'hoy'}  |  Generado: {datetime.now():%Y-%m-%d %H:%M}"
    if m["has_demo"]:
        rs["A3"] = "DATOS DE DEMOSTRACIÓN: no son datos reales de ninguna empresa."; rs["A3"].font = Font(bold=True, color="C00000")
    kpis = [("Ingresos", m["revenue"]), ("Costo de ventas", m["cogs"]), ("Gastos", m["expenses"]), ("Beneficio estimado", m["profit"]),
            ("Unidades vendidas", m["units"]), ("Pedidos", m["orders"]), ("Valor del inventario", m["inventory_value"]), ("Productos a reponer", m["low_stock"])]
    for i, (k, v) in enumerate(kpis):
        a, b = rs.cell(5, i + 1, k), rs.cell(6, i + 1, round(v, 2))
        a.font = Font(bold=True, color="FFFFFF"); a.fill = HEAD; a.alignment = Alignment(wrap_text=True, horizontal="center")
        b.font = Font(size=14, bold=True); b.alignment = Alignment(horizontal="center"); b.number_format = "#,##0.00"
        rs.column_dimensions[a.column_letter].width = 20
    notes = ["Beneficio estimado = ingresos - costo de ventas (unidades x costo del producto) - gastos.",
             "Son cálculos administrativos y estimaciones, no estados financieros ni documentos fiscales oficiales: valídalos con un contador."]
    if m["unknown_skus"]: notes.append(f"Aviso: {m['unknown_skus']} ventas tienen un SKU que no está en Productos; su costo se tomó como 0.")
    for i, t in enumerate(notes): rs.cell(40 + i, 1, t).font = Font(italic=True)
    ca = wb.create_sheet("Calculos")
    for col, h in zip("ABCD", ["Mes", "Ingresos", "Gastos", "Beneficio simple"]): ca[f"{col}1"] = h
    for i, (mo, (r, g)) in enumerate(m["_monthly"], 2): ca.append([mo, round(r, 2), round(g, 2), round(r - g, 2)])
    for col, h in zip("FG", ["Producto", "Ingresos"]): ca[f"{col}1"] = h
    for i, (n, v) in enumerate(m["_top"], 2): ca[f"F{i}"], ca[f"G{i}"] = n, round(v, 2)
    for col, h in zip("IJ", ["Categoría de gasto", "Monto"]): ca[f"{col}1"] = h
    for i, (n, v) in enumerate(m["_cats"], 2): ca[f"I{i}"], ca[f"J{i}"] = n, round(v, 2)
    for col, h in zip("LMN", ["Producto", "Existencias", "Mínimo"]): ca[f"{col}1"] = h
    for i, p in enumerate(m["_low"][:10], 2): ca[f"L{i}"], ca[f"M{i}"], ca[f"N{i}"] = p["name"], p["stock"], p["min_stock"]
    for c in ca[1]: c.font = Font(bold=True)
    def ref(col, n, hdr=True): return Reference(ca, min_col=col, min_row=1 if hdr else 2, max_row=n + 1)
    def place(ch, title, anchor, w=15.5, h=7.5): ch.title, ch.width, ch.height = title, w, h; rs.add_chart(ch, anchor)
    nm, nt, nc, nl = len(m["_monthly"]), len(m["_top"]), len(m["_cats"]), min(len(m["_low"]), 10)
    if nm:
        ch = LineChart(); ch.add_data(Reference(ca, min_col=2, max_col=4, min_row=1, max_row=nm + 1), titles_from_data=True)
        ch.set_categories(ref(1, nm, False))
        for sr in ch.series: sr.smooth = False
        place(ch, "Ingresos, gastos y beneficio por mes", "A9")
    if nt:
        ch = BarChart(); ch.type = "bar"; ch.add_data(ref(7, nt), titles_from_data=True); ch.set_categories(ref(6, nt, False)); ch.legend = None
        place(ch, "Productos con más ingresos", "E9")
    if nc:
        ch = PieChart(); ch.add_data(ref(10, nc), titles_from_data=True); ch.set_categories(ref(9, nc, False)); place(ch, "Gastos por categoría", "A25")
    if nl:
        ch = BarChart(); ch.add_data(Reference(ca, min_col=13, max_col=14, min_row=1, max_row=nl + 1), titles_from_data=True)
        ch.set_categories(ref(12, nl, False)); place(ch, "Productos por reponer (existencias vs mínimo)", "E25")
    _table(wb.create_sheet("Ventas"), "TblVentas", ["Fecha", "SKU", "Producto", "Categoría", "Cantidad", "Precio unitario", "Total", "Cliente"],
           [[date.fromisoformat(s["date"]), s["sku"], pm.get(s["sku"], {}).get("name", ""), pm.get(s["sku"], {}).get("category", ""), s["qty"], s["unit_price"],
             round(s["qty"] * s["unit_price"], 2), s["customer"]] for s in sales], [12, 12, 24, 16, 10, 14, 12, 16])
    _table(wb.create_sheet("Inventario"), "TblInventario", ["SKU", "Producto", "Categoría", "Existencias", "Mínimo", "Costo", "Precio", "Valor a costo", "Estado"],
           [[p["sku"], p["name"], p["category"], p["stock"], p["min_stock"], p["cost"], p["price"], round(p["stock"] * p["cost"], 2),
             "Reponer" if p["stock"] <= p["min_stock"] else "OK"] for p in prods], [12, 24, 16, 12, 10, 10, 10, 14, 10])
    _table(wb.create_sheet("Gastos"), "TblGastos", ["Fecha", "Categoría", "Monto", "Nota"],
           [[date.fromisoformat(e["date"]), e["category"], e["amount"], e["note"]] for e in exps], [12, 20, 12, 30])
    for name in ("Ventas", "Gastos"):
        for row in wb[name].iter_rows(min_row=2, max_col=1):
            row[0].number_format = "yyyy-mm-dd"
    return _send(wb, f"reporte_empresa_{date.today()}.xlsx")
