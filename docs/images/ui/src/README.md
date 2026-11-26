# UI mock-ups (§4 of the Requirements Analysis)

`gen.py` writes one HTML page per screen next to `mock.css`; each page is rendered to PNG with headless Chrome.
UI-02 is not a mock-up: it is a screenshot of the built trip form (`npm run dev` in `frontend/`).

```bash
python3 gen.py .
chrome --headless=new --hide-scrollbars --allow-file-access-from-files --force-device-scale-factor=2 \
  --window-size=375,812 --screenshot=../ui-01-login.png ui-01-login.html   # UI-03 desktop: 1366,820
```

The font comes from `frontend/node_modules` (run `npm ci` in `frontend/` first). Place names, prices and times are examples.
