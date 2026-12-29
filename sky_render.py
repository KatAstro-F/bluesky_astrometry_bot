"""Draws the images of a reply from a local solution: annotated photo, place in the sky, surroundings, table of results."""
import csv
import datetime
import gzip
import json
import math
import os
from collections import namedtuple
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from local_solver import separation

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ressources", "sky")
MAX_BYTES = 900 * 1024   # Bluesky refuses images of 1 MB

PAPER, INK, GREY = (255, 255, 255), (0, 0, 0), (95, 95, 95)
# One color for all the marks, that of astrometry.net: a picture of the sky has nearly no pure green, so it's seen on
# red and blue nebulae as well as on the dark sky.
GREEN = (70, 245, 70)
SKY, FIGURES, NAMES = (0, 0, 0), (105, 105, 105), (200, 200, 200)   # charts: background, constellations, texts
KINDS = "Galaxy", "Nebula", "Cluster", "Planetary nebula", "Dark nebula", "Star"


# ---------------------------------------------------------------- data

@lru_cache(maxsize=None)
def stars():
    """(ra, dec, mag, color index, proper name, bayer, flamsteed, constellation, HD, light-years), brightest first."""
    with gzip.open(os.path.join(DATA, "stars.csv.gz"), "rt", encoding="utf-8", newline="") as f:
        return [(float(r[0]), float(r[1]), float(r[2]), float(r[3]), *r[4:]) for r in csv.reader(f)]


@lru_cache(maxsize=None)
def sky():
    with gzip.open(os.path.join(DATA, "sky.json.gz"), "rt", encoding="utf-8") as f:
        return json.load(f)


Extra = namedtuple("Extra", "ra dec name type major_arcmin minor_arcmin angle designation messier common_name aliases")


@lru_cache(maxsize=None)
def extras():
    """UGC galaxies and RCW nebulae, which the solver doesn't know."""
    with open(os.path.join(DATA, "extras.csv"), encoding="utf-8", newline="") as f:
        return [Extra(float(r[0]), float(r[1]), r[2], r[3], float(r[4]), float(r[5]) if r[5] else None,
                      float(r[6]) if r[6] else None, r[2], None, "", "") for r in csv.reader(f)]


Neighbour = namedtuple("Neighbour", "ra dec name type common_name major_arcmin magnitude")


@lru_cache(maxsize=None)
def neighbours():
    """Famous deep sky objects, which are named around an image: the solver only lists those inside it."""
    with open(os.path.join(DATA, "neighbours.csv"), encoding="utf-8", newline="") as f:
        return [Neighbour(float(r[0]), float(r[1]), *r[2:5], float(r[5] or 0), r[6]) for r in csv.reader(f)]


POLE_RA, POLE_DEC, NODE = 192.85948, 27.12825, 122.93192   # galactic coordinates, J2000


def galactic(ra, dec):
    a, d, p = math.radians(ra - POLE_RA), math.radians(dec), math.radians(POLE_DEC)
    b = math.asin(max(-1, min(1, math.sin(d) * math.sin(p) + math.cos(d) * math.cos(p) * math.cos(a))))
    l = NODE - math.degrees(math.atan2(math.cos(d) * math.sin(a),
                                       math.sin(d) * math.cos(p) - math.cos(d) * math.sin(p) * math.cos(a)))
    return l % 360, math.degrees(b)


@lru_cache(maxsize=None)
def milky_way():
    """Brightness by galactic longitude and latitude, a pixel per quarter of a degree."""
    return Image.open(os.path.join(DATA, "milky_way.png")).convert("L")


@lru_cache(maxsize=None)
def constellation_table():
    rows = []
    with open(os.path.join(DATA, "constellations.txt"), encoding="utf-8") as f:
        for line in f:
            if not line.startswith("#") and line.strip():
                low, high, dec, code, name = line.strip().split(None, 4)
                rows.append((float(low), float(high), float(dec), code, name))
    return rows


def constellation(ra, dec):
    """The constellation of a J2000 position: the table of Roman (1987) is in the equinox of B1875."""
    t = -1.25001   # Julian centuries from J2000 to B1875
    zeta, z, theta = (math.radians(a * t / 3600) for a in (2306.2181 + 0.30188 * t, 2306.2181 + 1.09468 * t,
                                                         2004.3109 - 0.42665 * t))
    a, d = math.radians(ra) + zeta, math.radians(dec)
    x = math.cos(d) * math.sin(a)
    y = math.cos(theta) * math.cos(d) * math.cos(a) - math.sin(theta) * math.sin(d)
    s = math.sin(theta) * math.cos(d) * math.cos(a) + math.cos(theta) * math.sin(d)
    hours = math.degrees(math.atan2(x, y) + z) / 15 % 24
    dec = math.degrees(math.asin(max(-1, min(1, s))))
    for low, high, south, _, name in constellation_table():
        if dec >= south and low <= hours < high:
            return name
    return "Octans"


@lru_cache(maxsize=None)
def font(size, weight="Regular"):
    return ImageFont.truetype(os.path.join(DATA, f"DejaVuSans{'-Bold' if weight == 'Bold' else ''}.ttf"), size)


def kind(obj):
    t = type_name(obj).lower()
    if "planetary" in t:
        return "Planetary nebula"
    if "dark" in t:
        return "Dark nebula"
    if "galax" in t:
        return "Galaxy"
    if "nebula" in t or "region" in t or "remnant" in t:
        return "Nebula"
    return "Cluster" if "cluster" in t or "association" in t else "Nebula" if t == "object" else "Star"


TELLING = ("Nebula", "Galaxy", "Galaxies", "Cluster", "Loop", "Veil", "Pillars", "Cloud")
# Usual names which the catalogues lack, or give to another object (OpenNGC calls IC 434 the Flame Nebula)
BETTER_NAMES = {
    "M 17": "Omega Nebula", "M 33": "Triangulum Galaxy", "M 44": "Beehive Cluster", "M 74": "Phantom Galaxy",
    "M 101": "Pinwheel Galaxy", "NGC 104": "47 Tucanae", "NGC 253": "Sculptor Galaxy", "NGC 869": "Double Cluster",
    "NGC 884": "Double Cluster", "NGC 2024": "Flame Nebula", "NGC 2070": "Tarantula Nebula", "NGC 2359": "Thor's Helmet",
    "NGC 2361": "Thor's Helmet", "NGC 7380": "Wizard Nebula", "IC 63": "Ghost of Cassiopeia", "IC 342": "Hidden Galaxy",
    "IC 434": "Horsehead Nebula region", "IC 443": "Jellyfish Nebula", "IC 1318": "Sadr Region",
    "IC 4592": "Blue Horsehead Nebula", "M 11": "Wild Duck Cluster", "M 13": "Hercules Cluster",
    "M 24": "Sagittarius Star Cloud", "M 76": "Little Dumbbell Nebula", "NGC 2237": "Rosette Nebula",
    "NGC 2246": "Rosette Nebula", "NGC 40": "Bow-Tie Nebula", "NGC 1909": "Witch Head Nebula",
}
# Images of a famous target which only has a neighbour in the catalogues: (title, designation and type)
SUBJECTS = {"vdB 142": ("Elephant's Trunk Nebula", "IC 1396A · Dark globule")}
STAR_NAMES = {("Mu", "Cep"): "Garnet Star", ("The-1", "Ori"): "Trapezium"}


def type_name(obj):
    if obj.name == "IC 1318":   # the nebula around gamma Cygni, which the catalogue takes for the star
        return "nebula"
    if obj.name == "NGC 1981":
        return "open cluster"
    return {"object": "nebula", "cluster with nebula": "nebula and cluster"}.get(obj.type, obj.type)


def common_name(obj):
    names = [n.strip() for n in (obj.common_name or "").split(",")]
    # The most telling one: "Jellyfish Nebula" rather than "Gem A"
    name = BETTER_NAMES.get(obj.name) or next((n for n in names if n.split(" ")[-1] in TELLING), names[0])
    name = name[4:] if name.lower().startswith("the ") else name
    return name[:1].upper() + name[1:]


def ra_text(ra):
    s = round(ra * 240) % 86400
    return f"{s // 3600:02d}h {s // 60 % 60:02d}m {s % 60:02d}s"


