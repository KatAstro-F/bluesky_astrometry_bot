"""Draws the images of a reply from a local solution: annotated photo, place in the sky, surroundings, identity card."""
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

NIGHT, PANEL, LINE = (9, 13, 27), (18, 25, 46), (48, 62, 100)
WHITE, MUTED, ACCENT = (240, 244, 255), (150, 163, 196), (255, 196, 92)
KINDS = {  # label: color
    "Galaxy": (255, 196, 92),
    "Nebula": (255, 128, 160),
    "Cluster": (110, 214, 255),
    "Planetary nebula": (120, 240, 180),
    "Dark nebula": (178, 160, 235),
    "Star": (214, 226, 255),
}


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
    return ImageFont.truetype(os.path.join(DATA, f"Inter-{weight}.ttf"), max(8, round(size)))


# ---------------------------------------------------------------- texts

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
    "IC 4592": "Blue Horsehead Nebula",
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


def star_color(index):
    stops = ((-0.3, (166, 194, 255)), (0.3, (240, 244, 255)), (0.8, (255, 238, 205)), (1.6, (255, 190, 130)))
    if index <= stops[0][0]:
        return stops[0][1]
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if index <= b:
            t = (index - a) / (b - a)
            return tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))
    return stops[-1][1]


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


FRAME = 2000, 1333   # Bluesky crops the thumbnails of a grid to 3:2: an image of this shape is shown whole


def wrap(value, f, width):
    lines = [""]
    for word in value.split(" "):
        if lines[-1] and f.getlength(f"{lines[-1]} {word}") > width:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return lines


def fit_wrapped(value, size, width, most, weight="Regular", smallest=40):
    """The largest font which writes the text in at most this number of lines, and these lines."""
    while True:
        f = font(size, weight)
        lines = wrap(value, f, width)
        if size <= smallest or len(lines) <= most and max(f.getlength(line) for line in lines) <= width:
            return f, [ellipsis(line, f, width) for line in lines[:most]]
        size *= 0.94


def draw_compass(d, solution, cx, cy, radius):
    """The directions of north and east on the photo."""
    center = solution.to_pixel(solution.ra, solution.dec)
    step = min(solution.reach * 0.2, 1)
    for name, ra, dec, color in (("N", solution.ra, solution.dec + step, ACCENT),
                                 ("E", solution.ra + step / max(0.02, math.cos(math.radians(solution.dec))),
                                  solution.dec, MUTED)):
        point = solution.to_pixel(ra, dec)
        if not point or not center or abs(solution.dec) > 89:
            continue
        dx, dy = point[0] - center[0], point[1] - center[1]
        n = math.hypot(dx, dy) or 1
        dx, dy = dx / n, dy / n
        ex, ey = cx + dx * radius * 0.7, cy + dy * radius * 0.7
        d.line((cx, cy, ex, ey), fill=color, width=6)
        s = radius * 0.2
        d.polygon([(ex + dx * s, ey + dy * s), (ex - dy * s * .7, ey + dx * s * .7), (ex + dy * s * .7, ey - dx * s * .7)],
                  fill=color)
        d.text((cx + dx * radius * 1.2, cy + dy * radius * 1.2), name, font=font(38, "Bold"), fill=color, anchor="mm")


def draw_scale(d, solution, x, y, room, factor):
    """A scale bar from x, of a round angle."""
    nice = [n / 3600 for n in (10, 20, 30)] + [n / 60 for n in (1, 2, 5, 10, 20, 30)] + [1, 2, 5, 10, 20]
    per_pixel = solution.scale / 3600 / factor
    fitting = [n for n in nice if n / per_pixel <= room] or nice[:1]
    bar = min(fitting, key=lambda n: abs(math.log(n / (per_pixel * room * 0.8))))
    length = bar / per_pixel
    d.line((x, y, x + length, y), fill=WHITE, width=6)
    for end in (x, x + length):
        d.line((end, y - 14, end, y + 14), fill=WHITE, width=6)
    label = f"{bar:g}°" if bar >= 1 else f"{bar * 60:.0f}′" if bar >= 1 / 60 else f"{bar * 3600:.0f}″"
    d.text((x + length / 2, y - 38), label, font=font(38, "SemiBold"), fill=WHITE, anchor="mm")


