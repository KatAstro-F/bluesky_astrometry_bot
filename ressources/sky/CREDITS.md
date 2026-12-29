# Sky data credits

- `stars.csv.gz`: derived from the [HYG database](https://codeberg.org/astronexus/hyg) v4.1 by David Nash, CC BY-SA 4.0.
  Changes: columns reduced, sorted by magnitude, distances converted to light-years and kept only below 125 pc.
- `sky.json.gz`:
  - constellation lines: [ConstellationLines](https://github.com/MarcvdSluys/ConstellationLines) by Marc van der Sluys,
    CC BY 4.0, as converted to J2000 positions by [Asterion](https://github.com/asterion-solver/asterion);
- `milky_way.png`: drawn from the outlines of [d3-celestial](https://github.com/ofrohn/d3-celestial) by Olaf Frohn,
  BSD 3-Clause (`d3-celestial-LICENSE.txt`).
- `neighbours.csv`: a selection of [OpenNGC](https://github.com/mattiaverga/OpenNGC) by Mattia Verga, CC BY-SA 4.0.
- `extras.csv`: Uppsala General Catalogue of Galaxies, Nilson P. (1973), CDS VII/26D, galaxies of at least 1'; and
  Rodgers A.W., Campbell C.T., Whiteoak J.B. (1960), H-alpha emission regions in the southern Milky Way, CDS VII/216.
  Retrieved with VizieR (CDS, Strasbourg).
- `constellations.txt`: Roman N.G. (1987), PASP 99, 695, CDS VI/42, as published by Asterion.
- `Inter-*.ttf`: [Inter](https://rsms.me/inter/) by The Inter Project Authors, SIL Open Font License 1.1 (`Inter-LICENSE.txt`).

The plate solver is [Asterion](https://github.com/asterion-solver/asterion) (Apache 2.0). Its deep sky objects come from
OpenNGC (CC BY-SA 4.0) and the catalogues of Sharpless, van den Bergh and Lynds (VizieR, CDS). Its star catalogues use
Tycho-2 and data from the ESA mission Gaia, processed by the Gaia DPAC.
