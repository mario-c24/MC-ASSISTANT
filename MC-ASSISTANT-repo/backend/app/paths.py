import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
# BUNDLE: recursos de solo lectura (interfaz, catálogo). USER: datos que el usuario puede escribir.
BUNDLE = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parents[2]
USER = Path(sys.executable).resolve().parent if FROZEN else BUNDLE
