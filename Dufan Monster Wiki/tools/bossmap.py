import zipfile, glob, os, re, io, gzip, collections, ctypes, json
import nbtlib
try: ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
except Exception: pass
A = os.environ["APPDATA"]
NS = ("cataclysm","mowziesmobs","bosses_of_mass_destruction","legendary_monsters","block_factorys_bosses","born_in_chaos_v1","graveyard","twilightforest","aether","undergarden","eternal_starlight","deeperdarker","friendsandfoes","mutantmonsters")
found = collections.defaultdict(set)
def walk(t, path, hits):
    if isinstance(t, nbtlib.tag.Compound):
        for k, v in t.items():
            if k in ("id", "entity_type", "EntityId") and isinstance(v, nbtlib.tag.String) and ":" in str(v): hits.add(str(v))
            walk(v, path, hits)
    elif isinstance(t, nbtlib.tag.List):
        for v in t: walk(v, path, hits)
for j in glob.glob(A + "/.minecraft-monster/mods/*.jar"):
    z = zipfile.ZipFile(j)
    for n in z.namelist():
        m = re.match(r"data/([^/]+)/structures?/(.+)\.nbt$", n)
        if not m or m.group(1) not in NS: continue
        try: t = nbtlib.File.parse(io.BytesIO(gzip.decompress(z.read(n))))
        except Exception:
            try: t = nbtlib.File.parse(io.BytesIO(z.read(n)))
            except Exception: continue
        hits = set()
        for key in ("entities", "blocks"):
            if key in t: walk(t[key], n, hits)
        for h in hits:
            ns = h.split(":")[0]
            if ns in NS and "block" not in h.split(":")[1][:6]:
                found[h].add(m.group(1) + ":" + m.group(2).rsplit("/", 1)[0] if "/" in m.group(2) else m.group(1) + ":" + m.group(2))
ents = {k: sorted(v)[:6] for k, v in found.items()}
json.dump(ents, open("bossmap.json", "w"), indent=1)
for k in sorted(ents):
    print(k, "->", ents[k])
