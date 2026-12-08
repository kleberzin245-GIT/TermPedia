"""Testes de download, conversão e renderização da pixel art."""

from __future__ import annotations

import io
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any

from termpedia_core.constants import MAX_DOWNLOAD_BYTES
from termpedia_core.pixel import (
    PixelError,
    _neutral_background,
    convert_image,
    download_image,
    load_pixel_art,
    pillow_available,
    render_ascii,
    render_pixel_art,
    render_256,
    render_truecolor,
    rgb_to_xterm256,
)
from termpedia_core.ui import display_width
from tests.helpers import FakeResponse

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


def png_bytes(size: tuple[int, int] = (100, 50), color: Any = (200, 30, 30)) -> bytes:
    if Image is None:
        raise RuntimeError("Pillow indisponível")
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "PNG")
    return buffer.getvalue()


@unittest.skipIf(not pillow_available(), "Pillow não instalado")
class ConversionTests(unittest.TestCase):
    def test_gradient_and_block_is_converted(self) -> None:
        image = Image.new("RGB", (120, 60))
        pixels = image.load()
        for y in range(60):
            for x in range(120):
                pixels[x, y] = (x * 2 % 256, y * 4 % 256, (x + y) % 256)
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        converted = convert_image(buffer.getvalue(), width=40, colors=24)
        self.assertEqual(converted.mode, "RGB")
        self.assertLessEqual(converted.width, 40)
        self.assertEqual(converted.size, (40, 20))
        unique = {converted.getpixel((x, y)) for x in range(converted.width) for y in range(converted.height)}
        self.assertLessEqual(len(unique), 24)
        self.assertGreater(len(unique), 1)

    def test_odd_height_and_half_blocks(self) -> None:
        image = Image.new("RGB", (10, 5), (10, 20, 30))
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        converted = convert_image(buffer.getvalue(), width=10, colors=8)
        self.assertEqual(converted.height, 5)
        truecolor = render_truecolor(converted)
        self.assertEqual(len(truecolor), 3)
        self.assertEqual(len(render_256(converted)), 3)
        self.assertEqual(len(render_ascii(converted)), 3)
        for line in truecolor + render_256(converted):
            self.assertTrue(line.endswith("\x1b[0m"))
            self.assertEqual(display_width(line), 10)
        for line in render_ascii(converted):
            self.assertEqual(len(line), 10)

    def test_transparency_composites_on_neutral_background(self) -> None:
        image = Image.new("RGBA", (30, 30), (0, 0, 0, 0))
        for x in range(10, 20):
            for y in range(10, 20):
                image.putpixel((x, y), (240, 240, 240, 255))
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        converted = convert_image(buffer.getvalue(), width=30, colors=16)
        self.assertEqual(converted.mode, "RGB")
        self.assertEqual(converted.size, (30, 30))
        light = Image.new("RGBA", (10, 10), (255, 255, 255, 0))
        for x in range(5):
            for y in range(5):
                light.putpixel((x, y), (240, 240, 240, 255))
        dark = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        for x in range(5):
            for y in range(5):
                dark.putpixel((x, y), (10, 10, 10, 255))
        self.assertEqual(_neutral_background(light), (244, 244, 242))
        self.assertEqual(_neutral_background(dark), (24, 26, 32))

    def test_extreme_ratio_is_center_cropped(self) -> None:
        wide = Image.new("RGB", (400, 100), (100, 100, 100))
        buffer = io.BytesIO()
        wide.save(buffer, "PNG")
        converted = convert_image(buffer.getvalue(), width=40, colors=16)
        self.assertEqual(converted.size, (40, 20))

    def test_normal_ratio_preserved(self) -> None:
        normal = Image.new("RGB", (200, 100), (100, 100, 100))
        buffer = io.BytesIO()
        normal.save(buffer, "PNG")
        converted = convert_image(buffer.getvalue(), width=40, colors=16)
        self.assertEqual(converted.size, (40, 20))

    def test_svg_like_content_falls_back(self) -> None:
        with self.assertRaises(PixelError):
            convert_image(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")

    def test_dither_option_is_accepted(self) -> None:
        image = Image.new("RGB", (40, 20), (120, 30, 30))
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        converted = convert_image(
            buffer.getvalue(), width=20, colors=8, dither=True
        )
        self.assertEqual(converted.mode, "RGB")

    def test_quantization_colors_respected(self) -> None:
        image = Image.new("RGB", (64, 32))
        for x in range(64):
            for y in range(32):
                image.putpixel((x, y), (x * 4, y * 8, 128))
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        converted = convert_image(buffer.getvalue(), width=32, colors=4)
        unique = {converted.getpixel((x, y)) for x in range(converted.width) for y in range(converted.height)}
        self.assertLessEqual(len(unique), 4)


@unittest.skipIf(not pillow_available(), "Pillow não instalado")
class RenderTests(unittest.TestCase):
    def _image(self, width: int = 4, height: int = 4) -> Any:
        return Image.new("RGB", (width, height), (120, 80, 40))

    def test_truecolor_sequences(self) -> None:
        lines = render_pixel_art(self._image(), "truecolor")
        self.assertTrue(lines)
        self.assertIn("\x1b[38;2;120;80;40m", lines[0])
        self.assertIn("\x1b[48;2;120;80;40m", lines[0])
        self.assertTrue(all(line.endswith("\x1b[0m") for line in lines))

    def test_256_sequences_are_in_xterm_range(self) -> None:
        lines = render_pixel_art(self._image(), "256")
        indexes = [int(value) for line in lines for value in re.findall(r";5;(\d+)m", line)]
        self.assertTrue(indexes)
        self.assertTrue(all(16 <= index <= 255 for index in indexes))
        self.assertTrue(all(line.endswith("\x1b[0m") for line in lines))

    def test_no_color_uses_ascii_ramp(self) -> None:
        image = Image.new("RGB", (8, 4), (255, 255, 255))
        lines = render_pixel_art(image, "none")
        self.assertTrue(lines)
        self.assertNotIn("\x1b", "".join(lines))
        self.assertTrue(set("".join(lines)).issubset(set(" .:-=+*#%@")))

    def test_ascii_gradient(self) -> None:
        image = Image.new("RGB", (10, 2))
        for x in range(10):
            value = int(255 * x / 9)
            for y in range(2):
                image.putpixel((x, y), (value, value, value))
        line = render_ascii(image)[0]
        self.assertEqual(line[0], " ")
        self.assertEqual(line[-1], "@")

    def test_16_color_sequences(self) -> None:
        lines = render_pixel_art(self._image(), "16", render_mode="blocos")
        self.assertTrue(lines)
        self.assertIn("\x1b[", lines[0])
        self.assertNotIn("38;2;", lines[0])
        self.assertNotIn("38;5;", lines[0])
        self.assertTrue(lines[0].endswith("\x1b[0m"))

    def test_braille_is_compact_and_colored_per_cell(self) -> None:
        image = Image.new("RGB", (8, 8), (220, 20, 20))
        lines = render_pixel_art(image, "truecolor", render_mode="braille")
        self.assertEqual(len(lines), 4)
        self.assertEqual(display_width(lines[0]), 8)
        self.assertIn("\x1b[38;2;220;20;20m", lines[0])
        self.assertIn("⣿", lines[0])
        mono = render_pixel_art(image, "none", render_mode="braille")
        self.assertNotIn("\x1b", "".join(mono))

    def test_explicit_ascii_render_mode_wins_over_color(self) -> None:
        lines = render_pixel_art(self._image(), "truecolor", render_mode="ascii")
        self.assertNotIn("\x1b", "".join(lines))

    def test_xterm_conversion_bounds(self) -> None:
        self.assertEqual(rgb_to_xterm256(0, 0, 0), 16)
        self.assertEqual(rgb_to_xterm256(255, 255, 255), 231)
        for rgb in ((128, 128, 128), (255, 0, 0), (0, 255, 0), (0, 0, 255)):
            self.assertTrue(16 <= rgb_to_xterm256(*rgb) <= 255)


class DownloadTests(unittest.TestCase):
    def _opener(self, response: Any) -> Any:
        calls = []

        def opener(request: Any, *, timeout: Any = None) -> Any:
            calls.append((request, timeout))
            return response

        opener.calls = calls  # type: ignore[attr-defined]
        return opener

    def test_valid_image_download_and_close(self) -> None:
        response = FakeResponse(
            png_bytes(),
            headers={"Content-Type": "image/png", "Content-Length": "1000"},
            url="https://upload.wikimedia.org/gato.png",
        )
        opener = self._opener(response)
        data = download_image("https://upload.wikimedia.org/gato.png", opener=opener)
        self.assertTrue(data.startswith(b"\x89PNG"))
        self.assertTrue(response.closed)
        self.assertIn("TermPedia/1.1", opener.calls[0][0].get_header("User-agent"))

    def test_rejects_non_image_content_type(self) -> None:
        response = FakeResponse(
            b"<html>", headers={"Content-Type": "text/html"},
            url="https://upload.wikimedia.org/x",
        )
        with self.assertRaises(PixelError):
            download_image("https://upload.wikimedia.org/x", opener=self._opener(response))
        self.assertTrue(response.closed)

    def test_rejects_download_over_5mb(self) -> None:
        response = FakeResponse(
            b"x" * (MAX_DOWNLOAD_BYTES + 1),
            headers={"Content-Type": "image/png"},
            url="https://upload.wikimedia.org/x.png",
        )
        with self.assertRaises(PixelError) as caught:
            download_image(
                "https://upload.wikimedia.org/x.png", opener=self._opener(response)
            )
        self.assertIn("5 MB", str(caught.exception))
        self.assertTrue(response.closed)

    def test_rejects_unsafe_urls_and_redirects(self) -> None:
        with self.assertRaises(PixelError):
            download_image("http://upload.wikimedia.org/x.png")
        response = FakeResponse(
            png_bytes(),
            headers={"Content-Type": "image/png"},
            url="https://evil.example/x.png",
        )
        with self.assertRaises(PixelError):
            download_image(
                "https://upload.wikimedia.org/x.png", opener=self._opener(response)
            )
        self.assertTrue(response.closed)

    @unittest.skipIf(not pillow_available(), "Pillow não instalado")
    def test_cache_reuses_converted_image(self) -> None:
        response = FakeResponse(
            png_bytes((120, 60)),
            headers={"Content-Type": "image/png"},
            url="https://upload.wikimedia.org/gato.png",
        )
        opener = self._opener(response)
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "cache"
            first = load_pixel_art(
                "https://upload.wikimedia.org/gato.png",
                width=40,
                colors=16,
                cache_dir=cache,
                opener=opener,
            )
            second = load_pixel_art(
                "https://upload.wikimedia.org/gato.png",
                width=40,
                colors=16,
                cache_dir=cache,
                opener=opener,
            )
            self.assertIsNotNone(first)
            self.assertIsNotNone(second)
            self.assertEqual(len(opener.calls), 1)
            self.assertEqual(len(list(cache.glob("*.png"))), 1)

    def test_invalid_image_url_no_opener(self) -> None:
        with self.assertRaises(PixelError):
            load_pixel_art(
                "https://evil.example/x.png",
                cache_dir=Path(tempfile.gettempdir()),
            )


if __name__ == "__main__":
    unittest.main()