def dec_text(dec):
    s = round(abs(dec) * 3600)
    return f"{'-' if dec < 0 else '+'}{s // 3600:02d}° {s // 60 % 60:02d}′ {s % 60:02d}″".replace("-", "−")


def angle_text(degrees):
    if degrees >= 1:
        return f"{degrees:.1f}°" if degrees < 10 else f"{degrees:.0f}°"
    minutes = degrees * 60
    return f"{minutes:.0f}′" if minutes >= 10 else f"{minutes:.1f}′" if minutes >= 1 else f"{minutes * 60:.0f}″"


def best_season(ra):
    """When the position is highest around midnight: the Sun is then on the opposite side."""
    day = datetime.date(2025, 9, 22) + datetime.timedelta(days=(ra % 360) / 360 * 365.25)
    part = "early" if day.day <= 10 else "mid" if day.day <= 20 else "late"
    return f"mid-{day.strftime('%B')}" if part == "mid" else f"{part} {day.strftime('%B')}"


GREEK = dict(zip("Alp Bet Gam Del Eps Zet Eta The Iot Kap Lam Mu Nu Xi Omi Pi Rho Sig Tau Ups Phi Chi Psi Ome".split(),
                 "αβγδεζηθικλμνξοπρστυφχψω"))


def star_name(star):
    if star[4] or (star[5], star[7]) in STAR_NAMES:
        return star[4] or STAR_NAMES[star[5], star[7]]
    base, _, index = star[5].partition("-")
    if base in GREEK:
        return f"{GREEK[base]}{index.translate(str.maketrans('123456789', '¹²³⁴⁵⁶⁷⁸⁹'))} {star[7]}"
    return f"{star[6]} {star[7]}" if star[6] else ""


# ---------------------------------------------------------------- what the image contains

class Scene:
    """What to say about a solution: its main object, the other ones and its stars, the most interesting first."""

    def __init__(self, solution):
        self.solution = solution
        self.constellation = constellation(solution.ra, solution.dec)
        half = math.hypot(solution.width, solution.height) / 2
        ranked = []
        found = list(solution.objects)
        if solution.reach < 4:
            found += [e for e in extras() if abs(e.dec - solution.dec) <= solution.reach
                      and separation(solution.ra, solution.dec, e.ra, e.dec) <= solution.reach
                      and not any(self.same(e, o) for o in solution.objects)]
        for index, obj in enumerate(found):
            point = solution.to_pixel(obj.ra, obj.dec)
            if not solution.contains(point):
                continue
            offset = math.hypot(point[0] - solution.width / 2, point[1] - solution.height / 2) / half
            size = (obj.major_arcmin or 0) / 60
            # The solver sorts by prominence; the subject is also usually centered, and fits in the image.
            if solution.reach < 4:
                score = index * 0.25 + offset
            else:   # many objects: the large and bright ones are those which people see
                magnitude = getattr(obj, "magnitude", None)
                score = index * 0.01 + 1.5 * offset - min(1, size) * 0.9 - (0.3 if obj.messier or obj.common_name else 0) \
                    + (0.8 if kind(obj) in ("Galaxy", "Star") and (magnitude or 99) > 9 else 0)
            score += (1.5 if size > 4 * solution.reach else 0) \
                - (0.4 if obj.messier else 0) - (0.2 if obj.common_name else 0) \
                + (0.8 if obj.designation.startswith(("LBN", "LDN", "UGC")) else 0) \
                + (1.5 if kind(obj) == "Star" else 0)
            ranked.append((score, index, obj, point, offset, size))
        ranked.sort(key=lambda r: r[:2])
        self.objects = [(r[2], r[3]) for r in ranked]
        if solution.reach >= 15:   # nothing is the subject: the most spectacular first, wherever it is
            ranked.sort(key=lambda r: r[0] - 1.5 * r[4])
        # In a wide field, a small object away from the center isn't the subject
        subjects = [r[2] for r in ranked[:1] if solution.reach < 2.5
                    or solution.reach < 15 and (r[4] < 0.45 or r[5] > 0.2 * solution.reach)]
        self.main = subjects[0] if subjects else None
        if self.main and common_name(self.main) and not self.main.messier:   # M 16 rather than its nebula, IC 4703
            self.main = next((o for o, _ in self.objects if o.messier and common_name(o) == common_name(self.main)), self.main)

        self.stars = []
        limit = 4.6 if solution.reach > 10 else 7 if solution.reach > 2 else 12
        for star in stars():
            if star[2] > limit:
                break
            if abs(star[1] - solution.dec) <= solution.reach \
                    and separation(solution.ra, solution.dec, star[0], star[1]) <= solution.reach:
                point = solution.to_pixel(star[0], star[1])
                if solution.contains(point):
                    # The components of multiple stars count once, the brightest one
                    name = star_name(star)
                    if not name or not any(star_name(s) == name and (separation(star[0], star[1], s[0], s[1]) < 0.05 or
                                           math.hypot(point[0] - q[0], point[1] - q[1]) < 0.012 * half)
                                           for s, q in self.stars):
                        self.stars.append((star, point))
        self.named_stars = [(s, p) for s, p in self.stars if star_name(s)]

    @staticmethod
    def same(extra, obj):
        """Whether an object of the solver is already there, under another name."""
        distance = separation(extra.ra, extra.dec, obj.ra, obj.dec) * 60
        if extra.type == "galaxy":
            return "galax" in obj.type and distance < 1.5
        return kind(obj) == "Nebula" and distance < max(5, 0.5 * (obj.major_arcmin or 0))

    @property
    def title(self):
        if not self.main:
            return self.constellation if self.solution.reach < 15 else f"Around {self.constellation}"
        return SUBJECTS[self.main.name][0] if self.main.name in SUBJECTS else common_name(self.main) or self.main.name

    @property
    def subtitle(self):
        if not self.main:
            names = [common_name(o) or o.name for o, _ in self.objects if o.messier or o.common_name][:2]
            view = "Wide view of the sky" if self.solution.reach >= 15 else "Star field"
            return f"{view} with {' and '.join(names)}" if names else view
        if self.main.name in SUBJECTS:
            return f"{SUBJECTS[self.main.name][1]} in {self.constellation}"
        name = f"{self.main.name} · " if common_name(self.main) else ""
        what = type_name(self.main)
        return f"{name}{what[:1].upper() + what[1:]} in {self.constellation}"


# ---------------------------------------------------------------- drawing helpers

def text_size(value, f):
    box = f.getbbox(value)
    return box[2], f.size * 1.2


def fit_font(value, size, width, weight="Regular", smallest=12):
    while size > smallest and font(size, weight).getlength(value) > width:
        size *= 0.94
    return font(size, weight)


def ellipsis(value, f, width):
    if f.getlength(value) <= width:
        return value
    while value and f.getlength(value + "…") > width:
        value = value[:-1]
    return value.rstrip() + "…"


