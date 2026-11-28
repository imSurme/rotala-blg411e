import pathlib
import sys

M = pathlib.Path(sys.argv[1])
LOGO = '<div class="mark"><svg viewBox="0 0 32 32"><circle cx="7" cy="24" r="3.5"/><circle cx="25" cy="8" r="3.5"/><path d="M7 20.5V17a6 6 0 0 1 6-6h6a6 6 0 0 0 6-6"/></svg>rotala</div>'


def top(right='<div class="av">E</div>'):
    return f'<div class="top">{LOGO}{right}</div>'


ICON = {
    "warn": '<svg class="ico" viewBox="0 0 24 24"><path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17h.01"/></svg>',
    "up": '<svg viewBox="0 0 24 24"><path d="M12 19V5M6 11l6-6 6 6"/></svg>',
    "down": '<svg viewBox="0 0 24 24"><path d="M12 5v14M6 13l6 6 6-6"/></svg>',
    "x": '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>',
    "search": '<svg class="ico" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg>',
    "send": '<svg class="ico" viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
    "chat": '<svg class="ico" viewBox="0 0 24 24"><path d="M4 5h16v11H9l-5 4z"/></svg>',
    "map": '<svg class="ico" viewBox="0 0 24 24"><path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14"/></svg>',
    "list": '<svg class="ico" viewBox="0 0 24 24"><path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/></svg>',
}


def page(body, cls=""):
    return f'<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="mock.css"></head><body class="{cls}">{body}</body></html>'


def mapsvg(w, h, pts, hotel):
    # stylised Istanbul-like base: water band (Golden Horn / Bosphorus), a few roads
    path = " ".join(
        f"{'M' if i == 0 else 'L'}{x * w:.0f},{y * h:.0f}" for i, (x, y) in enumerate([hotel, *pts])
    )
    marks = "".join(
        f'<g transform="translate({x * w:.0f},{y * h:.0f})"><circle r="13" fill="#222" stroke="#fff" stroke-width="2.5"/><text y="4.5" text-anchor="middle" font-size="13" font-weight="700" fill="#fff" font-family="Figtree">{i + 1}</text></g>'
        for i, (x, y) in enumerate(pts)
    )
    hx, hy = hotel[0] * w, hotel[1] * h
    return f'''<svg class="base" viewBox="0 0 {w} {h}" preserveAspectRatio="none">
<rect width="{w}" height="{h}" fill="#f2efe9"/>
<path d="M0,{h * 0.18} C{w * 0.3},{h * 0.10} {w * 0.55},{h * 0.28} {w},{h * 0.12} L{w},0 L0,0Z" fill="#aad3df"/>
<path d="M{w * 0.78},0 C{w * 0.74},{h * 0.4} {w * 0.86},{h * 0.7} {w * 0.8},{h} L{w},{h} L{w},0Z" fill="#aad3df"/>
<path d="M0,{h * 0.55} L{w * 0.75},{h * 0.48} M{w * 0.1},{h} L{w * 0.35},{h * 0.2} M{w * 0.45},{h} L{w * 0.6},{h * 0.25} M0,{h * 0.8} L{w * 0.78},{h * 0.74}" stroke="#fff" stroke-width="6" fill="none"/>
<path d="M0,{h * 0.55} L{w * 0.75},{h * 0.48} M{w * 0.1},{h} L{w * 0.35},{h * 0.2} M{w * 0.45},{h} L{w * 0.6},{h * 0.25} M0,{h * 0.8} L{w * 0.78},{h * 0.74}" stroke="#e6e1d8" stroke-width="1" fill="none"/>
<rect x="{w * 0.5}" y="{h * 0.55}" width="{w * 0.16}" height="{h * 0.14}" rx="6" fill="#d8e8c8"/>
<path d="{path}" stroke="#2349b8" stroke-width="3" fill="none" stroke-dasharray="1 0" stroke-linejoin="round"/>
<g transform="translate({hx:.0f},{hy:.0f})"><rect x="-13" y="-13" width="26" height="26" rx="7" fill="#2349b8" stroke="#fff" stroke-width="2.5"/><text y="4.5" text-anchor="middle" font-size="13" font-weight="700" fill="#fff" font-family="Figtree">H</text></g>
{marks}</svg><div class="credit">© <u>OpenStreetMap</u> contributors</div>'''


