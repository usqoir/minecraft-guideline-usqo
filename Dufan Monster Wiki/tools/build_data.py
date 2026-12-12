# Build all JSON data + icon atlases for the Dufan Monster Wiki from the game's own files.
# Usage: python -I tools/build_data.py   (run from the project root)
# Reads: vanilla 1.21.1 client jar, NeoForge universal jar, every jar in %APPDATA%/.minecraft-monster/mods
# Writes: site/data/*.json, site/img/atlas_*.png
import zipfile, glob, json, os, re, io, math, collections, ctypes, sys, time
from PIL import Image
import numpy as np

try: ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)  # below normal: user may be playing
except Exception: pass

T0 = time.time()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "site", "data"); IMG = os.path.join(ROOT, "site", "img")
os.makedirs(OUT, exist_ok=True); os.makedirs(IMG, exist_ok=True)
A = os.environ["APPDATA"]
VANILLA = A + "/.minecraft/versions/1.21.1/1.21.1.jar"
NEO = glob.glob(A + "/.minecraft/libraries/net/neoforged/neoforge/21.1.268/*universal*.jar")
MODS = sorted(glob.glob(A + "/.minecraft-monster/mods/*.jar"))
CLIENT_ONLY = re.compile(r"(?i)sodium|iris|xaero|jade|appleskin|mousetweaks|entityculling|skinlayers|txnilib|modernfix|ferritecore")

def log(*a): print(f"[{time.time()-T0:6.1f}s]", *a, flush=True)

# ---------------------------------------------------------------- sources
class Src:
    def __init__(self, name, z, mod): self.name, self.z, self.mod = name, z, mod
sources = []
def add_jar(path, label, depth=0):
    try: z = zipfile.ZipFile(path) if isinstance(path, str) else zipfile.ZipFile(path)
    except Exception: return
    sources.append(Src(label, z, label))
    if depth == 0:
        for n in z.namelist():
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                add_jar(io.BytesIO(z.read(n)), label + "/" + os.path.basename(n), 1)
add_jar(VANILLA, "minecraft")
for p in NEO: add_jar(p, "neoforge")
for p in MODS: add_jar(p, os.path.basename(p))

# loaded mod ids (for neoforge:mod_loaded conditions) + display names
modids, modnames = {"minecraft", "neoforge", "c"}, {"minecraft": "Minecraft", "neoforge": "NeoForge", "c": "Umum"}
for s in sources:
    for n in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
        try: t = s.z.read(n).decode("utf-8", "ignore")
        except KeyError: continue
        for block in re.split(r"\[\[mods\]\]", t)[1:]:
            m = re.search(r'modId\s*=\s*"([^"]+)"', block); d = re.search(r'displayName\s*=\s*"([^"]+)"', block)
            if m:
                modids.add(m.group(1))
                if d: modnames[m.group(1)] = d.group(1)
log("sources", len(sources), "modids", len(modids))

def iter_files(prefix_re):
    rx = re.compile(prefix_re)
    for s in sources:
        for n in s.z.namelist():
            m = rx.match(n)
            if m: yield s, n, m
def readj(s, n):
    try: return json.loads(s.z.read(n).decode("utf-8-sig"))
    except Exception: return None

# ---------------------------------------------------------------- lang
lang = {}
for s, n, m in iter_files(r"assets/([^/]+)/lang/en_us\.json$"):
    d = readj(s, n)
    if isinstance(d, dict): lang.update(d)
# vanilla en_us lives in the client jar already
log("lang keys", len(lang))
def clean(t): return re.sub(r"§.", "", t or "").strip()

# ---------------------------------------------------------------- tags
TAGKINDS = {"item": "item", "items": "item", "block": "block", "blocks": "block", "worldgen/biome": "biome", "entity_type": "entity", "entity_types": "entity"}
rawtags = {k: {} for k in set(TAGKINDS.values())}
for s, n, m in iter_files(r"data/([^/]+)/tags/(items?|blocks?|worldgen/biome|entity_types?)/(.+)\.json$"):
    if "/datapacks/" in n: continue
    d = readj(s, n)
    if not isinstance(d, dict): continue
    kind = TAGKINDS[m.group(2)]; tid = m.group(1) + ":" + m.group(3)
    vals = []
    for v in d.get("values", []):
        vals.append(v["id"] if isinstance(v, dict) else v)
    if d.get("replace") or tid not in rawtags[kind]: rawtags[kind][tid] = list(vals)
    else: rawtags[kind][tid] += vals
