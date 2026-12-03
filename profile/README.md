# Profile renderer maintenance

All editable professional content lives in `profile/config.json`. Brand glyph metadata is in `profile/icons.json`; generated output belongs in `profile/cards/`.

## Regenerate

Windows PowerShell:

```powershell
python -m pip install -r profile/requirements.txt
python profile/render.py
$env:STATIC = "1"; python profile/render.py; Remove-Item Env:STATIC
```

Linux/macOS:

```bash
python3 -m pip install -r profile/requirements.txt
python3 profile/render.py
STATIC=1 python3 profile/render.py
```

Set `GITHUB_TOKEN` to populate contribution-calendar, streak and search metrics. Without it, the renderer preserves the last valid cache and labels unavailable values instead of inventing data. Never commit a token.

GitHub Actions validates the review branch on push. Automated refresh commits run only on `main` once the workflow is merged there.

Open `profile/preview.html` in a browser for the complete preview. `STATIC=1` disables renderer-controlled CSS motion; essential content is always visible in both modes. GitHub may cache SVG images, and reduced-motion behavior depends on the image-rendering context.

Validation:

```bash
python profile/validate.py
```

The generated custom rank is decorative. Its documented weighting is activity breadth 40%, collaboration signals 25%, repository stewardship 20%, and consistency 15%; missing data contributes zero.