PTS = [(0.30, 0.40), (0.47, 0.33), (0.58, 0.47), (0.42, 0.62)]
HOTEL = (0.25, 0.70)

stops_day1 = f"""
<div class="stop"><div class="num">1</div><div><div class="row"><span class="name">Hagia Sophia</span><span class="small">Free</span></div>
<div class="small">Place of worship · 09:30–10:30</div><div class="why">The city's best-known monument, five minutes from your hotel.</div>
<div class="warn">{ICON["warn"]}Visits may be restricted during prayer times.</div></div></div>
<div class="leg">Walk 9 min</div>
<div class="stop"><div class="num">2</div><div><div class="row"><span class="name">Topkapı Palace</span><span class="small">₺2,400</span></div>
<div class="small">Palace · 10:40–13:10</div><div class="why">Ottoman court and treasury; planned before its last entry at 17:00.</div></div></div>
<div class="stop"><div class="num meal">L</div><div><div class="row"><span class="name">Lunch</span><span class="small">≈ ₺450</span></div><div class="small">13:10–14:10</div></div></div>
<div class="leg">Walk 12 min · estimated</div>
<div class="stop"><div class="num">3</div><div><div class="row"><span class="name">Istanbul Archaeology Museums</span><span class="small">₺900</span></div>
<div class="small">Museum · 14:20–16:00</div>
<div class="warn">{ICON["warn"]}Check the opening hours before you go.</div></div></div>"""

route_head = """<div class="row" style="align-items:center"><div><h2>3 days in Istanbul</h2><div class="small">Sat 26 – Mon 28 Dec · Draft</div></div><div class="btn dark sm">Save</div></div>
<div class="chips" style="margin-top:14px"><span class="chip on">Day 1 · Sat</span><span class="chip">Day 2 · Sun</span><span class="chip">Day 3 · Mon</span></div>
<div class="totals" style="margin-top:12px"><div><b>₺4,650</b><span>Day 1 cost</span></div><div><b>34 min</b><span>Travel</span></div><div><b>₺10,350</b><span>Budget left</span></div></div>"""

