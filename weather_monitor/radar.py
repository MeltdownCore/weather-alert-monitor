"""Radar map rendering: NASA GIBS base tiles + RainViewer radar tiles."""
from __future__ import annotations

import io
import math
import threading
import time
from collections import OrderedDict

from PIL import Image, ImageEnhance

from . import api, config

TILE = 256
_max_lat = 85.05112878
_mem_cache: "OrderedDict[tuple, Image.Image]" = OrderedDict()
_mem_lock = threading.Lock()
_MEM_LIMIT = 320

GIBS = ("https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/"
        "BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg")
GIBS_MAX_ZOOM = 8
RADAR_SCHEME = "4"      # The Weather Channel style palette
RADAR_OPTIONS = "1_0"   # smooth tiles, rain palette (no snow tint)


# ---------------------------------------------------------------- projection
def lonlat_to_world(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    lat = max(-_max_lat, min(_max_lat, lat))
    n = TILE * (2 ** zoom)
    x = (lon + 180.0) / 360.0 * n
    sin_lat = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + sin_lat) / (1 - sin_lat)) / (4 * math.pi)) * n
    return x, y


def world_to_lonlat(x: float, y: float, zoom: int) -> tuple[float, float]:
    n = TILE * (2 ** zoom)
    lon = x / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1 - 2 * y / n)))
    return math.degrees(lat_rad), lon


def latlon_to_view_xy(center_lat: float, center_lon: float, zoom: int,
                      width: int, height: int, lat: float, lon: float) -> tuple[float, float]:
    """Return the canvas pixel of a coordinate for a centered map view."""
    zoom = max(1, min(max_zoom(), int(zoom)))
    cx, cy = lonlat_to_world(center_lat, center_lon, zoom)
    x, y = lonlat_to_world(lat, lon, zoom)
    return width / 2.0 + (x - cx), height / 2.0 + (y - cy)


def view_to_latlon(center_lat: float, center_lon: float, zoom: int,
                   width: int, height: int, px: float, py: float) -> tuple[float, float]:
    """Return (lat, lon) for a pixel in a centered map view."""
    zoom = max(1, min(max_zoom(), int(zoom)))
    cx, cy = lonlat_to_world(center_lat, center_lon, zoom)
    lat, lon = world_to_lonlat(cx + (px - width / 2.0), cy + (py - height / 2.0), zoom)
    return max(-85.0, min(85.0, float(lat))), float(lon)


def tiles_for_view(lat, lon, width, height, zoom):
    cx, cy = lonlat_to_world(lat, lon, zoom)
    left, top = cx - width / 2, cy - height / 2
    x0, y0 = int(math.floor(left / TILE)), int(math.floor(top / TILE))
    x1, y1 = int(math.floor((left + width - 1) / TILE)), int(math.floor((top + height - 1) / TILE))
    return left, top, range(x0, x1 + 1), range(y0, y1 + 1)


def max_zoom() -> int:
    return 10


# ---------------------------------------------------------------- tile fetch
def _cache_file(kind: str, zoom: int, x: int, y: int, ext: str, tag: str = "") -> "config.Path":
    from pathlib import Path
    folder = config.TILE_DIR / kind / (tag or "base")
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{zoom}_{x}_{y}.{ext}"


def _load_tile(url: str, kind: str, zoom: int, x: int, y: int, ext: str, tag: str = "") -> Image.Image | None:
    key = (kind, tag, zoom, x, y)
    with _mem_lock:
        if key in _mem_cache:
            _mem_cache.move_to_end(key)
            return _mem_cache[key].copy()
    path = _cache_file(kind, zoom, x, y, ext, tag)
    data = None
    if path.exists() and (time.time() - path.stat().st_mtime) < 3 * 3600:
        try:
            data = path.read_bytes()
        except OSError:
            data = None
    if data is None:
        try:
            data = api.fetch_bytes(url, timeout=12)
            path.write_bytes(data)
        except Exception:
            if path.exists():
                try:
                    data = path.read_bytes()
                except OSError:
                    data = None
    if not data:
        return None
    try:
        img = Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        return None
    with _mem_lock:
        _mem_cache[key] = img.copy()
        while len(_mem_cache) > _MEM_LIMIT:
            _mem_cache.popitem(last=False)
    return img


