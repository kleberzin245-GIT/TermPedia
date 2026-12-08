"""Download, conversão e renderização da pixel art no terminal."""

from __future__ import annotations

import io
import os
import tempfile
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .constants import (
    ASCII_RAMP,
    CONTRAST_FACTOR,
    DEFAULT_COLORS,
    DEFAULT_PIXEL_WIDTH,
    HTTP_TIMEOUT,
    MAX_COLORS,
    MAX_DOWNLOAD_BYTES,
    MAX_PIXEL_HEIGHT,
    MAX_PIXEL_WIDTH,
    SATURATION_FACTOR,
    USER_AGENT,
)
from .data import image_cache_path, is_allowed_image_url, prune_cache

try:  # Pillow é a única dependência externa e é opcional.
    from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError
except ImportError:  # pragma: no cover - exercitado apenas sem Pillow
    Image = None  # type: ignore[assignment]
    ImageEnhance = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]
    UnidentifiedImageError = OSError  # type: ignore[assignment,misc]


class PixelError(Exception):
    """Falha amigável ao obter ou converter uma imagem."""


class PillowUnavailable(PixelError):
    """Pillow não está instalado."""


@dataclass
class PixelArt:
    """Imagem pequena pronta para renderização e o caminho do cache."""

    image: Any
    cached: bool = False


def pillow_available() -> bool:
    """Indica se Pillow pode ser usado."""
    return Image is not None


def _require_pillow() -> None:
    if Image is None:
        raise PillowUnavailable(
            "Pillow não está instalado; não consigo preparar a pixel art."
        )


def _resampling(name: str) -> Any:
    resampling = getattr(Image, "Resampling", Image)
    return getattr(resampling, name)


def _quantize_method(colors: int = DEFAULT_COLORS) -> Any:
    """Escolhe o método de quantização conforme a paleta pedida."""
    quantize = getattr(Image, "Quantize", Image)
    if int(colors) >= 48:
        return getattr(quantize, "FASTOCTREE", getattr(quantize, "MEDIANCUT"))
    return getattr(quantize, "MEDIANCUT")


def _dither_method(enabled: bool) -> Any:
    dither = getattr(Image, "Dither", Image)
    return getattr(dither, "FLOYDSTEINBERG" if enabled else "NONE")


def _response_header(response: Any, name: str) -> str:
    headers = getattr(response, "headers", None)
    if headers is not None and hasattr(headers, "get"):
        value = headers.get(name)
        if value is not None:
            return str(value)
    return ""


def download_image(
    url: str,
    *,
    opener: Optional[Callable[..., Any]] = None,
    timeout: int = HTTP_TIMEOUT,
) -> bytes:
    """Baixa no máximo 5 MB de uma URL de imagem permitida."""
    if not is_allowed_image_url(url):
        raise PixelError("A imagem não veio de um endereço permitido.")
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "image/*",
        },
    )
    open_image = opener or urlopen
    try:
        with closing(open_image(request, timeout=timeout)) as response:
            final_url = response.geturl() if hasattr(response, "geturl") else url
            if not is_allowed_image_url(final_url):
                raise PixelError("O download foi redirecionado para um host não permitido.")
            content_type = _response_header(response, "Content-Type").split(";", 1)[0]
            if not content_type.strip().lower().startswith("image/"):
                raise PixelError("O endereço não retornou uma imagem.")
            length_header = _response_header(response, "Content-Length").strip()
            if length_header:
                try:
                    if int(length_header) > MAX_DOWNLOAD_BYTES:
                        raise PixelError("A imagem passa do limite de 5 MB.")
                except ValueError:
                    pass
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise PixelError("A imagem passa do limite de 5 MB.")
                chunks.append(chunk)
    except PixelError:
        raise
    except HTTPError as exc:
        try:
            exc.close()
        except OSError:
            pass
        raise PixelError(f"A Wikipédia respondeu HTTP {exc.code} ao buscar a imagem.") from exc
    except (URLError, OSError, TimeoutError) as exc:
        raise PixelError("Não consegui baixar a imagem.") from exc
    if not chunks:
        raise PixelError("A imagem baixada está vazia.")
    return b"".join(chunks)


