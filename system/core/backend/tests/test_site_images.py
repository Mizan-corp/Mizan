"""Widths of an uploaded photo (app/platform/site/images.py, PLAN M1-08a). No database.

Pins: which widths a photo gets (never larger than itself, no near-duplicate of its own width);
every width decodes as AVIF or WebP at the size it claims; the size is the one a browser draws,
EXIF orientation applied; transparency and the colour profile survive; an animated image keeps
only its size; a photo that would unpack into too many pixels is refused before it is decoded;
and without an AVIF encoder the widths are WebP only.
"""
import io
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageCms

from app.platform.site import images


def photo(w, h, fmt='JPEG', mode='RGB', **save):
    img = Image.new(mode, (w, h))
    # A gradient, so the encoders have something to work on and the orientation is visible.
    img.putdata([((x * 255) // max(1, w - 1), (y * 255) // max(1, h - 1), 90) + ((200,) if mode == 'RGBA' else ())
                 for y in range(h) for x in range(w)] if w * h <= 400_000 else [(120, 160, 200)] * (w * h))
    buf = io.BytesIO()
    img.save(buf, fmt, **save)
    return buf.getvalue()


def opened(width):
    img = Image.open(io.BytesIO(width.data))
    img.load()
    return img


class LadderTests(unittest.TestCase):
    def test_the_widths_a_photo_gets(self):
        self.assertEqual(images.ladder(4000), [320, 640, 960, 1280, 1920, 2560])
        self.assertEqual(images.ladder(2560), [320, 640, 960, 1280, 1920, 2560])
        self.assertEqual(images.ladder(1950), [320, 640, 960, 1280, 1950])  # not 1920 and 1950 both
        self.assertEqual(images.ladder(1000), [320, 640, 1000])
        self.assertEqual(images.ladder(320), [320])
        self.assertEqual(images.ladder(200), [200])


class PrepareTests(unittest.TestCase):
    def test_a_4000_px_photo_gets_every_width_in_avif_and_webp(self):
        self.assertTrue(images.avif_available(), 'the pinned Pillow encodes AVIF')
        out = images.prepare(photo(4000, 3000, quality=85))
        self.assertEqual((out.width, out.height), (4000, 3000))
        got = [(w.content_type, w.width, w.height) for w in out.widths]
        expected = [(t, w, w * 3 // 4) for t in ('image/avif', 'image/webp') for w in (320, 640, 960, 1280, 1920, 2560)]
        self.assertEqual(got, expected)
        for w in out.widths:
            with self.subTest(type=w.content_type, width=w.width):
                img = opened(w)
                self.assertEqual(img.format, {'image/avif': 'AVIF', 'image/webp': 'WEBP'}[w.content_type])
                self.assertEqual(img.size, (w.width, w.height))
        by = {(w.content_type, w.width): len(w.data) for w in out.widths}
        self.assertLess(by['image/webp', 320], by['image/webp', 2560])

    def test_a_small_photo_is_never_made_larger(self):
        out = images.prepare(photo(300, 200, 'PNG'))
        self.assertEqual([(w.content_type, w.width, w.height) for w in out.widths],
                         [('image/avif', 300, 200), ('image/webp', 300, 200)])

    def test_the_size_is_the_one_a_browser_draws(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # stored landscape, drawn turned a quarter: portrait
        out = images.prepare(photo(400, 300, exif=exif.tobytes()))
        self.assertEqual((out.width, out.height), (300, 400))
        webp = [w for w in out.widths if w.content_type == 'image/webp']
        self.assertEqual([(w.width, w.height) for w in webp], [(300, 400)])
        self.assertEqual(opened(webp[0]).size, (300, 400))

    def test_transparency_and_the_colour_profile_are_kept(self):
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
        out = images.prepare(photo(500, 400, 'PNG', mode='RGBA', icc_profile=icc))
        for w in out.widths:
            with self.subTest(type=w.content_type, width=w.width):
                img = opened(w)
                self.assertIn('A', img.getbands())
                self.assertEqual(img.getpixel((10, 10))[3], 200)
                self.assertEqual(img.info.get('icc_profile'), icc)

    def test_an_animated_image_keeps_only_its_size(self):
        frames = [Image.new('RGB', (120, 80), c) for c in ((255, 0, 0), (0, 0, 255))]
        buf = io.BytesIO()
        frames[0].save(buf, 'GIF', save_all=True, append_images=frames[1:], duration=200, loop=0)
        out = images.prepare(buf.getvalue())
        self.assertEqual((out.width, out.height, out.widths), (120, 80, ()))

    def test_too_many_pixels_is_refused_before_decoding(self):
        data = photo(100, 100, 'PNG')
        with patch.object(images, 'MAX_PIXELS', 9_999), patch.object(Image.Image, 'load') as load:
            with self.assertRaisesRegex(images.ImageRefused, '100 × 100 px'):
                images.prepare(data)
        load.assert_not_called()

    def test_what_is_not_an_image_is_refused(self):
        with self.assertRaises(images.ImageRefused):
            images.prepare(b'not an image at all')
        with self.assertRaises(images.ImageRefused):
            images.prepare(photo(200, 200)[:400])  # cut off after the header

    def test_without_an_avif_encoder_the_widths_are_webp(self):
        with patch.object(images, 'avif_available', return_value=False):
            out = images.prepare(photo(1000, 500))
        self.assertEqual([(w.content_type, w.width) for w in out.widths],
                         [('image/webp', 320), ('image/webp', 640), ('image/webp', 1000)])


if __name__ == '__main__':
    unittest.main()