def _base_tile(zoom: int, x: int, y: int) -> Image.Image | None:
    z = min(zoom, GIBS_MAX_ZOOM)
    limit = 2 ** z
    if not (0 <= y < limit):
        return None
    tx = x % limit
    return _load_tile(GIBS.format(z=z, x=tx, y=y), "base", z, tx, y, "jpeg")


def _radar_tile(host: str, path: str, zoom: int, x: int, y: int) -> Image.Image | None:
    z = min(zoom, max_zoom())
    limit = 2 ** z
    if not (0 <= y < limit):
        return None
    tx = x % limit
    tag = path.strip("/").split("/")[-1] + f"_{RADAR_SCHEME}{RADAR_OPTIONS}"
    url = f"{host}{path}/{TILE}/{z}/{tx}/{y}/{RADAR_SCHEME}/{RADAR_OPTIONS}.png"
    return _load_tile(url, "radar", z, tx, y, "png", tag)


def _draw_layer(target: Image.Image, lat: float, lon: float, width: int, height: int,
                zoom: int, tile_zoom: int, get_tile) -> None:
    """Draw tiles of tile_zoom onto a canvas drawn at `zoom`."""
    factor = 2 ** (zoom - tile_zoom)
    cx, cy = lonlat_to_world(lat, lon, tile_zoom)
    left = cx - (width / factor) / 2.0
    top = cy - (height / factor) / 2.0
    x0, y0 = int(math.floor(left / TILE)), int(math.floor(top / TILE))
    x1 = int(math.floor((left + width / factor - 1) / TILE))
    y1 = int(math.floor((top + height / factor - 1) / TILE))
    coords = [(tx, ty) for ty in range(y0, y1 + 1) for tx in range(x0, x1 + 1)]
    tiles = api.parallel_map(lambda pair: get_tile(pair[0], pair[1]), coords, workers=8)
    for (tx, ty), tile in zip(coords, tiles):
        if tile is None:
            continue
        size = TILE * factor
        if factor != 1:
            tile = tile.resize((size, size), Image.BILINEAR)
        dest = (int(round(tx * TILE * factor - left * factor)),
                int(round(ty * TILE * factor - top * factor)))
        crop = _crop_for(tile, dest, width, height)
        if crop is None:
            continue
        target.alpha_composite(crop, dest=(max(0, dest[0]), max(0, dest[1])))


# ---------------------------------------------------------------- compose
def _colorblind_pixel(px):
    """Map one radar pixel to a blue/orange/pink safe palette."""
    r, g, b, a = px
    if a < 8:
        return px
    import colorsys
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    if s < 0.16:
        stop = (235, 240, 245) if v > 0.85 else (190, 200, 212)
    elif h >= 0.78:
        stop = (204, 121, 167)      # pink/magenta: extreme
    elif h < 0.055 or h >= 0.94:
        stop = (213, 94, 0)         # vermillion: very heavy
    elif h < 0.19:
        stop = (230, 159, 0)        # orange: heavy
    elif h < 0.47:
        stop = (240, 228, 66)       # yellow: moderate
    else:
        stop = (86, 180, 233)       # sky blue: light
    # Keep some of the original brightness so weak echoes stay soft.
    mix_t = 0.35 + 0.65 * min(1.0, v * 1.15)
    color = tuple(int(stop[i] * mix_t + 12 * (1 - mix_t)) for i in range(3))
    return color + (a,)


def apply_colorblind(img: Image.Image) -> Image.Image:
    """Return a copy with a color-blind-safe radar palette."""
    out = img.copy()
    pixels = out.load()
    w, h = out.size
    for y in range(h):
        for x in range(w):
            px = pixels[x, y]
            if px[3] >= 8:
                pixels[x, y] = _colorblind_pixel(px)
    return out