def overlaps(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def save(image, path):
    """Saves a JPEG under the size limit, reducing its quality before its size."""
    image = image.convert("RGB")
    while True:
        for quality in (93, 88, 82, 76):
            image.save(path, "JPEG", quality=quality, optimize=True)
            if os.path.getsize(path) <= MAX_BYTES:
                return path
        image = image.resize((int(image.width * 0.9), int(image.height * 0.9)), Image.LANCZOS)


class Labels:
    """Places labels where they hide neither each other nor the marks."""

    def __init__(self, width, height, obstacles=()):
        self.width, self.height = width, height
        self.taken = list(obstacles)

    def place(self, x, y, radius, w, h, force=False, border=()):
        """The box of a label next to a mark: around its center, or along its border when it's large."""
        gap = h * 0.25
        best = None
        if border:
            for i in range(0, 72, 4):
                px, py = border[i % len(border)]
                n = math.hypot(px - x, py - y) or 1
                ux, uy = (px - x) / n, (py - y) / n
                for side in (1, -1):   # outside, else inside
                    cx = px + side * ux * (w / 2 + gap) if abs(ux) > 0.38 else px
                    cy = py + side * uy * (h / 2 + gap) + side * uy * abs(ux) * h * 0.4
                    box = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
                    if box[0] < gap or box[1] < gap or box[2] > self.width - gap or box[3] > self.height - gap:
                        continue
                    cost = sum(overlaps(box, t) for t in self.taken) / (w * h) + (0 if side > 0 else 0.06) \
                        + (0 if uy < 0 else 0.01) + 0.01 * abs(abs(ux) - 0.6)
                    if best is None or cost < best[0]:
                        best = (cost, box)
            if best and best[0] < 0.25:
                self.taken.append(best[1])
                return best[1]
            best = None
        for scale in (1.0, 1.0 + 1.3 * h / max(radius, h)):
            r = radius * scale + gap
            d = r * 0.72
            for rank, (left, top) in enumerate((
                    (x + d, y - d - h), (x + d, y + d), (x - d - w, y - d - h), (x - d - w, y + d),
                    (x + r, y - h / 2), (x - r - w, y - h / 2), (x - w / 2, y - r - h), (x - w / 2, y + r))):
                box = (left, top, left + w, top + h)
                if left < gap or top < gap or box[2] > self.width - gap or box[3] > self.height - gap:
                    continue
                cost = sum(overlaps(box, t) for t in self.taken) / (w * h) + rank * 0.004 + (scale - 1) * 0.02
                if best is None or cost < best[0]:
                    best = (cost, box)
        if best is None and force:   # a ring larger than the image: the label goes inside
            left, top = min(max(x - w / 2, gap), self.width - w - gap), min(max(y - h / 2, gap), self.height - h - gap)
            best = (0, (left, top, left + w, top + h))
        if best is None or (best[0] > 0.12 and not force):
            return None
        self.taken.append(best[1])
        return best[1]

    def place_on_edge(self, w, h, force=False):
        """The box of a label along the top or the bottom."""
        gap = h * 0.5
        boxes = [(left, top, left + w, top + h) for top in (gap, self.height - gap - h)
                 for left in (gap + (self.width - 2 * gap - w) * i / 4 for i in (2, 1, 3, 0, 4))]
        costs = [(sum(overlaps(box, t) for t in self.taken) / (w * h) + rank * 0.004, box) for rank, box in enumerate(boxes)]
        cost, box = min(costs)
        if cost > 0.12 and not force:
            return None
        self.taken.append(box)
        return box


# ---------------------------------------------------------------- 1. annotated photo

def ellipse_points(solution, obj, factor):
    """The outline of an object on the photo, from its size and position angle on the sky."""
    major = (obj.major_arcmin or 0) / 120
    minor = (obj.minor_arcmin or obj.major_arcmin or 0) / 120
    if obj.angle is None:   # unknown orientation: the circle which contains it
        minor = major
    angle = math.radians(obj.angle or 0)
    points = []
    for i in range(73):
        t = math.radians(i * 5)
        north = major * math.cos(t) * math.cos(angle) - minor * math.sin(t) * math.sin(angle)
        east = major * math.cos(t) * math.sin(angle) + minor * math.sin(t) * math.cos(angle)
        point = solution.to_pixel(obj.ra + east / max(0.05, math.cos(math.radians(obj.dec))), obj.dec + north, 3)
        if point is None:
            return []
        points.append((point[0] * factor, point[1] * factor))
    return points


def dashes(points, length):
    """An outline cut in dashes of the same length."""
    parts, part, room, on = [], [points[0]] if points else [], length, True
    for a, b in zip(points, points[1:]):
        total = math.hypot(b[0] - a[0], b[1] - a[1])
        done = 0
        while total - done > room:
            done += room
            p = a[0] + (b[0] - a[0]) * done / total, a[1] + (b[1] - a[1]) * done / total
            if on:
                parts.append(part + [p])
            part, room, on = [p], length, not on
        room -= total - done
        part.append(b)
    return parts + ([part] if on and len(part) > 1 else [])


def tangled(rings, main, allowed=1):
    """The names of the rings to replace by a small mark, so that few of them cross. rings: {name: (x, y, radius)}"""
    def crossings(name):
        x, y, r = rings[name]
        return sum(abs(r - r2) < math.hypot(x - x2, y - y2) < r + r2
                   for other, (x2, y2, r2) in rings.items() if other != name and other not in dots)

    dots = set()
    while True:
        counts = {name: crossings(name) for name in rings if name not in dots}
        if sum(counts.values()) / 2 <= allowed:
            return dots
        # The most tangled one, the largest if equal
        dots.add(max((n for n in counts if n != main), key=lambda n: (counts[n], rings[n][2])))


def wrap(value, f, width):
    lines = [""]
    for word in value.split(" "):
        if lines[-1] and f.getlength(f"{lines[-1]} {word}") > width:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return lines


RA_STEPS = [n / 240 for n in (1, 2, 5, 10, 20, 30, 60, 120, 300, 600, 1200, 1800, 3600, 7200, 10800)]   # from 1 s to 3 h
DEC_STEPS = [n / 3600 for n in (5, 10, 20, 30, 60, 120, 300, 600, 1200, 1800, 3600, 7200, 18000, 36000, 72000)]


def tick_text(value, step, is_ra):
    """A round coordinate, without the units that are always zero."""
    total = round(abs(value) * 240) if is_ra else round(abs(value) * 3600)
    if is_ra:
        total = round((value % 360) * 240) % 86400
    a, b, c = total // 3600, total // 60 % 60, total % 60
    units = "hms" if is_ra else "°′″"
    text = f"{a}{units[0]}"
    unit = step * (240 if is_ra else 3600)
    if unit < 3600:
        text += f"{b:02d}{units[1]}"
    if unit < 60:
        text += f"{c:02d}{units[2]}"
    return text if is_ra else ("−" if value < 0 and total else "+" if total else "") + text


def draw_axes(page, box, to_sky, size):
    """The border of a figure, graduated in right ascension and declination. to_sky: from a point of the figure, whose
    origin is its top left corner."""
    d = ImageDraw.Draw(page)
    left, top, right, bottom = box
    width, height, n = right - left, bottom - top, 160
    edges = {}
    for name, start, end in (("bottom", (0, height), (width, height)), ("top", (0, 0), (width, 0)),
                             ("left", (0, height), (0, 0)), ("right", (width, height), (width, 0))):
        samples, last = [], None
        for i in range(n + 1):
            point = start[0] + (end[0] - start[0]) * i / n, start[1] + (end[1] - start[1]) * i / n
            place = to_sky(*point)
            if place:
                ra = place[0] if last is None else last + (place[0] - last + 180) % 360 - 180   # no jump at 0h
                last = ra
                samples.append((*point, ra, place[1]))
        edges[name] = samples
    d.rectangle((left - 2, top - 2, right + 1, bottom + 1), outline=INK, width=2)
    f, small = font(size), size * 0.4

    def span(samples, axis):
        values = [p[axis] for p in samples]
        return max(values) - min(values) if values else 0

    low = edges["bottom"]
    if len(low) < 2 or len(edges["left"]) < 2:
        return
    shrink = max(0.02, math.cos(math.radians(sum(p[3] for p in low) / len(low))))
    ra_below = span(low, 2) * shrink >= span(low, 3)   # else the photo lies on its side
    for name, samples in edges.items():
        level = name in ("bottom", "top")
        axis = 2 if ra_below == level else 3
        reference = edges["bottom" if level else "left"]
        wanted = max(1e-6, span(reference, axis)) / max(2, min(6, (width if level else height) / (size * 7)))
        step = next((v for v in (RA_STEPS if axis == 2 else DEC_STEPS) if v >= wanted), 45 if axis == 2 else 30)
        used = []
        for a, b in zip(samples, samples[1:]):
            lower, upper = sorted((a[axis], b[axis]))
            for k in range(math.ceil(lower / step), math.floor(upper / step) + 1):
                t = (k * step - a[axis]) / ((b[axis] - a[axis]) or 1)
                x, y = left + a[0] + (b[0] - a[0]) * t, top + a[1] + (b[1] - a[1]) * t
                tick = size * 0.5
                inwards = {"bottom": (0, -1), "top": (0, 1), "left": (1, 0), "right": (-1, 0)}[name]
                dx, dy = along(to_sky, x - left, y - top, inwards, axis - 2)
                dx, dy = dx * tick, dy * tick
                d.line((x, y, x + dx, y + dy), fill=PAPER, width=2)   # inwards, over the dark sky
                text = tick_text(k * step, step, axis == 2)
                half = f.getlength(text) / 2
                place = x if level else y
                if name not in ("bottom", "left") or any(abs(place - u) < half + v + size * 0.6 for u, v in used) \
                        or not (left if level else top) + half <= place <= (right if level else bottom) - half:
                    continue
                used.append((place, half))
                if level:
                    d.text((x, bottom + small), text, font=f, fill=INK, anchor="mt")
                else:
                    vertical(page, left - small, y, text, f)
        if name in ("bottom", "left"):
            label = "Right ascension (J2000)" if axis == 2 else "Declination (J2000)"
            if level:
                d.text(((left + right) / 2, bottom + small + size * 1.4), label, font=f, fill=INK, anchor="mt")
            else:
                vertical(page, left - small - size * 1.4, (top + bottom) / 2, label, f)


def along(to_sky, x, y, inwards, axis):
    """The direction of the line of constant right ascension (axis 0) or declination (1), towards the inside."""
    x, y = x + inwards[0] * 3, y + inwards[1] * 3
    here, right, down = to_sky(x, y), to_sky(x + 1, y), to_sky(x, y + 1)
    if not (here and right and down):
        return inwards
    gx, gy = ((p[axis] - here[axis] + 180) % 360 - 180 for p in (right, down))
    n = math.hypot(gx, gy)
    if not n:
        return inwards
    dx, dy = -gy / n, gx / n
    side = dx * inwards[0] + dy * inwards[1]
    if abs(side) < 0.4:   # nearly along the border
        return inwards
    return (dx, dy) if side > 0 else (-dx, -dy)


def vertical(page, right, y, value, f):
    """A text which reads upwards, on the left of a point."""
    w, h = math.ceil(f.getlength(value)) + 4, math.ceil(f.size * 1.3)
    image = Image.new("L", (w, h), 0)
    ImageDraw.Draw(image).text((w / 2, h * 0.8), value, font=f, fill=255, anchor="ms")
    image = image.transpose(Image.ROTATE_90)
    page.paste(INK, (round(right - h * 0.85), round(y - w / 2)), image)


def compass(solution, x, y, radius):
    """The arrows to north and east on the photo: [(name, end)]"""
    center = solution.to_pixel(solution.ra, solution.dec)
    step = min(solution.reach * 0.2, 1)
    arrows = []
    for name, ra, dec in (("N", solution.ra, solution.dec + step),
                          ("E", solution.ra + step / max(0.02, math.cos(math.radians(solution.dec))), solution.dec)):
        point = solution.to_pixel(ra, dec)
        if point and center and abs(solution.dec) <= 89:
            dx, dy = point[0] - center[0], point[1] - center[1]
            n = math.hypot(dx, dy) or 1
            arrows.append((name, dx / n * radius, dy / n * radius))
    # Moved so that both arrows fit in a square around the point
    ox = -(max(0, *[a[1] for a in arrows]) + min(0, *[a[1] for a in arrows])) / 2 if len(arrows) == 2 else 0
    oy = -(max(0, *[a[2] for a in arrows]) + min(0, *[a[2] for a in arrows])) / 2 if len(arrows) == 2 else 0
    return (x + ox, y + oy), arrows


def scale_bar(solution, room, factor):
    """The length of a bar of a round angle, and this angle."""
    nice = [n / 3600 for n in (10, 20, 30)] + [n / 60 for n in (1, 2, 5, 10, 20, 30)] + [1, 2, 5, 10, 20]
    per_pixel = solution.scale / 3600 / factor
    bar = max([n for n in nice if n / per_pixel <= room] or nice[:1])
    return bar / per_pixel, f"{bar:g}°" if bar >= 1 else f"{bar * 60:.0f}′" if bar >= 1 / 60 else f"{bar * 3600:.0f}″"


def annotated(scene, photo, path):
    solution = scene.solution
    factor = 1800 / max(photo.size)
    size = round(photo.width * factor), round(photo.height * factor)
    image = photo.convert("RGB")
    if size != image.size:
        image = image.resize(size, Image.LANCZOS)
    width, height = size
    # A phone shows the page about 390 points wide, whatever its size in pixels: texts of 8 points there
    zoom = max(1, width / 1210)
    unit = 21 * zoom
    ss = 2
    layer = Image.new("RGBA", (width * ss, height * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)   # replaces the pixels: drawing with a transparent color erases
    thin = 3 * ss

    def polyline(points, color, w=thin, shadow=True):
        points = [(x * ss, y * ss) for x, y in points]
        if shadow:
            d.line(points, fill=(0, 0, 0, 120), width=w + 2 * ss, joint="curve")
        d.line(points, fill=color, width=w, joint="curve")

    # Constellation figures, when the field is wide enough to show some
    texts = []
    if solution.reach > 6:
        for code, *coords in sky()["lines"]:
            seen = []
            for k in range(0, len(coords) - 2, 2):
                a, b = (solution.to_pixel(coords[k + j], coords[k + j + 1], 1.3) for j in (0, 2))
                if a and b and (solution.contains(a) or solution.contains(b)):
                    polyline([(a[0] * factor, a[1] * factor), (b[0] * factor, b[1] * factor)], GREEN + (150,), 2 * ss)
                    seen += [p for p in (a, b) if solution.contains(p)]
            if len(seen) >= 4:
                texts.append((sum(p[0] for p in seen) / len(seen) * factor, sum(p[1] for p in seen) / len(seen) * factor,
                              0, sky()["names"].get(code, code), unit * 1.3, False, []))

    # Deep sky objects. Few enough to stay readable; faint complexes only when there's nothing better.
    most = 9
    chosen = []
    for obj, point in scene.objects:
        minor_catalog = obj.designation.startswith(("LBN", "LDN"))
        if len(chosen) >= (4 if minor_catalog else most):
            continue
        if (obj.major_arcmin or 0) / 60 > 3 * solution.reach and obj is not scene.main:
            continue
        if solution.reach >= 15 and not (obj.messier or obj.common_name):
            continue
        # Faint stars of the NGC and IC, and the components of multiple galaxies
        if (kind(obj) == "Star" and "star" in obj.type or " NED" in obj.name) and obj is not scene.main:
            continue
        chosen.append((obj, point))

    def radius_of(obj, point):
        return max((math.hypot(px - point[0] * factor, py - point[1] * factor)
                    for px, py in ellipse_points(solution, obj, factor)), default=0)

    # A cluster and its nebula, under the same name: one mark, with both designations
    largest = 0.75 * math.hypot(width, height)   # no ring beyond
    subject = scene.main.name if scene.main else None
    named = {o.name: " / ".join(filter(None, (o.name, common_name(o)))) for o, _ in chosen}
    for i, (a, pa) in enumerate(list(chosen)):
        for b, pb in chosen[i + 1:]:
            if "Galaxy" not in (kind(a), kind(b)) and common_name(a) and common_name(a) == common_name(b) and (a, pa) in chosen and (b, pb) in chosen:
                ra, rb = radius_of(a, pa), radius_of(b, pb)
                if math.hypot(pa[0] - pb[0], pa[1] - pb[1]) * factor < max(ra, rb):
                    kept, gone = ((b, pb), (a, pa)) if ra >= largest > rb or rb > ra and rb < largest else ((a, pa), (b, pb))
                    named[kept[0].name] = f"{a.name} / {b.name} / {common_name(a)}"
                    if subject == gone[0].name:
                        subject = kept[0].name
                    chosen.remove(gone)
    rings = {}
    for obj, point in chosen:
        x, y = point[0] * factor, point[1] * factor
        radius = max((math.hypot(px - x, py - y) for px, py in ellipse_points(solution, obj, factor)), default=0)
        if unit * 3 < radius < largest:
            rings[obj.name] = (x, y, radius)
    dots = tangled(rings, subject)
    obstacles, borders, private = [], {}, {}
    for obj, point in reversed(chosen):
        x, y = point[0] * factor, point[1] * factor
        outline = ellipse_points(solution, obj, factor)
        radius = max((math.hypot(px - x, py - y) for px, py in outline), default=0)
        if radius < unit * 0.7:
            radius = unit * 0.7
            outline = [(x + radius * math.cos(math.radians(a)), y + radius * math.sin(math.radians(a)))
                       for a in range(0, 361, 10)]
        shapes = []
        if obj.name in dots:
            radius = unit * 0.8   # around its center, often a star which stays visible
            outline = [(x + radius * math.cos(math.radians(a)), y + radius * math.sin(math.radians(a)))
                       for a in range(0, 361, 10)]
            shapes.append((outline, GREEN + (255,), thin))
            near = unit * 2.6   # the labels of the other objects stay away, or they would seem to name this one
            private[obj.name] = (x - near, y - near, x + near, y + near)
        elif radius < largest:
            if obj.designation.startswith(("LBN", "LDN")):   # dashed: their positions and sizes are rough
                shapes += [(part, GREEN + (255,), thin) for part in dashes(outline, unit * 0.8)]
            else:
                shapes.append((outline, GREEN + (255,), thin))
        texts.insert(0, (x, y, radius, named[obj.name], unit * 1.35, obj.name, shapes))
        borders[obj.name] = outline
        if radius >= largest:
            continue
        if radius < unit * 3:
            obstacles += [(x - radius, y - radius, x + radius, y + radius)] * 3   # never hidden by a label
        else:   # labels avoid the lines, and the core of the objects
            t = unit * 0.3
            obstacles += [(px - t, py - t, px + t, py + t) for px, py in outline]
            if radius < 0.35 * min(width, height):   # in a larger one, other objects have to be named
                core = min(radius * 0.35, unit * 5)
                obstacles.append((x - core, y - core, x + core, y + core))

    # Stars: the ones with a name, then HD numbers when there's little else to show
    picked = [(s, p, star_name(s)) for s, p in scene.named_stars if s[4]][:4]
    if len(picked) < 3:
        picked += [(s, p, star_name(s)) for s, p in scene.named_stars if not s[4]][:3 - len(picked)]
    if len(picked) + len(chosen) < 4:
        picked += [(s, p, f"HD {s[8]}") for s, p in scene.stars if s[8] and not star_name(s)][:4 - len(picked) - len(chosen)]
    marked = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in private.values()]   # no cross over these marks
    for star, point, name in picked:
        x, y = point[0] * factor, point[1] * factor
        r = unit * 0.62
        if not (unit * 3 < x < width - unit * 3 and unit * 3 < y < height - unit * 3):
            continue
        if any(math.hypot(x - mx, y - my) < unit * 2.6 for mx, my in marked):   # double stars are marked once
            continue
        marked.append((x, y))
        shapes = [([(x + dx * r, y + dy * r), (x + dx * r * 1.9, y + dy * r * 1.9)], GREEN + (255,), thin)
                  for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]   # an open cross leaves the star visible
        texts.append((x, y, r * 1.6, name, unit * 1.15, False, shapes))
        obstacles += [(x - r * 1.9, y - r * 1.9, x + r * 1.9, y + r * 1.9)] * 2

    labels, placed, drawn = Labels(width, height, obstacles + list(private.values()) * 5), [], []
    for x, y, radius, value, points, wanted, shapes in texts:
        own = private.get(wanted)
        if own:
            labels.taken = [t for t in labels.taken if t is not own]
        main = bool(wanted) and wanted == subject
        border = borders.get(wanted, ()) if radius > unit * 2 else ()
        # No room for the common name: the designation alone may fit
        for text in dict.fromkeys((value, value.split(" / ")[0])):
            f = fit_font(text, points, width * 0.8, "Regular", smallest=unit)
            text = ellipsis(text, f, width * 0.8)
            w, h = text_size(text, f)
            if wanted and radius >= largest:   # it fills the photo: named along an edge, away from the other rings
                box = labels.place_on_edge(w, h, force=main)
            else:
                box = labels.place(x, y, radius, w, h, border=border, force=main)
            if box:   # some space between two labels, or they would read as one
                labels.taken.append((box[0] - unit, box[1] - unit * 0.8, box[2] + unit, box[3] + unit * 0.8))
                break
        if own:
            labels.taken += [own] * 5
        if box:   # a mark without its name would be a riddle: both are drawn, or none
            placed.append((box, text, f))
            if shapes:
                drawn.append((radius, x, y, borders.get(wanted, ()), shapes))
    # The large rings first: they are interrupted around the small objects, and under the names
    drawn.sort(key=lambda r: -r[0])
    for i, (radius, x, y, border, shapes) in enumerate(drawn):
        crossing = [r for r, _, _, points, _ in drawn[:i]
                    if any(math.hypot(px - x, py - y) < radius * 1.3 for px, py in points)]
        if crossing and min(crossing) > 2 * radius:
            hole = [((x + (px - x) * 1.12) * ss, (y + (py - y) * 1.12) * ss) for px, py in border] \
                or [((x + dx * radius * 1.2) * ss, (y + dy * radius * 1.2) * ss) for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1))]
            d.polygon(hole, fill=(0, 0, 0, 0))
        for shape in shapes:
            polyline(*shape)
    for box, _, _ in placed:
        gap = unit * 0.25
        d.rectangle([v * ss for v in (box[0] - gap, box[1], box[2] + gap, box[3])], fill=(0, 0, 0, 0))
    layer = layer.resize(size, Image.LANCZOS)
    image.paste(layer.convert("RGB"), (0, 0), layer.getchannel("A"))
    d = ImageDraw.Draw(image)
    for box, text, f in placed:
        d.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), text, font=f, fill=GREEN, anchor="mm",
               stroke_width=3, stroke_fill=SKY)

    # The page: graduated axes, then a caption, the scale and the directions under the photo, which may be signed
    def z(value):
        return round(value * zoom)

    left, top, side = z(96), 24, 26
    room = width - z(360)
    size_text = z(28)
    bold, plain = font(size_text, "Bold"), font(size_text)
    head = wrap(f"{scene.title}. {scene.subtitle}.", bold, room)
    dashed = any(len(shapes) > 4 for _, _, _, border, shapes in drawn if border)
    facts = wrap(f"Center RA {ra_text(solution.ra)}, Dec {dec_text(solution.dec)}. Field {angle_text(solution.field_width)} × "
                 f"{angle_text(solution.field_height)}, {solution.scale:.2f}″/px. {solution.stars:,} stars matched."
                 + (" Dashed: approximate outline." if dashed else ""), plain, room)
    y = top + height + z(100)
    page = Image.new("RGB", (width + left + side, round(y + max(z(130), (len(head) + len(facts)) * size_text * 1.4 + 20))), PAPER)
    page.paste(image, (left, top))
    draw_axes(page, (left, top, left + width, top + height), lambda px, py: solution.to_sky(px / factor, py / factor), z(24))
    d = ImageDraw.Draw(page)
    bar, value = scale_bar(solution, z(170), factor)
    x, f = left + width - z(160) - bar, font(z(24))
    d.line((x, y + z(50), x + bar, y + z(50)), fill=INK, width=z(3))
    for end in (x, x + bar):
        d.line((end, y + z(42), end, y + z(58)), fill=INK, width=z(3))
    d.text((x + bar / 2, y + z(36)), value, font=f, fill=INK, anchor="ms")
    (cx, cy), arrows = compass(solution, left + width - z(60), y + z(46), z(56))
    for name, dx, dy in arrows:
        d.line((cx, cy, cx + dx, cy + dy), fill=INK, width=z(3))
        d.polygon([(cx + dx * 1.1, cy + dy * 1.1)] + [(cx + dx * 0.8 + side * dy * 0.12, cy + dy * 0.8 - side * dx * 0.12)
                                                      for side in (1, -1)], fill=INK)
        d.text((cx + dx * 1.42, cy + dy * 1.42), name, font=f, fill=INK, anchor="mm")
    for lines, f in ((head, bold), (facts, plain)):
        for line in lines:
            d.text((left, y), line, font=f, fill=INK)
            y += size_text * 1.4
    return save(page, path)


