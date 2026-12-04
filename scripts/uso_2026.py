"""Uso del carril bici en 2026 frente a 2025 (pendiente 128a): control de exposición mientras no haya siniestros de 2026.

Para qué: cuando el portal publique los siniestros de 2026, el juicio del indicador 3.2.2 (meta.py) dirá si bajan o suben;
esta comparación dice si, a la vez, ha cambiado el uso medido del carril bici. No entra en el cribado ni en la web: los
contadores de 2026 no tienen siniestros con los que emparejarse.

Método: IMD de laborables por contador y mes de los ODS de Movilidad (una hoja por mes; código en mayúscula, sin distinguir
cómo lo escribe la hoja: «p2821» = «P2821»; los meses a 0 se tratan como avería, como en cribado_eb.py). Se comparan solo
los pares contador × mes con dato los dos años, en los meses que tenga el último fichero (enero-octubre de 2026); entra el
contador con al menos MIN_MESES meses comunes. Índice = suma de las medias de 2026 / suma de las de 2025 (pesa cada contador
por su uso); también la mediana del cambio por contador. IC 95 % por bootstrap de contadores (scipy.stats.bootstrap, BCa,
emparejado). Los contadores cercanos (dos sentidos de una vía) no son independientes: el IC es algo optimista.
Referencia: la misma comparación 2024 → 2025 en los mismos meses, para ver si el cambio es de un orden habitual.

Salidas: outputs/uso_2026.json (resumen) y outputs/uso_2026.csv (por contador).
"""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
INT = ROOT / "data/raw/intensidades"
NUEVO, BASE, REF = 2026, 2025, 2024
MIN_MESES = 6
N_BOOT = 9999
MESES = {m: i + 1 for i, m in enumerate(["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO",
                                          "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"])}


def fichero(a):
    """El ODS del año: en data/raw/intensidades/ o, si aún no está integrado, en 2026_sin_integrar/."""
    for p in (INT / f"carril_bici_{a}.ods", INT / f"{a}_sin_integrar/carril_bici_{a}.ods"):
        if p.exists():
            return p
    raise FileNotFoundError(f"carril_bici_{a}.ods")


def mes_de(nombre):
    n = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().upper()
    m = [v for k, v in MESES.items() if re.search(rf"(^|_){k}(_|$)", n.replace("__", "_"))]
    assert len(m) == 1, nombre
    return m[0]


@lru_cache
def imd_mensual(a):
    """(cod, mes, imd) de un año; código en mayúscula, columna del código e IMD detectadas por contenido (como cribado_eb.py)."""
    filas = []
    for nom, h in pd.read_excel(fichero(a), engine="odf", sheet_name=None, header=None).items():
        cod = h.apply(lambda c: c.astype(str).str.strip().str.upper().str.fullmatch(r"P\d+").mean()).idxmax()
        f = h[h[cod].astype(str).str.strip().str.upper().str.fullmatch(r"P\d+")]
        num = f.drop(columns=cod).apply(lambda c: pd.to_numeric(c, errors="coerce").notna().mean())
        filas.append(pd.DataFrame({"cod": f[cod].astype(str).str.strip().str.upper(), "mes": mes_de(nom),
                                   "imd": pd.to_numeric(f[num[num > .5].index.max()], errors="coerce")}))
    d = pd.concat(filas)
    d = d[d.imd > 0]
    return d.groupby(["cod", "mes"]).imd.mean()           # códigos repetidos en una hoja: la media