def _mean_luminance(image: Any) -> float:
    sample = image.convert("RGBA") if image.mode != "RGBA" else image.copy()
    sample.thumbnail((64, 64), _resampling("BOX"))
    raw = sample.tobytes()
    total = 0.0
    weight = 0.0
    for index in range(0, len(raw), 4):
        red, green, blue, alpha = raw[index : index + 4]
        if alpha <= 0:
            continue
        luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
        total += luminance * alpha
        weight += alpha
    if weight <= 0:
        return 0.0
    return total / weight


def _local_contrast(image: Any) -> float:
    """Contraste local médio, usado para comparar reamostragens."""
    sample = image.convert("L").copy()
    sample.thumbnail((64, 64), _resampling("BOX"))
    raw = sample.tobytes()
    width = sample.width
    total = 0
    count = 0
    for y in range(sample.height):
        row = y * width
        for x in range(width):
            index = row + x
            if x + 1 < width:
                total += abs(raw[index] - raw[index + 1])
                count += 1
            if y + 1 < sample.height:
                total += abs(raw[index] - raw[index + width])
                count += 1
    return total / count if count else 0.0


def _resize_best(rgb: Any, size: tuple[int, int]) -> Any:
    """Compara BOX e LANCZOS e escolhe o resultado visualmente melhor."""
    source_luminance = _mean_luminance(rgb)
    best_image = None
    best_score = float("-inf")
    for name in ("BOX", "LANCZOS"):
        candidate = rgb.resize(size, _resampling(name))
        candidate = ImageEnhance.Color(candidate).enhance(SATURATION_FACTOR)
        candidate = ImageEnhance.Contrast(candidate).enhance(CONTRAST_FACTOR)
        average_error = abs(_mean_luminance(candidate) - source_luminance)
        score = _local_contrast(candidate) - average_error * 3.0
        if score > best_score:
            best_image, best_score = candidate, score
    return best_image


def _neutral_background(rgba: Any) -> tuple[int, int, int]:
    mean = _mean_luminance(rgba)
    return (244, 244, 242) if mean >= 128 else (24, 26, 32)


def _composite(rgba: Any) -> Any:
    alpha = rgba.getchannel("A")
    if alpha.getextrema()[0] >= 255:
        return rgba.convert("RGB")
    background = _neutral_background(rgba)
    canvas = Image.new("RGBA", rgba.size, (*background, 255))
    return Image.alpha_composite(canvas, rgba).convert("RGB")


def _target_size(width: int, height: int, max_width: int) -> tuple[int, int]:
    target_width = max(1, min(int(max_width), width))
    target_height = max(1, round(height * (target_width / width)))
    if target_height > MAX_PIXEL_HEIGHT:
        target_height = MAX_PIXEL_HEIGHT
        target_width = max(1, round(width * (target_height / height)))
    return target_width, target_height


