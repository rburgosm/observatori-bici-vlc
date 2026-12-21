"""¿Usa la web valores de contadores estimados o averiados? (comprobación del 21/12/2026)

Para qué: la vista de puntos de conteo (cribado_eb.py) usa la IMD mensual de los ODS de Movilidad, que no marcan nada. El
Excel «evolución imd mensual» de Movilidad sí marca, solo para ~30 carriles representativos, los valores con «IMD
fiabilidad < 85 %» (texto rojo sobre amarillo) y las «IMD estimada» (texto verde sobre amarillo). Este script:
  1. cruza esos valores marcados (2022 en adelante) con lo que traen los ODS el mismo mes: ausente (el cribado lo trata
     como avería, bien), igual, o distinto (el ODS trae la lectura averiada y Movilidad la corrigió después);
  2. busca en TODOS los contadores de 2022-2025 meses anómalos (IMD > 0 pero muy por debajo de la mediana del propio
     contador), que son el mismo patrón en contadores sin revisión, y mide cuánto cambian las medias anuales
     contador × año (lo que usa el cribado) si se quitan.
No cambia nada de la web. Salidas: outputs/contadores_estimados.json (resumen) y outputs/contadores_estimados.csv.
"""
import json
import re
from pathlib import Path

import openpyxl
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
INT = ROOT / "data/raw/intensidades"
XLSX = sorted(INT.glob("evolucion_imd_mensual_2019-*.xlsx"), key=lambda p: p.stat().st_mtime)[-1]
MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE",
         "DICIEMBRE"]
PATRON = r"P\d+"
UMBRAL = 0.3          # mes «anómalo»: IMD > 0 y < 30 % de la mediana de su contador


def meses_ods(a):
    """IMD por contador y mes de un ODS anual; columnas detectadas por contenido, como cribado_eb.imd_anual."""
    out = []
    for nombre, h in pd.read_excel(INT / f"carril_bici_{a}.ods", engine="odf", sheet_name=None, header=None).items():
        m = [i for i, x in enumerate(MESES, 1) if x in str(nombre).upper()]
        if not m:
            continue
        es_cod = h.apply(lambda c: c.astype(str).str.strip().str.upper().str.fullmatch(PATRON).mean())
        c_cod = es_cod.idxmax()
        filas = h[h[c_cod].astype(str).str.strip().str.upper().str.fullmatch(PATRON)]
        num = filas.drop(columns=c_cod).apply(lambda c: pd.to_numeric(c, errors="coerce").notna().mean())
        c_imd = num[num > .5].index.max()
        out.append(pd.DataFrame({"cod": filas[c_cod].astype(str).str.strip().str.upper(), "a": a, "m": m[0],
                                 "imd": pd.to_numeric(filas[c_imd], errors="coerce")}))
    return pd.concat(out)


años = [a for a in range(2022, 2027) if (INT / f"carril_bici_{a}.ods").exists()]
ods = pd.concat(meses_ods(a) for a in años).dropna(subset=["imd"])

# 1. valores marcados en el Excel de Movilidad
ws = openpyxl.load_workbook(XLSX, data_only=True)["Carriles Bici Representativos"]
cab = {c: str(ws.cell(1, c).value) for c in range(3, ws.max_column + 1)}
marcados = []
for r in range(2, ws.max_row + 1):
    cod = ws.cell(r, 1).value
    if not re.fullmatch(r"\d+", str(cod).strip()):
        continue
    for c, mes in cab.items():
        x = ws.cell(r, c)
        if not re.fullmatch(r"\d{4}-\d{2}", mes) or mes < "2022" or not isinstance(x.value, (int, float)):
            continue
        if x.fill.fgColor.rgb != "FFFFFF00":
            continue
        tipo = "estimada" if x.font.color is not None and x.font.color.rgb == "FF00B050" else "fiabilidad<85"
        a, m = int(mes[:4]), int(mes[5:])
        o = ods[(ods.cod == f"P{str(cod).strip()}") & (ods.a == a) & (ods.m == m)].imd
        if a not in años:
            en = "sin ODS de ese año"
        elif o.empty or (o == 0).all():
            en = "ausente o 0 (el cribado lo trata como avería)"
        elif (abs(o - x.value) < 1).any():
            en = "igual"
        else:
            en = "distinto"
        marcados.append({"mes": mes, "contador": f"P{str(cod).strip()}", "descripcion": ws.cell(r, 2).value, "marca": tipo,
                         "imd_movilidad": round(x.value), "imd_ods": None if o.empty else round(float(o.iloc[0])),
                         "en_ods": en})
marc = pd.DataFrame(marcados)

# 2. meses anómalos en todos los contadores (años del cribado: 2022-2025)
t = ods[(ods.imd > 0) & (ods.a <= 2025)].copy()
t["ratio"] = t.imd / t.groupby("cod").imd.transform("median")
raros = t[t.ratio < UMBRAL]
base = t.groupby(["cod", "a"]).imd.mean()
limpio = t[t.ratio >= UMBRAL].groupby(["cod", "a"]).imd.mean()
cmp = pd.concat([base, limpio], axis=1, keys=["todos", "sin_anomalos"]).dropna()
cmp["cambio_pct"] = 100 * (cmp.sin_anomalos / cmp.todos - 1)

res = {
    "fichero_movilidad": str(XLSX.relative_to(ROOT)),
    "marcados_2022_en_adelante": len(marc),
    "marcados_por_situacion_en_ods": marc.en_ods.value_counts().to_dict() if len(marc) else {},
    "marcados_distintos": marc[marc.en_ods == "distinto"].to_dict("records") if len(marc) else [],
    "meses_contador_2022_2025": int(len(t)),
    "umbral_anomalo": UMBRAL,
    "meses_anomalos": int(len(raros)),
    "meses_anomalos_pct": round(100 * len(raros) / len(t), 2),
    "contadores_con_meses_anomalos": int(raros.cod.nunique()),
    "contador_año_total": int(len(cmp)),
    "contador_año_media_cambia_mas_5pct": int((cmp.cambio_pct.abs() > 5).sum()),
    "contador_año_media_cambia_mas_20pct": int((cmp.cambio_pct.abs() > 20).sum()),
    "peores": cmp.sort_values("cambio_pct", ascending=False).head(10).round(1).reset_index().to_dict("records"),
}
(ROOT / "outputs/contadores_estimados.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
pd.concat([marc.assign(origen="marcado_movilidad"),
           raros.assign(origen="mes_anomalo").rename(columns={"cod": "contador"})], ignore_index=True
          ).to_csv(ROOT / "outputs/contadores_estimados.csv", index=False)
print(json.dumps({k: v for k, v in res.items() if k not in ("peores", "marcados_distintos")}, ensure_ascii=False, indent=1))
print("distintos:", [(d["mes"], d["contador"], d["imd_movilidad"], d["imd_ods"]) for d in res["marcados_distintos"]])
print("peores contador-año:", [(p["cod"], p["a"], round(p["todos"]), round(p["sin_anomalos"]), p["cambio_pct"]) for p in res["peores"]])
