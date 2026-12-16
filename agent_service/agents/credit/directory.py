"""Reviewed seed directory. Inclusion is not a guarantee or product authorization."""
from urllib.parse import urlsplit
from ...core.institution_domains import institution_root
SBS="https://www.sbs.gob.pe/app/pp/empresasweb/Paginas/EmpCaptarDep.aspx"
REVIEWED="2026-12-06"
ENTITIES={
 "viabcp.com":("BCP","https://www.viabcp.com/creditos/credito-efectivo/prestamo-personal-bcp"),
 "interbank.pe":("Interbank","https://interbank.pe/creditos/prestamos/prestamo-personal"),
 "bbva.pe":("BBVA","https://www.bbva.pe/personas/productos/prestamos/personales.html"),
 "scotiabank.com.pe":("Scotiabank","https://www.scotiabank.com.pe/Personas/Prestamos/Prestamos/prestamo-clientes"),
 "mibanco.com.pe":("Mibanco","https://www.mibanco.com.pe/categoria/requisitos-consumo-personal"),
 "cajaarequipa.pe":("Caja Arequipa","https://www.cajaarequipa.pe/personas/creditos/"),
}
def identity(url):
    try:
        parsed=urlsplit(url)
        if parsed.scheme!="https" or parsed.username or parsed.password or parsed.port not in (None,443): return None
        host=(parsed.hostname or "").removeprefix("www.")
    except ValueError: return None
    host = institution_root(host)
    if host not in ENTITIES: return None
    name,product=ENTITIES[host]
    return {"name":name,"product":product,"source":SBS,"reviewed_at":REVIEWED,"scope":"LISTED_DEPOSIT_TAKING_ENTITY"}