def convert_image(
    data: bytes,
    *,
    width: int = DEFAULT_PIXEL_WIDTH,
    colors: int = DEFAULT_COLORS,
    dither: bool = False,
) -> Any:
    """Abre, recorta, reduz, realça e quantiza uma imagem."""
    _require_pillow()
    target_width = max(1, min(int(width), MAX_PIXEL_WIDTH))
    target_colors = max(1, min(int(colors), MAX_COLORS))
    try:
        with Image.open(io.BytesIO(data)) as opened:
            opened.load()
            frame = ImageOps.exif_transpose(opened)
            rgba = frame.convert("RGBA")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise PixelError("A imagem não pôde ser aberta pelo Pillow.") from exc
    except Exception as exc:  # imagens hostis podem disparar erros variados
        raise PixelError("A imagem não pôde ser processada.") from exc

    if rgba.width < 1 or rgba.height < 1:
        raise PixelError("A imagem não tem dimensões válidas.")
    rgb = _composite(rgba)

    # Recorte central inteligente: limita a proporção a 2:1 e, em retratos,
    # preserva um pouco mais o topo, onde costumam ficar rostos e logotipos.
    width_px, height_px = rgb.size
    if width_px > height_px * 2:
        new_width = max(1, round(height_px * 2))
        left = (width_px - new_width) // 2
        rgb = rgb.crop((left, 0, left + new_width, height_px))
    elif height_px > width_px * 2:
        new_height = max(1, round(width_px * 2))
        top = int((height_px - new_height) * 0.35)
        rgb = rgb.crop((0, top, width_px, top + new_height))

    target_width, target_height = _target_size(rgb.width, rgb.height, target_width)
    rgb = _resize_best(rgb, (target_width, target_height))
    found = rgb.getcolors(maxcolors=target_colors + 1)
    if found is not None and len(found) <= target_colors:
        return rgb.copy()
    try:
        quantized = rgb.quantize(
            colors=target_colors,
            method=_quantize_method(target_colors),
            dither=_dither_method(dither),
        )
    except (ValueError, OSError) as exc:
        raise PixelError("Não consegui reduzir a paleta da imagem.") from exc
    return quantized.convert("RGB")


def _load_cached(path: Path) -> Optional[Any]:
    if not path.exists():
        return None
    try:
        with Image.open(path) as cached:
            cached.load()
            return cached.convert("RGB").copy()
    except (OSError, ValueError):
        try:
            path.unlink()
        except OSError:
            pass
        return None


