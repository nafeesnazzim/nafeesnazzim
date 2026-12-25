#!/usr/bin/env python3
"""Clean a certificate photo and add it to the certificates page.

  clean  photo of a paper certificate -> flat, evenly lit A4 page (PNG)
  pdf    one or more pages            -> searchable PDF for the records
  add    page image + its details     -> web copies, page entry, list and totals
  check  confirm that every entry, picture and total agrees

Needs: pip install opencv-python-headless numpy pikepdf, and tesseract for "pdf".
Run from the repository root. Examples are in tools/README.md.
"""
import argparse, html, os, re, subprocess, sys, tempfile
import cv2
import numpy as np

SITE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "certificates")
SECTIONS = ["cyber", "university", "academic", "languages", "islamic", "activities"]


def order_key(slug):
    """Newest first; undated entries go last."""
    m = re.match(r"(\d{4})(?:-(\d{2})(?!\d))?(?:-(\d{2})(?!\d))?", slug)
    return tuple(int(x or 0) for x in m.groups()) if m else (0, 0, 0)


# ---------- clean ----------
def flatten(img, corners, turn):
    """Straighten the page from its four corners (top left, top right, bottom right, bottom left, as seen in the photo)."""
    c = np.float32(corners)
    w = (np.linalg.norm(c[1] - c[0]) + np.linalg.norm(c[2] - c[3])) / 2
    h = (np.linalg.norm(c[3] - c[0]) + np.linalg.norm(c[2] - c[1])) / 2
    W, H = (2480, 3508) if h >= w else (3508, 2480)
    m = cv2.getPerspectiveTransform(c, np.float32([[0, 0], [W, 0], [W, H], [0, H]]))
    out = cv2.warpPerspective(img, m, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    codes = {"cw": cv2.ROTATE_90_CLOCKWISE, "ccw": cv2.ROTATE_90_COUNTERCLOCKWISE, "180": cv2.ROTATE_180}
    return cv2.rotate(out, codes[turn]) if turn != "none" else out


def even_light(img, colour):
    """Divide out the lamp light. For full-colour designs only brightness is evened, so colours stay as printed."""
    h, w = img.shape[:2]
    lin = (img.astype(np.float32) / 255) ** 2.2
    s = cv2.resize(lin, (w // 8, h // 8), interpolation=cv2.INTER_AREA)
    bg = cv2.morphologyEx(s, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    y, x = np.mgrid[-1:1:bg.shape[0] * 1j, -1:1:bg.shape[1] * 1j]
    terms = np.stack([x ** i * y ** j for i in range(4) for j in range(4 - i)], -1).astype(np.float32)
    lum = bg.mean(2)
    sat = (bg.max(2) - bg.min(2)) / (bg.max(2) + 1e-6)
    paper = lum > np.percentile(lum, 35) if colour else (sat < np.percentile(sat, 60) + .02) & (lum > .5 * np.percentile(lum, 85))
    A, Y, k = terms[paper], np.log(bg[paper] + 1e-4), np.ones(int(paper.sum()), np.float32)
    for _ in range(20):
        coef = np.linalg.lstsq(A * k[:, None], Y * k[:, None], rcond=None)[0]
        r = (Y - A @ coef).mean(1)
        k = 1 / (1 + (r / .05) ** 2)
    light = np.exp(terms @ coef).astype(np.float32)
    if colour:
        light = np.repeat(light.mean(2, keepdims=True), 3, 2)
        light *= np.percentile(s / light, 98)
    out = np.clip(lin / cv2.resize(light, (w, h), interpolation=cv2.INTER_CUBIC), 0, 1.2) ** (1 / 2.2)
    out = cv2.bilateralFilter(out.astype(np.float32), 9, .05, 2.4)
    out = out + .7 * (out - cv2.GaussianBlur(out, (0, 0), 1.7))
    low, high = (.04, .99) if colour else (.10, .965)
    return (np.clip((out - low) / (high - low), 0, 1) * 255 + .5).astype(np.uint8)


def clean(a):
    img = cv2.imread(a.photo)
    if img is None:
        sys.exit(f"Cannot read {a.photo}")
    if max(img.shape[:2]) < 3000:
        print(f"Note: the photo is only {img.shape[1]} x {img.shape[0]}. Ask for the original as a file if you can.")
    if a.corners:
        corners = [tuple(float(v) for v in p.split(",")) for p in a.corners]
    else:
        h, w = img.shape[:2]
        corners = [(0, 0), (w, 0), (w, h), (0, h)]
    cv2.imwrite(a.out, even_light(flatten(img, corners, a.turn), a.colour))
    print("Saved", a.out, "- compare it with the photo before using it.")


# ---------- pdf ----------
def pdf(a):
    import pikepdf
    doc, keep = pikepdf.new(), []
    with tempfile.TemporaryDirectory() as t:
        for i, page in enumerate(a.pages):
            jpg = f"{t}/{i}.jpg"
            cv2.imwrite(jpg, cv2.imread(page), [cv2.IMWRITE_JPEG_QUALITY, 90])
            subprocess.run(["tesseract", jpg, f"{t}/{i}", "--dpi", "300", "-l", a.lang, "pdf"], check=True, capture_output=True)
            keep.append(pikepdf.open(f"{t}/{i}.pdf"))
            doc.pages.extend(keep[-1].pages)
        with doc.open_metadata() as m:
            m["dc:title"] = os.path.splitext(os.path.basename(a.out))[0].replace("-", " ")
            if a.note:
                m["dc:description"] = a.note
        doc.save(a.out)
    print("Saved", a.out, len(a.pages), "page(s)")


# ---------- add ----------
def seal(place):
    return f'<span class="seal p{place[0]}">{place}<span class="vh"> place</span></span>'


def hang(li, lead):
    """The newest technical certificate hangs large under the picture light. All others are plain entries."""
    slug = slug_of(li)
    li = re.sub(r'<li class="(?:lead|cert)"', f'<li class="{"lead" if lead else "cert"}"', li, count=1)
    li = re.sub(r'loading="\w+"', f'loading="{"eager" if lead else "lazy"}"', li.replace('<span class="glow"></span>', ""))
    li = re.sub(r' srcset="[^"]*" sizes="[^"]*"', "", li)
    if lead:
        li = li.replace('<span class="frame">', '<span class="glow"></span><span class="frame">', 1)
        li = li.replace(f'src="thumbs/{slug}.webp"', f'src="thumbs/{slug}.webp" srcset="thumbs/{slug}.webp 800w, '
                        f'images/{slug}.webp 1400w" sizes="(min-width:64rem) 50vw, 94vw"', 1)
    return li


def entries(block):
    return re.findall(r'<li class="(?:lead|cert)"[^>]*>.*?</li>', block, re.S)


def slug_of(li):
    return re.search(r' id="([^"]+)" data-cert', li).group(1)


def refresh_totals(page):
    total = 0
    for s in SECTIONS:
        n = len(entries(re.search(rf'<section id="{s}".*?</section>', page, re.S).group(0)))
        page = re.sub(rf'(<a href="#{s}">[^<]*</a> <span>)\d+', rf"\g<1>{n}", page)
        total += n
    return re.sub(r"\b\d+ certificates, from", f"{total} certificates, from", page), total


def add(a):
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", a.slug):
        sys.exit("The slug must be lowercase words joined by dashes, e.g. 2027-03-14-aws-cloud-practitioner")
    path = f"{SITE}/index.html"
    page = open(path, encoding="utf-8").read()
    if f'id="{a.slug}"' in page:
        sys.exit("That certificate is already on the page.")
    img = cv2.imread(a.image)
    if img is None:
        sys.exit(f"Cannot read {a.image}")
    for box in a.cover:
        x0, y0, x1, y1 = (int(v) for v in box.split(","))
        img[y0:y1, x0:x1] = np.median(img[max(0, y0 - 12):y0, x0:x1].reshape(-1, 3), 0)
    h, w = img.shape[:2]
    for folder, side, q in (("images", 1400, 80), ("thumbs", 800, 80)):
        k = min(1, side / max(h, w))
        small = cv2.resize(img, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA)
        cv2.imwrite(f"{SITE}/{folder}/{a.slug}.webp", small, [cv2.IMWRITE_WEBP_QUALITY, q])
    e = html.escape
    th, tw = small.shape[:2]
    li = (f'<li class="cert" style="--r:{tw / th:.4f}"><a href="images/{a.slug}.webp" id="{a.slug}" data-cert>'
          f'<span class="frame"><img src="thumbs/{a.slug}.webp" width="{tw}" height="{th}" alt="" loading="lazy">'
          + (seal(a.place) if a.place else "") + "</span>\n"
          f'<span class="txt"><span class="t">{e(a.title)}</span><span class="o">{e(a.issuer)}</span><span class="d">{e(a.date)}</span>'
          + (f'<span class="r">{e(a.result)}</span>' if a.result else "") + "</span></a></li>")
    old = re.search(rf'<section id="{a.section}".*?</section>', page, re.S).group(0)
    items = sorted(entries(old) + [li], key=lambda x: order_key(slug_of(x)), reverse=True)
    items = [hang(x, a.section == "cyber" and i == 0) for i, x in enumerate(items)]
    new = re.sub(r"<ul>.*?</ul>", lambda _: "<ul>\n" + "\n".join(items) + "\n</ul>", old, count=1, flags=re.S)
    page, total = refresh_totals(page.replace(old, new))
    open(path, "w", encoding="utf-8").write(page)

    # the plain list that GitHub shows
    title = html.unescape(re.search(r"<h2>(.*?)</h2>", new).group(1))
    listing = open(f"{SITE}/README.md", encoding="utf-8").read()
    part = re.search(rf"## {re.escape(title)}\n\n.*?(?=\n\n|\Z)", listing, re.S).group(0)
    head, rows = part.split("| --- | --- | --- | --- |\n")
    result = ", ".join(x for x in ((f"{a.place} place" if a.place else ""), a.result) if x) or "Awarded"
    rows = rows.split("\n") + [f"| [{a.title}](images/{a.slug}.webp) | {a.issuer} | {a.date} | {result} |"]
    rows.sort(key=lambda r: order_key(re.search(r"\(images/(.+?)\.webp\)", r).group(1)), reverse=True)
    listing = listing.replace(part, head + "| --- | --- | --- | --- |\n" + "\n".join(rows))
    open(f"{SITE}/README.md", "w", encoding="utf-8").write(listing)
    print(f"Added. The page now has {total} certificates.")
    print(f"Link: https://nafeesnazzim.github.io/nafeesnazzim/certificates/#{a.slug}")
    check(a)


# ---------- check ----------
def check(_):
    page = open(f"{SITE}/index.html", encoding="utf-8").read()
    listing = open(f"{SITE}/README.md", encoding="utf-8").read()
    slugs = [slug_of(x) for x in entries(page)]
    on_disk = {f: {n[:-5] for n in os.listdir(f"{SITE}/{f}")} for f in ("images", "thumbs")}
    problems = []
    if len(slugs) != len(set(slugs)):
        problems.append("an entry appears twice")
    for f, names in on_disk.items():
        if names != set(slugs):
            problems.append(f"{f}: {sorted(names ^ set(slugs))}")
    if set(re.findall(r"\(images/(.+?)\.webp\)", listing)) != set(slugs):
        problems.append("the README list does not match the page")
    if refresh_totals(page)[0] != page:
        problems.append("the totals on the page are out of date")
    if problems:
        sys.exit("Problems: " + "; ".join(problems))
    print(f"Check passed: {len(slugs)} certificates, all pictures, the list and the totals agree.")


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = p.add_subparsers(required=True)
c = sub.add_parser("clean"); c.set_defaults(run=clean)
c.add_argument("photo"); c.add_argument("out"); c.add_argument("--corners", nargs=4, metavar="X,Y", help="page corners in the photo: top left, top right, bottom right, bottom left")
c.add_argument("--turn", choices=["none", "cw", "ccw", "180"], default="none", help="turn after flattening, to make it upright")
c.add_argument("--colour", action="store_true", help="for full-colour backgrounds")
c = sub.add_parser("pdf"); c.set_defaults(run=pdf)
c.add_argument("out"); c.add_argument("pages", nargs="+"); c.add_argument("--lang", default="eng"); c.add_argument("--note", default="")
c = sub.add_parser("add"); c.set_defaults(run=add)
c.add_argument("image")
for name in ("section", "slug", "title", "issuer", "date"):
    c.add_argument("--" + name, required=True, **({"choices": SECTIONS} if name == "section" else {}))
c.add_argument("--result", default=""); c.add_argument("--place", default="", choices=["", "1st", "2nd", "3rd"], help="shown as a gold, silver or bronze seal")
c.add_argument("--cover", action="append", default=[], metavar="X0,Y0,X1,Y1", help="cover a private number on the web copy")
c = sub.add_parser("check"); c.set_defaults(run=check)

if __name__ == "__main__":
    a = p.parse_args()
    a.run(a)
