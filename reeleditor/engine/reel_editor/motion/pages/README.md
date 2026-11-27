# The reel's motion page

`layer.html` draws a reel's top third on a see-through 1080x1920 page from the `data.json` that `motion.py` writes
beside it. `capture.cjs` seeks it frame by frame and saves each frame as a PNG. `motion.prepare()` copies this folder
into the reel's work folder, adds Oswald from the engine's `fonts/`, and writes the data and pictures there.

- `vendor/`: GSAP 3.15.1, which setup fetches from GSAP's own npm package under GSAP's licence. It is never part of
  this repository.
- `fonts/`: Inter (SIL Open Font License, `fonts/Inter-OFL.txt`); Oswald is copied in from the engine's `fonts/`.
