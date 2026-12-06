# Uso: pyinstaller MC-Assistant.spec --noconfirm
from PyInstaller.utils.hooks import collect_submodules

a = Analysis(
    ["launcher.py"],
    pathex=["."],
    datas=[("frontend", "frontend"), ("backend/app/catalog.json", "backend/app")],
    hiddenimports=collect_submodules("uvicorn") + ["multipart", "python_multipart"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="MC-Assistant", console=True, upx=False)
