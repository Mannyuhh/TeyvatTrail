"""Local progress, ranking, routing and image motion estimation."""
import csv
import json
import math
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATUSES = ("Unvisited", "Collected", "Already collected", "Locked", "Uncertain")
OCULUS_COLORS={"Anemoculus":"#63f2d4","Geoculus":"#ffc55a","Electroculus":"#c18bff","Dendroculus":"#b4e56c","Hydroculus":"#5ebaff","Pyroculus":"#ff795a","Lunoculus":"#dad0ff","Cryoculus":"#a9e9ff"}
SHRINE_COLOR="#ffe18c"
SHRINE_REGIONS=("Mondstadt","Liyue","Inazuma","Sumeru","Fontaine","Natlan","Nod-Krai","Snezhnaya")
MAP_NAMES={"teyvat":"Teyvat","sea-of-bygone-eras":"Sea of Bygone Eras","ancient-sacred-mountain":"Ancient Sacred Mountain","frostmoon":"Frostmoon"}
DEFAULTS = {"overlay": True, "line": True, "markers": True, "watermark": True, "watermark_pos": None,
            "opacity": 0.94, "minimap": [60, 17, 216, 216], "hud": [30, 270],
            "units_per_pixel": 0.85, "flip_x": False, "flip_y": False,
            "profile": "Default", "mode": "Primogems", "near": 20, "show_found": True, "map_marker_style": 2,
            "cv_auto": True, "world_map_chests": True, "world_map_oculi": True, "world_map_shrines": True, "shrine_regions": list(SHRINE_REGIONS), "guide_mode": "Chests", "oculus_types": list(OCULUS_COLORS), "map_layer": "surface", "edge_chests": True, "menu_position": None, "menu_dim": 0.58}

# Shared translation between HoYoLAB east/south and the BetterGI GPS frame.
# Full-map projection cancels this translation because the art atlas uses the
# very same coordinates. GPS bearings use the calibrated world axes.
MAP_EAST_OFFSET=747.4478
MAP_SOUTH_OFFSET=-2332.2024
DEPTH_NAMES={0:"Surface",1:"Underground",2:"Underwater",3:"Flooded cave"}

def official_to_world(east,south):
    return -south-MAP_SOUTH_OFFSET,-east-MAP_EAST_OFFSET

def chest_layer(p):
    depth=int(p.get("depth") or 0);floor=int(p.get("floor") or 0);group=int(p.get("group") or 0)
    layer="surface" if not depth and not floor else f"{depth}:{group}:{floor}"
    world=p.get("map","teyvat")
    return layer if world=="teyvat" else f"map|{world}|{layer}"

def map_for_layer(layer):
    return layer.split("|")[1] if layer.startswith("map|") else "teyvat"

def layer_points(points,layer):
    return [p for p in points if chest_layer(p)==layer]

def load_chests(path=ROOT / "data" / "hoyolab-chests.csv"):
    with open(path, encoding="utf-8-sig", newline="") as f:
        points=[]
        for r in csv.DictReader(f):
            if "east" in r:
                east,south=float(r["east"]),float(r["south"]);x,y=official_to_world(east,south)
                p=dict(id=r["id"],name=r["name"],x=x,y=y,east=east,south=south,category="Chest",reward=None,
                       depth=int(r["depth"]),group=int(r["group"]),floor=int(r["floor"]),area=int(r["area"]),water_depth=r.get("water_depth") or None)
            else:
                # Explicit legacy/custom CSV path remains compatible; bundled data
                # is always sourced from the official snapshot.
                p=dict(id=r["id"],name=r["name"],x=float(r["x"]),y=float(r["y"]),category="Chest",reward=None,depth=0,group=0,floor=0)
            points.append(p)
        return points

def load_oculi(path=ROOT/"data"/"hoyolab-oculi.csv"):
    result=[]
    with open(path,encoding="utf-8-sig",newline="") as f:
        for r in csv.DictReader(f):
            east,south=float(r["east"]),float(r["south"])
            x,y=official_to_world(east,south)
            result.append(dict(id="oculus:"+r["id"],source_id=r["id"],name=r["name"],category="Oculus",
                x=x,y=y,east=east,south=south,reward=None,map=r["map"],depth=int(r["depth"]),
                group=int(r["group"]),floor=int(r["floor"]),area=int(r["area"]),water_depth=r.get("water_depth") or None))
    return result

