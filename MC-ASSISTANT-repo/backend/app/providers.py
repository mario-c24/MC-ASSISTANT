"""Adaptadores de proveedores. Para agregar uno nuevo: crea una clase Provider y regístrala en PROVIDERS."""
import json, os
import httpx

class ProviderError(Exception):
    pass

def adapt(history, supports_images=False):
    """El historial se guarda en formato neutro; cada proveedor recibe solo lo que acepta.
    Hoy solo hay texto. Cuando existan adjuntos, aquí se convierten o se descartan según el modelo."""
    return [{"role": m["role"], "content": m["content"]} for m in history]

def _explain(e: Exception) -> str:
    if isinstance(e, httpx.ConnectError):
        return "No se pudo conectar con el servicio. Revisa tu internet o que el motor esté encendido."
    if isinstance(e, httpx.TimeoutException):
        return "El servicio no respondió a tiempo. Intenta de nuevo o elige otro modelo."
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        hints = {401: "La clave API no es válida o no tiene permiso.", 404: "El modelo no existe o no está disponible.",
                 429: "Se alcanzó el límite de solicitudes. Espera un momento."}
        return f"Error {code}. " + hints.get(code, "El servicio rechazó la solicitud.")
    return f"Error inesperado: {e}"

class Provider:
    id = ""; name = ""; offline = False
    async def status(self) -> dict: ...
    async def list_models(self) -> list: ...
    async def stream(self, messages, model): ...

    async def test(self, model: str) -> dict:
        """Prueba real de chat (no solo listar modelos)."""
        try:
            out = ""
            async for t in self.stream([{"role": "user", "content": "Responde solo: ok"}], model):
                out += t
                if len(out) > 20: break
            return {"ok": True, "sample": out.strip()[:40]}
        except ProviderError as e:
            return {"ok": False, "error": str(e)}

class Nvidia(Provider):
    id = "nvidia"; name = "NVIDIA API"; offline = False
    base = property(lambda s: os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"))

    def _headers(self):
        key = os.getenv("NVIDIA_API_KEY")
        if not key:
            raise ProviderError("Falta NVIDIA_API_KEY. Agrégala en el archivo .env y reinicia la app.")
        return {"Authorization": f"Bearer {key}"}

    async def status(self):
        return {"id": self.id, "name": self.name, "offline": False,
                "configured": bool(os.getenv("NVIDIA_API_KEY"))}

    async def list_models(self):
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                r = await c.get(f"{self.base}/models", headers=self._headers())
                r.raise_for_status()
                return sorted(m["id"] for m in r.json().get("data", []))
        except httpx.HTTPError as e:
            raise ProviderError(_explain(e))

    async def stream(self, messages, model):
        if not model:
            raise ProviderError("Elige un modelo de NVIDIA (escribe su id, por ejemplo el que ves en build.nvidia.com).")
        body = {"model": model, "messages": messages, "stream": True, "max_tokens": 1024}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60, connect=10)) as c:
                async with c.stream("POST", f"{self.base}/chat/completions", json=body, headers=self._headers()) as r:
                    r.raise_for_status()
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"): continue
                        data = line[5:].strip()
                        if data == "[DONE]": break
                        try:
                            delta = json.loads(data)["choices"][0]["delta"].get("content")
                        except (KeyError, IndexError, json.JSONDecodeError):
                            continue
                        if delta: yield delta
        except httpx.HTTPError as e:
            raise ProviderError(_explain(e))

class Ollama(Provider):
    id = "ollama"; name = "Modelo local (Ollama)"; offline = True
    base = property(lambda s: os.getenv("OLLAMA_URL", "http://localhost:11434"))

    async def status(self):
        try:
            async with httpx.AsyncClient(timeout=2) as c:
                (await c.get(f"{self.base}/api/tags")).raise_for_status()
            return {"id": self.id, "name": self.name, "offline": True, "configured": True, "running": True}
        except httpx.HTTPError:
            return {"id": self.id, "name": self.name, "offline": True, "configured": False, "running": False}

    async def list_models(self):
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.get(f"{self.base}/api/tags"); r.raise_for_status()
                return [m["name"] for m in r.json().get("models", [])]
        except httpx.HTTPError:
            raise ProviderError("Ollama no está activo. Instálalo desde ollama.com y ábrelo.")

    async def stream(self, messages, model):
        if not model:
            raise ProviderError("Elige un modelo local instalado.")
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=5)) as c:
                async with c.stream("POST", f"{self.base}/api/chat",
                                    json={"model": model, "messages": messages, "stream": True}) as r:
                    r.raise_for_status()
                    async for line in r.aiter_lines():
                        if not line: continue
                        d = json.loads(line)
                        if d.get("message", {}).get("content"): yield d["message"]["content"]
                        if d.get("done"): break
        except httpx.HTTPError as e:
            raise ProviderError(_explain(e))

PROVIDERS = {p.id: p for p in (Nvidia(), Ollama())}

async def pick_auto():
    """Auto: NVIDIA si hay clave e internet; si no, el modelo local."""
    nv = PROVIDERS["nvidia"]
    if (await nv.status())["configured"]:
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                await c.get(f"{nv.base}/models", headers=nv._headers())
            return "nvidia"
        except (httpx.HTTPError, ProviderError):
            pass
    return "ollama"