_tagcache = {}
def expand(kind, tid, seen=None):
    key = (kind, tid)
    if key in _tagcache: return _tagcache[key]
    seen = seen or set()
    if tid in seen: return []
    seen.add(tid); out = []
    for v in rawtags[kind].get(tid, []):
        if v.startswith("#"): out += expand(kind, v[1:], seen)
        else: out.append(v if ":" in v else "minecraft:" + v)
    out = list(dict.fromkeys(out)); _tagcache[key] = out; return out
log("tags", {k: len(v) for k, v in rawtags.items()})

# ---------------------------------------------------------------- items + names
models = {}   # "ns:item/x" or "ns:block/x" -> (src, json)
for s, n, m in iter_files(r"assets/([^/]+)/models/(.+)\.json$"):
    d = readj(s, n)
    if isinstance(d, dict): models[m.group(1) + ":" + m.group(2)] = d
textures = {}  # "ns:block/x" -> (src, name)
for s, n, m in iter_files(r"assets/([^/]+)/textures/(.+)\.png$"):
    textures[m.group(1) + ":" + m.group(2)] = (s, n)
def name_of(iid):
    ns, p = iid.split(":", 1)
    for k in (f"item.{ns}.{p}", f"block.{ns}.{p}", f"entity.{ns}.{p}"):
        if k in lang: return clean(lang[k])
    return None
items = {}
for key in models:
    ns, p = key.split(":", 1)
    if p.startswith("item/") and "/" not in p[5:]:
        iid = ns + ":" + p[5:]
        nm = name_of(iid)
        if nm: items[iid] = {"n": nm}
log("items with model+name", len(items))
def modof(iid): return iid.split(":", 1)[0]

# extra descriptions (tooltips) from lang
desc_rx = re.compile(r"^(item|block)\.([^.]+)\.([^.]+)\.(.+)$")
descs = collections.defaultdict(list)
for k, v in lang.items():
    m = desc_rx.match(k)
    if m and (m.group(2) + ":" + m.group(3)) in items:
        suf = m.group(4)
        if re.search(r"(?i)desc|tooltip|lore|info|line|^\d+$|hint|text", suf):
            t = clean(v)
            if t and "%s" not in t and len(t) < 400: descs[m.group(2) + ":" + m.group(3)].append((k, t))
for iid, lst in descs.items():
    items[iid]["d"] = [t for _, t in sorted(lst)][:8]

# ---------------------------------------------------------------- icons
S = 32
def load_tex(ref):
    if not ref or ref.startswith("#"): return None
    if ":" not in ref: ref = "minecraft:" + ref
    t = textures.get(ref)
    if not t: return None
    try:
        im = Image.open(io.BytesIO(t[0].z.read(t[1]))).convert("RGBA")
    except Exception: return None
    w, h = im.size
    if h > w: im = im.crop((0, 0, w, w))
    return im
def model_chain(ref):
    if ":" not in ref: ref = "minecraft:" + ref
    chain, seen = [], set()
    while ref and ref not in seen:
        seen.add(ref); d = models.get(ref)
        if d is None: chain.append((ref, None)); break
        chain.append((ref, d)); p = d.get("parent")
        if not p: break
        ref = p if ":" in p else "minecraft:" + p
    return chain
def resolve_textures(chain):
    tx = {}
    for _, d in reversed(chain):
        if d and isinstance(d.get("textures"), dict): tx.update(d["textures"])
    def r(v, depth=0):
        while isinstance(v, str) and v.startswith("#") and depth < 10: v = tx.get(v[1:]); depth += 1
        return v
    return {k: r(v) for k, v in tx.items()}
def flat(im):
    return im.resize((S, S), Image.NEAREST)
def iso_cube(top, left, right):
    # draw a 3/4 view cube on an S x S canvas
    N = 16
    top, left, right = [x.resize((N, N), Image.NEAREST) for x in (top, left, right)]
    out = Image.new("RGBA", (S, S))
    def shade(im, f):
        a = np.array(im).astype(float); a[..., :3] *= f; return Image.fromarray(a.clip(0, 255).astype("uint8"))
    left, right = shade(left, 0.80), shade(right, 0.62)
    # target geometry (S=32): top diamond, two side parallelograms
    cx, h = S / 2, S / 4  # half width 16, top half-height 8
    def warp(src, quad):
        # quad = target coords of src corners (tl, tr, br, bl); inverse map via perspective coeffs
        dst = [(0, 0), (N, 0), (N, N), (0, N)]
        A_ = []; B_ = []
        for (x, y), (u, v) in zip(quad, dst):
            A_.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); B_.append(u)
            A_.append([0, 0, 0, x, y, 1, -v * x, -v * y]); B_.append(v)
        coef = np.linalg.solve(np.array(A_, float), np.array(B_, float))
        return src.transform((S, S), Image.PERSPECTIVE, tuple(coef), Image.NEAREST)
    t = warp(top, [(cx, 0), (S, h), (cx, 2 * h), (0, h)])
    l = warp(left, [(0, h), (cx, 2 * h), (cx, S), (0, S - h)])
    rr = warp(right, [(cx, 2 * h), (S, h), (S, S - h), (cx, S)])
    for layer in (l, rr, t): out.alpha_composite(layer)
    return out
