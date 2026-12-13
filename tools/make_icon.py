"""Genera el logo de Repro: un CD girando, con brillo tornasolado, sobre un cuadrado grafito.

Uso:  .venv\\Scripts\\python tools\\make_icon.py
Crea  app/static/icon.png (512 px), app/static/icon.ico (16–256 px) y app/static/disc.png (solo el disco).
"""

from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parent.parent / "app" / "static"
S = 1024  # se dibuja grande y se reduce: bordes suaves


def smooth(edge: np.ndarray, width: float) -> np.ndarray:
    """0→1 suave en un borde (antialiasing)."""
    return np.clip(edge / width + 0.5, 0, 1)


def hsv_to_rgb(h, s, v):
    i = np.floor(h * 6) % 6
    f = h * 6 - np.floor(h * 6)
    p, q, t = v * (1 - s), v * (1 - f * s), v * (1 - (1 - f) * s)
    r = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [v, q, p, p, t, v])
    g = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [t, v, v, q, p, p])
    b = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [p, p, t, v, v, q])
    return np.stack([r, g, b], -1)


def render() -> Image.Image:
    y, x = np.mgrid[0:S, 0:S].astype(np.float32) / S
    aa = 1.5 / S

    # --- fondo: cuadrado redondeado grafito con degradado vertical
    m, rad = 0.04, 0.22
    qx = np.maximum(np.abs(x - 0.5) - (0.5 - m - rad), 0)
    qy = np.maximum(np.abs(y - 0.5) - (0.5 - m - rad), 0)
    sq = smooth(rad - np.hypot(qx, qy), aa)
    top, bottom = np.array([0.17, 0.17, 0.21]), np.array([0.06, 0.06, 0.08])
    bg = top + (bottom - top) * y[..., None]

    # --- CD
    cx, cy, R = 0.5, 0.5, 0.36
    dx, dy = x - cx, y - cy
    r = np.hypot(dx, dy) / R
    th = np.arctan2(dy, dx)

    silver = 0.78 + 0.10 * (1 - r)  # algo más claro hacia el centro
    base = np.repeat(silver[..., None], 3, -1) * np.array([0.93, 0.95, 1.0])

    # Efecto de giro: el brillo tornasolado se "arrastra" en el sentido del giro (horario),
    # como en una foto de un disco en marcha. Se promedian copias rotadas que se desvanecen.
    def light(angle):
        w = np.clip(np.cos(2 * (angle + 0.65)), 0, 1)
        return w ** 2.2, w ** 40

    steps = np.arange(28)
    weights = np.exp(-steps / 7.0)
    weights /= weights.sum()
    wedge = np.zeros_like(r)
    spec = np.zeros_like(r)
    for k, wt in zip(steps, weights):
        a, b = light(th + k * 0.045)  # copias cada vez más atrás en el giro
        wedge += wt * a
        spec += wt * b
    wedge = np.clip(wedge * 1.35, 0, 1)
    hue = (r * 0.9 + th / (2 * np.pi) * 0.35 + 0.55) % 1.0
    rainbow = hsv_to_rgb(hue, 0.55 * np.ones_like(hue), np.ones_like(hue))
    disc = base * (1 - 0.75 * wedge[..., None]) + rainbow * (0.75 * wedge[..., None])
    disc += (spec * 0.9 * (r > 0.45))[..., None]

    # Estelas de velocidad: arcos finos que se desvanecen detrás del brillo.
    for ring, start, length in ((0.62, 0.35, 1.3), (0.80, 3.5, 1.5), (0.93, 0.9, 1.0)):
        along = (th - start) % (2 * np.pi)  # 0 = cabeza del arco
        tail = np.where(along < length, 1 - along / length, 0) ** 1.6
        band = np.exp(-((r - ring) ** 2) / 0.00012)
        disc += (band * tail * 0.32)[..., None]

    # Surcos muy sutiles.
    disc *= (0.993 + 0.007 * np.sin(r * 260))[..., None]

    # anillo transparente interior y agujero
    clear = (r > 0.30) & (r < 0.42)
    disc[clear] = disc[clear] * 0.55 + np.array([0.55, 0.58, 0.64]) * 0.45
    disc_mask = smooth(1 - r, aa / R) * smooth(r - 0.155, aa / R)
    hub_edge = np.exp(-((r - 0.42) ** 2) / 0.0004) * 0.25  # borde del sello central
    disc -= hub_edge[..., None]
    rim = np.exp(-((r - 0.995) ** 2) / 0.00015) * 0.25     # canto exterior
    disc -= rim[..., None]

    # sombra suave bajo el CD
    shadow = np.exp(-((np.hypot(dx, dy - 0.012) / R - 1.0).clip(0) ** 2) / 0.004) * 0.45 * (r >= 1)
    img = bg * (1 - shadow[..., None])
    img = img * (1 - disc_mask[..., None]) + np.clip(disc, 0, 1) * disc_mask[..., None]

    rgba = np.dstack([np.clip(img, 0, 1), sq]) * 255
    return Image.fromarray(rgba.astype(np.uint8), "RGBA")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    big = render()
    big.resize((512, 512), Image.LANCZOS).save(OUT / "icon.png")
    big.resize((256, 256), Image.LANCZOS).save(
        OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    )
    # Solo el disco, sin fondo, para la animación de giro dentro de la app.
    disc_only = big.crop((int(S * 0.13), int(S * 0.13), int(S * 0.87), int(S * 0.87)))
    disc_only = disc_only.resize((512, 512), Image.LANCZOS)
    disc_only.putalpha(_disc_alpha(512))
    disc_only.save(OUT / "disc.png")
    print("Escrito:", OUT / "icon.png", OUT / "icon.ico", OUT / "disc.png")


def _disc_alpha(n: int) -> Image.Image:
    """Máscara del CD (círculo con agujero) para recortar disc.png."""
    y, x = np.mgrid[0:n, 0:n].astype(np.float32) / n
    rr = np.hypot(x - 0.5, y - 0.5) / (0.36 / 0.74)
    a = smooth(1 - rr, 2.0 / n / 0.486) * smooth(rr - 0.155, 2.0 / n / 0.486)
    return Image.fromarray((a * 255).astype(np.uint8), "L")


if __name__ == "__main__":
    main()