# ---------------------------------------------------------------- 2 and 3. sky charts

class Chart:
    """A stereographic chart, north up and east left."""

    def __init__(self, ra, dec, field, width, height):
        self.ra0, self.dec0 = math.radians(ra), math.radians(dec)
        self.width, self.height = width, height
        self.k = width / 2 / (2 * math.tan(math.radians(field / 4)))
        self.field = field
        self.ra, self.dec = ra, dec

    def project(self, ra, dec, limit=150):
        ra, dec = math.radians(ra) - self.ra0, math.radians(dec)
        c = math.sin(self.dec0) * math.sin(dec) + math.cos(self.dec0) * math.cos(dec) * math.cos(ra)
        if c < math.cos(math.radians(limit)):
            return None
        m = 2 / (1 + c) * self.k
        return (self.width / 2 - m * math.cos(dec) * math.sin(ra),
                self.height / 2 - m * (math.cos(self.dec0) * math.sin(dec) - math.sin(self.dec0) * math.cos(dec) * math.cos(ra)))

    def unproject(self, px, py):
        x, y = -(px - self.width / 2) / self.k, -(py - self.height / 2) / self.k
        rho = math.hypot(x, y)
        if rho < 1e-12:
            return self.ra, self.dec
        c = 2 * math.atan(rho / 2)
        dec = math.asin(max(-1, min(1, math.cos(c) * math.sin(self.dec0) + y * math.sin(c) * math.cos(self.dec0) / rho)))
        ra = self.ra0 + math.atan2(x * math.sin(c), rho * math.cos(self.dec0) * math.cos(c) - y * math.sin(self.dec0) * math.sin(c))
        return math.degrees(ra) % 360, math.degrees(dec)

    def visible(self, point, margin=0):
        return point is not None and -margin <= point[0] <= self.width + margin and -margin <= point[1] <= self.height + margin


