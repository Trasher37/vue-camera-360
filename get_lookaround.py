import sys, math, io
from PIL import Image
import pillow_heif
pillow_heif.register_heif_opener()
from streetlevel import lookaround

# position exacte de la camera (decodee du parametre _mvs du lien Apple Plans)
lat, lon = 47.195183977, 8.535393528
zoom = int(sys.argv[1]) if len(sys.argv) > 1 else 0

tile = lookaround.get_coverage_tile_by_latlon(lat, lon)
panos = tile.panos if hasattr(tile, "panos") else tile
def dist(p):
    return math.hypot(p.lat - lat, (p.lon - lon) * math.cos(math.radians(lat))) * 111000
panos = sorted(panos, key=dist)
for p in panos[:4]:
    print(f"  {p.id}  {p.date:%Y-%m-%d}  {dist(p):.1f} m")
pano = panos[0]
print("Pano choisi:", pano.id, f"{dist(pano):.1f} m")

auth = lookaround.Authenticator()
faces = [Image.open(io.BytesIO(lookaround.get_panorama_face(pano, f, zoom, auth))) for f in range(6)]
img = lookaround.to_equirectangular(faces, pano.camera_metadata)
out = f"Haldenstrasse8_Baar_360_zoom{zoom}.jpg"
img.convert("RGB").save(out, quality=95)
print("Saved", out, img.size)
