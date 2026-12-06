"""Punto de entrada del ejecutable: inicia el servidor local y abre el navegador."""
import threading, time, webbrowser
import uvicorn
from backend.app.main import app

URL = "http://127.0.0.1:8000"

def _open():
    time.sleep(1.5)
    webbrowser.open(URL)

if __name__ == "__main__":
    print("MC Assistant en", URL, "- cierra esta ventana para apagarlo.")
    threading.Thread(target=_open, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