def warp_photo(chart, solution, photo):
    """The photo as it lies on the sky, as a layer of the chart."""
    corners = [chart.project(*p) for p in solution.corners() if p]
    edge = [chart.project(*p) for p in (solution.to_sky(solution.width * i / 8, y) for i in range(9)
                                        for y in (0, solution.height - 1)) if p]
    points = [p for p in corners + edge if p]
    if len(points) < 4:
        return None, None
    left, top = max(0, math.floor(min(p[0] for p in points)) - 2), max(0, math.floor(min(p[1] for p in points)) - 2)
    right = min(chart.width, math.ceil(max(p[0] for p in points)) + 2)
    bottom = min(chart.height, math.ceil(max(p[1] for p in points)) + 2)
    # Reduced first to about the resolution of the chart, otherwise the stars would twinkle
    shrink = min(1.0, chart.field / chart.width * 3600 / solution.scale and
                 solution.scale / (chart.field / chart.width * 3600) * 1.3)
    small = photo.convert("RGBA").resize((max(8, round(photo.width * shrink)), max(8, round(photo.height * shrink))),
                                         Image.LANCZOS)
    fx, fy = small.width / photo.width, small.height / photo.height
    step = max(4, min(32, max(right - left, bottom - top) // 24))
    mesh = []

    @lru_cache(maxsize=None)
    def source(x, y):
        p = solution.to_pixel(*chart.unproject(x, y))
        return p and ((p[0] + 0.5) * fx, (p[1] + 0.5) * fy)

    for y in range(top, bottom, step):
        for x in range(left, right, step):
            x2, y2 = min(x + step, right), min(y + step, bottom)
            quad = [source(*c) for c in ((x, y), (x, y2), (x2, y2), (x2, y))]
            if all(quad) and max(q[0] for q in quad) > 0 and max(q[1] for q in quad) > 0 \
                    and min(q[0] for q in quad) < small.width and min(q[1] for q in quad) < small.height:
                mesh.append(((x - left, y - top, x2 - left, y2 - top), [v for q in quad for v in q]))
    if not mesh or right <= left or bottom <= top:
        return None, None
    return small.transform((right - left, bottom - top), Image.MESH, mesh, Image.BICUBIC), (left, top)


def outline(chart, solution):
    w, h, n = solution.width - 1, solution.height - 1, 12
    border = [(w * i / n, 0) for i in range(n)] + [(w, h * i / n) for i in range(n)] \
        + [(w - w * i / n, h) for i in range(n)] + [(0, h - h * i / n) for i in range(n + 1)]
    points = [(p := solution.to_sky(*b)) and chart.project(*p) for b in border]
    return points if all(points) else []


CHART = 1370, 790   # the figure, in a page of 1500 x 1000


def draw_chart(scene, photo, path, field, title, wide, least=0):
    """Returns the path, or None when fewer than `least` other objects could be named on the chart."""
    solution = scene.solution
    (width, height), ss = CHART, 2
    chart = Chart(solution.ra, solution.dec, field, width * ss, height * ss)
    image = Image.new("RGB", (chart.width, chart.height), SKY)

    # Milky Way, computed on a coarse grid since it's blurred
    cell = 16
    glow = Image.new("L", (chart.width // cell + 1, chart.height // cell + 1), 0)
    pixels, bright = glow.load(), milky_way().load()
    for y in range(glow.height):
        for x in range(glow.width):
            l, b = galactic(*chart.unproject((x + 0.5) * cell, (y + 0.5) * cell))
            pixels[x, y] = bright[int(l * 4) % 1440, max(0, min(719, int((90 - b) * 4)))]
    glow = glow.filter(ImageFilter.GaussianBlur(1.2)).resize((glow.width * cell, glow.height * cell), Image.BICUBIC)
    glow = glow.crop((0, 0, *image.size)).point(lambda v: v * (0.3 if wide else 0.2))
    image.paste((190, 190, 190), (0, 0), glow)

    d = ImageDraw.Draw(image, "RGBA")
    # Grid
    ra_step, dec_step = ((30, 15) if field > 40 else (15, 5) if field > 14 else (5, 2) if field > 5 else (1, 0.5) if field > 1.5 else (.25, .125))
    if abs(solution.dec) + field / 2 > 80:
        ra_step = max(ra_step, 30)
    reach = field * 0.62

    def curve(points, color, w):
        run = []
        for p in points + [None]:
            if p and chart.visible(p, chart.width * 0.4):
                run.append(p)
            else:
                if len(run) > 1:
                    d.line(run, fill=color, width=w, joint="curve")
                run = []

    low, high = max(-90, solution.dec - reach), min(90, solution.dec + reach)
    dec = math.ceil(low / dec_step) * dec_step
    span = min(180, reach / max(0.03, math.cos(math.radians(min(89, max(abs(low), abs(high)))))))
    while dec <= high:
        curve([chart.project(solution.ra - span + span * i / 60, dec) for i in range(121)], (255, 255, 255, 38), ss)
        dec += dec_step
    k = math.ceil((solution.ra - span) / ra_step)
    while k * ra_step <= solution.ra + span and k * ra_step < solution.ra - span + 360:
        curve([chart.project(k * ra_step, low + (high - low) * i / 60) for i in range(61)], (255, 255, 255, 38), ss)
        k += 1

    # Constellation figures
    names = []
    for code, *coords in sky()["lines"]:
        seen = []
        for i in range(0, len(coords) - 2, 2):
            a, b = chart.project(*coords[i:i + 2]), chart.project(*coords[i + 2:i + 4])
            if a and b and (chart.visible(a, 400) or chart.visible(b, 400)):
                d.line((*a, *b), fill=FIGURES, width=round(1.5 * ss))
                seen += [p for p in (a, b) if chart.visible(p)]
        if len(seen) >= 3:
            names.append((sum(p[0] for p in seen) / len(seen), sum(p[1] for p in seen) / len(seen),
                          sky()["names"].get(code, code)))

    # Stars
    limit = 5.6 if field > 40 else 7.0 if field > 14 else 9.0 if field > 5 else 12
    faintest = limit + 0.5
    named, dots = [], []
    for star in stars():
        if star[2] > limit:
            break
        if abs(star[1] - solution.dec) > field:
            continue
        p = chart.project(star[0], star[1])
        if chart.visible(p):
            r = ss * (0.8 + 1.05 * max(0, faintest - star[2]) ** 1.05 * (0.72 if field > 40 else 0.62))
            d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=PAPER)
            if star[4] and star[2] < (2.3 if field > 40 else 5):
                named.append((p[0], p[1], r, star[4]))
                dots.append((p[0] - r - 4 * ss, p[1] - r - 4 * ss, p[0] + r + 4 * ss, p[1] + r + 4 * ss))

    # The photo, where it is on the sky
    layer, at = warp_photo(chart, solution, photo)
    border = outline(chart, solution)
    extent = max((abs(p[i] - q[i]) for p in border for q in border for i in (0, 1)), default=0)
    if layer:
        image.paste(layer.convert("RGB"), at, layer.getchannel("A"))
    if border:
        d.line(border, fill=GREEN, width=round(2.4 * ss), joint="curve")
    box = (min(p[0] for p in border), min(p[1] for p in border), max(p[0] for p in border), max(p[1] for p in border)) \
        if border else (chart.width / 2,) * 2 + (chart.width / 2,) * 2
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    if extent < 150 * ss:   # small on this chart: a target makes it visible
        r = max(extent * 0.75, 26 * ss)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=GREEN, width=round(2.4 * ss))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            d.line((cx + dx * r, cy + dy * r, cx + dx * r * 1.45, cy + dy * r * 1.45), fill=GREEN, width=round(2.4 * ss))
        box = (cx - r * 1.45, cy - r * 1.45, cx + r * 1.45, cy + r * 1.45)

    # Other objects around
    shown, rings = [] if wide else selection(chart, solution, ss), []
    for _, p, r in shown:
        t = 5 * ss
        rings += [(p[0] + r * math.cos(a) - t, p[1] + r * math.sin(a) - t, p[0] + r * math.cos(a) + t, p[1] + r * math.sin(a) + t)
                  for a in (math.radians(b) for b in range(0, 360, 15))] if r > 20 * ss else [(p[0] - r, p[1] - r, p[0] + r, p[1] + r)]
    labels = Labels(chart.width, chart.height, [box] + rings + dots)
    texts = []
    f = font(36 * ss)
    value = scene.title
    w, h = text_size(value, f)
    texts.append((labels.place(cx, cy, (box[3] - box[1]) / 2, w, h) if wide else None, value, f, GREEN, h))
    if texts[0][0]:   # some space around the title
        a = texts[0][0]
        labels.taken.append((a[0] - 20 * ss, a[1] - 14 * ss, a[2] + 20 * ss, a[3] + 14 * ss))
    if not wide:
        for obj, p, r in shown:
            f = font(31 * ss)
            value = " / ".join(filter(None, (obj.name, common_name(obj))))
            w, h = text_size(value, f)
            d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), outline=PAPER, width=2 * ss)
            if box[0] < p[0] < box[2] and box[1] < p[1] < box[3]:   # under the target: its label is outside, with a line
                away = max(box[2] - box[0], box[3] - box[1]) / 2 * 1.05
                angle = math.atan2(p[1] - cy, p[0] - cx)
                ends = [(cx + away * math.cos(angle + t), cy + away * math.sin(angle + t)) for t in (0, .25, -.25, .5, -.5)]
                place = labels.place(cx, cy, away, w, h, border=ends)
                if place:
                    end = min(max(p[0], place[0]), place[2]), min(max(p[1], place[1]), place[3])
                    n = math.hypot(end[0] - p[0], end[1] - p[1]) or 1
                    d.line((p[0] + (end[0] - p[0]) * r / n, p[1] + (end[1] - p[1]) * r / n, *end), fill=PAPER, width=2 * ss)
            else:
                place = labels.place(*p, r, w, h)
                if place is None and common_name(obj):
                    value = obj.name
                    w, h = text_size(value, f)
                    place = labels.place(*p, r, w, h)
            texts.append((place, value, f, PAPER, h))
        scene.nearby = [obj for (obj, _, _), t in zip(shown, texts[1:]) if t[0]]   # the same ones in the table
        if len(scene.nearby) < least:
            return None
    for x, y, r, value in named[:9]:
        f = font(27 * ss)
        w, h = text_size(value, f)
        texts.append((labels.place(x, y, r, w, h), value, f, NAMES, h))
    for x, y, value in names:
        f = font(29 * ss)
        w, h = text_size(value, f)
        texts.append((labels.place(x, y, 0, w, h), value, f, (150, 150, 150), h))
    for place, value, f, color, h in texts:
        if place:
            d.text((place[0], place[1] + h / 2), value, font=f, fill=color, anchor="lm", stroke_width=2 * ss, stroke_fill=SKY)

    page = Image.new("RGB", (1500, 1000), PAPER)
    left, top = 106, 88
    page.paste(image.resize((width, height), Image.LANCZOS), (left, top))
    draw_axes(page, (left, top, left + width, top + height), lambda x, y: chart.unproject(x * ss, y * ss), 29)
    d = ImageDraw.Draw(page)
    note = f"{angle_text(field)} wide, north up, east left"
    d.text((left + width, 60), note, font=font(29), fill=INK, anchor="rs")
    f = fit_font(title, 40, width - font(29).getlength(note) - 40, "Bold")
    d.text((left, 60), title, font=f, fill=INK, anchor="ls")
    return save(page, path)