def frame(scene, size):
    """The frame of the annotated photo: (image, size of the photo, its position, scale). The caption is large enough to
    be read in a thumbnail: beside the photo, or under it when it's wide."""
    solution = scene.solution
    width, height = FRAME
    ratio = size[0] / size[1]
    image = Image.new("RGB", FRAME, NIGHT)
    d = ImageDraw.Draw(image)
    facts = [f"RA {ra_text(solution.ra)}", f"Dec {dec_text(solution.dec)}",
             f"{angle_text(solution.field_width)} × {angle_text(solution.field_height)}", f"{solution.scale:.2f}″/px"]
    if ratio > 1.36:
        band = 258
        ph = min(height - band, round(width / ratio))
        pw = round(ph * ratio)
        band = height - ph
        at = ((width - pw) // 2, 0)
        top = ph + (band - 258) // 2
        d.rectangle((0, ph, width, ph + 7), fill=ACCENT)
        room = 1330
        f = fit_font(scene.title, 128, room, "Bold", smallest=70)
        d.text((44, top + 112), ellipsis(scene.title, f, room), font=f, fill=WHITE, anchor="ls")
        f = fit_font(scene.subtitle, 50, room, "SemiBold", smallest=36)
        d.text((44, top + 192), ellipsis(scene.subtitle, f, room), font=f, fill=ACCENT, anchor="ls")
        d.text((44, top + 240), "   ".join(facts), font=font(34), fill=MUTED, anchor="ls")
        draw_scale(d, solution, 1440, top + 150, 330, pw / size[0])
        draw_compass(d, solution, 1880, top + 138, 74)
    else:
        side = max(600, round(width - height * ratio))
        pw = width - side
        ph = round(pw / ratio)
        if ph > height:
            ph, pw = height, round(height * ratio)
        at = (0, (height - ph) // 2)
        d.rectangle((pw, 0, pw + 7, height), fill=ACCENT)
        x, room = pw + 52, width - pw - 96
        f, lines = fit_wrapped(scene.title, 150, room, 3, "Bold", 64)
        y = 70
        for line in lines:
            d.text((x, y), line, font=f, fill=WHITE)
            y += f.size * 1.12
        y += 26
        f, lines = fit_wrapped(scene.subtitle, 62, room, 4, "SemiBold", 40)
        for line in lines:
            d.text((x, y), line, font=f, fill=ACCENT)
            y += f.size * 1.25
        others = [o for o, _ in scene.objects if o is not scene.main]
        rows = min(len(others), int((height - 550 - y - 110) // 64), 7)
        if rows > 0:
            y += 44
            d.text((x, y), "ALSO HERE" if scene.main else "IN VIEW", font=font(34, "Bold"), fill=MUTED)
            y += 56
            for obj in others[:rows]:
                d.ellipse((x, y + 16, x + 24, y + 40), fill=KINDS[kind(obj)])
                name = common_name(obj)
                f = font(46, "SemiBold")
                d.text((x + 42, y), ellipsis(f"{obj.name}  {name}" if name else obj.name, f, room - 42), font=f, fill=WHITE)
                y += 64
        y = height - 520
        for line in facts:
            d.text((x, y), line, font=font(46), fill=MUTED)
            y += 62
        draw_scale(d, solution, x, height - 90, room - 230, pw / size[0])
        draw_compass(d, solution, width - 130, height - 120, 78)
    return image, (pw, ph), at, pw / size[0]


def annotated(scene, photo, path):
    solution = scene.solution
    framed, size, at, factor = frame(scene, photo.size)
    image = photo.convert("RGB")
    if size != image.size:
        image = image.resize(size, Image.LANCZOS)
    width, height = size
    unit = 28 if solution.reach >= 15 else min(34, max(25, width * 0.026))   # smaller on a narrow or a crowded photo
    ss = 2
    layer = Image.new("RGBA", (width * ss, height * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    thin = max(2, round(unit * 0.16 * ss))

    def polyline(points, color, w=thin, shadow=True):
        points = [(x * ss, y * ss) for x, y in points]
        if shadow:
            d.line(points, fill=(0, 0, 0, 130), width=w * 2 + 2, joint="curve")
        d.line(points, fill=color, width=w, joint="curve")

    # Constellation figures, when the field is wide enough to show some
    texts = []
    if solution.reach > 6:
        for code, *coords in sky()["lines"]:
            seen = []
            for k in range(0, len(coords) - 2, 2):
                a, b = (solution.to_pixel(coords[k + j], coords[k + j + 1], 1.3) for j in (0, 2))
                if a and b and (solution.contains(a) or solution.contains(b)):
                    polyline([(a[0] * factor, a[1] * factor), (b[0] * factor, b[1] * factor)], (130, 190, 255, 170), thin,
                             False)
                    seen += [p for p in (a, b) if solution.contains(p)]
            if len(seen) >= 4:
                texts.append((sum(p[0] for p in seen) / len(seen) * factor, sum(p[1] for p in seen) / len(seen) * factor,
                              0, sky()["names"].get(code, code).upper(), (150, 200, 255), unit * 1.3, "SemiBold", False, []))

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
        chosen.append((obj, point))
    rings = {}
    for obj, point in chosen:
        x, y = point[0] * factor, point[1] * factor
        radius = max((math.hypot(px - x, py - y) for px, py in ellipse_points(solution, obj, factor)), default=0)
        if unit * 3 < radius < 0.75 * math.hypot(width, height):
            rings[obj.name] = (x, y, radius)
    dots = tangled(rings, scene.main and scene.main.name)
    obstacles, borders, private = [], {}, {}
    for obj, point in reversed(chosen):
        color = KINDS[kind(obj)]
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
            shapes.append((outline, color + (235,), thin))
            near = unit * 2.6   # the labels of the other objects stay away, or they would seem to name this one
            private[obj.name] = (x - near, y - near, x + near, y + near)
        elif radius < 0.75 * math.hypot(width, height):
            shown = sum(0 <= px < width and 0 <= py < height for px, py in outline) / len(outline)
            if obj.designation.startswith(("LBN", "LDN")):   # dashed: their positions and sizes are rough
                dash = [outline[i:i + 2] for i in range(0, len(outline) - 1, 2)]
                shapes += [(part, color + (170,), thin) for part in dash]
            else:
                shapes.append((outline, color + (235 if shown > 0.6 else 120,), thin if obj is not scene.main else round(thin * 1.5)))
        name = common_name(obj)
        value = f"{obj.name}  {name}" if name else obj.name
        if obj is scene.main and name:   # its designation is in the caption
            value = name
        texts.insert(0, (x, y, radius, value, color, unit * (2.0 if obj is scene.main else 1.45),
                         "Bold" if obj is scene.main else "SemiBold", obj.name, shapes))
        borders[obj.name] = outline
        if radius < unit * 3:
            obstacles += [(x - radius, y - radius, x + radius, y + radius)] * 3   # never hidden by a label
        else:   # labels avoid the lines, and the core of the objects
            t = unit * 0.3
            obstacles += [(px - t, py - t, px + t, py + t) for px, py in outline]
            core = min(radius * 0.35, unit * 5)
            obstacles.append((x - core, y - core, x + core, y + core))

    # Stars: the ones with a name, then HD numbers when there's little else to show
    picked = [(s, p, star_name(s)) for s, p in scene.named_stars if s[4]][:6]
    if len(picked) < 5:
        picked += [(s, p, star_name(s)) for s, p in scene.named_stars if not s[4]][:5 - len(picked)]
    if len(picked) + len(chosen) < 4:
        picked += [(s, p, f"HD {s[8]}") for s, p in scene.stars if s[8] and not star_name(s)][:4 - len(picked) - len(chosen)]
    marked = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in private.values()]   # no cross over these marks
    for star, point, name in picked:
        x, y = point[0] * factor, point[1] * factor
        r = unit * 0.62
        if any(math.hypot(x - mx, y - my) < unit * 2.6 for mx, my in marked):   # double stars are marked once
            continue
        marked.append((x, y))
        shapes = [([(x + dx * r, y + dy * r), (x + dx * r * 1.9, y + dy * r * 1.9)], KINDS["Star"] + (235,), thin)
                  for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]   # an open cross leaves the star visible
        texts.append((x, y, r * 1.6, name, KINDS["Star"], unit * 1.15, "SemiBold", False, shapes))
        obstacles += [(x - r * 1.9, y - r * 1.9, x + r * 1.9, y + r * 1.9)] * 2

    labels, placed = Labels(width, height, obstacles + list(private.values()) * 5), []
    for x, y, radius, value, color, points, weight, wanted, shapes in texts:
        own = private.get(wanted)
        if own:
            labels.taken = [t for t in labels.taken if t is not own]
        main = bool(wanted) and scene.main is not None and wanted == scene.main.name
        border = borders.get(wanted, ()) if radius > unit * 2 else ()
        # No room for the common name: the designation alone may fit
        for text in dict.fromkeys((value, value.split("  ")[0])):
            f = fit_font(text, points, width * 0.8, weight, smallest=unit)
            text = ellipsis(text, f, width * 0.8)
            w, h = text_size(text, f)
            tag = bool(shapes)   # the names of constellations have no background
            w, h = (w + h * 0.6, h * 1.12) if tag else (w, h)
            box = labels.place(x, y, radius, w, h, border=border, force=main)
            if box:
                break
        if own:
            labels.taken += [own] * 5
        if box:   # a mark without its name would be a riddle: both are drawn, or none
            placed.append((box, text, f, color, "main" if main else "object" if wanted else "star" if tag else ""))
            for shape in shapes:
                polyline(*shape)
    # Labels are tags: they stay visible on any picture, even in a thumbnail
    for box, _, f, color, style in placed:
        if style:
            d.rounded_rectangle([v * ss for v in box], radius=f.size * 0.3 * ss, fill=color + (255,) if style == "main" else NIGHT + (225,),
                                outline=color + (255,) if style == "object" else None, width=round(unit * 0.09 * ss))
    layer = layer.resize(size, Image.LANCZOS)
    image.paste(layer.convert("RGB"), (0, 0), layer.getchannel("A"))
    d = ImageDraw.Draw(image)
    for box, text, f, color, style in placed:
        d.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), text, font=f, fill=NIGHT if style == "main" else color, anchor="mm",
               stroke_width=0 if style else 4, stroke_fill=NIGHT)
    framed.paste(image, at)
    return save(framed, path)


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


def draw_chart(scene, photo, path, field, title, wide, least=0):
    """Returns the path, or None when fewer than `least` other objects could be named on the chart."""
    solution = scene.solution
    width, height, ss = 1500, 1000, 2
    chart = Chart(solution.ra, solution.dec, field, width * ss, height * ss)
    image = Image.new("RGB", (chart.width, chart.height), NIGHT)

    # Milky Way, computed on a coarse grid since it's blurred
    cell = 16
    glow = Image.new("L", (chart.width // cell + 1, chart.height // cell + 1), 0)
    pixels, bright = glow.load(), milky_way().load()
    for y in range(glow.height):
        for x in range(glow.width):
            l, b = galactic(*chart.unproject((x + 0.5) * cell, (y + 0.5) * cell))
            pixels[x, y] = bright[int(l * 4) % 1440, max(0, min(719, int((90 - b) * 4)))]
    glow = glow.filter(ImageFilter.GaussianBlur(1.2)).resize((glow.width * cell, glow.height * cell), Image.BICUBIC)
    glow = glow.crop((0, 0, *image.size)).point(lambda v: v * (0.5 if wide else 0.3))
    image.paste((128, 146, 205), (0, 0), glow)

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
        curve([chart.project(solution.ra - span + span * i / 60, dec) for i in range(121)], (90, 110, 170, 70), ss)
        dec += dec_step
    k = math.ceil((solution.ra - span) / ra_step)
    while k * ra_step <= solution.ra + span and k * ra_step < solution.ra - span + 360:
        curve([chart.project(k * ra_step, low + (high - low) * i / 60) for i in range(61)], (90, 110, 170, 70), ss)
        k += 1

    # Constellation figures
    names = []
    for code, *coords in sky()["lines"]:
        seen = []
        for i in range(0, len(coords) - 2, 2):
            a, b = chart.project(*coords[i:i + 2]), chart.project(*coords[i + 2:i + 4])
            if a and b and (chart.visible(a, 400) or chart.visible(b, 400)):
                d.line((*a, *b), fill=(110, 160, 235, 150), width=round(1.5 * ss))
                seen += [p for p in (a, b) if chart.visible(p)]
        if len(seen) >= 3:
            names.append((sum(p[0] for p in seen) / len(seen), sum(p[1] for p in seen) / len(seen),
                          sky()["names"].get(code, code).upper()))

    # Stars
    limit = 5.6 if field > 40 else 7.0 if field > 14 else 9.0 if field > 5 else 12
    faintest = limit + 0.5
    named = []
    for star in stars():
        if star[2] > limit:
            break
        if abs(star[1] - solution.dec) > field:
            continue
        p = chart.project(star[0], star[1])
        if chart.visible(p):
            r = ss * (0.8 + 1.05 * max(0, faintest - star[2]) ** 1.05 * (0.72 if field > 40 else 0.62))
            color = star_color(star[3])
            if r > 5 * ss:
                d.ellipse((p[0] - r * 1.8, p[1] - r * 1.8, p[0] + r * 1.8, p[1] + r * 1.8), fill=color + (36,))
            d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=color)
            if star[4] and star[2] < (2.3 if field > 40 else 5):
                named.append((p[0], p[1], r, star[4]))

    # The photo, where it is on the sky
    layer, at = warp_photo(chart, solution, photo)
    border = outline(chart, solution)
    extent = max((abs(p[i] - q[i]) for p in border for q in border for i in (0, 1)), default=0)
    if layer:
        image.paste(layer.convert("RGB"), at, layer.getchannel("A"))
    if border:
        d.line(border, fill=ACCENT, width=round(2.4 * ss), joint="curve")
    box = (min(p[0] for p in border), min(p[1] for p in border), max(p[0] for p in border), max(p[1] for p in border)) \
        if border else (chart.width / 2,) * 2 + (chart.width / 2,) * 2
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    if extent < 150 * ss:   # small on this chart: a target makes it visible
        r = max(extent * 0.75, 26 * ss)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=ACCENT, width=round(2.4 * ss))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            d.line((cx + dx * r, cy + dy * r, cx + dx * r * 1.45, cy + dy * r * 1.45), fill=ACCENT, width=round(2.4 * ss))
        box = (cx - r * 1.45, cy - r * 1.45, cx + r * 1.45, cy + r * 1.45)

    # Other objects around
    header = 160 * ss
    shown, rings = [], []
    for obj in [] if wide else around(solution, 0, field * 0.62):
        p = chart.project(obj.ra, obj.dec)
        r = max(9 * ss, (obj.major_arcmin or 0) / 120 / field * chart.width)
        if chart.visible(p, -20) and p[1] > header and not solution.contains(solution.to_pixel(obj.ra, obj.dec)) \
                and r <= chart.width / 4 and len(shown) < 10:
            shown.append((obj, p, r))
            t = 5 * ss
            rings += [(p[0] + r * math.cos(a) - t, p[1] + r * math.sin(a) - t, p[0] + r * math.cos(a) + t, p[1] + r * math.sin(a) + t)
                      for a in (math.radians(b) for b in range(0, 360, 15))] if r > 20 * ss else [(p[0] - r, p[1] - r, p[0] + r, p[1] + r)]
    labels = Labels(chart.width, chart.height, [(0, 0, chart.width, header), box] + rings)
    texts = []
    f = font(44 * ss, "Bold")
    value = scene.title
    w, h = text_size(value, f)
    texts.append((labels.place(cx, cy, (box[3] - box[1]) / 2, w, h) if wide else None, value, f, ACCENT, h))
    if not wide:
        for obj, p, r in shown:
            color = KINDS[kind(obj)]
            f = font(27 * ss, "SemiBold")
            value = f"{obj.name}  {common_name(obj)}".strip()
            w, h = text_size(value, f)
            d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), outline=color + (240,), width=3 * ss)
            if box[0] < p[0] < box[2] and box[1] < p[1] < box[3]:   # under the target: its label is outside, with a line
                away = max(box[2] - box[0], box[3] - box[1]) / 2 * 1.05
                angle = math.atan2(p[1] - cy, p[0] - cx)
                ends = [(cx + away * math.cos(angle + t), cy + away * math.sin(angle + t)) for t in (0, .25, -.25, .5, -.5)]
                place = labels.place(cx, cy, away, w, h, border=ends)
                if place:
                    end = min(max(p[0], place[0]), place[2]), min(max(p[1], place[1]), place[3])
                    n = math.hypot(end[0] - p[0], end[1] - p[1]) or 1
                    d.line((p[0] + (end[0] - p[0]) * r / n, p[1] + (end[1] - p[1]) * r / n, *end), fill=color + (200,), width=2 * ss)
            else:
                place = labels.place(*p, r, w, h)
                if place is None and common_name(obj):
                    value = obj.name
                    w, h = text_size(value, f)
                    place = labels.place(*p, r, w, h)
            texts.append((place, value, f, color, h))
        if sum(t[0] is not None for t in texts[1:]) < least:
            return None
    for x, y, r, value in named[:14]:
        f = font(24 * ss)
        w, h = text_size(value, f)
        texts.append((labels.place(x, y, r, w, h), value, f, (206, 216, 240), h))
    for x, y, value in names:
        f = font(30 * ss, "SemiBold")
        w, h = text_size(value, f)
        texts.append((labels.place(x, y, 0, w, h), value, f, (130, 172, 240), h))
    for place, value, f, color, h in texts:
        if place:
            d.text((place[0], place[1] + h / 2), value, font=f, fill=color, anchor="lm", stroke_width=3 * ss, stroke_fill=NIGHT)

    # Header
    d.rectangle((0, 0, chart.width, 140 * ss), fill=NIGHT + (235,))
    d.rectangle((0, 140 * ss, chart.width, 145 * ss), fill=ACCENT)
    d.text((36 * ss, 76 * ss), title, font=font(68 * ss, "Bold"), fill=WHITE, anchor="ls")
    where = scene.title if scene.constellation in scene.title else f"{scene.title} · {scene.constellation}"
    f = fit_font(where, 36 * ss, 1080 * ss, "SemiBold")
    d.text((36 * ss, 122 * ss), where, font=f, fill=ACCENT, anchor="ls")
    d.text((chart.width - 36 * ss, 70 * ss), f"{angle_text(field)} wide", font=font(36 * ss, "SemiBold"), fill=WHITE, anchor="rs")
    d.text((chart.width - 36 * ss, 120 * ss), "North up · East left", font=font(28 * ss), fill=MUTED, anchor="rs")
    return save(image.resize((width, height), Image.LANCZOS), path)


def targets(solution, field):
    """How many famous objects a chart of this width shows, out of the photo."""
    chart = Chart(solution.ra, solution.dec, field, 1500, 1000)
    count = 0
    for obj in around(solution, 0, field * 0.62):
        p = chart.project(obj.ra, obj.dec)
        count += chart.visible(p, -20) and p[1] > 160 and not solution.contains(solution.to_pixel(obj.ra, obj.dec))
    return count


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
    solution = scene.solution
    width, height, ss = 1500, 1000, 2
    image = Image.new("RGB", (width * ss, height * ss), NIGHT)
    d = ImageDraw.Draw(image, "RGBA")

    def text(x, y, value, size, color=WHITE, weight="Regular", anchor="ls", room=None):
        f = font(size * ss, weight)
        if room:
            f = fit_font(value, size * ss, room * ss, weight, smallest=size * ss * 0.62)
            value = ellipsis(value, f, room * ss)
        d.text((x * ss, y * ss), value, font=f, fill=color, anchor=anchor)

    def panel(x, y, w, h):
        d.rounded_rectangle((x * ss, y * ss, (x + w) * ss, (y + h) * ss), radius=18 * ss, fill=PANEL)

    text(50, 92, scene.title, 60, WHITE, "Bold", room=1400)
    text(50, 142, scene.subtitle, 30, ACCENT, room=1400)

    facts = [("CENTER, RIGHT ASCENSION", ra_text(solution.ra)), ("CENTER, DECLINATION", dec_text(solution.dec)),
             ("FIELD OF VIEW", f"{angle_text(solution.field_width)} × {angle_text(solution.field_height)}"),
             ("RESOLUTION", f"{solution.scale:.2f}″ / pixel"),
             ("HIGHEST AT MIDNIGHT", best_season(solution.ra)), ("STARS IDENTIFIED", f"{solution.stars:,}")]
    for i, (label, value) in enumerate(facts):
        x, y = 50 + (i % 2) * 385, 180 + i // 2 * 122
        panel(x, y, 370, 108)
        text(x + 24, y + 40, label, 18, MUTED, "SemiBold")
        text(x + 24, y + 82, value, 32, WHITE, "SemiBold", room=325)

    # Field compared with the full Moon, 31' across
    x0, y0, w0, h0 = 835, 180, 615, 352
    panel(x0, y0, w0, h0)
    fw, fh = solution.field_width, solution.field_height
    moon = 31 / 60
    text(x0 + 24, y0 + 40, "SIZE IN THE SKY", 18, MUTED, "SemiBold")
    times = fw * fh / (math.pi * moon ** 2 / 4)
    said = f"{times:,.0f} full Moons would fill this field" if times >= 3 else \
        f"{times:.1f}× the area of the full Moon" if times >= 1 else f"{times * 100:.0f}% of the area of the full Moon"
    text(x0 + 24, y0 + h0 - 22, said, 24, WHITE, "SemiBold", room=w0 - 48)
    area_w, area_h = w0 - 48, h0 - 120
    show_moon = moon / fh * area_h > 3
    total_w = fw + (moon * 1.25 if show_moon else 0)
    s = min(area_w / total_w, area_h / max(fh, moon if show_moon else fh))
    px, py = x0 + 24 + (area_w - total_w * s) / 2, y0 + 58 + (area_h - fh * s) / 2
    thumb = photo.convert("RGB").resize((max(2, round(fw * s * ss)), max(2, round(fh * s * ss))), Image.LANCZOS)
    image.paste(thumb, (round(px * ss), round(py * ss)))
    d.rectangle((px * ss, py * ss, (px + fw * s) * ss, (py + fh * s) * ss), outline=ACCENT, width=2 * ss)
    if show_moon:
        r = moon * s / 2
        mx, my = px + (fw + moon * 0.75) * s, y0 + 58 + area_h / 2
        disk = moon_disk(max(4, round(2 * r * ss)))
        image.paste(disk.convert("RGB"), (round((mx - r) * ss), round((my - r) * ss)), disk.getchannel("A"))

    def line(x, y, color, name, what, size):
        d.ellipse((x * ss, (y - 16) * ss, (x + 14) * ss, (y - 2) * ss), fill=color)
        text(x + 28, y, name, 24, WHITE, "SemiBold", room=165)
        text(x + 205, y, what, 22, MUTED, room=325)
        text(x + 640, y, size, 22, color, anchor="rs")

    # Objects and stars
    panel(50, 550, 1400, 385)
    entries = [(KINDS[kind(o)], o.name, common_name(o) or type_name(o),
                angle_text(o.major_arcmin / 60) if o.major_arcmin else "") for o, _ in scene.objects]
    starred = [(KINDS["Star"], star_name(s), f"star, magnitude {s[2] + 0.0:.1f}".replace("-0.0", "0.0").replace("-", "−"), f"≈{int(float(s[9])):,} ly" if s[9] else "")
               for s, _ in scene.named_stars[:max(4, 14 - len(entries))]]
    keep = 14 - min(len(starred), 4)
    more = max(0, len(entries) - keep)
    rows = entries[:keep] + starred[:14 - min(len(entries), keep)]
    inside = {o.name for o, _ in scene.objects}
    # around() gives the most famous first: those are kept, then listed by distance
    close = sorted([o for o in around(solution, solution.reach, solution.reach + 16) if o.name not in inside][:7],
                   key=lambda o: separation(solution.ra, solution.dec, o.ra, o.dec)) if len(rows) <= 7 else []
    head = f"IN THIS IMAGE · {len(entries)} OBJECT{'S' if len(entries) != 1 else ''}"
    text(74, 590, head, 18, MUTED, "SemiBold")
    if more:
        text(1426, 590, f"+ {more} more in the alt text" if more < 60 else f"+ {more} more", 18, MUTED, anchor="rs")
    if not rows:
        text(74, 650, "No catalogued deep sky object in this field: just stars.", 24, WHITE)
    for i, (color, name, what, size) in enumerate(rows):
        x, y = 74 + (i // 7) * 690, 634 + (i % 7) * 44
        line(x, y, color, name, what, size)
    if close:
        text(764, 590, "FAMOUS TARGETS NEARBY", 18, MUTED, "SemiBold")
    for i, o in enumerate(close):
        line(764, 634 + i * 44, KINDS[kind(o)], o.name, common_name(o) or type_name(o),
             f"{angle_text(separation(solution.ra, solution.dec, o.ra, o.dec))} away")
    x = 50
    for label, color in KINDS.items():
        d.ellipse((x * ss, 957 * ss, (x + 12) * ss, 969 * ss), fill=color)
        text(x + 20, 970, label, 18, MUTED)
        x += 46 + font(18 * ss).getlength(label) / ss
    text(1450, 970, "Solved with Asterion", 18, MUTED, anchor="rs")
    return save(image.resize((width, height), Image.LANCZOS), path)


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
    images.append((draw_chart(scene, photo, f"{prefix}_sky.jpg", wide, "Where in the sky?", True),
                   f"Sky chart, north up: this photo in the constellation {scene.constellation}, among its neighbours."))
    if reach < 12:
        near = max(9.0, reach * 6)   # wide enough to show other targets
        while near < 36 and (len(around(solution, reach, near * 0.3)) < 4 if near < 24 else targets(solution, near) < 4):
            near += 2
        chart = draw_chart(scene, photo, f"{prefix}_near.jpg", near, "Next targets nearby", False, least=3)
        if chart:   # an almost empty chart would be of no use
            images.append((chart, f"Closer sky chart, {angle_text(near)} wide, with this photo at its place among the stars."))
    images.append((card(scene, photo, f"{prefix}_card.jpg"),
                   f"Identity card of the image: {scene.title}, coordinates, field compared with the full Moon, "
                   f"highest at midnight in {best_season(solution.ra)}, and its main objects."))
    return reply_text(scene), images


if __name__ == "__main__":   # preview, without posting anything: python sky_render.py image.jpg output_prefix
    import logging
    import sys
    from local_solver import LocalSolver
    logging.basicConfig(level=logging.INFO)
    message, rendered = render_all(LocalSolver(logging.getLogger()).solve(sys.argv[1]), sys.argv[1], sys.argv[2])
    print(message.encode("ascii", "replace").decode(), *[p for p, _ in rendered], sep="\n")
