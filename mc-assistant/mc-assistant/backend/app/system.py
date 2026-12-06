import psutil

def ram_info() -> dict:
    m = psutil.virtual_memory()
    return {"total_gb": round(m.total / 1e9, 1), "available_gb": round(m.available / 1e9, 1)}

def fits(model_gb: float) -> dict:
    """Estimación aproximada: tamaño del archivo x1.3 + 1 GB para contexto y sistema."""
    need = round(model_gb * 1.3 + 1.0, 1)
    info = ram_info()
    # ok: cabe con la RAM libre actual; tight: cabe si cierras otros programas; no: no cabe en este equipo
    level = "ok" if info["available_gb"] >= need else "tight" if info["total_gb"] >= need else "no"
    return {**info, "needed_gb": need, "level": level, "fits": level != "no"}
