"""
Builds the compact sky data of ressources/sky from their sources. Only needed to update them.
usage: python build_sky_data.py hygdata_v41.csv mw.json sky.json ugc.tsv pgc_ugc.tsv rcw.tsv NGC.csv addendum.csv
"""
import csv
import gzip
import json
import math
import re
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from local_solver import separation
from sky_render import galactic

OUT = "ressources/sky/"


def milky_way_map(source):
    """Brightness of the Milky Way, one pixel per 0.25 degree of galactic longitude and latitude."""
    size, scale = 6000, 520
    with open(source, encoding="utf-8") as f:
        features = json.load(f)["features"]
    # Seen from the galactic pole the band is a ring, whose outlines don't need to be cut anywhere
    total = Image.new("L", (1440, 720), 0)
    for feature in features:
        mask = Image.new("1", (size, size), 0)
        for polygon in feature["geometry"]["coordinates"]:
            for ring in polygon:
                points = []
                for ra, dec in ring:
                    l, b = galactic(ra, dec)
                    r = scale * 2 * math.tan(math.radians(90 - b) / 2)
                    points.append((size / 2 + r * math.cos(math.radians(l)), size / 2 + r * math.sin(math.radians(l))))
                one = Image.new("1", (size, size), 0)
                ImageDraw.Draw(one).polygon(points, fill=1)
                mask = ImageChops.logical_xor(mask, one)
        pixels, flat = mask.load(), Image.new("L", total.size, 0)
        out = flat.load()
        for y in range(720):
            r = scale * 2 * math.tan(math.radians(y / 4) / 2)
            for x in range(1440):
                px, py = size / 2 + r * math.cos(math.radians(x / 4)), size / 2 + r * math.sin(math.radians(x / 4))
                if 0 <= px < size and 0 <= py < size and pixels[int(px), int(py)]:
                    out[x, y] = 51
        total = ImageChops.add(total, flat)
    total.filter(ImageFilter.GaussianBlur(3)).save(OUT + "milky_way.png", optimize=True)


TYPES = {"G": "galaxy", "GPair": "galaxy pair", "GTrpl": "galaxy triplet", "GGroup": "galaxy group", "OCl": "open cluster",
         "GCl": "globular cluster", "PN": "planetary nebula", "HII": "HII region", "EmN": "emission nebula",
         "RfN": "reflection nebula", "Neb": "nebula", "Cl+N": "cluster with nebula", "SNR": "supernova remnant",
         "DrkN": "dark nebula", "*Ass": "star association"}


def neighbours(sources):
    """The objects worth naming around an image, the most famous first."""
    rows = []
    for source in sources:
        with open(source, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter=";"):
                if r["Type"] not in TYPES or not r["RA"]:
                    continue
                magnitude = min([float(r[k]) for k in ("V-Mag", "B-Mag") if r[k]] or [99])
                name = r["Common names"].split(",")[0]
                if not (r["M"] or name or magnitude < 9.5):
                    continue
                h, m, s = map(float, r["RA"].split(":"))
                sign = -1 if r["Dec"][0] == "-" else 1
                d, dm, ds = map(float, r["Dec"].lstrip("+-").split(":"))
                designation = f"M {int(r['M'])}" if r["M"] else r["Name"]
                if not r["M"]:
                    prefix = designation.rstrip("0123456789ABCDEFGHNS -") if designation[:3] not in ("NGC", "IC0", "IC1", "IC2", "IC3", "IC4", "IC5") else designation[:3].rstrip("012345")
                    rest = designation[len(prefix):].lstrip("0") if prefix in ("NGC", "IC") else None
                    designation = f"{prefix} {rest}" if rest else name or designation
                rows.append([round((h + m / 60 + s / 3600) * 15, 4), round(sign * (d + dm / 60 + ds / 3600), 4), designation,
                             TYPES[r["Type"]], "" if name == designation else name, r["MajAx"],
                             "" if magnitude == 99 else magnitude, bool(r["M"]) * 2 + bool(name)])
    rows.sort(key=lambda r: (-r[7], r[6] if r[6] != "" else 12))
    with open(OUT + "neighbours.csv", "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(r[:7] for r in rows)
    print(len(rows), "neighbours")


def precise_positions(pgc):
    """The positions of the UGC galaxies in the PGC: those of the UGC itself are wrong by up to a few arcminutes."""
    positions = {}
    with open(pgc, encoding="utf-8") as f:
        for line in f:
            r = line.rstrip("\n").split("\t")
            if len(r) == 4 and r[0][:1].isdigit():
                h, m, s = map(float, r[0].split())
                d, dm, ds = map(float, r[1].lstrip("+-").split())
                place = (h + m / 60 + s / 3600) * 15, (-1 if r[1][0] == "-" else 1) * (d + dm / 60 + ds / 3600)
                for number in re.findall(r"UGC ?(\d+)(?![\dA-Z])", r[3]):
                    positions.setdefault(number, place)
    return positions


def extras(ugc, pgc, rcw):
    """Objects the solver doesn't name: UGC galaxies of at least 1', and the southern nebulae of RCW."""
    rows, better = [], precise_positions(pgc)
    for source, prefix, kind in ((ugc, "UGC", "galaxy"), (rcw, "RCW", "HII region")):
        with open(source, encoding="utf-8") as f:
            lines = [line.rstrip("\n").split("\t") for line in f if line.strip() and not line.startswith("#")]
        for r in lines[3:]:
            ra, dec, number, major, minor = (v.strip() for v in r[:5])
            if not major or prefix == "UGC" and float(major) < 1:
                continue
            if prefix == "UGC" and number in better:
                near = better[number]
                if separation(float(ra), float(dec), *near) < 0.1:   # else another galaxy
                    ra, dec = near
            angle = r[5].strip() if prefix == "UGC" else ""
            rows.append([round(float(ra), 4), round(float(dec), 4), f"{prefix} {number}", kind, float(major), minor, angle])
    with open(OUT + "extras.csv", "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)
    print(len(rows), "extras")


def build(hyg, milky_way, asterion_sky, ugc, pgc, rcw, *open_ngc):
    extras(ugc, pgc, rcw)
    milky_way_map(milky_way)
    neighbours(open_ngc)
    rows = []
    with open(hyg, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["proper"] == "Sol" or not r["mag"]:
                continue
            distance = float(r["dist"] or 0)
            rows.append([round(float(r["ra"]) * 15, 4), round(float(r["dec"]), 4), float(r["mag"]),
                         round(float(r["ci"] or 0.6), 2), r["proper"], r["bayer"], r["flam"], r["con"], r["hd"],
                         # the parallaxes of far stars are too imprecise to be shown
                         round(distance * 3.2616) if 0 < distance < 125 else ""])
    rows.sort(key=lambda r: r[2])
    with gzip.open(OUT + "stars.csv.gz", "wt", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)

    with open(asterion_sky, encoding="utf-8") as f:
        sky = json.load(f)
    with gzip.open(OUT + "sky.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"lines": sky["lines"], "names": sky["names"]}, f, separators=(",", ":"))
    print(len(rows), "stars")


if __name__ == "__main__":
    build(*sys.argv[1:])
