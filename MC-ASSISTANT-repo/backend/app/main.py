import json, re, shutil, subprocess
from pathlib import Path
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from .paths import BUNDLE, USER  # noqa: E402
load_dotenv(USER / ".env")

from . import db, system  # noqa: E402
from .providers import PROVIDERS, ProviderError, adapt, pick_auto  # noqa: E402

MODELS = USER / "models"; MODELS.mkdir(exist_ok=True)
CATALOG = json.loads((Path(__file__).parent / "catalog.json").read_text(encoding="utf-8"))
MAX_GGUF_GB = 20

from . import business  # noqa: E402

app = FastAPI(title="MC Assistant")
db.init()
app.include_router(business.router)

def _provider(pid):
    if pid not in PROVIDERS: raise HTTPException(404, "Proveedor desconocido")
    return PROVIDERS[pid]

@app.get("/api/system")
def sys_info(): return system.ram_info()

@app.get("/api/providers")
async def providers(): return [await p.status() for p in PROVIDERS.values()]

@app.get("/api/providers/{pid}/models")
async def provider_models(pid: str):
    try: return await _provider(pid).list_models()
    except ProviderError as e: raise HTTPException(502, str(e))

class TestIn(BaseModel):
    model: str = ""

@app.post("/api/providers/{pid}/test")
async def test_provider(pid: str, body: TestIn): return await _provider(pid).test(body.model)

# ---------- Modelos locales ----------
@app.get("/api/models/files")
def model_files():
    return [{"file": f.name, "size_gb": round(f.stat().st_size / 1e9, 2)} for f in MODELS.glob("*.gguf")]

@app.post("/api/models/import")
async def import_model(file: UploadFile):
    name = Path(file.filename or "").name
    if not name.lower().endswith(".gguf"): raise HTTPException(400, "Solo se aceptan archivos .gguf")
    dest, size = MODELS / name, 0
    with open(dest, "wb") as f:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > MAX_GGUF_GB * 1e9:
                f.close(); dest.unlink(missing_ok=True); raise HTTPException(400, f"El archivo supera {MAX_GGUF_GB} GB")
            f.write(chunk)
    with open(dest, "rb") as f: magic = f.read(4)
    if magic != b"GGUF":
        dest.unlink(missing_ok=True); raise HTTPException(400, "El archivo no es un GGUF válido")
    return {"file": name, "size_gb": round(size / 1e9, 2), **system.fits(size / 1e9)}

class RegisterIn(BaseModel):
    file: str

@app.post("/api/models/register")
def register_model(body: RegisterIn):
    """Registra un .gguf importado en Ollama para poder usarlo."""
    path = MODELS / Path(body.file).name
    if not path.exists(): raise HTTPException(404, "Archivo no encontrado en models/")
    if not shutil.which("ollama"): raise HTTPException(400, "Ollama no está instalado. Descárgalo desde ollama.com")
    fit = system.fits(path.stat().st_size / 1e9)
    if not fit["fits"]:
        raise HTTPException(400, f"Este equipo tiene {fit['total_gb']} GB de RAM y el modelo necesita ~{fit['needed_gb']} GB")
    tag = re.sub(r"[^a-z0-9._-]", "-", path.stem.lower())
    mf = MODELS / f"{tag}.Modelfile"
    mf.write_text(f"FROM {path.resolve()}\n", encoding="utf-8")
    r = subprocess.run(["ollama", "create", tag, "-f", str(mf)], capture_output=True, text=True)
    if r.returncode: raise HTTPException(500, f"Ollama no pudo registrarlo: {r.stderr[-300:]}")
    return {"registered_as": tag}

@app.get("/api/catalog")
def catalog(): return [{**m, "fit": system.fits(m["estimated_gb"])} for m in CATALOG]

class PullIn(BaseModel):
    id: str

@app.post("/api/catalog/pull")
async def pull(body: PullIn):
    """Descarga SOLO cuando el usuario lo pide explícitamente."""
    item = next((m for m in CATALOG if m["id"] == body.id), None)
    if not item: raise HTTPException(404, "Modelo no está en el catálogo")
    if not system.fits(item["estimated_gb"])["fits"]:
        raise HTTPException(400, "La RAM total de este equipo no alcanza para este modelo")
    try:
        async with httpx.AsyncClient(timeout=None) as c:
            r = await c.post(f"{PROVIDERS['ollama'].base}/api/pull", json={"name": item["ollama_tag"], "stream": False})
            r.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(502, "No se pudo descargar. ¿Ollama está abierto y hay internet?")
    return {"installed_as": item["ollama_tag"]}

# ---------- Chat ----------
class ChatIn(BaseModel):
    conversation_id: int | None = None
    provider: str = "auto"
    model: str = ""
    message: str

def _sse(obj): return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"

@app.post("/api/chat")
async def chat(body: ChatIn):
    text = body.message.strip()
    if not text: raise HTTPException(400, "Mensaje vacío")
    pid = await pick_auto() if body.provider == "auto" else body.provider
    prov = _provider(pid)
    conv = body.conversation_id or db.new_conv(text[:40])
    db.add(conv, "user", text)
    messages = adapt(db.history(conv))

    async def gen():
        yield _sse({"conversation_id": conv, "provider": pid})
        out = []
        try:
            async for t in prov.stream(messages, body.model):
                out.append(t); yield _sse({"delta": t})
        except ProviderError as e:
            yield _sse({"error": str(e)})
        if out: db.add(conv, "assistant", "".join(out), pid, body.model)
        yield _sse({"done": True})
    return StreamingResponse(gen(), media_type="text/event-stream")

@app.get("/api/conversations")
def conversations(): return db.conversations()

@app.get("/api/conversations/{cid}")
def conversation(cid: int): return db.history(cid)

@app.get("/")
def index(): return FileResponse(BUNDLE / "frontend" / "index.html")