def selection(chart, solution, ss=1):
    """The famous objects to show on a chart around the photo: [(object, point, radius)]. Not those which would touch a
    more famous one: their names would pile up."""
    shown = []
    for obj in around(solution, 0, chart.field * 0.62):
        p = chart.project(obj.ra, obj.dec)
        r = max(9 * ss, (obj.major_arcmin or 0) / 120 / chart.field * chart.width)
        if chart.visible(p, -20 * ss) and r <= chart.width / 4 and not solution.contains(solution.to_pixel(obj.ra, obj.dec)) \
                and all(math.hypot(p[0] - q[0], p[1] - q[1]) > max(r, s) + 22 * ss for _, q, s in shown):
            shown.append((obj, p, r))
            if len(shown) == 9:
                break
    return shown


def targets(solution, field):
    """How many famous objects a chart of this width shows, out of the photo."""
    return len(selection(Chart(solution.ra, solution.dec, field, *CHART), solution))


def around(solution, nearest, farthest):
    """Famous objects between two distances from the center of the image, the most famous first."""
    return [o for o in neighbours() if nearest <= separation(solution.ra, solution.dec, o.ra, o.dec) < farthest]


# ---------------------------------------------------------------- 4. identity card

def moon_disk(size):
    """A full Moon with its main seas, drawn at the size needed."""
    n = 600
    moon = Image.new("RGB", (n, n), (222, 220, 210))
    d = ImageDraw.Draw(moon)
    for x, y, rx, ry in ((-.28, -.45, .27, .22), (.18, -.38, .17, .15), (.33, -.14, .2, .16), (.62, -.28, .1, .13),
                         (.55, .05, .13, .18), (.36, .15, .1, .1), (-.58, -.1, .22, .42), (-.2, .28, .17, .14),
                         (-.5, .35, .13, .12), (-.1, -.05, .16, .08)):
        d.ellipse([n / 2 * (1 + v) for v in (x - rx, y - ry, x + rx, y + ry)], fill=(158, 158, 158))
    moon = moon.filter(ImageFilter.GaussianBlur(13))
    d = ImageDraw.Draw(moon)
    for x, y, r in ((-.12, .7, .045), (-.32, -.12, .035), (-.62, -.12, .025), (-.68, -.4, .025)):   # bright craters
        d.ellipse([n / 2 * (1 + v) for v in (x - r, y - r, x + r, y + r)], fill=(244, 243, 236))
    moon = moon.filter(ImageFilter.GaussianBlur(4))
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).ellipse((2, 2, n - 3, n - 3), fill=255)
    moon.putalpha(mask)
    return moon.resize((size, size), Image.LANCZOS)


