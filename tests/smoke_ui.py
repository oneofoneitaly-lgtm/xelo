"""Apre tutte le schermate (primo avvio e programma) e salva le immagini. Uso: smoke_ui.py CARTELLA"""
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from PySide6.QtCore import QEventLoop, QSettings, QTimer
from PySide6.QtWidgets import QApplication

import main
import theme

errors = []
sys.excepthook = lambda *e: (errors.append(e), traceback.print_exception(*e))
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


app = QApplication([])
app.setStyle("Fusion")
theme.load_fonts(app)
settings = QSettings("Adryh01", "Xelo")
settings.clear()
controller = main.Xelo(app)
setup = controller.window


def shot(name, ms):
    wait(ms)
    controller.window.grab().save(str(out / f"{name}.png"))


shot("1-hello", 4500)
setup.language_page()
shot("2-lingua", 2500)
setup.theme_page()
shot("3-tema", 2000)
setup.scan_page()
shot("4-pc", 9000)
assert setup.pc, "rilevamento del PC non terminato"
setup.details_page()
shot("5-dettagli", 1500)
setup.ready_page()
shot("6-pronto", 2500)
setup.complete()
shot("7-programma", 800)
for number, button in enumerate(controller.window.nav):
    button.click()
    shot(f"8-pagina{number}", 300)
controller.window.change("theme", "light")
shot("9-chiaro", 800)
# risultati finti: i bottoni di ascolto e il pannello di stato
window = controller.window
window.go(0)
window.on_event({"type": "done", "folder": str(out), "files": [
    {"label": "Voce", "path": str(out / "voce.wav")},
    {"label": "Beat", "path": str(out / "beat.wav")}]})
window.status.setText("Fatto ✓")
shot("10-risultati", 400)
for key, chosen in (("scale", 115), ("theme", "system")):
    controller.window.change(key, chosen)
    wait(800)
    shot(f"11-{key}", 200)
settings.clear()
sys.exit(1 if errors else 0)
