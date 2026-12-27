"""Write the published SIR files from data.json: sir/index.html, site/sir.json and site/ap-map.svg."""
import json, pathlib, re

here = pathlib.Path(__file__).parent
root = here.parent.parent
raw = (here / "data.json").read_text()
data = json.loads(raw)
seats = data["seats"]

html = (here / "template.html").read_text(encoding="utf-8").replace("__DATA__", raw.replace("</", "<\\/"))
(root / "sir" / "index.html").write_text(html, encoding="utf-8")

# Small file for the home page: seat search and the hardest-hit list.
total = {k: sum(t[k] for t in seats) for k in ("base", "miss", "new", "back", "late", "final")}
(root / "site" / "sir.json").write_text(json.dumps(
    {"total": total, "seats": [[t["ac"], t["name"], t["dist"], t["base"], t["miss"]] for t in seats]},
    separators=(",", ":"), ensure_ascii=False), encoding="utf-8")

# Same colour steps as the map on /sir.
COLOURS = ["#dfe5e4", "#f0c5b4", "#e39479", "#d15f43", "#a92a17", "#6d1409"]
CUTS = [7, 10, 14, 20, 25]


def shrink(path):
    out = []
    for ring in path.split("Z")[:-1]:
        nums = [round(float(n) * 0.7) for n in re.findall(r"-?[\d.]+", ring)]
        pts = list(zip(nums[::2], nums[1::2]))
        pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
        out.append("M" + "L".join(f"{x} {y}" for x, y in pts) + "Z")
    return "".join(out)


shapes = "".join(
    f'<path fill="{COLOURS[sum(100 * t["miss"] / t["base"] >= cut for cut in CUTS)]}" d="{shrink(t["path"])}"/>'
    for t in seats)
w, h = round(data["w"] * 0.7), round(data["h"] * 0.7)
(root / "site" / "ap-map.svg").write_text(
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-2 -2 {w + 4} {h + 4}" stroke="#fff" stroke-width=".7" '
    f'stroke-linejoin="round">{shapes}</svg>')

for f in ("sir/index.html", "site/sir.json", "site/ap-map.svg"):
    print(f, (root / f).stat().st_size // 1024, "KB")