def card(scene, photo, path):
    """The results as the table of an article: horizontal rules only."""
    solution = scene.solution
    width, height, left, right = 1500, 1000, 60, 1440
    image = Image.new("RGB", (width, height), PAPER)
    d = ImageDraw.Draw(image)

    def text(x, y, value, size, color=INK, weight="Regular", anchor="ls", room=None):
        f = font(size, weight)
        if room:
            f = fit_font(value, size, room, weight, smallest=size * 0.7)
            value = ellipsis(value, f, room)
        d.text((x, y), value, font=f, fill=color, anchor=anchor)

    def rule(y, w=2, start=left, end=right):
        d.line((start, y, end, y), fill=INK, width=w)

    text(left, 64, scene.title, 46, weight="Bold", room=right - left)
    text(left, 110, scene.subtitle, 32, room=right - left)
    rule(130, 4)
    facts = [("Right ascension (J2000)", ra_text(solution.ra)), ("Declination (J2000)", dec_text(solution.dec)),
             ("Field of view", f"{angle_text(solution.field_width)} × {angle_text(solution.field_height)}"),
             ("Pixel scale", f"{solution.scale:.2f}″/px"), ("Stars matched", f"{solution.stars:,}"),
             ("Highest at midnight", best_season(solution.ra))]
    for i, (label, value) in enumerate(facts):
        y = 176 + i * 47
        text(left, y, label, 32, GREY)
        text(840, y, value, 32, anchor="rs", room=340)

    # Field compared with the full Moon, 31' across
    x0, y0, area_w, area_h = 890, 148, 550, 220
    fw, fh = solution.field_width, solution.field_height
    moon = 31 / 60
    times = fw * fh / (math.pi * moon ** 2 / 4)
    said = f"{times:,.0f} times the area of the full Moon" if times >= 3 else \
        f"{times:.1f} times the area of the full Moon" if times >= 1 else f"{times * 100:.0f}% of the area of the full Moon"
    show_moon = moon / fh * area_h > 3
    total_w = fw + (moon * 1.25 if show_moon else 0)
    s = min(area_w / total_w, area_h / max(fh, moon if show_moon else fh))
    px, py = x0 + (area_w - total_w * s) / 2, y0 + (area_h - fh * s) / 2
    image.paste(photo.convert("RGB").resize((max(2, round(fw * s)), max(2, round(fh * s))), Image.LANCZOS), (round(px), round(py)))
    if show_moon:
        r = moon * s / 2
        mx, my = px + (fw + moon * 0.75) * s, y0 + area_h / 2
        disk = moon_disk(max(4, round(2 * r)))
        image.paste(disk.convert("RGB"), (round(mx - r), round(my - r)), disk.getchannel("A"))
        d.ellipse((mx - r, my - r, mx + r, my + r), outline=GREY, width=1)
    text(x0 + area_w / 2, 411, said, 30, GREY, anchor="ms", room=area_w)

    # Objects and stars
    entries = [(o.name, common_name(o) or type_name(o), angle_text(o.major_arcmin / 60) if o.major_arcmin else "")
               for o, _ in scene.objects]
    starred = [(star_name(s), f"star, mag. {s[2] + 0.0:.1f}".replace("-0.0", "0.0").replace("-", "−"),
                f"≈{int(float(s[9])):,} ly" if s[9] else "") for s, _ in scene.named_stars[:max(4, 14 - len(entries))]]
    keep = 14 - min(len(starred), 4)
    more = max(0, len(entries) - keep)
    rows = entries[:keep] + starred[:14 - min(len(entries), keep)]
    inside = {o.name for o, _ in scene.objects}
    near_ones = getattr(scene, "nearby", None) or [o for o in around(solution, 0, solution.reach + 16) if o.name not in inside
                                                   and not solution.contains(solution.to_pixel(o.ra, o.dec))]
    # The most famous come first: those are kept, then listed by distance
    close = sorted(near_ones[:7], key=lambda o: separation(solution.ra, solution.dec, o.ra, o.dec)) if len(rows) <= 7 else []
    near = [(o.name, common_name(o) or type_name(o), angle_text(separation(solution.ra, solution.dec, o.ra, o.dec))) for o in close]
    columns = [("In this image", "Size", rows[:7])]
    if near:
        columns.append(("Nearby targets", "Distance", near))
    elif len(rows) > 7:
        columns.append(("In this image (continued)", "Size", rows[7:]))
    rule(436, 4)
    for i, (head, last, lines) in enumerate(columns):
        x, w = (left, 660) if i == 0 else (780, 660)
        text(x, 479, head, 31, weight="Bold")
        text(x + w, 479, last, 31, weight="Bold", anchor="rs")
        for j, (name, what, size) in enumerate(lines):
            y = 543 + j * 56
            text(x, y, name, 32, room=190)
            text(x + 206, y, what, 32, GREY, room=330)
            text(x + w, y, size, 32, anchor="rs", room=118)
    rule(496)
    if not rows:
        text(left, 543, "No catalogued deep sky object: only stars.", 30, room=660)
    rule(908, 4)
    if more:
        text(left, 958, f"{more} more objects" + (" in the alt text" if more < 60 else ""), 29, GREY)
    text(right, 958, "Astrometric solution: Asterion", 29, GREY, anchor="rs")
    return save(image, path)


