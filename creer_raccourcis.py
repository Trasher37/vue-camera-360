"""
Cree les raccourcis « Vue caméra 360 » (menu Démarrer et Bureau) qui lancent l'outil
comme une application : serveur sans console + fenetre Chrome/Edge sans barre d'adresse.

Lancer :  python creer_raccourcis.py          (ou via Installer.bat)
Retirer : python creer_raccourcis.py --retirer
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "Vue caméra 360"


def pythonw():
    exe = Path(sys.executable).with_name("pythonw.exe")
    if exe.is_file():
        return str(exe)
    return shutil.which("pythonw") or shutil.which("pyw") or sys.executable


def folders():
    ps = "[Environment]::GetFolderPath('Programs'); [Environment]::GetFolderPath('Desktop')"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                         capture_output=True, text=True, check=True).stdout.split("\n")
    return [Path(p.strip()) for p in out if p.strip()]


def ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def create(lnk):
    target = pythonw()
    args = f'"{ROOT / "serveur.py"}" --app'
    ps = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + ps_quote(lnk) + ");"
        "$s.TargetPath = " + ps_quote(target) + ";"
        "$s.Arguments = " + ps_quote(args) + ";"
        "$s.WorkingDirectory = " + ps_quote(ROOT) + ";"
        "$s.IconLocation = " + ps_quote(ROOT / "icons" / "icon.ico") + ";"
        "$s.Description = " + ps_quote(NAME) + ";"
        "$s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


if __name__ == "__main__":
    for folder in folders():
        lnk = folder / f"{NAME}.lnk"
        if "--retirer" in sys.argv:
            if lnk.exists():
                lnk.unlink()
                print(f"Retiré : {lnk}")
        else:
            create(lnk)
            print(f"Raccourci créé : {lnk}")