def render(center_lat: float, center_lon: float, width: int, height: int, zoom: int,
           radar: tuple[str, str] | None = None, marker: bool = True,
           colorblind: bool = False) -> Image.Image:
    """Compose one RGBA frame. radar = (host, path) or None."""
    width, height = max(64, int(width)), max(64, int(height))
    zoom = max(1, min(max_zoom(), int(zoom)))

    base = Image.new("RGBA", (width, height), (8, 14, 26, 255))
    _draw_layer(base, center_lat, center_lon, width, height, zoom,
                min(zoom, GIBS_MAX_ZOOM), lambda tx, ty: _base_tile(zoom, tx, ty))

    # dark, cool tint so radar colours stand out
    shade = Image.new("RGBA", base.size, (10, 18, 33, 105))
    base = Image.alpha_composite(base, shade)
    base = ImageEnhance.Color(base).enhance(0.9)
    base = ImageEnhance.Brightness(base).enhance(1.05)

    if radar:
        host, path = radar
        layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        _draw_layer(layer, center_lat, center_lon, width, height, zoom, min(zoom, max_zoom()),
                    lambda tx, ty: _radar_tile(host, path, zoom, tx, ty))
        if colorblind:
            layer = apply_colorblind(layer)
        base = Image.alpha_composite(base, layer)

    if marker:
        from PIL import ImageDraw
        draw = ImageDraw.Draw(base)
        cx, cy = width // 2, height // 2
        for r, alpha in ((16, 60), (11, 90), (7, 130)):
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(120, 200, 255, alpha), width=2)
        draw.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=(255, 255, 255, 255))
        draw.ellipse((cx - 2, cy - 2, cx + 2, cy + 2), fill=(77, 163, 255, 255))
    return base


def _crop_for(tile: Image.Image, pos, width, height):
    """Return the part of a tile that lands inside the canvas."""
    px, py = pos
    sx0, sy0 = max(0, -px), max(0, -py)
    sx1 = min(tile.width, width - px)
    sy1 = min(tile.height, height - py)
    if sx1 <= sx0 or sy1 <= sy0:
        return None
    return tile.crop((sx0, sy0, sx1, sy1))


def scale_bar(width: int, zoom: int, lat: float) -> tuple[int, str]:
    meters_per_pixel = 156543.03392 * math.cos(math.radians(lat)) / (2 ** zoom)
    target = meters_per_pixel * 110
    nice = [500000, 200000, 100000, 50000, 20000, 10000, 5000, 2000, 1000, 500, 200, 100, 50, 20, 10]
    for value in nice:
        if target >= value:
            px = value / meters_per_pixel
            if value >= 1000:
                return int(round(px)), f"{value / 1000:g} km"
            return int(round(px)), f"{value:g} m"
    return 100, "10 m"


def legend_colors(colorblind: bool = False) -> list[tuple[str, float]]:
    """Radar intensity scale (light -> heavy)."""
    if colorblind:
        return [
            ("#A9D8F2", 0.05), ("#56B4E9", 0.18), ("#9FD8F0", 0.3),
            ("#F0E442", 0.45), ("#E69F00", 0.6), ("#D55E00", 0.75),
            ("#CC79A7", 0.9), ("#EDEFF2", 1.0),
        ]
    return [
        ("#3EC1F0", 0.05), ("#1E86E8", 0.18), ("#2DBD6E", 0.3),
        ("#8AE234", 0.45), ("#FCE94F", 0.6), ("#FCAF3E", 0.75),
        ("#EF2929", 0.9), ("#D400A6", 1.0),
    ]


def radar_frame_url(host: str, path: str, zoom: int, x: int, y: int) -> str:
    return f"{host}{path}/{TILE}/{zoom}/{x}/{y}/{RADAR_SCHEME}/{RADAR_OPTIONS}.png"


def clear_memory_cache() -> None:
    with _mem_lock:
        _mem_cache.clear()