# ---------------------------------------------------------------- reply

def reply_text(scene, limit=300):
    solution = scene.solution
    lines = [f"🔭 {scene.title}", scene.subtitle, "",
             f"Center {ra_text(solution.ra)} · {dec_text(solution.dec)}",
             f"Field {angle_text(solution.field_width)} × {angle_text(solution.field_height)} · {solution.scale:.2f}″/px"]
    others = [o.name + (f" ({common_name(o)})" if common_name(o) else "") for o, _ in scene.objects if o is not scene.main]
    text = "\n".join(lines)
    if others:
        head = "\nAlso here: " if scene.main else "\nIn view: "
        shown = ""
        for i, name in enumerate(others):
            candidate = shown + (", " if shown else "") + name
            left = len(others) - i - 1
            if len(text + head + candidate) + (len(f" +{left} more") if left else 0) > limit:
                break
            shown = candidate
        else:
            i += 1
        if shown:
            text += head + shown + (f" +{len(others) - i} more" if i < len(others) < 60 else "")
    return text


def alt_text(scene, limit=1900):
    solution = scene.solution
    text = (f"Annotated photo: {scene.title}, {scene.subtitle}. Center RA {ra_text(solution.ra)}, Dec {dec_text(solution.dec)}. "
            f"Field {angle_text(solution.field_width)} by {angle_text(solution.field_height)}, {solution.scale:.2f} arcsec per pixel.")
    names = [o.name + (f" ({common_name(o)})" if common_name(o) else "") for o, _ in scene.objects]
    if names:
        text += " Objects: " + ", ".join(names) + "."
    named = [star_name(s) for s, _ in scene.named_stars[:15]]
    if named:
        text += " Stars: " + ", ".join(named) + "."
    return text if len(text) <= limit else text[:limit - 1].rsplit(",", 1)[0] + "…"


def render_all(solution, image_path, prefix):
    """Returns (reply text, [(image path, alt text), ...])."""
    scene = Scene(solution)
    with Image.open(image_path) as photo:
        photo = photo.convert("RGB")
    reach = solution.reach
    images = [(annotated(scene, photo, f"{prefix}_annotated.jpg"), alt_text(scene))]
    wide = min(170, max(70, reach * 3.2))
    images.append((draw_chart(scene, photo, f"{prefix}_sky.jpg", wide, f"Position in {scene.constellation}", True),
                   f"Sky chart, north up: this photo in the constellation {scene.constellation}, among its neighbours."))
    if reach < 12:
        near = max(9.0, reach * 6)   # wide enough to show other targets
        while near < 36 and targets(solution, near) < 5:
            near += 2
        first = next((o for o in around(solution, 0, near * 0.62)
                      if not solution.contains(solution.to_pixel(o.ra, o.dec))), None)
        if first and first not in [o for o, _, _ in selection(Chart(solution.ra, solution.dec, near, *CHART), solution)]:
            near *= 1.2   # the most famous one is just out of the chart
        chart = draw_chart(scene, photo, f"{prefix}_near.jpg", near, f"Targets near {scene.title if scene.main else 'this field'}", False, least=3)
        if chart:   # an almost empty chart would be of no use
            images.append((chart, f"Closer sky chart, {angle_text(near)} wide, with this photo at its place among the stars."))
    images.append((card(scene, photo, f"{prefix}_card.jpg"),
                   f"Table of results: {scene.title}, coordinates, field compared with the full Moon, "
                   f"highest at midnight in {best_season(solution.ra)}, and its main objects."))
    return reply_text(scene), images


if __name__ == "__main__":   # preview, without posting anything: python sky_render.py image.jpg output_prefix
    import logging
    import sys
    from local_solver import LocalSolver
    logging.basicConfig(level=logging.INFO)
    message, rendered = render_all(LocalSolver(logging.getLogger()).solve(sys.argv[1]), sys.argv[1], sys.argv[2])
    print(message.encode("ascii", "replace").decode(), *[p for p, _ in rendered], sep="\n")
