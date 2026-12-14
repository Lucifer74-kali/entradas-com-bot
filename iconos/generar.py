"""Genera los iconos de EntradasCom (logotipo de entradas.com) a partir de iconos/logo512.png.b64.

  python iconos/generar.py android   -> android/app/src/main/res/mipmap-*/ic_launcher(_foreground).png
  python iconos/generar.py windows   -> windows/EntradasCom/EntradasCom.ico

Lo ejecutan los workflows de GitHub antes de compilar (el logotipo va en texto base64 para guardarlo en el repositorio).
"""
import base64
import io
import sys
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
AZUL = (31, 39, 103)
logo = Image.open(io.BytesIO(base64.b64decode((RAIZ / "iconos" / "logo512.png.b64").read_text()))).convert("RGB")


def con_margen(tam, escala):
    """El logotipo (cuadrado, con su fondo azul) reducido a «escala» y centrado en un cuadrado azul de lado «tam»."""
    c = Image.new("RGB", (tam, tam), AZUL)
    lado = round(tam * escala)
    c.paste(logo.resize((lado, lado), Image.LANCZOS), ((tam - lado) // 2, (tam - lado) // 2))
    return c


def android():
    for d, s in {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}.items():
        carpeta = RAIZ / "android/app/src/main/res" / f"mipmap-{d}"
        carpeta.mkdir(parents=True, exist_ok=True)
        logo.resize((s, s), Image.LANCZOS).save(carpeta / "ic_launcher.png")
        # Icono adaptativo: 108 dp con la zona segura en el centro
        con_margen(round(s * 108 / 48), 0.72).save(carpeta / "ic_launcher_foreground.png")


def windows():
    destino = RAIZ / "windows/EntradasCom/EntradasCom.ico"
    logo.resize((256, 256), Image.LANCZOS).save(destino, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                                                (128, 128), (256, 256)])


if __name__ == "__main__":
    for que in sys.argv[1:] or ["android", "windows"]:
        {"android": android, "windows": windows}[que]()
        print("Iconos generados:", que)