def load_shrines(path=ROOT/"data"/"hoyolab-shrines.csv"):
    result=[]
    with open(path,encoding="utf-8-sig",newline="") as f:
        for r in csv.DictReader(f):
            east,south=float(r["east"]),float(r["south"])
            x,y=official_to_world(east,south)
            result.append(dict(id="shrine:"+r["id"],source_id=r["id"],name=r["region"]+" Shrine of Depths",
                category="Shrine",region=r["region"],label_id=int(r["label"]),x=x,y=y,east=east,south=south,reward=None,
                map=r["map"],depth=int(r["depth"]),group=int(r["group"]),floor=int(r["floor"]),area=int(r["area"]),z_level=int(r["z_level"])))
    return result

def layer_options(points):
    floors={}
    try:
        groups=json.loads((ROOT/"data"/"hoyolab-floors.json").read_text(encoding="utf-8"))+json.loads((ROOT/"data"/"hoyolab-oculi-floors.json").read_text(encoding="utf-8"))
        for g in groups:
            for f in g["floors"]:floors[(g["id"],f["id"])]=(g.get("name",""),f.get("name",""),f.get("short",""))
    except (OSError,ValueError,KeyError):pass
    area_names={1:"Mondstadt",2:"Liyue",3:"Inazuma",4:"Sumeru",8:"Fontaine",11:"Natlan",13:"Nod-Krai",16:"Snezhnaya"}
    counts={}
    for p in points:
        key=chest_layer(p)
        if key not in counts:counts[key]=[p,0]
        counts[key][1]+=1
    options={"surface":f"Surface ({counts.get('surface',[None,0])[1]})"}
    for key,(p,n) in sorted(counts.items(),key=lambda kv:(kv[1][0].get("area",0),kv[0])):
        if key=="surface":continue
        world=map_for_layer(key)
        if key.endswith("|surface"):
            options[key]=f"{MAP_NAMES.get(world,world)} / Surface ({n})";continue
        depth=p.get("depth",0);group=p.get("group",0);floor=p.get("floor",0)
        g,name,short=floors.get((group,floor),("","",""))
        region=area_names.get(p.get("area"),f"Region {p.get('area','?')}") if group or floor else "All regions"
        if world!="teyvat":region=MAP_NAMES.get(world,world)
        label=DEPTH_NAMES.get(depth,"Layer") if depth else "Layer"
        if floor:detail=f"{name or g or 'Floor'}"+(f" [{short}]" if short else "")+f" #{floor}"
        else:detail="floor unassigned"
        options[key]=f"{region} / {label} / {detail} ({n})"
    return options

def load_waypoints():
    regions={"蒙德":"Mondstadt","璃月":"Liyue","稻妻":"Inazuma","须弥":"Sumeru","枫丹":"Fontaine","纳塔":"Natlan","挪德卡莱":"Nod-Krai","至冬":"Snezhnaya"}
    places={"蒙德城":"Mondstadt City","风起地":"Windrise","清泉镇":"Springvale","星落湖":"Starfell Lake","苍风高地":"Windwail Highland","坠星山谷":"Starfell Valley","风啸山坡":"Galesong Hill","千风神殿":"Thousand Winds Temple","璃月港":"Liyue Harbor"}
    def translate(s):
        for a,b in {**regions,**places}.items():s=s.replace(a,b)
        return s
    with open(ROOT / "data" / "waypoints.tsv", encoding="utf-8") as f:
        return [dict(scene=int(a), map=b, id=c, name=d.replace("传送锚点","Teleport Waypoint").replace("七天神像","Statue of the Seven"), region=translate(e), area=translate(g), x=float(x), y=float(z), height=float(y))
                for a,b,c,d,e,g,x,y,z in csv.reader(f, delimiter="\t")]

def atomic_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)

