"""Follow every voter on the 2025 final roll into the SIR 2026 draft and final rolls.

usage: recount.py <2025 final dir> <SIR draft dir> <SIR final dir> <2025 parts.parquet> <boundaries dir> <csv out dir>

Writes data.json next to this file and two CSVs to the out dir. Needs: pip install duckdb
Rolls and parts file: https://labs.s1d.me/the-eci-project
Boundaries: https://github.com/Marma-Fintech-Organization/india-electoral-boundaries (data/states/ap/ac)
"""
import csv, json, math, pathlib, sys
import duckdb

OLD, DRAFT, FINAL, PARTS, GEO, OUT = sys.argv[1:7]
HERE = pathlib.Path(__file__).parent
c = duckdb.connect()
c.execute("set preserve_insertion_order=false")

COLS = """ac::int ac, part::int part, epic_token e, epic_format ef, name_token n, relation_name_token r,
          age, gender g, status_code sc"""
STRUCK = "('S','E','R','Q')"  # stamped as deleted: shifted, expired, repeated, disqualified
LIVE = f"coalesce(status_code,'') not in {STRUCK}"


def load(table, folder, where="true"):
    c.execute(f"""create table {table} as select row_number() over () id, {COLS}
                  from read_parquet('{folder}/ac=*/data.parquet') where {where}""")


load("o", OLD)
load("d", DRAFT)
load("f", FINAL, LIVE)

# People struck off in 2025 are counted only if they also have a live entry. One row per voter ID.
c.execute(f"""create table a as
  with live as (select o.*, exists(select 1 from f where f.e=o.e and f.ac=o.ac) same
                from o where coalesce(sc,'') not in {STRUCK})
  select * from live where e is null
  union all
  select * from live where e is not null
  qualify row_number() over (partition by e order by same desc, id)=1""")


def follow(roll, out):
    """Classify every 2025 voter by what happened to them in `roll`."""
    c.execute(f"create table fresh_{roll} as select * from {roll} where not exists(select 1 from o where o.e={roll}.e)")
    # Same seat, name, relative's name and gender, 0-2 years older: same person with a misread or reissued ID.
    c.execute(f"""create table hit_{roll} as
      select distinct a.id oid, n.id nid from a join fresh_{roll} n
        on a.ac=n.ac and a.n=n.n and a.r=n.r and a.g=n.g and n.age-a.age between 0 and 2
      where not exists(select 1 from {roll} x where x.e=a.e)""")
    c.execute(f"""create table {out} as select a.id, case
        when exists(select 1 from {roll} x where x.e=a.e and x.ac=a.ac) then 'same'
        when exists(select 1 from {roll} x where x.e=a.e) then 'moved'
        when a.id in (select oid from hit_{roll}) then 'rematched'
        when ef in ('modern','old') then 'missing' else 'unclear' end k from a""")


follow("d", "kd")
follow("f", "kf")
c.execute("""create table v as select a.*, kf.k, kd.k k_draft,
    case when age<20 then 0 when age>=80 then 7 else least(age//10-1,6) end band
  from a join kf using(id) join kd using(id)""")


def rows(q):
    return c.execute(q).fetchall()


seats = {}
FIELDS = ("base", "same", "moved", "rematched", "unclear", "miss", "missF", "missM", "draftMiss", "back", "late")
for ac, *vals in rows("""select ac, count(*),
      count(*) filter(k='same'), count(*) filter(k='moved'), count(*) filter(k='rematched'),
      count(*) filter(k='unclear'), count(*) filter(k='missing'),
      count(*) filter(k='missing' and g='F'), count(*) filter(k='missing' and g='M'),
      count(*) filter(k_draft='missing'),
      count(*) filter(k_draft='missing' and k<>'missing'),
      count(*) filter(k='missing' and k_draft<>'missing')
      from v group by 1"""):
    seats[ac] = dict(zip(FIELDS, vals), ac=ac, age=[[0, 0, 0, 0] for _ in range(8)])
for ac, n in rows("select ac,count(*) from f group by 1"):
    seats[ac]["final"] = n
for ac, n in rows("select ac,count(*) from fresh_f where id not in (select nid from hit_f) group by 1"):
    seats[ac]["new"] = n
for ac, b, g, n, m in rows("""select ac,band,g,count(*),count(*) filter(k='missing') from v
      where band is not null and g in ('F','M') group by all"""):
    i = 0 if g == "F" else 2
    seats[ac]["age"][b][i:i + 2] = [n, m]

