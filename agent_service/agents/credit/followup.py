"""Grounded follow-up; no external calls or personal data submission."""
import re
from .directory import identity
def answer(job,question):
    q=question.lower()
    if re.search(r"\b(?:dni|clave|contraseña|tarjeta)\b|\d{8,}|@",q):
        return "No compartas identificadores ni credenciales. Pregunta por montos, tasas o condiciones."
    rows=job.get("result",{}).get("results",[])
    matches=[r for r in rows if r.get("matched_range") and r.get("status")!="ERROR"]
    if re.search(r"aprueb|aproba|segur|garant|prest[aá]n",q):
        return "No podemos confirmar aprobación. Cada entidad evalúa ingresos, historial y requisitos. Los rangos publicados solo indican alternativas para consultar."
    if re.search(r"tasa|tcea|tea|barat|costo|inter[eé]s",q):
        rates=[(r["bank"],e["text"],e["source"]) for r in matches for e in r.get("public_evidence",[]) if e.get("kind")=="rate"]
        if not rates: return "No hay tasas verificadas suficientes para comparar. Solicita cotizaciones con el mismo monto y plazo, y compara la TCEA y el costo total."
        return "Hay tasas publicadas, pero no necesariamente para el mismo producto o perfil. Revisa las fuentes y compara cotizaciones equivalentes: "+ "; ".join(f"{n}: {t} ({u})" for n,t,u in rates[:3])
    if re.search(r"plazo|cuota|mes",q):
        return "Usa el simulador con una TEA y plazo de tu cotización. No podemos deducir una cuota real a partir de un monto máximo publicado."
    if re.search(r"mejor|opci[oó]n|coincid|entidad|banco",q):
        names=list(dict.fromkeys(r["bank"] for r in matches if identity(r["url"])))
        return ("Entidades del directorio inicial con rangos compatibles: "+", ".join(names[:8])+". Confirma costos y requisitos." if names else "No hay coincidencias suficientes en el directorio inicial. Revisa las referencias con cautela.")
    return "Puedo explicar coincidencias, tasas, plazos y aprobación de esta búsqueda. Para cambiar el monto, inicia otra búsqueda."