def comparar(a, b, meses):
    """Contadores con >= MIN_MESES meses comunes (de `meses`) con dato en a y b: media por año, índice y bootstrap."""
    x = pd.concat({a: imd_mensual(a), b: imd_mensual(b)}, axis=1).dropna()
    x = x[x.index.get_level_values("mes").isin(meses)]
    n_mes = x.groupby(level="cod").size()
    x = x[x.index.get_level_values("cod").isin(n_mes[n_mes >= MIN_MESES].index)]
    c = x.groupby(level="cod").mean().assign(meses=n_mes)
    c["cambio"] = c[b] / c[a] - 1
    ya, yb = c[a].to_numpy(), c[b].to_numpy()
    rng = np.random.default_rng(20261204)
    ic_ind = stats.bootstrap((yb, ya), lambda u, v, axis=-1: u.sum(axis) / v.sum(axis), paired=True, vectorized=True,
                             n_resamples=N_BOOT, method="BCa", random_state=rng).confidence_interval
    ic_med = stats.bootstrap((c.cambio.to_numpy(),), np.median, n_resamples=N_BOOT, method="BCa",
                             random_state=rng).confidence_interval
    # por mes, con los mismos contadores (índice de la suma)
    pm = x.groupby(level="mes").agg(**{"n": (a, "size"), "ia": (a, "sum"), "ib": (b, "sum")})
    r = lambda v: round(float(v), 4)
    return c, {
        "de": a, "a": b, "meses": sorted(int(m) for m in meses), "n_contadores": int(len(c)),
        "n_pares_contador_mes": int(len(x)),
        "indice": r(yb.sum() / ya.sum()), "cambio_pct": round(100 * (yb.sum() / ya.sum() - 1), 1),
        "ic95_cambio_pct": [round(100 * (float(ic_ind.low) - 1), 1), round(100 * (float(ic_ind.high) - 1), 1)],
        "mediana_cambio_contador_pct": round(100 * float(c.cambio.median()), 1),
        "ic95_mediana_pct": [round(100 * float(ic_med.low), 1), round(100 * float(ic_med.high), 1)],
        "contadores_que_suben": int((c.cambio > 0).sum()),
        "imd_media": {str(a): round(float(ya.mean())), str(b): round(float(yb.mean()))},
        "por_mes_cambio_pct": {int(m): round(100 * float(v.ib / v.ia - 1), 1) for m, v in pm.iterrows()},
        "por_mes_n": {int(m): int(v.n) for m, v in pm.iterrows()},
    }


meses_nuevo = sorted(imd_mensual(NUEVO).index.get_level_values("mes").unique())
c, res = comparar(BASE, NUEVO, meses_nuevo)
_, ref = comparar(REF, BASE, meses_nuevo)
total = {a: int(imd_mensual(a).index.get_level_values("cod").nunique()) for a in (BASE, NUEVO)}
fuera = {"solo_2025": sorted(set(imd_mensual(BASE).index.get_level_values("cod")) - set(imd_mensual(NUEVO).index.get_level_values("cod"))),
         "solo_2026": sorted(set(imd_mensual(NUEVO).index.get_level_values("cod")) - set(imd_mensual(BASE).index.get_level_values("cod")))}
out = {"fichero_2026": str(fichero(NUEVO).relative_to(ROOT)), "min_meses_comunes": MIN_MESES, "n_boot": N_BOOT,
       "contadores_con_dato": total, "solo_un_año": {k: len(v) for k, v in fuera.items()}, "ejemplos_solo_un_año": {k: v[:8] for k, v in fuera.items()},
       "comparacion": res, "referencia_2024_2025": ref,
       "nota": ("IMD de laborables del carril bici (no separa bici y patinete). Índice = suma 2026 / suma 2025 en los mismos "
                "contadores y meses; IC 95 % por bootstrap de contadores (BCa). Los contadores vecinos no son independientes.")}
(ROOT / "outputs").mkdir(exist_ok=True)
(ROOT / "outputs/uso_2026.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
c.rename(columns={BASE: f"imd_{BASE}", NUEVO: f"imd_{NUEVO}"}).round({f"imd_{BASE}": 1, f"imd_{NUEVO}": 1, "cambio": 4}) \
 .sort_values("cambio").to_csv(ROOT / "outputs/uso_2026.csv")
print(json.dumps({k: out[k] for k in ("contadores_con_dato", "solo_un_año")}, ensure_ascii=False))
for k in ("comparacion", "referencia_2024_2025"):
    v = out[k]
    print(f"{v['de']}→{v['a']} meses {v['meses'][0]}-{v['meses'][-1]}: {v['n_contadores']} contadores, cambio {v['cambio_pct']} % "
          f"(IC95 {v['ic95_cambio_pct']}), mediana {v['mediana_cambio_contador_pct']} % (IC95 {v['ic95_mediana_pct']}), "
          f"suben {v['contadores_que_suben']}; por mes {v['por_mes_cambio_pct']}")
