"""
Local plate solving with Asterion (https://github.com/asterion-solver/asterion): no third-party service is needed.

The catalogues are installed once, in $ASTERION_CATALOGS or ~/.asterion/catalogs:
    python local_solver.py --install
"""
import math
import sys

import asterion
from PIL import Image

CATALOGS = ("tycho2", "gaia-500")  # fields down to about 9'
MAX_PIXELS = 25_000_000            # larger images are reduced first, to bound the memory
TIMEOUT = 20                       # seconds, for each attempt

# Heavily processed JPEG images sometimes hide their stars from the default detection. These attempts were
# chosen on the images the bot received: (resize factor, solver options), the most productive first.
ATTEMPTS = (
    (1, {}),
    (2, {}),
    (1, {"max_stars": 200}),
    (0.5, {}),
    (1, {"sigma": 10}),
)


class NotSolved(Exception):
    """The image was read, but its position in the sky wasn't found."""


def separation(ra1, dec1, ra2, dec2):
    """Angular distance in degrees."""
    ra1, dec1, ra2, dec2 = map(math.radians, (ra1, dec1, ra2, dec2))
    h = math.sin((dec2 - dec1) / 2) ** 2 + math.cos(dec1) * math.cos(dec2) * math.sin((ra2 - ra1) / 2) ** 2
    return math.degrees(2 * math.asin(min(1, math.sqrt(h))))


class Solution:
    """A solved image. Pixels are those of the original image, whatever the size which was solved."""

    def __init__(self, result, factor, width, height):
        self._result = result
        self._factor = factor
        self.width, self.height = width, height
        self.ra, self.dec = result.ra, result.dec
        self.scale = result.scale * factor
        self.stars = result.matched_stars
        self.field_width, self.field_height = result.field_width, result.field_height
        self.reach = max(separation(self.ra, self.dec, *p) for p in self.corners() if p) if any(self.corners()) \
            else math.hypot(self.field_width, self.field_height) / 2
        self.objects = result.objects

    def corners(self):
        return [self.to_sky(x, y) for x, y in
                ((0, 0), (self.width - 1, 0), (self.width - 1, self.height - 1), (0, self.height - 1))]

    def to_pixel(self, ra, dec, margin=1.6):
        """The pixel of a position, or None when it's too far from the image to be projected reliably."""
        if separation(self.ra, self.dec, ra, dec) > min(85, self.reach * margin):
            return None
        try:
            x, y = self._result.sky_to_pixel(ra % 360, dec)
        except asterion.AsterionError:
            return None
        return (x + 0.5) / self._factor - 0.5, (y + 0.5) / self._factor - 0.5

    def to_sky(self, x, y):
        try:
            return self._result.pixel_to_sky((x + 0.5) * self._factor - 0.5, (y + 0.5) * self._factor - 0.5)
        except asterion.AsterionError:
            return None

    def contains(self, point, margin=0.0):
        return point is not None and -margin <= point[0] < self.width + margin \
            and -margin <= point[1] < self.height + margin


class LocalSolver:
    def __init__(self, logger, catalog_directory=None):
        self.logger = logger
        self.solver = asterion.Solver(catalog_directory)

    def solve(self, image_path):
        """Returns a Solution, or raises NotSolved."""
        with Image.open(image_path) as image:
            gray = image.convert("L")
        width, height = gray.size
        base = min(1.0, math.sqrt(MAX_PIXELS / (width * height)))
        for resize, options in ATTEMPTS:
            factor = base * resize
            if resize > 1 and width * height * factor ** 2 > MAX_PIXELS:
                continue
            size = max(1, round(width * factor)), max(1, round(height * factor))
            pixels = gray if size == gray.size else gray.resize(size, Image.LANCZOS)
            result = self.solver.solve(pixels.tobytes(), *size, sample_type="uint8", timeout=TIMEOUT, **options)
            if result.solved:
                self.logger.info("Solved locally: RA %.4f Dec %.4f, %.3f arcsec/pix, %s stars (resize %s, %s)",
                                 result.ra, result.dec, result.scale * factor, result.matched_stars, resize, options)
                return Solution(result, size[0] / width, width, height)
        raise NotSolved("No solution found by the local solver.")


if __name__ == "__main__" and "--install" in sys.argv:
    installed = {c.name for c in asterion.catalogs() if c.installed}
    for name in CATALOGS:
        if name not in installed:
            print("Installing", name)
            asterion.install_catalog(name)
    print("Catalogues installed in", asterion.default_catalog_directory())