booths = rows(f"""select v.ac, v.part, count(*), count(*) filter(k='missing'),
      any_value(p.ps_name_norm), any_value(p.ps_address_norm)
      from v left join '{PARTS}' p on p.ac=v.ac and p.part_no=v.part group by 1,2 order by 1,2""")

NAMES = {18: "Vizianagaram", 21: "Visakhapatnam East", 22: "Visakhapatnam South", 23: "Visakhapatnam North"}
DIST = {"NTR": "NTR", "YSR KADAPA": "YSR Kadapa", "DR. B.R. AMBEDKAR KONASEEMA": "Konaseema",
        "SRI POTTI SRIRAMULU NELLORE": "Nellore", "ALLURI SITHARAMA RAJU": "Alluri Sitharama Raju"}
W = 1000
X0, X1, Y0, Y1 = 76.76, 84.7651, 12.6241, 19.1668
kx = math.cos(math.radians((Y0 + Y1) / 2))
s = W / ((X1 - X0) * kx)
H = round((Y1 - Y0) * s)


def path(geom):
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    out = []
    for poly in polys:
        for ring in poly:
            pts, last = [], None
            for lon, lat, *_ in ring:
                p = (round((lon - X0) * kx * s, 1), round((Y1 - lat) * s, 1))
                if p != last:
                    pts.append(p)
                last = p
            out.append("M" + "L".join(f"{x:g} {y:g}" for x, y in pts) + "Z")
    return "".join(out)


for ac, t in seats.items():
    feature = json.load(open(f"{GEO}/{ac}.geojson"))
    p = feature["properties"]
    assert p["acNo"] == ac
    t["name"] = NAMES.get(ac, p["acName"].title())
    t["dist"] = DIST.get(p["districtName"], p["districtName"].title())
    t["path"] = path(feature["geometry"])
    mine = [b for b in booths if b[0] == ac]
    t["booths"] = len(mine)
    t["top"] = [[b[1], b[2], b[3], (b[4] or b[5] or "")[:70]] for b in
                sorted((b for b in mine if b[2] >= 200), key=lambda b: -b[3] / b[2])[:8]]
    assert t["base"] == t["same"] + t["moved"] + t["rematched"] + t["unclear"] + t["miss"]
    assert t["draftMiss"] - t["back"] + t["late"] == t["miss"]
    assert sum(b[2] for b in mine) == t["base"] and sum(b[3] for b in mine) == t["miss"]

L = [seats[k] for k in sorted(seats)]
assert len(L) == 175
json.dump(dict(w=W, h=H, seats=L), open(HERE / "data.json", "w"), separators=(",", ":"))

with open(f"{OUT}/constituencies.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["ac_no", "constituency", "district", "voters_2025_final", "missing_from_sir_final", "missing_pct",
                "missing_women", "missing_men", "moved_to_another_seat", "matched_by_name_and_age", "id_unreadable",
                "new_in_final", "sir_final_total", "missing_from_sir_draft", "returned_after_draft",
                "removed_after_draft"])
    for t in L:
        w.writerow([t["ac"], t["name"], t["dist"], t["base"], t["miss"], round(100 * t["miss"] / t["base"], 2),
                    t["missF"], t["missM"], t["moved"], t["rematched"], t["unclear"], t["new"], t["final"],
                    t["draftMiss"], t["back"], t["late"]])
with open(f"{OUT}/booths.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["ac_no", "constituency", "part_no_2025", "polling_station", "address", "voters_2025_final",
                "missing_from_sir_final", "missing_pct"])
    for ac, part, base, miss, name, addr in booths:
        w.writerow([ac, seats[ac]["name"], part, name or "", addr or "", base, miss, round(100 * miss / base, 2)])


def total(k):
    return sum(t[k] for t in L)


print({k: total(k) for k in (*FIELDS, "new", "final")})
print("rate", round(100 * total("miss") / total("base"), 2))
for label, key in (("share", lambda t: -t["miss"] / t["base"]), ("number", lambda t: -t["miss"])):
    r = sorted(L, key=key)
    print(label, [(t["ac"], t["name"], t["miss"], round(100 * t["miss"] / t["base"], 1)) for t in r[:12]],
          "... lowest", [(t["name"], t["miss"], round(100 * t["miss"] / t["base"], 1)) for t in r[-3:]])
for i in range(8):
    q = [sum(t["age"][i][j] for t in L) for j in range(4)]
    print("age band", i, q, "women %.1f%% men %.1f%%" % (100 * q[1] / q[0], 100 * q[3] / q[2]))
