# Bluesky Astrometry Bot

This repository hosts a Bluesky bot that performs astrometry on images mentioned in posts. When the bot is mentioned in a post containing an image, it finds where the image is in the sky and replies.

Images are solved on the machine of the bot with [Asterion](https://github.com/asterion-solver/asterion). No third-party astrometry service is needed; nova.astrometry.net is only tried once when the local solver finds nothing (`NOVA_FALLBACK` in `bot.py`).

## Features

1. **Annotated photo**: Messier, NGC, IC, Sharpless, LBN, LDN, vdB, Barnard, UGC and RCW objects at their real size, named stars, constellation figures on wide fields, and a large caption with a scale bar and the directions of north and east. The image has the 3:2 shape of the thumbnails of Bluesky, so that nothing is cropped and the title stays readable.
2. **Where in the sky?**: the photo at its place among the constellations and the Milky Way.
3. **Next targets nearby**: its surroundings, with the famous objects around. It is left out when fewer than three can be shown.
4. **Identity card**: coordinates, field compared with the full Moon, when it is highest at midnight, objects and stars.

<img src="ressources/example_annotated.jpg" alt="Annotated photo" width="45%"> <img src="ressources/example_sky.jpg" alt="Where in the sky" width="45%">
<img src="ressources/example_near.jpg" alt="Next targets nearby" width="45%"> <img src="ressources/example_card.jpg" alt="Identity card" width="45%">

The data and fonts used are credited in [ressources/sky/CREDITS.md](ressources/sky/CREDITS.md).

---

## Installation

1. Clone this repository:
    ```bash
    git clone https://github.com/KatAstro-F/bluesky_astrometry_bot.git
    cd bluesky_astrometry_bot
    ```

2. Install the required Python packages:
    ```bash
    pip install -r requirements.txt
    ```
    Ensure you have Python 3.10+ and pip installed.

3. Install the star catalogues, once (2.3 GB, in `~/.asterion/catalogs` or `$ASTERION_CATALOGS`):
    ```bash
    python local_solver.py --install
    ```

4. Preview a reply without posting anything:
    ```bash
    python sky_render.py photo.jpg results/preview
    ```

---

## Configuration

1. Create a `credentials.py` file at the root of the project.

2. Add the following structure to your `credentials.py` file:
    ```python
    credentials = {
        "botname": "your-bot-name",
        "BLUESKY_USERNAME": "your-bot-username.bsky.social",
        "BLUESKY_PASSWORD": "your-bluesky-password",
        "API_KEY": "your-astrometry-api-key"
    }
    ```

---

## Running the Bot

### One-Time Execution
Run the bot manually with:
```bash
python bot.py
```

### Scheduled Execution (via cron)
Use the provided `run_astrometry.sh` script to ensure the bot runs every 5 minutes and auto-restarts on crashes:
```bash
chmod +x run_astrometry.sh
./run_astrometry.sh
```
Set it up in your crontab for periodic execution:
```bash
*/5 * * * * /path/to/bluesky_astrometry_bot/run_astrometry.sh
```

---

The bot listens for mentions on Bluesky, downloads attached images, solves them locally, and posts a reply with the analysis results.