files = {}
# UI-01
files["ui-01-login"] = page(
    top('<span class="small">Help</span>')
    + """<div class="pad">
<h1>Welcome to Rotala</h1><p class="sub" style="margin-top:6px">Log in to plan and keep your Istanbul trips.</p>
<div class="seg" style="margin-top:20px"><span class="on">Log in</span><span>Register</span></div>
<div class="alert" style="margin-top:18px">E-mail address or password is incorrect</div>
<div class="field"><label>E-mail address</label><div class="input">elena.r@example.com</div></div>
<div class="field"><label>Password</label><div class="input">••••••••••</div></div>
<div class="btn primary" style="margin-top:22px">Log in</div>
<p class="small" style="margin-top:16px;text-align:center">New here? <b style="color:#222">Create an account</b></p>
<hr><p class="small"><b style="color:#222">Register</b> shows the password rules (8–128 characters, no common passwords) and the privacy notice. After 10 failed attempts, the page says when you can try again.</p>
</div>"""
)
# UI-03 phone
files["ui-03-route"] = page(
    top()
    + f"""<div class="pad" style="padding-bottom:0">{route_head}</div>
<div class="map" style="height:200px;margin-top:14px">{mapsvg(375, 200, PTS[:3], HOTEL)}</div>
<div class="pad" style="padding-top:6px">{stops_day1}</div>
<div class="bar" style="display:flex;gap:10px"><div class="btn ghost" style="flex:1">{ICON["list"]}Edit stops</div><div class="btn primary" style="flex:1.3">{ICON["chat"]}Edit by text</div></div>"""
)
# UI-03 desktop
files["ui-03-route-desktop"] = page(
    top()
    + f"""<div style="display:grid;grid-template-columns:480px 1fr;height:764px">
<div class="pad" style="overflow:hidden;border-right:1px solid var(--line);padding:24px">{route_head}<div style="margin-top:8px">{stops_day1}</div></div>
<div class="map">{mapsvg(886, 764, PTS[:3], HOTEL)}</div></div>""",
    "desk",
)
# UI-04 details sheet
files["ui-04-stop-details"] = page(
    top()
    + f"""<div class="pad" style="padding-bottom:0">{route_head}</div>
<div class="map" style="height:200px;margin-top:14px">{mapsvg(375, 200, PTS[:3], HOTEL)}</div>
<div class="scrim"></div>
<div class="sheet"><div class="grab"></div>
<div class="row"><div><h2>Topkapı Palace</h2><div class="small">Palace · Stop 2 of day 1</div></div><div class="ibtn">{ICON["x"]}</div></div>
<dl class="dl"><dt>Address</dt><dd>Cankurtaran, Fatih</dd><dt>Website</dt><dd style="color:#0b57d0">millisaraylar.gov.tr</dd>
<dt>Hours, Sat 26 Dec</dt><dd>09:00–18:00, last entry 17:00 · <span class="ok">Open</span><br><span class="small">Verified on the official site, 12 Nov 2026</span></dd>
<dt>Planned cost</dt><dd>₺2,400</dd><dt>Fee today</dt><dd>₺2,400 for foreign visitors<br><span class="small">Source: official tariff</span></dd>
<dt>Visit</dt><dd>10:40–13:10 (150 min)</dd></dl>
<p class="small" style="margin-top:16px">Place data © OpenStreetMap contributors</p></div>"""
)
# UI-05 NL edit
files["ui-05-text-edit"] = page(
    top()
    + f"""<div class="pad" style="padding-bottom:0"><div class="row"><div><h2>Edit by text</h2><div class="small">Weekend in Istanbul · Draft</div></div><div class="ibtn">{ICON["x"]}</div></div></div>
<div class="pad" style="padding-top:6px">
<div class="bubble me">lower the budget to 3000 TL and skip Galata Tower</div>
<div class="bubble bot"><b>Updated.</b> Budget set to 3,000 TL; Galata Tower removed. Day 2 now ends at 18:40.<div class="small" style="margin-top:6px">Route checked again · 1 warning</div></div>
<div class="bubble me">move the bazaar to the other day</div>
<div class="bubble bot">Which day should the Grand Bazaar move to?<div class="chips" style="margin-top:8px;flex-wrap:wrap"><span class="chip" style="background:#fff">Day 1 · Sat</span><span class="chip" style="background:#fff">Cancel</span></div></div>
<p class="small" style="margin-top:14px;text-align:center">18 of 20 text edits left today</p>
</div>
<div class="bar"><div class="input ph" style="justify-content:space-between">Describe a change…<span style="color:#222">{ICON["send"]}</span></div>
<p class="small" style="margin-top:8px">Don't type personal data such as e-mail addresses or phone numbers.</p></div>"""
)


# UI-06 manual edit + search
def editrow(n, name, meta, up=True, down=True, rm=True):
    return f"""<div class="stop" style="grid-template-columns:30px 1fr auto;align-items:center"><div class="num">{n}</div><div><div class="name">{name}</div><div class="small">{meta}</div></div>
<div style="display:flex;gap:6px"><div class="ibtn {"" if up else "off"}">{ICON["up"]}</div><div class="ibtn {"" if down else "off"}">{ICON["down"]}</div><div class="ibtn {"" if rm else "off"}">{ICON["x"]}</div></div></div>"""