CUBE_PARENTS = ("block/cube", "block/cube_all", "block/cube_column", "block/cube_bottom_top", "block/orientable", "block/cube_top", "block/cube_column_horizontal", "block/leaves", "block/cube_mirrored_all", "block/orientable_with_bottom", "block/cube_directional", "block/template_glazed_terracotta", "block/cube_north_west_mirrored_all")
TINT_RX = re.compile(r"(^|_)(grass|fern|leaves|vine|vines|lily_pad)($|_)")
def tint_color(iid):
    ns, p = iid.split(":", 1)
    if not TINT_RX.search(p) or any(x in p for x in ("cherry", "azalea", "pale", "seagrass", "twisting", "weeping", "cave_vines", "dead")): return None
    if "spruce" in p: return (0x61, 0x99, 0x61)
    if "birch" in p: return (0x80, 0xA7, 0x55)
    return (0x77, 0xAB, 0x2F)
def tinted(im, rgb):
    a = np.array(im).astype(float); a[..., 0] *= rgb[0] / 255; a[..., 1] *= rgb[1] / 255; a[..., 2] *= rgb[2] / 255
    return Image.fromarray(a.clip(0, 255).astype("uint8"))
def icon_for(iid):
    im = _icon_for(iid)
    return im
def _icon_for(iid):
    ns, p = iid.split(":", 1)
    tc = tint_color(iid)
    _lt = load_tex
    def load_tex_t(ref):
        t = _lt(ref)
        if t is not None and tc and (iid != "minecraft:grass_block" or (ref or "").endswith("grass_block_top")):
            a = np.array(t.convert("RGB")).astype(float); sat = (a.max(2) - a.min(2)).mean() / 255
            if sat < 0.08: t = tinted(t, tc)
        return t
    globals()["load_tex"] = load_tex_t
    try:
        return _icon_body(iid, ns, p)
    finally:
        globals()["load_tex"] = _lt
def _icon_body(iid, ns, p):
    chain = model_chain(f"{ns}:item/{p}")
    tx = resolve_textures(chain)
    parents = [c[0].split(":", 1)[1] for c in chain]
    if tx.get("layer0"):
        im = None
        for i in range(5):
            t = load_tex(tx.get(f"layer{i}"))
            if t is None: continue
            t = flat(t)
            if im is None: im = t
            else: im.alpha_composite(t)
        if im is not None: return im
    if any(pp in CUBE_PARENTS for pp in parents) or "block/block" in parents and tx.get("all"):
        g = lambda *ks: next((load_tex(tx[k]) for k in ks if tx.get(k) and load_tex(tx[k]) is not None), None)
        top = g("top", "end", "all", "up", "texture", "particle")
        side = g("front", "side", "all", "north", "texture", "particle")
        side2 = g("side", "all", "east", "texture", "particle") or side
        if top and side: return iso_cube(top, side, side2)
    for k in ("texture", "cross", "plant", "all", "side", "particle", "pattern", "wool", "top", "flowerbed", "crop", "fan", "torch", "pane", "edge", "lantern", "rail", "body", "front"):
        t = load_tex(tx.get(k))
        if t is not None: return flat(t)
    for guess in (f"{ns}:item/{p}", f"{ns}:block/{p}"):
        t = load_tex(guess)
        if t is not None: return flat(t)
    return None
icons = []
for iid in sorted(items):
    try: im = icon_for(iid)
    except Exception: im = None
    if im is not None:
        items[iid]["i"] = len(icons); icons.append(im)
