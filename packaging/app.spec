# PyInstaller recipe: one folder with two programs that share their libraries.
#   SkillReceipts.exe    the app window
#   skill-receipts.exe   the scraper and builder for the command line
from pathlib import Path

ROOT = Path(SPECPATH).parent
SOURCE = ROOT / "src"

shared = dict(
    pathex=[str(SOURCE)],
    datas=[(str(ROOT / "site"), "site"), (str(SOURCE / "skill_receipts" / "data"), "skill_receipts/data")],
    hiddenimports=["skill_receipts.build", "skill_receipts.crawl", "skill_receipts.server", "skill_receipts.desktop"],
    excludes=["tkinter", "PIL", "playwright", "pytest", "PyInstaller", "setuptools", "pip"],
)
window = Analysis([str(ROOT / "packaging" / "window.py")], **shared)
console = Analysis([str(ROOT / "packaging" / "console.py")], **shared)

icon = str(ROOT / "packaging" / "app.ico")
details = str(ROOT / "packaging" / "version.txt")
window_exe = EXE(PYZ(window.pure), window.scripts, exclude_binaries=True, name="SkillReceipts", console=False, icon=icon, version=details, upx=False)
console_exe = EXE(PYZ(console.pure), console.scripts, exclude_binaries=True, name="skill-receipts", console=True, icon=icon, version=details, upx=False)
COLLECT(window_exe, console_exe, window.binaries, window.datas, console.binaries, console.datas, name="SkillReceipts", upx=False)