def _save_cache(path: Path, image: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            try:
                os.chmod(path.parent, 0o700)
            except OSError:
                pass
        fd, temporary = tempfile.mkstemp(
            prefix=".termpedia-img-", suffix=".png", dir=str(path.parent)
        )
        os.close(fd)
        try:
            image.save(temporary, format="PNG")
            if os.name == "posix":
                os.chmod(temporary, 0o600)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
        prune_cache(path.parent)
    except OSError:
        return


def load_pixel_art(
    url: Optional[str],
    *,
    width: int = DEFAULT_PIXEL_WIDTH,
    colors: int = DEFAULT_COLORS,
    dither: bool = False,
    cache_dir: Path,
    opener: Optional[Callable[..., Any]] = None,
) -> Optional[Any]:
    """Usa cache, baixa e converte a imagem; devolve RGB quantizado."""
    _require_pillow()
    if not url:
        return None
    if not is_allowed_image_url(url):
        raise PixelError("A imagem não veio de um endereço permitido.")
    cache_path = image_cache_path(Path(cache_dir), url, width, colors, dither)
    cached = _load_cached(cache_path)
    if cached is not None:
        return cached
    data = download_image(url, opener=opener)
    image = convert_image(data, width=width, colors=colors, dither=dither)
    _save_cache(cache_path, image)
    return image


def _luminance(red: int, green: int, blue: int) -> float:
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def rgb_to_xterm256(red: int, green: int, blue: int) -> int:
    """Converte RGB para um índice do cubo 16-231 ou da escala 232-255."""
    red = max(0, min(255, int(red)))
    green = max(0, min(255, int(green)))
    blue = max(0, min(255, int(blue)))
    levels = (0, 95, 135, 175, 215, 255)
    ri = min(range(6), key=lambda index: abs(levels[index] - red))
    gi = min(range(6), key=lambda index: abs(levels[index] - green))
    bi = min(range(6), key=lambda index: abs(levels[index] - blue))
    cube_index = 16 + 36 * ri + 6 * gi + bi
    cube_color = (levels[ri], levels[gi], levels[bi])

    gray_lum = _luminance(red, green, blue)
    gray_step = max(0, min(23, round((gray_lum - 8) / 10)))
    gray_value = 8 + 10 * gray_step
    gray_index = 232 + gray_step

    def distance(color: tuple[int, int, int]) -> float:
        return (
            (color[0] - red) ** 2
            + (color[1] - green) ** 2
            + (color[2] - blue) ** 2
        )

    if distance((gray_value, gray_value, gray_value)) < distance(cube_color):
        return gray_index
    return cube_index


def _pixel(image: Any, x: int, y: int) -> tuple[int, int, int]:
    value = image.getpixel((x, y))
    if isinstance(value, int):
        return (value, value, value)
    if isinstance(value, tuple) and len(value) >= 3:
        return (int(value[0]), int(value[1]), int(value[2]))
    return (0, 0, 0)


def _paired_rows(image: Any) -> list[tuple[tuple[int, int, int], tuple[int, int, int]]]:
    rows = []
    for y in range(0, image.height, 2):
        for x in range(image.width):
            top = _pixel(image, x, y)
            bottom = _pixel(image, x, y + 1) if y + 1 < image.height else top
            rows.append((top, bottom))
    return rows


def render_truecolor(image: Any) -> list[str]:
    """Renderiza com meio bloco e cores RGB de 24 bits."""
    lines: list[str] = []
    for y in range(0, image.height, 2):
        parts: list[str] = []
        for x in range(image.width):
            top = _pixel(image, x, y)
            bottom = _pixel(image, x, y + 1) if y + 1 < image.height else top
            parts.append(
                f"\x1b[38;2;{top[0]};{top[1]};{top[2]}m"
                f"\x1b[48;2;{bottom[0]};{bottom[1]};{bottom[2]}m▀"
            )
        lines.append("".join(parts) + "\x1b[0m")
    return lines


def render_256(image: Any) -> list[str]:
    """Renderiza com meio bloco e índices xterm-256."""
    lines: list[str] = []
    for y in range(0, image.height, 2):
        parts: list[str] = []
        for x in range(image.width):
            top = _pixel(image, x, y)
            bottom = _pixel(image, x, y + 1) if y + 1 < image.height else top
            fg = rgb_to_xterm256(*top)
            bg = rgb_to_xterm256(*bottom)
            parts.append(f"\x1b[38;5;{fg}m\x1b[48;5;{bg}m▀")
        lines.append("".join(parts) + "\x1b[0m")
    return lines


def render_ascii(image: Any) -> list[str]:
    """Versão sem cores, com rampa de luminosidade e meio bloco lógico."""
    lines: list[str] = []
    ramp = ASCII_RAMP
    for y in range(0, image.height, 2):
        chars: list[str] = []
        for x in range(image.width):
            top = _pixel(image, x, y)
            bottom = _pixel(image, x, y + 1) if y + 1 < image.height else top
            luminance = (_luminance(*top) + _luminance(*bottom)) / 2
            index = int(round(luminance / 255 * (len(ramp) - 1)))
            chars.append(ramp[max(0, min(len(ramp) - 1, index))])
        lines.append("".join(chars))
    return lines


_ANSI16 = (
    ((0, 0, 0), "30", "40"),
    ((205, 49, 49), "31", "41"),
    ((13, 188, 121), "32", "42"),
    ((229, 229, 16), "33", "43"),
    ((36, 114, 200), "34", "44"),
    ((188, 63, 188), "35", "45"),
    ((17, 168, 205), "36", "46"),
    ((229, 229, 229), "37", "47"),
    ((102, 102, 102), "90", "100"),
    ((241, 76, 76), "91", "101"),
    ((35, 209, 139), "92", "102"),
    ((245, 245, 67), "93", "103"),
    ((59, 142, 234), "94", "104"),
    ((214, 112, 214), "95", "105"),
    ((41, 184, 219), "96", "106"),
    ((255, 255, 255), "97", "107"),
)


def _nearest_ansi16(color: tuple[int, int, int]) -> tuple[str, str]:
    _, code, background = min(
        _ANSI16,
        key=lambda item: (
            (item[0][0] - color[0]) ** 2
            + (item[0][1] - color[1]) ** 2
            + (item[0][2] - color[2]) ** 2
        ),
    )
    return code, background


def render_16(image: Any) -> list[str]:
    """Renderiza com meio bloco usando as 16 cores ANSI básicas."""
    lines: list[str] = []
    for y in range(0, image.height, 2):
        parts: list[str] = []
        for x in range(image.width):
            top = _pixel(image, x, y)
            bottom = _pixel(image, x, y + 1) if y + 1 < image.height else top
            fg, _ = _nearest_ansi16(top)
            _, bg = _nearest_ansi16(bottom)
            parts.append(f"\x1b[{fg}m\x1b[{bg}m▀")
        lines.append("".join(parts) + "\x1b[0m")
    return lines


_BRAILLE_BITS = (
    (0, 0, 0x01),
    (0, 1, 0x02),
    (0, 2, 0x04),
    (0, 3, 0x40),
    (1, 0, 0x08),
    (1, 1, 0x10),
    (1, 2, 0x20),
    (1, 3, 0x80),
)


def _color_sequence(color: tuple[int, int, int], mode: str) -> str:
    if mode == "truecolor":
        return f"\x1b[38;2;{color[0]};{color[1]};{color[2]}m"
    if mode == "16":
        code, _ = _nearest_ansi16(color)
        return f"\x1b[{code}m"
    return f"\x1b[38;5;{rgb_to_xterm256(*color)}m"


def render_braille(image: Any, color_mode: str = "none") -> list[str]:
    """Braille 2x4 por célula, com cor opcional por célula.

    A imagem é ampliada para manter a mesma largura do modo de blocos,
    ganhando resolução vertical efetiva.
    """
    sample = image.resize(
        (max(1, image.width * 2), max(1, image.height * 2)),
        _resampling("LANCZOS"),
    )
    mode = color_mode.strip().casefold()
    if mode in {"ansi256"}:
        mode = "256"
    if mode not in {"truecolor", "256", "16"}:
        mode = "none"
    values = [
        _luminance(*_pixel(sample, x, y))
        for y in range(sample.height)
        for x in range(sample.width)
    ]
    threshold = sum(values) / len(values) if values else 128.0
    threshold = max(32.0, min(224.0, threshold))
    lines: list[str] = []
    for y in range(0, sample.height, 4):
        parts: list[str] = []
        for x in range(0, sample.width, 2):
            bits = 0
            colored: list[tuple[int, int, int]] = []
            for dx, dy, bit in _BRAILLE_BITS:
                px, py = x + dx, y + dy
                if px >= sample.width or py >= sample.height:
                    continue
                color = _pixel(sample, px, py)
                if _luminance(*color) >= threshold:
                    bits |= bit
                    colored.append(color)
            if bits == 0:
                parts.append(" ")
                continue
            char = chr(0x2800 + bits)
            if mode == "none" or not colored:
                parts.append(char)
                continue
            average = (
                sum(item[0] for item in colored) // len(colored),
                sum(item[1] for item in colored) // len(colored),
                sum(item[2] for item in colored) // len(colored),
            )
            parts.append(_color_sequence(average, mode) + char)
        lines.append("".join(parts) + ("\x1b[0m" if mode != "none" else ""))
    return lines


def render_blocos(image: Any, color_mode: str = "none") -> list[str]:
    """Meio bloco ``▀`` com truecolor, 256, 16 cores ou rampa ASCII."""
    mode = color_mode.strip().casefold()
    if mode == "truecolor":
        return render_truecolor(image)
    if mode in {"256", "ansi256"}:
        return render_256(image)
    if mode == "16":
        return render_16(image)
    return render_ascii(image)


def render_pixel_art(
    image: Any, color_mode: str = "none", render_mode: str = "auto"
) -> list[str]:
    """Escolhe o renderizador conforme cor e preferência do usuário."""
    mode = color_mode.strip().casefold()
    style = render_mode.strip().casefold()
    if style not in {"auto", "blocos", "braille", "ascii"}:
        style = "auto"
    if style == "auto":
        style = "ascii" if mode == "none" else "blocos"
    if style == "ascii":
        return render_ascii(image)
    if style == "braille":
        return render_braille(image, mode)
    return render_blocos(image, mode)