PER = 32 * 32  # icons per atlas (1024x1024)
atlases = []
for a in range(0, len(icons), PER):
    sheet = Image.new("RGBA", (32 * S, 32 * S))
    for k, im in enumerate(icons[a:a + PER]):
        sheet.paste(im, ((k % 32) * S, (k // 32) * S))
    fn = f"atlas_{a // PER}.png"; sheet.save(os.path.join(IMG, fn), optimize=True); atlases.append(fn)
log("icons", len(icons), "of", len(items), "atlases", atlases)

# ---------------------------------------------------------------- conditions
def cond_ok(conds):
    if conds is None: return True
    if isinstance(conds, dict): conds = [conds]
    for c in conds:
        if not isinstance(c, dict): continue
        t = c.get("type", "")
        if t in ("neoforge:mod_loaded", "forge:mod_loaded", "fabric:all_mods_loaded"):
            mids = [c.get("modid")] if c.get("modid") else c.get("values", [])
            if not all(x in modids for x in mids): return False
        elif t in ("neoforge:not", "forge:not"):
            if cond_ok([c.get("value")]): return False
        elif t in ("neoforge:and", "forge:and"):
            if not cond_ok(c.get("values", [])): return False
        elif t in ("neoforge:or", "forge:or"):
            if not any(cond_ok([v]) for v in c.get("values", [])): return False
        elif t in ("neoforge:false", "forge:false"): return False
        elif t in ("neoforge:item_exists", "forge:item_exists"):
            if c.get("item") not in items: return False
        elif t in ("neoforge:tag_empty", "forge:tag_empty"):
            if expand("item", c.get("tag", "")): return False
    return True

# ---------------------------------------------------------------- recipes
used_tags = set()
def ing(x):
    """normalize an ingredient -> list of alternatives: each 'ns:item' or '#tag'"""
    if x is None: return []
    if isinstance(x, str): return ["#" + x[1:] if x.startswith("#") else (x if ":" in x else "minecraft:" + x)]
    if isinstance(x, list):
        out = []
        for v in x: out += ing(v)
        return out
    if isinstance(x, dict):
        if "item" in x: return [x["item"]]
        if "id" in x and isinstance(x["id"], str) and "count" in x: return [x["id"]]
        if "tag" in x: used_tags.add(x["tag"]); return ["#" + x["tag"]]
        for k in ("children", "values", "ingredients", "ingredient", "base", "items"):
            if k in x: return ing(x[k])
        if "neoforge:ingredient_type" in x or "type" in x:
            for k in ("items", "tag", "item", "children"):
                if k in x: return ing(x[k] if k != "tag" else {"tag": x[k]})
    return []
def res(x):
    if isinstance(x, str): return {"i": x, "c": 1}
    if isinstance(x, dict):
        iid = x.get("id") or x.get("item")
        if isinstance(iid, dict): iid = iid.get("id") or iid.get("item")
        if iid: return {"i": iid, "c": int(x.get("count", 1)) if str(x.get("count", 1)).isdigit() else 1}
    return None
OUTKEYS = ("result", "results", "output", "outputs", "result_item", "resultItem", "outcome", "output_item")
def generic_refs(d, out_mode=False, acc=None):
    acc = acc if acc is not None else {"in": [], "out": []}
    if isinstance(d, dict):
        if ("item" in d or "tag" in d or ("id" in d and isinstance(d.get("id"), str) and ":" in d.get("id", ""))) and not any(isinstance(v, (dict, list)) and k not in ("components",) for k, v in d.items() if k not in ("count",)):
            if out_mode:
                r = res(d)
                if r: acc["out"].append(r)
            else:
                alts = ing(d)
                if alts: acc["in"].append(alts)
            return acc
        for k, v in d.items():
            if k in ("type", "neoforge:conditions", "conditions", "group", "category"): continue
            generic_refs(v, out_mode or k in OUTKEYS, acc)
    elif isinstance(d, list):
        for v in d: generic_refs(v, out_mode, acc)
    elif isinstance(d, str) and ":" in d and d in items:
        if out_mode: acc["out"].append({"i": d, "c": 1})
        else: acc["in"].append([d])
    elif isinstance(d, str) and d.startswith("#") and ":" in d:
        if not out_mode: acc["in"].append([d]); used_tags.add(d[1:])
    return acc
recipes = {}
for s, n, m in iter_files(r"data/([^/]+)/recipes?/(.+)\.json$"):
    if "/datapacks/" in n or "/advancement" in n: continue
    d = readj(s, n)
    if not isinstance(d, dict): continue
    rid = m.group(1) + ":" + m.group(2)
    if not cond_ok(d.get("neoforge:conditions") or d.get("conditions")):
        recipes.pop(rid, None); continue
    t = d.get("type", "")
    if t and ":" not in t: t = "minecraft:" + t
    r = {"id": rid, "t": t}
    try:
        if t == "minecraft:crafting_shaped":
            pat = d["pattern"]; key = {k: ing(v) for k, v in d["key"].items()}
            w = max(len(row) for row in pat); r["w"], r["h"] = w, len(pat)
            r["g"] = [[key.get(ch, []) if ch != " " else [] for ch in row.ljust(w)] for row in pat]
            r["o"] = [res(d["result"])]
        elif t == "minecraft:crafting_shapeless":
            r["g"] = [ing(v) for v in d["ingredients"]]; r["o"] = [res(d["result"])]
        elif t in ("minecraft:smelting", "minecraft:blasting", "minecraft:smoking", "minecraft:campfire_cooking"):
            r["g"] = [ing(d["ingredient"])]; r["o"] = [res(d["result"])]
            r["x"] = {"time": d.get("cookingtime"), "xp": d.get("experience")}
        elif t == "minecraft:stonecutting":
            r["g"] = [ing(d["ingredient"])]; r["o"] = [res(d["result"])]
        elif t == "minecraft:smithing_transform":
            r["g"] = [ing(d.get("template")), ing(d.get("base")), ing(d.get("addition"))]; r["o"] = [res(d["result"])]
        elif t == "minecraft:smithing_trim":
            r["g"] = [ing(d.get("template")), ing(d.get("base")), ing(d.get("addition"))]; r["o"] = []
        elif t.startswith("minecraft:crafting_special") or t == "minecraft:crafting_decorated_pot":
            continue
        else:
            acc = generic_refs(d)
            r["g"] = acc["in"]; r["o"] = acc["out"]
            extra = {k: v for k, v in d.items() if isinstance(v, (int, float, str)) and k not in ("type", "group", "category") and not (isinstance(v, str) and (v in items or v.startswith("#")))}
            if extra: r["x"] = extra
    except Exception:
        continue
    r["o"] = [o for o in r.get("o", []) if o]
    if not r["o"] and t != "minecraft:smithing_trim" and not r.get("g"): continue
    recipes[rid] = r
# recipe type labels
TYPE_LABEL = {
 "minecraft:crafting_shaped": "Crafting Table", "minecraft:crafting_shapeless": "Crafting (bebas posisi)",
 "minecraft:smelting": "Furnace", "minecraft:blasting": "Blast Furnace", "minecraft:smoking": "Smoker",
 "minecraft:campfire_cooking": "Campfire", "minecraft:stonecutting": "Stonecutter",
 "minecraft:smithing_transform": "Smithing Table", "minecraft:smithing_trim": "Smithing Table (hiasan armor)",
}
rtypes = sorted({r["t"] for r in recipes.values()})
for t in rtypes:
    if t not in TYPE_LABEL:
        ns, p = t.split(":", 1)
        TYPE_LABEL[t] = f"{modnames.get(ns, ns.title())}: " + p.replace("_", " ").title()
def slots_of(r):
    g = r.get("g", [])
    return [a for row in g for a in row] if r["t"] == "minecraft:crafting_shaped" else g
for r in recipes.values():
    for alts in slots_of(r):
        for a in alts:
            if a.startswith("#"): used_tags.add(a[1:])
log("recipes", len(recipes), "types", len(rtypes))

# ---------------------------------------------------------------- loot tables
def num(v):
    if isinstance(v, (int, float)): return (v, v)
    if isinstance(v, dict):
        t = v.get("type", "minecraft:uniform")
        if "min" in v and "max" in v:
            a, b = num(v["min"]), num(v["max"]); return (a[0], b[1])
        if t.endswith("binomial"): n_ = num(v.get("n", 1)); return (0, n_[1])
        if "value" in v: return num(v["value"])
    return (1, 1)
def cond_info(conds):
    chance, flags = 1.0, set()
    for c in conds or []:
        ct = c.get("condition", "")
        if ct.endswith("random_chance"): chance *= float(c.get("chance", 1)) if isinstance(c.get("chance"), (int, float)) else 1
        elif ct.endswith("random_chance_with_enchanted_bonus"):
            uc = c.get("unenchanted_chance", 1); chance *= float(uc) if isinstance(uc, (int, float)) else 1; flags.add("looting")
        elif ct.endswith("random_chance_with_looting"): chance *= float(c.get("chance", 1)); flags.add("looting")
        elif ct.endswith("killed_by_player"): flags.add("player")
        elif ct.endswith("match_tool"): flags.add("tool")
        elif ct.endswith("survives_explosion"): pass
        elif ct.endswith("entity_properties"): flags.add("kondisi")
        elif ct.endswith("inverted"): flags.add("kondisi")
        elif ct.endswith("table_bonus"): flags.add("tool")
        elif ct: flags.add("kondisi")
    return chance, flags
def entry_list(e, out, parent_w=1.0):
    t = e.get("type", "")
    if t.endswith("alternatives") or t.endswith("group") or t.endswith("sequence"):
        for ch in e.get("children", []): entry_list(ch, out)
        return
    out.append(e)
loot = {}
for s, n, m in iter_files(r"data/([^/]+)/loot_tables?/(.+)\.json$"):
    if "/datapacks/" in n: continue
    d = readj(s, n)
    if not isinstance(d, dict): continue
    lid = m.group(1) + ":" + m.group(2)
    if not cond_ok(d.get("neoforge:conditions")): loot.pop(lid, None); continue
    rows = []
    for pool in d.get("pools", []):
        rmin, rmax = num(pool.get("rolls", 1)); ravg = (rmin + rmax) / 2 or 1
        pchance, pflags = cond_info(pool.get("conditions"))
        ents = []
        for e in pool.get("entries", []): entry_list(e, ents)
        total = sum(max(0, int(e.get("weight", 1))) for e in ents if not e.get("type", "").endswith("empty")) + sum(int(e.get("weight", 1)) for e in ents if e.get("type", "").endswith("empty"))
        for e in ents:
            et = e.get("type", "")
            if et.endswith("empty"): continue
            w = max(0, int(e.get("weight", 1))) if isinstance(e.get("weight", 1), (int, float)) else 1
            p1 = w / total if total else 0
            ech, eflags = cond_info(e.get("conditions"))
            cmin, cmax = 1, 1
            for f in e.get("functions", []):
                fn = f.get("function", "")
                if fn.endswith("set_count"): cmin, cmax = num(f.get("count", 1))
                elif fn.endswith("looting_enchant") or fn.endswith("enchanted_count_increase"): eflags.add("looting")
                elif fn.endswith("enchant_randomly") or fn.endswith("enchant_with_levels"): eflags.add("enchant")
            pch, _ = pchance, None
            chance = (1 - (1 - p1 * ech) ** ravg) * pchance
            row = {"c": round(min(1, chance), 4), "n": [cmin, cmax]}
            fl = sorted(pflags | eflags)
            if fl: row["f"] = fl
            if et.endswith("item"): row["i"] = e.get("name")
            elif et.endswith("tag"): row["i"] = "#" + e.get("name", ""); used_tags.add(e.get("name", ""))
            elif et.endswith("loot_table"):
                v = e.get("value") or e.get("name")
                if isinstance(v, str): row["t"] = v
                else: continue
            else: continue
            rows.append(row)
    if rows: loot[lid] = rows
# global loot modifiers that add an item to a specific table (e.g. Heart of the Deep from the Warden)
for s, n, m in iter_files(r"data/([^/]+)/loot_modifiers/(.+)\.json$"):
    d = readj(s, n)
    if not isinstance(d, dict) or not cond_ok(d.get("neoforge:conditions")): continue
    conds = d.get("conditions") or []
    tables = [c.get("loot_table_id") for c in conds if isinstance(c, dict) and str(c.get("condition", "")).endswith("loot_table_id")]
    if not tables: continue
    it = d.get("item") or d.get("addition") or d.get("result")
    if isinstance(it, dict): it = it.get("id") or it.get("item")
    if not isinstance(it, str) or ":" not in it: continue
    ch, fl = cond_info([c for c in conds if not str(c.get("condition", "")).endswith("loot_table_id")])
    row = {"i": it, "c": round(ch, 4), "n": [d.get("min", 1), d.get("max", d.get("min", 1))], "f": sorted(fl | {"mod"})}
    for t in tables: loot.setdefault(t, []).append(row)
log("loot tables", len(loot))

# ---------------------------------------------------------------- entities
entities = {}
for k, v in lang.items():
    m = re.match(r"^entity\.([^.]+)\.([^.]+)$", k)
    if m:
        eid = m.group(1) + ":" + m.group(2)
        entities[eid] = {"n": clean(v)}
for eid, e in entities.items():
    ns, p = eid.split(":", 1)
    lt = f"{ns}:entities/{p}"
    if lt in loot: e["l"] = lt
    egg = f"{ns}:{p}_spawn_egg"
    if egg in items: e["egg"] = egg
# keep living mobs: those with loot table or spawn egg, plus every entity named in goals.json
goal_ids = set()
gp = os.path.join(ROOT, "site", "data", "goals.json")
if os.path.exists(gp):
    for stg in json.load(open(gp, encoding="utf-8"))["stages"]:
        for g_ in stg["goals"]: goal_ids.add(g_["e"])
mobs = {k: v for k, v in entities.items() if "l" in v or "egg" in v or k in goal_ids}

# natural spawns: biome jsons + neoforge biome modifiers
biomes = {}
for s, n, m in iter_files(r"data/([^/]+)/worldgen/biome/(.+)\.json$"):
    if "/datapacks/" in n: continue
    bid = m.group(1) + ":" + m.group(2)
    nm = lang.get(f"biome.{m.group(1)}.{m.group(2)}")
    biomes[bid] = {"n": clean(nm) if nm else m.group(2).replace("_", " ").replace("/", " ").title()}
    d = readj(s, n)
    if isinstance(d, dict):
        for cat, lst in (d.get("spawners") or {}).items():
            for sp in lst or []:
                t = sp.get("type")
                if t in mobs: mobs[t].setdefault("sp", set()).add(bid)
def biome_list(spec):
    if spec is None: return []
    if isinstance(spec, str): return expand("biome", spec[1:]) if spec.startswith("#") else [spec]
    if isinstance(spec, list):
        out = []
        for v in spec: out += biome_list(v)
        return out
    return []
for s, n, m in iter_files(r"data/([^/]+)/neoforge/biome_modifiers?/(.+)\.json$"):
    d = readj(s, n)
    if not isinstance(d, dict) or not cond_ok(d.get("neoforge:conditions")): continue
    if not str(d.get("type", "")).endswith("add_spawns"): continue
    sps = d.get("spawners"); sps = [sps] if isinstance(sps, dict) else (sps or [])
    bl = biome_list(d.get("biomes"))
    for sp in sps:
        t = sp.get("type")
        if t in mobs: mobs[t].setdefault("sp", set()).update(bl)
for v in mobs.values():
    if "sp" in v: v["sp"] = sorted(v["sp"])
log("mobs", len(mobs), "biomes", len(biomes))

# dimensions of biomes
NETHER = set(expand("biome", "minecraft:is_nether")); END = set(expand("biome", "minecraft:is_end"))
DIMNS = {"twilightforest": "Twilight Forest", "aether": "The Aether", "undergarden": "The Undergarden", "eternal_starlight": "Eternal Starlight", "deeperdarker": "The Otherside"}
def dim_of(bid):
    ns = bid.split(":")[0]
    if ns in DIMNS: return DIMNS[ns]
    if bid in NETHER or ns == "incendium": return "Nether"
    if bid in END: return "The End"
    return "Overworld"
for bid, b in biomes.items(): b["d"] = dim_of(bid)

# ---------------------------------------------------------------- structures
structures = {}
for s, n, m in iter_files(r"data/([^/]+)/worldgen/structure/(.+)\.json$"):
    if "/datapacks/" in n: continue
    d = readj(s, n)
    if not isinstance(d, dict): continue
    sid = m.group(1) + ":" + m.group(2)
    bl = biome_list(d.get("biomes"))
    nm = lang.get(f"structure.{m.group(1)}.{m.group(2)}") or lang.get(f"{m.group(1)}.structure.{m.group(2)}")
    st = {"n": clean(nm) if nm else m.group(2).split("/")[-1].replace("_", " ").title(), "b": sorted(set(bl))}
    dims = sorted({dim_of(b) for b in bl}) if bl else []
    if dims: st["d"] = dims
    structures[sid] = st
# boss / mob placement from structure templates (bossmap.json produced by tools/bossmap.py)
bm_path = os.path.join(ROOT, "tools", "bossmap.json")
if os.path.exists(bm_path):
    bm = json.load(open(bm_path))
    for eid, places in bm.items():
        if eid in mobs: mobs[eid]["in"] = places
# chest loot linked to structures by name similarity (labelled as a guess in the UI)
chest_ids = [l for l in loot if "/chests/" in "/" + l.split(":", 1)[1] or l.split(":", 1)[1].startswith("chests/")]
def tokens(x): return set(t for t in re.split(r"[^a-z0-9]+", x.lower()) if len(t) > 2 and t not in ("chest", "chests", "loot", "common", "rare", "the", "and"))
for sid, st in structures.items():
    ns, p = sid.split(":", 1); tk = tokens(p)
    hits = [c for c in chest_ids if c.split(":")[0] == ns and tk and tk <= tokens(c.split(":", 1)[1])]
    if not hits:
        hits = [c for c in chest_ids if c.split(":")[0] == ns and tk & tokens(c.split(":", 1)[1]) and len(tk & tokens(c.split(":", 1)[1])) >= max(1, len(tk) - 1)]
    if hits: st["c"] = sorted(hits)[:12]
log("structures", len(structures))

# ---------------------------------------------------------------- enchantments
enchants = {}
for s, n, m in iter_files(r"data/([^/]+)/enchantment/(.+)\.json$"):
    if "/datapacks/" in n: continue
    d = readj(s, n)
    if not isinstance(d, dict): continue
    eid = m.group(1) + ":" + m.group(2)
    de = d.get("description"); nm = clean(lang.get(de["translate"], "")) if isinstance(de, dict) and "translate" in de else (de if isinstance(de, str) else "")
    sup = d.get("supported_items"); prim = d.get("primary_items")
    def lab(x):
        if isinstance(x, str) and x.startswith("#"):
            used_tags.add(x[1:]); return x
        return x if isinstance(x, (str, list)) else None
    desc = clean(lang.get(f"enchantment.{m.group(1)}.{m.group(2)}.desc", "")) or clean(lang.get(f"enchantment.{m.group(1)}.{m.group(2)}.description", ""))
    excl = d.get("exclusive_set")
    enchants[eid] = {"n": nm or m.group(2).replace("_", " ").title(), "max": d.get("max_level"), "w": d.get("weight"),
                     "s": lab(sup), "p": lab(prim), "slots": d.get("slots"), "x": excl if isinstance(excl, (str, list)) else None, "d": desc or None}
log("enchants", len(enchants))

# ---------------------------------------------------------------- advancements
advs = {}
for s, n, m in iter_files(r"data/([^/]+)/advancements?/(.+)\.json$"):
    if "/datapacks/" in n or "/recipes/" in n: continue
    d = readj(s, n)
    if not isinstance(d, dict) or not isinstance(d.get("display"), dict): continue
    aid = m.group(1) + ":" + m.group(2)
    if not cond_ok(d.get("neoforge:conditions")): continue
    disp = d["display"]
    def tx(v):
        if isinstance(v, dict):
            if "translate" in v:
                base = lang.get(v["translate"], v.get("fallback") or v["translate"])
                args = [tx(w) for w in v.get("with", [])]
                try:
                    k = 0
                    def sub(mm):
                        nonlocal k
                        if mm.group(1): idx = int(mm.group(1)) - 1
                        else: idx = k; k += 1
                        return args[idx] if idx < len(args) else ""
                    base = re.sub(r"%(?:(\d+)\$)?s", sub, base)
                except Exception: pass
                return clean(base + "".join(tx(e) for e in v.get("extra", [])))
            return clean(str(v.get("text", "")) + "".join(tx(e) for e in v.get("extra", [])))
        if isinstance(v, list): return "".join(tx(e) for e in v)
        return clean(v) if isinstance(v, str) else ""
    ic = disp.get("icon", {}); ic = ic.get("id") or ic.get("item") if isinstance(ic, dict) else None
    a = {"n": tx(disp.get("title")), "d": tx(disp.get("description")), "i": ic, "p": d.get("parent"), "f": disp.get("frame", "task")}
    # entities this advancement asks you to kill
    crit_txt = json.dumps(d.get("criteria", {}))
    if "player_killed_entity" in crit_txt or "killed" in crit_txt:
        kills = sorted({e for e in re.findall(r'"([a-z0-9_.-]+:[a-z0-9_/.-]+)"', crit_txt) if e in entities})
        if kills: a["k"] = kills
    if disp.get("hidden"): a["h"] = 1
    if a["n"]: advs[aid] = a
log("advancements", len(advs))

# ---------------------------------------------------------------- dimensions
dims = {}
for s, n, m in iter_files(r"data/([^/]+)/dimension/(.+)\.json$"):
    if "/datapacks/" in n: continue
    dims[m.group(1) + ":" + m.group(2)] = {"mod": m.group(1)}
# portal-related tags (frame blocks, activator items), straight from the mods' data
portal_tags = {}
for kind in ("block", "item"):
    for tid in rawtags[kind]:
        if "portal" in tid and not tid.startswith("minecraft:") and "blacklist" not in tid and "ruined" not in tid and "spawnable" not in tid:
            portal_tags[f"{kind}:{tid}"] = expand(kind, tid)
dims_info = {"tags": portal_tags}

# ---------------------------------------------------------------- tags export (only used ones)
tags_out = {}
for t in sorted(used_tags):
    lst = [x for x in expand("item", t) if x in items]
    if lst: tags_out[t] = lst

# ---------------------------------------------------------------- write
def dump(name, obj):
    p = os.path.join(OUT, name)
    with open(p, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    log("wrote", name, f"{os.path.getsize(p)/1e6:.2f} MB")
dump("items.json", {"items": items, "atlases": atlases, "size": S, "per": 32, "mods": {k: v for k, v in modnames.items()}})
dump("tags.json", tags_out)
dump("recipes.json", {"types": {t: TYPE_LABEL[t] for t in rtypes}, "list": list(recipes.values())})
dump("loot.json", loot)
dump("mobs.json", {"mobs": mobs, "biomes": biomes})
dump("structures.json", structures)
dump("enchants.json", enchants)
dump("advancements.json", advs)
dump("meta.json", {"built": time.strftime("%Y-%m-%d"), "mods": sorted(modids), "modnames": modnames, "dims": dims, "portal": dims_info,
                   "counts": {"items": len(items), "recipes": len(recipes), "loot": len(loot), "mobs": len(mobs), "structures": len(structures), "enchants": len(enchants), "advancements": len(advs)}})
log("done")
