# Development

Everything comes from `carts.json`; never edit `carts/` or `pins.json` by hand.

- **Labels:** `labels/<base>.png` is the standard cart's label and `labels/wooble_<base>_ds.png`
  the (DS) cart's (a `labels/<cart id>.png` always wins over `labels/<base>.png`). They are made on
  bryanthaboi's G1R Deluxe templates (the engine's `assets/labels/gblabels.psd`, 500 x 441, and
  `gbalabels.psd`, 1774 x 887); the (DS) ones add the DS stamp, a full-size overlay of the same
  size. cartkit refuses a label over 256 KB, so the GBA ones are saved at about half size (the
  launcher draws them at about 512 x 260). The full-size originals are kept outside this repo.
  Without a label, a plain placeholder is drawn. `docs/banner.jpg` is the README's banner.
- **Mods:** add the mod to `mods`, `load_order` and the `sets` that carry it.
- **Release:** push to `main`. The Carts workflow repins every mod to its newest release, writes the
  carts, bumps the patch version if anything changed since the last tag, and publishes all 22
  `.g1rcart` files, `carts-index.json` and `sha256sums.txt` as one release. It also runs nightly, so
  a new mod release reaches the carts within a day. Actions > Carts > Run workflow runs it now.

Locally (needs [cartkit](https://github.com/bryanthaboi/gen1recomp/blob/dev/tools/cartkit.py)):

```bash
python tools/build.py pin        # GITHUB_TOKEN avoids GitHub's anonymous rate limit
python tools/build.py write
python tools/build.py pack --cartkit path/to/cartkit.py --online
```