class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.path = self.directory / "progress.json"
        self.data = {"settings": DEFAULTS.copy(), "profiles": {}}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                self.data["settings"].update(loaded.get("settings", {}))
                if loaded.get("settings", {}).get("map_marker_style",0)<2:
                    self.data["settings"]["show_found"]=True
                    self.data["settings"]["map_marker_style"]=2
                self.data["profiles"] = loaded.get("profiles", {})
            except (ValueError, OSError):
                backup = self.path.with_suffix(".invalid.json")
                if not backup.exists(): self.path.replace(backup)
        self.settings = self.data["settings"]
        if self.settings.get("minimap")==[34,30,222,222]:self.settings["minimap"]=list(DEFAULTS["minimap"])
        self.switch(self.settings["profile"])

    def switch(self, name):
        name = name.strip() or "Player"
        self.settings["profile"] = name
        self.profile = self.data["profiles"].setdefault(name, {"markers": {}, "quests": [], "custom": [], "anchor": None})
        for k,v in {"markers": {}, "quests": [], "custom": [], "anchor": None}.items():
            self.profile.setdefault(k,v)
        self.save()

    def save(self):
        atomic_json(self.path, self.data)

    def status(self, id):
        return self.profile["markers"].get(str(id), "Unvisited")

    def mark(self, id, status):
        if status not in STATUSES: raise ValueError("Invalid status")
        self.profile["markers"][str(id)] = status
        self.save()

def nearest(points, position, store, limit=1, include_uncertain=False):
    if not position: return []
    eligible = ("Unvisited", "Uncertain") if include_uncertain else ("Unvisited",)
    return sorted((p for p in points if store.status(p["id"]) in eligible),
                  key=lambda p: distance(p, position))[:limit]

def distance(p, position):
    return math.hypot(p["x"]-position[0], p["y"]-position[1])

def route(points, position, store, limit=12):
    remaining = [p for p in points if store.status(p["id"]) == "Unvisited"]
    result = []
    if not position: return result
    for _ in range(min(limit, len(remaining))):
        p = min(remaining, key=lambda q: distance(q, position))
        result.append(p)
        remaining.remove(p)
        position = (p["x"],p["y"])
    return result

def rank_quests(quests, mode="Primogems"):
    done = {str(q["id"]) for q in quests if q.get("status") == "Completed"}
    def eligible(q):
        return q.get("status") == "Available" and all(str(p) in done for p in q.get("requires", []))
    def score(q):
        mins = max(float(q.get("minutes") or 0), 1)
        if mode == "Completion": return (1 + float(q.get("unlocks", 0))) / mins
        if q.get("reward") is None or not q.get("minutes"): return -1
        return (float(q["reward"]) + float(q.get("bonus", 0))) * 60 / mins
    result = [(q, score(q)) for q in quests if eligible(q)]
    return sorted(result, key=lambda q:q[1], reverse=True)

def motion(previous, current, size=72, radius=8):
    """Estimate translation of a north-locked minimap using masked zero-mean correlations.
    Excludes center arrow and outer HUD ring. Returns dx, dy, correlation, ambiguity.
    The observed map motion is opposite player motion.
    """
    if len(previous) != size*size or len(current) != size*size: return None
    center=(size-1)/2
    samples=[(x,y) for y in range(radius+2,size-radius-2,3)
             for x in range(radius+2,size-radius-2,3)
             if 12**2 < (x-center)**2+(y-center)**2 < (size/2-10)**2]
    base=[previous[y*size+x] for x,y in samples]
    mean=sum(base)/len(base)
    a=[v-mean for v in base]
    aa=sum(v*v for v in a)
    if aa/len(a)<18: return None
    scores=[]
    for dy in range(-radius,radius+1):
        for dx in range(-radius,radius+1):
            b=[current[(y+dy)*size+x+dx] for x,y in samples]
            m=sum(b)/len(b)
            bb=sum((v-m)**2 for v in b)
            score=sum(u*(v-m) for u,v in zip(a,b))/math.sqrt(aa*bb) if bb>1 else -1
            scores.append((score,dx,dy))
    score,dx,dy=max(scores)
    other=max((s for s,x,y in scores if abs(x-dx)>1 or abs(y-dy)>1),default=-1)
    return dx,dy,score,score-other
