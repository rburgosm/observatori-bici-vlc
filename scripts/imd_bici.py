"""IMD de laborables del carril bici por contador, con las lecturas de avería fuera (módulo común).

Lo usan cribado_eb.py (exposición de cada punto de conteo), exportar_web.py (qué contadores tiene cada punto) y
contadores_estimados.py (la comprobación). Así los tres ven los mismos meses.

Lectura: los ODS de Movilidad (una hoja por mes; el formato cambia entre hojas: columnas desplazadas, sin «Sentido»), con
las columnas detectadas por contenido. Un mes es avería y no entra:
  - si la IMD es 0 o falta (como hasta ahora);
  - si es una lectura anómala: IMD > 0 pero por debajo del UMBRAL (30 %) de la mediana mensual del propio contador en los
    años que se piden. Son averías parciales: Movilidad corrige algunas en su Excel de evolución, pero los ODS no las
    marcan (p. ej., P1444 en octubre de 2023: 38 bicis al día frente a unas 2.200 estimadas). Decisión del 21/12/2026,
    después de scripts/contadores_estimados.py; detalle en las notas internas de trabajo.
"""
from pathlib import Path

import pandas as pd

UMBRAL = 0.3
MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE",
         "DICIEMBRE"]


def meses_ods(path, patron=r"P\d+"):
    """Filas cod, m, imd (una por contador y hoja mensual) de un ODS anual de Movilidad."""
    partes = []
    for nombre, h in pd.read_excel(path, engine="odf", sheet_name=None, header=None).items():
        m = [i for i, x in enumerate(MESES, 1) if x in str(nombre).upper()]
        es_cod = h.apply(lambda c: c.astype(str).str.strip().str.upper().str.fullmatch(patron).mean())
        c_cod = es_cod.idxmax()
        filas = h[h[c_cod].astype(str).str.strip().str.upper().str.fullmatch(patron)]
        num = filas.drop(columns=c_cod).apply(lambda c: pd.to_numeric(c, errors="coerce").notna().mean())
        c_imd = num[num > .5].index.max()                  # la columna numérica más a la derecha
        partes.append(pd.DataFrame({"cod": filas[c_cod].astype(str).str.strip().str.upper(), "m": m[0] if m else None,
                                    "imd": pd.to_numeric(filas[c_imd], errors="coerce")}))
    return pd.concat(partes)


def meses_bici(dir_int, años):
    """Todos los meses con IMD > 0 de los años pedidos, con la marca `anomalo` (por debajo del UMBRAL de la mediana del
    contador en esos años)."""
    d = pd.concat(meses_ods(Path(dir_int) / f"carril_bici_{a}.ods").assign(a=a) for a in años)
    d = d[d.imd > 0].copy()
    d["ratio"] = d.imd / d.groupby("cod").imd.transform("median")
    d["anomalo"] = d.ratio < UMBRAL
    return d


def imd_bici_anual(dir_int, años):
    """{año: DataFrame indexado por código con la media (`mean`) y el número de meses válidos (`size`)}, sin averías."""
    d = meses_bici(dir_int, años)
    d = d[~d.anomalo]
    return {a: d[d.a == a].groupby("cod").imd.agg(["mean", "size"]) for a in años}
