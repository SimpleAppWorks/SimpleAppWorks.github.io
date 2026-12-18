#!/usr/bin/env python3
"""Publish scheduled blog articles whose time (India time) has arrived.

Reads .github/scheduled-articles.json. Article files and their index, hub and
sitemap entries are taken from the source branch. Safe to run more than once:
anything already published is left alone, and links to articles that are not
out yet are shown as plain text until they are.
"""
import datetime, json, os, re, subprocess, sys

SITE = "https://simpleappworks.github.io/"
cfg = json.load(open(".github/scheduled-articles.json"))
SRC = "origin/" + cfg["source_branch"]
now = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)).replace(tzinfo=None)
if len(sys.argv) > 1:
    now = datetime.datetime.fromisoformat(sys.argv[1])
today = now.date()

def src(path):
    return subprocess.run(["git", "show", f"{SRC}:{path}"], check=True,
                          capture_output=True, text=True).stdout

released, pending, when = [], [], {}
for slot, slugs in sorted(cfg["days"].items()):
    at = datetime.datetime.fromisoformat(slot)  # India time; a date alone means midnight
    for s in slugs:
        when[s] = at.date()
        (released if at <= now else pending).append(s)
pending_names = {s.split("/")[1] for s in pending}

def long_date(d): return d.strftime("%B ") + str(d.day) + d.strftime(", %Y")
def short_date(d): return d.strftime("%b ") + str(d.day) + d.strftime(", %Y")
def redate(text, d):
    return (text.replace("2026-12-16", d.isoformat())
                .replace("December 16, 2026", long_date(d))
                .replace("Dec 16, 2026", short_date(d)))

def hide_pending_links(html):
    # Drop "keep reading" cards that point at articles not out yet.
    def card(m):
        return "" if m.group(2) in pending_names else m.group(0)
    html = re.sub(r'[ \t]*<a class="keep-card[^"]*" href="(?:[^"]*/)?(([a-z0-9-]+))\.html">.*?</a>\n?',
                  card, html, flags=re.S)
    # Turn other links to those articles into plain text for now.
    def inline(m):
        return m.group(2) if m.group(1) in pending_names else m.group(0)
    return re.sub(r'<a href="(?:[^"]*/)?([a-z0-9-]+)\.html(?:#[^"]*)?">(.*?)</a>', inline, html, flags=re.S)

changed = False
def write(path, text):
    global changed
    old = open(path).read() if os.path.exists(path) else None
    if old != text:
        open(path, "w").write(text); changed = True

new_today = []
for s in released:
    path = f"blog/{s}.html"
    if not os.path.exists(path):
        new_today.append(s)
    write(path, hide_pending_links(redate(src(path), when[s])))

def block(text, pattern):
    m = re.search(pattern, text, re.S)
    return m.group(0) if m else None

# Category indexes: put each new card in the same group the source branch uses.
for cat in ("myself", "thin-launcher"):
    path = f"blog/{cat}/index.html"
    live, staged = open(path).read(), src(path)
    for s in new_today:
        c, name = s.split("/")
        if c != cat or f'href="{name}.html"' in live:
            continue
        card = block(staged, rf'        <a class="post-card lift" href="{name}\.html".*?</a>\n')
        start = staged.find(card)
        groups = [g for g in re.finditer(r'<div class="post-group" data-group="([a-z]+)">', staged) if g.start() < start]
        if groups:
            g = groups[-1].group(1)
            anchor = re.search(rf'<div class="post-group" data-group="{g}">.*?<div class="post-grid">\n', live, re.S)
        else:
            anchor = re.search(r'<div class="post-grid">\n', live)
        live = live[:anchor.end()] + redate(card, when[s]) + live[anchor.end():]
    if cat == "myself" and new_today:
        lede = block(staged, r'<p class="lede"[^>]*>.*?</p>')
        live = re.sub(r'<p class="lede"[^>]*>.*?</p>', lambda m: lede, live, count=1, flags=re.S)
    write(path, live)

GROUP_KICKER = {"compare": "COMPARISONS", "psych": "PSYCHOLOGY", "use": "USE CASES"}
def make_row(live_hub, s):
    """Build a Latest posts row from an existing row, for articles the source hub doesn't list."""
    cat, name = s.split("/")
    template = block(live_hub, r'      <a class="post-row lift" href="[^"]+">.*?</a>\n')
    index = open(f"blog/{cat}/index.html").read()
    card_at = index.find(f'href="{name}.html"')
    title = re.search(r'<span class="card-title">(.*?)</span>', index[card_at:], re.S).group(1)
    if cat == "myself":
        kicker = "MYSELF"
    else:
        groups = [g for g in re.finditer(r'data-group="([a-z]+)"', index) if g.start() < card_at]
        kicker = GROUP_KICKER.get(groups[-1].group(1) if groups else "", "THIN LAUNCHER")
    row = re.sub(r'href="[^"]+"', f'href="{s}.html"', template, count=1)
    row = re.sub(r'<span class="kicker">.*?</span>', f'<span class="kicker">{kicker} · {short_date(when[s])}</span>', row, count=1)
    return re.sub(r'<span class="title">.*?</span>', f'<span class="title">{title}</span>', row, count=1)

# Blog hub: newest first at the top of Latest posts, and article counts.
path = "blog/index.html"
live, staged = open(path).read(), src(path)
for s in new_today:
    if f'href="{s}.html"' in live:
        continue
    row = block(staged, rf'      <a class="post-row lift" href="{re.escape(s)}\.html">.*?</a>\n')
    if row is None:
        row = make_row(live, s)
    i = live.find('<div class="post-list">\n') + len('<div class="post-list">\n')
    live = live[:i] + redate(row, when[s]) + live[i:]
counts = {c: len(re.findall(r'class="post-card lift"', open(f"blog/{c}/index.html").read())) for c in ("thin-launcher", "myself")}
for c, n in counts.items():
    live = re.sub(rf'(href="{c}/index.html".*?<span class="chip">)\d+( articles</span>)',
                  lambda m: f"{m.group(1)}{n}{m.group(2)}", live, count=1, flags=re.S)
write(path, live)

# Sitemap.
path = "sitemap.xml"
live = open(path).read()
for s in new_today:
    loc = f"{SITE}blog/{s}.html"
    if loc in live:
        continue
    entry = (f"  <url>\n    <loc>{loc}</loc>\n    <lastmod>{when[s].isoformat()}</lastmod>\n"
             f"    <changefreq>monthly</changefreq>\n    <priority>0.7</priority>\n  </url>\n")
    live = live.replace("</urlset>", entry + "</urlset>")
write(path, live)

print(f"{now:%Y-%m-%d %H:%M} IST: {len(released)} released, {len(pending)} still scheduled, new today: {new_today}")
if "GITHUB_OUTPUT" in os.environ:
    open(os.environ["GITHUB_OUTPUT"], "a").write(f"changed={'true' if changed else 'false'}\n")