files["ui-06-manual-edit"] = page(
    top()
    + f"""<div class="pad" style="padding-bottom:0"><div class="row"><div><h2>Edit stops</h2><div class="small">Day 2 · Sun 27 Dec</div></div><div class="btn dark sm">Done</div></div>
{editrow(1, "Spice Bazaar", "Market · 09:30–10:30", up=False)}
{editrow(2, "Istanbul Archaeology Museums", "Museum · 10:50–12:30")}
<div class="warn">{ICON["warn"]}This museum now starts after its last entry (17:00).</div>
{editrow(3, "Galata Tower", "Viewpoint · 14:00–15:00", down=False)}
</div>
<div class="scrim"></div>
<div class="sheet"><div class="grab"></div><h2>Add a place</h2>
<div class="input" style="margin-top:12px;gap:8px">{ICON["search"]}suleymaniye</div>
<div class="card" style="display:flex;justify-content:space-between;align-items:center"><div><div class="name">Süleymaniye Camii</div><div class="small">Place of worship · Fatih</div></div><div class="btn dark sm">Add to Day 2</div></div>
<div class="card" style="display:flex;justify-content:space-between;align-items:center"><div><div class="name">Süleymaniye Hamamı</div><div class="small">Historic site · Fatih</div></div><div class="btn ghost sm">Add</div></div>
<p class="small" style="margin-top:12px">Search by name, with or without Turkish letters, or pick a category.</p></div>"""
)


# UI-07 my routes + save dialog
def rcard(t, meta, changed):
    return f"""<div class="card"><div class="row"><div class="name">{t}</div><span class="small">{changed}</span></div><div class="small">{meta}</div>
<div style="display:flex;gap:8px;margin-top:10px"><div class="btn ghost sm">Open</div><div class="btn ghost sm">Rename</div><div class="btn ghost sm" style="color:var(--error)">Delete</div></div></div>"""


files["ui-07-my-routes"] = page(
    top()
    + f"""<div class="pad"><h1>My routes</h1>
<div class="sect">Saved</div>
{rcard("Cultural Istanbul", "Sat 26 Dec · 3 days", "Changed 24 Nov")}
{rcard("Bosphorus weekend", "Sat 19 Dec · 2 days", "Changed 20 Nov")}
<div class="sect">Drafts</div><p class="small" style="margin-top:4px">Drafts are deleted after 7 days without changes.</p>
<div class="card"><div class="row"><div class="name">Draft · Sat 26 Dec</div><span class="small">Changed today</span></div><div class="small">3 days · 1 place no longer available</div></div>
</div>
<div class="scrim"></div>
<div class="sheet"><div class="grab"></div><h2>Save route</h2>
<div class="field"><label>Title</label><div class="input">Cultural Istanbul</div><div class="small" style="margin-top:6px">1–200 characters. Later changes are saved automatically.</div></div>
<div style="display:flex;gap:10px;margin-top:18px"><div class="btn ghost" style="flex:1">Cancel</div><div class="btn primary" style="flex:1.4">Save</div></div></div>"""
)
# UI-08 account
files["ui-08-account"] = page(
    top()
    + """<div class="pad"><h1>Account</h1>
<div class="card" style="margin-top:18px"><div class="small">Logged in as</div><div class="name">elena.r@example.com</div><div class="small">Traveler</div></div>
<div class="btn ghost" style="margin-top:14px">Log out</div>
<hr>
<h2>Delete account</h2><p class="sub" style="margin-top:6px">Your account and all your routes are deleted. This cannot be undone.</p>
<div class="field"><label>Password</label><div class="input err">••••••</div><div class="ferr">The password is not correct</div></div>
<div class="btn danger" style="margin-top:18px">Delete my account</div>
</div>"""
)
for name, html in files.items():
    (M / f"{name}.html").write_text(html)
print("\n".join(files))
