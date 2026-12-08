"""
FRONT LINE — serveur de jeu multijoueur (v2)
Lancer :  python server.py   puis ouvrir http://localhost:8080

Variables d'environnement (toutes facultatives) :
  PORT          port HTTP (8080)
  BOTS          nombre de combattants visé, complété par des bots (5 ; 0 = pas de bots)
  BOT_SKILL     précision des bots, 0.5 = facile, 1 = normal, 1.5 = difficile
  KILL_LIMIT    éliminations pour gagner une manche en chacun pour soi (30)
  TEAM_KILL_LIMIT éliminations d'équipe pour gagner en mode équipes (50)
  MODE          mode au démarrage : ffa (chacun pour soi), coop (équipe contre l'IA), tdm (équipe contre équipe)
  MATCH_TIME    durée d'une manche en secondes (600)
  DATABASE_URL  base PostgreSQL (ex. Supabase) pour garder les profils en ligne ;
                sinon fichier SQLite frontline.db à côté du serveur
  DATA_DIR      dossier du fichier SQLite
  UNLOCK_ALL=1  débloque toutes les armes (pour tester)
  MAX_HP        points de vie des soldats (150)
  BOT_DMG       multiplicateur des dégâts des bots (0.6)
"""
import asyncio
import json
import math
import os
import random
import re
import secrets
import socket
import sqlite3
import threading
import time

from aiohttp import web, WSMsgType

PORT = int(os.environ.get("PORT", 8080))
HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", HERE)
KILL_LIMIT = int(os.environ.get("KILL_LIMIT", 30))
MATCH_TIME = int(os.environ.get("MATCH_TIME", 600))
BOT_FILL = int(os.environ.get("BOTS", 5))
BOT_SKILL = float(os.environ.get("BOT_SKILL", 1.0))
TEAM_KILL_LIMIT = int(os.environ.get("TEAM_KILL_LIMIT", 50))
MODES = {"ffa": "Chacun pour soi", "coop": "Équipe contre l'IA", "tdm": "Équipe contre équipe"}
SKILLS = {"facile": 0.6, "normal": 1.0, "difficile": 1.4, "veteran": 1.8}
TEAM_NAMES = {1: "Alliés", 2: "Ennemis"}
TEAM_COLORS = {1: "#3d74d6", 2: "#c8402e"}
MAX_ENTITIES = 16  # humains + bots
UNLOCK_ALL = os.environ.get("UNLOCK_ALL") == "1"
DATABASE_URL = os.environ.get("DATABASE_URL", "")
RESPAWN_DELAY = 3.5
SPAWN_PROTECTION = 2.5
MAX_PLAYERS = 12
TICK = 1 / 20

# ================================================================ armes
# dmg = dégâts par balle (ou par plomb), hm = multiplicateur tête, cd = cadence mini (s),
# pel = plombs max par tir, lvl = niveau de déblocage
WEAPONS = {
    "ar":      dict(dmg=25,  hm=1.8,  cd=0.088, pel=1, lvl=1,  slot="p"),
    "smg":     dict(dmg=20,  hm=1.6,  cd=0.07,  pel=1, lvl=1,  slot="p"),
    "sniper":  dict(dmg=100, hm=2.0,  cd=0.9,   pel=1, lvl=1,  slot="p"),
    "ak":      dict(dmg=31,  hm=1.8,  cd=0.1,   pel=1, lvl=5,  slot="p"),
    "shotgun": dict(dmg=14,  hm=1.3,  cd=0.75,  pel=8, lvl=7,  slot="p"),
    "lmg":     dict(dmg=26,  hm=1.6,  cd=0.075, pel=1, lvl=13, slot="p"),
    "barrett": dict(dmg=110, hm=2.0,  cd=0.38,  pel=1, lvl=18, slot="p"),
    "pistol":  dict(dmg=34,  hm=1.75, cd=0.11,  pel=1, lvl=1,  slot="s"),
    "deagle":  dict(dmg=55,  hm=2.0,  cd=0.27,  pel=1, lvl=10, slot="s"),
    "knife":   dict(dmg=150, hm=1.0,  cd=0.45,  pel=1, lvl=1,  slot="k"),
    # nouvelles armes
    "uzi":     dict(dmg=17,  hm=1.5,  cd=0.055, pel=1, lvl=2,  slot="p"),
    "svd":     dict(dmg=62,  hm=2.0,  cd=0.22,  pel=1, lvl=4,  slot="p"),
    "glock":   dict(dmg=18,  hm=1.6,  cd=0.055, pel=1, lvl=6,  slot="s"),
    "vector":  dict(dmg=22,  hm=1.6,  cd=0.06,  pel=1, lvl=8,  slot="p"),
    "p90":     dict(dmg=20,  hm=1.6,  cd=0.066, pel=1, lvl=11, slot="p"),
    "revolver": dict(dmg=70, hm=2.0,  cd=0.45,  pel=1, lvl=14, slot="s"),
    "scar":    dict(dmg=36,  hm=1.8,  cd=0.105, pel=1, lvl=15, slot="p"),
    "rpg":     dict(dmg=0,   hm=1.0,  cd=1.5,   pel=1, lvl=16, slot="s"),
    "aa12":    dict(dmg=13,  hm=1.3,  cd=0.2,   pel=8, lvl=20, slot="p"),
    "minigun": dict(dmg=20,  hm=1.5,  cd=0.035, pel=1, lvl=24, slot="p"),
    "r870":    dict(dmg=16,  hm=1.3,  cd=0.85,  pel=8, lvl=3,  slot="p"),
    "m14":     dict(dmg=46,  hm=2.1,  cd=0.16,  pel=1, lvl=9,  slot="p"),
}

# ---------------------------------------------------------------- coffres d'armes
# rareté : 0 commune, 1 rare, 2 épique, 3 légendaire (plus c'est haut, plus c'est rare)
RARITY = {"ar": 0, "smg": 0, "uzi": 0, "r870": 0, "pistol": 0, "glock": 0,
          "ak": 1, "vector": 1, "p90": 1, "svd": 1, "shotgun": 1, "deagle": 1,
          "scar": 2, "lmg": 2, "aa12": 2, "sniper": 2, "m14": 2, "revolver": 2,
          "barrett": 3, "minigun": 3, "rpg": 3}
RARITY_W = [50, 30, 15, 5]
STYLE_LONG = ["sniper", "svd", "m14", "barrett"]
STYLE_ASSAULT = ["ar", "ak", "scar"]
STYLE_CLOSE = ["smg", "uzi", "vector", "p90", "shotgun", "r870", "aa12"]
CHEST_ITEM_LIFE = 30
CHEST_RESET = (60, 90)

# grenades (l = létale, t = tactique) et atouts (k)
EQUIP = {
    "frag":     dict(lvl=1,  slot="l", name="Grenade"),
    "semtex":   dict(lvl=3,  slot="l", name="Semtex"),
    "molotov":  dict(lvl=9,  slot="l", name="Cocktail Molotov"),
    "smoke":    dict(lvl=1,  slot="t", name="Fumigène"),
    "flash":    dict(lvl=6,  slot="t", name="Grenade flash"),
    "vest":     dict(lvl=1,  slot="k", name="Gilet pare-balles"),
    "sprinter": dict(lvl=4,  slot="k", name="Sprinteur"),
    "hands":    dict(lvl=7,  slot="k", name="Main sûre"),
    "demo":     dict(lvl=12, slot="k", name="Artificier"),
}
# explosifs : dégâts maximum acceptés par explosion
EXPLOSIVES = {"nade": 135, "frag": 135, "semtex": 145, "rpg": 165, "molotov": 16}

# ================================================================ progression
MAX_LEVEL = 30
RANKS = [(1, "Recrue"), (2, "Soldat"), (4, "Soldat 1re classe"), (6, "Caporal"), (8, "Caporal-chef"),
         (10, "Sergent"), (13, "Sergent-chef"), (16, "Adjudant"), (19, "Lieutenant"), (22, "Capitaine"),
         (25, "Commandant"), (28, "Colonel"), (30, "Général")]
TIER_XP = [250, 750, 2000]
CHALLENGES = [
    # id, nom, description ({n} = objectif), statistique, objectifs des 3 paliers
    ("kills", "Tueur", "Élimine {n} ennemis", "kills", [10, 50, 200]),
    ("heads", "Tireur d'élite", "Élimine {n} ennemis d'un tir à la tête", "headshots", [5, 25, 100]),
    ("streak", "Inarrêtable", "Fais une série de {n} éliminations sans mourir", "best_streak", [3, 5, 10]),
    ("long", "Longue portée", "Élimine {n} ennemis à plus de 40 m", "long_kills", [3, 20, 60]),
    ("sniper", "Œil de lynx", "Élimine {n} ennemis au fusil de précision", "sniper_kills", [5, 30, 100]),
    ("smg", "Nettoyeur", "Élimine {n} ennemis à la MP5", "w_smg", [10, 50, 150]),
    ("shotgun", "Portée de bras", "Élimine {n} ennemis au fusil à pompe", "w_shotgun", [10, 40, 120]),
    ("pistol", "Arme de poing", "Élimine {n} ennemis au pistolet", "pistol_kills", [5, 25, 80]),
    ("nade", "Artificier", "Élimine {n} ennemis avec des explosifs", "nade_kills", [3, 15, 50]),
    ("rpg", "Démolisseur", "Élimine {n} ennemis au lance-roquettes", "w_rpg", [3, 15, 50]),
    ("rain", "Déluge", "Appelle {n} pluies de missiles", "rains", [1, 5, 20]),
    ("knife", "Lame silencieuse", "Élimine {n} ennemis au couteau", "knife_kills", [1, 10, 30]),
    ("wins", "Champion", "Gagne {n} manches", "wins", [1, 5, 20]),
    ("matches", "Vétéran", "Termine {n} manches", "matches", [3, 15, 50]),
    ("teamwins", "Frères d'armes", "Gagne {n} manches en équipe", "team_wins", [1, 5, 20]),
    ("bots", "Chasseur de robots", "Élimine {n} bots [IA]", "bot_kills", [25, 100, 400]),
    ("streaks", "Soutien aérien", "Appelle {n} frappes aériennes", "airstrikes", [1, 10, 40]),
    ("drops", "Récupérateur", "Ramasse {n} ravitaillements", "pickups", [5, 30, 120]),
    ("maps", "Globe-trotter", "Joue sur {n} univers différents", "maps_played", [2, 3, 4]),
]
CAMOS = [(25, "foret", "Forêt"), (75, "urbain", "Urbain"), (150, "or", "Or")]


def level_cost(n):
    return 400 + 100 * n


def level_info(xp):
    lvl, rem = 1, xp
    while lvl < MAX_LEVEL and rem >= level_cost(lvl):
        rem -= level_cost(lvl)
        lvl += 1
    return lvl, rem, (level_cost(lvl) if lvl < MAX_LEVEL else 0)


def rank_name(lvl):
    r = RANKS[0][1]
    for lv, n in RANKS:
        if lvl >= lv:
            r = n
    return r


def default_data():
    return {"stats": {"kills": 0, "deaths": 0, "headshots": 0, "best_streak": 0, "long_kills": 0,
                      "sniper_kills": 0, "pistol_kills": 0, "nade_kills": 0, "knife_kills": 0,
                      "wins": 0, "matches": 0, "maps": [], "wkills": {}, "team_wins": 0, "bot_kills": 0, "airstrikes": 0, "pickups": 0, "rains": 0},
            "ch": {}, "loadout": {"p": "ar", "s": "pistol", "l": "frag", "t": "smoke", "k": "vest"}}


# ================================================================ stockage des profils
class Store:
    def __init__(self):
        self.lock = threading.Lock()
        self.pg = None
        self.url = None
        self.kind = "sqlite"
        if DATABASE_URL:
            import psycopg  # pip install "psycopg[binary]"
            urls = [DATABASE_URL]
            # Supabase : le pooler peut être sur aws-0 ou aws-1 selon le projet
            for a, b in (("aws-0-", "aws-1-"), ("aws-1-", "aws-0-")):
                if a in DATABASE_URL and "pooler.supabase.com" in DATABASE_URL:
                    urls.append(DATABASE_URL.replace(a, b))
            for u in urls:
                try:
                    self.pg = psycopg.connect(u, autocommit=True, connect_timeout=10)
                    self.url, self.kind = u, "postgres"
                    print("  Profils : base PostgreSQL", u.split("@")[-1].split("/")[0])
                    break
                except Exception as e:
                    print("  Connexion PostgreSQL impossible (" + u.split("@")[-1].split("/")[0] + ") :", str(e).strip()[:160])
        if self.pg:
            self.ph = "%s"
            self.db = self.pg
        else:
            if DATABASE_URL:
                print("  -> repli sur SQLite (progression non conservée aux redémarrages)")
            os.makedirs(DATA_DIR, exist_ok=True)
            self.db = sqlite3.connect(os.path.join(DATA_DIR, "frontline.db"), check_same_thread=False)
            self.ph = "?"
        self.exec("CREATE TABLE IF NOT EXISTS profiles (token TEXT PRIMARY KEY, name TEXT, xp INTEGER, data TEXT, updated REAL)")

    def exec(self, sql, args=()):
        sql = sql.replace("?", self.ph)
        with self.lock:
            for attempt in (1, 2):
                try:
                    cur = self.db.cursor()
                    cur.execute(sql, args)
                    rows = cur.fetchall() if cur.description else []
                    if not self.pg:
                        self.db.commit()
                    return rows
                except Exception:
                    if not self.pg or attempt == 2:
                        raise
                    import psycopg  # connexion coupée : on se reconnecte une fois
                    self.db = self.pg = psycopg.connect(self.url, autocommit=True, connect_timeout=10)

    def load(self, token):
        rows = self.exec("SELECT name, xp, data FROM profiles WHERE token = ?", (token,))
        return rows[0] if rows else None

    def top(self, n=10):
        rows = self.exec("SELECT name, xp, data FROM profiles WHERE xp > 0 ORDER BY xp DESC LIMIT ?", (n,))
        out = []
        for name, xp, data in rows:
            try:
                st = json.loads(data or "{}").get("stats", {})
            except ValueError:
                st = {}
            lvl = level_info(int(xp or 0))[0]
            out.append({"name": name or "Soldat", "xp": int(xp or 0), "level": lvl, "rank": rank_name(lvl),
                        "kills": st.get("kills", 0), "wins": st.get("wins", 0)})
        return out

    def save(self, token, name, xp, data):
        self.exec("INSERT INTO profiles (token, name, xp, data, updated) VALUES (?, ?, ?, ?, ?) "
                  "ON CONFLICT (token) DO UPDATE SET name = excluded.name, xp = excluded.xp, "
                  "data = excluded.data, updated = excluded.updated",
                  (token, name, xp, json.dumps(data), time.time()))


STORE = None


class Profile:
    def __init__(self, token, name="", xp=0, data=None, guest=False):
        self.token, self.name, self.xp, self.guest = token, name, xp, guest
        d = default_data()
        if data:
            d["stats"].update(data.get("stats", {}))
            d["ch"].update(data.get("ch", {}))
            d["loadout"].update(data.get("loadout", {}))
        self.data = d

    @classmethod
    def load(cls, token):
        row = STORE.load(token)
        if row:
            return cls(token, row[0] or "", int(row[1] or 0), json.loads(row[2] or "{}"))
        return cls(token)

    async def save(self):
        if self.guest:
            return
        try:
            await asyncio.to_thread(STORE.save, self.token, self.name, self.xp, self.data)
        except Exception as e:
            print("Erreur de sauvegarde :", e)

    @property
    def stats(self):
        return self.data["stats"]

    @property
    def level(self):
        return level_info(self.xp)[0]

    def stat(self, key):
        if key.startswith("w_"):
            return self.stats["wkills"].get(key[2:], 0)
        if key == "maps_played":
            return len(self.stats["maps"])
        return self.stats.get(key, 0)

    def unlocked(self, w):
        c = WEAPONS.get(w) or EQUIP.get(w)
        return bool(c) and (UNLOCK_ALL or self.level >= c["lvl"])

    def check_challenges(self):
        done = []
        for cid, name, _, key, targets in CHALLENGES:
            tier = self.data["ch"].get(cid, 0)
            while tier < 3 and self.stat(key) >= targets[tier]:
                done.append((name, tier + 1, TIER_XP[tier]))
                tier += 1
            self.data["ch"][cid] = tier
        return done

    def payload(self):
        lvl, cur, need = level_info(self.xp)
        chs = []
        for cid, name, desc, key, targets in CHALLENGES:
            tier = self.data["ch"].get(cid, 0)
            t = targets[min(tier, 2)]
            chs.append({"id": cid, "name": name, "desc": desc.format(n=t), "tier": tier,
                        "progress": min(self.stat(key), t), "target": t,
                        "reward": TIER_XP[tier] if tier < 3 else 0})
        return {"t": "profile", "name": self.name, "guest": self.guest, "level": lvl, "rank": rank_name(lvl),
                "xp": self.xp, "cur": cur, "need": need, "max": MAX_LEVEL,
                "unlocks": {w: (1 if UNLOCK_ALL else c["lvl"]) for w, c in list(WEAPONS.items()) + list(EQUIP.items())},
                "loadout": self.data["loadout"], "stats": {k: v for k, v in self.stats.items() if k != "maps"},
                "maps": len(self.stats["maps"]), "challenges": chs, "camos": CAMOS,
                "ranks": RANKS}


# ================================================================ cartes / univers
class MapBuilder:
    def __init__(self, seed):
        self.boxes, self.reserved, self.rnd = [], [], random.Random(seed)

    def box(self, x, z, w, d, h, k, y=0.0):
        self.boxes.append({"x": round(x, 3), "z": round(z, 3), "w": round(w, 3), "d": round(d, 3),
                           "h": round(h, 3), "y": round(y, 3), "k": k})
        if y < 1.5:
            self.reserved.append((x - w / 2, x + w / 2, z - d / 2, z + d / 2))

    def perimeter(self, k="wall", h=6, S=48):
        for x, z, w, d in [(0, -S - 1, 2 * S + 4, 2), (0, S + 1, 2 * S + 4, 2),
                           (-S - 1, 0, 2, 2 * S + 4), (S + 1, 0, 2, 2 * S + 4)]:
            self.boxes.append({"x": x, "z": z, "w": w, "d": d, "h": h, "y": 0, "k": k})

    @staticmethod
    def segments(L):
        m = L / 2
        if L < 8:
            return [(0, m - 0.9, "s"), (m - 0.9, m + 0.9, "door"), (m + 0.9, L, "s")]
        a = L * 0.15
        return [(0, a, "s"), (a, a + 1.6, "win"), (a + 1.6, m - 0.9, "s"), (m - 0.9, m + 0.9, "door"),
                (m + 0.9, L - a - 1.6, "s"), (L - a - 1.6, L - a, "win"), (L - a, L, "s")]

    def building(self, cx, cz, w, d, H=3.6, k="bld"):
        T = 0.4
        for axis, sx, sz, L in [("x", cx - w / 2, cz - d / 2, w), ("x", cx - w / 2, cz + d / 2, w),
                                ("z", cx - w / 2, cz - d / 2, d), ("z", cx + w / 2, cz - d / 2, d)]:
            for a, b, typ in self.segments(L):
                ln = b - a
                if ln <= 0.01:
                    continue
                mid = (a + b) / 2
                x, z, w_, d_ = (sx + mid, sz, ln, T) if axis == "x" else (sx, sz + mid, T, ln)
                if typ == "s":
                    self.box(x, z, w_, d_, H, k)
                elif typ == "win":
                    self.box(x, z, w_, d_, 1.0, k)
                    self.box(x, z, w_, d_, H - 2.2, k, 2.2)
                else:
                    self.box(x, z, w_, d_, H - 2.3, k, 2.3)
        self.reserved.append((cx - w / 2, cx + w / 2, cz - d / 2, cz + d / 2))

    def free(self, x, z, r, spawns, margin=1.5):
        if any(math.hypot(x - sx, z - sz) < 4 for sx, sz in spawns):
            return False
        return not any(a - margin - r <= x <= b + margin + r and c - margin - r <= z <= d + margin + r
                       for a, b, c, d in self.reserved)

    def scatter(self, k, n, spawns, size=(1.1, 1.1), h=(1.0, 1.0), stack=0.0, area=44):
        placed = tries = 0
        while placed < n and tries < 4000:
            tries += 1
            x, z = self.rnd.uniform(-area, area), self.rnd.uniform(-area, area)
            w = self.rnd.uniform(*size) if isinstance(size, tuple) and size[0] != size[1] else size[0]
            d = w if k in ("crate", "trunk", "tank") else self.rnd.uniform(*size)
            hh = self.rnd.uniform(*h)
            if not self.free(x, z, max(w, d) / 2, spawns):
                continue
            self.box(x, z, w, d, hh, k)
            if stack and self.rnd.random() < stack:
                self.box(x + self.rnd.uniform(-.1, .1), z + self.rnd.uniform(-.1, .1), w * 0.9, d * 0.9, hh, k, hh)
            placed += 1


def tower(m, x, z, face=1):
    """Tour de tir (plate-forme à 4 m) avec escalier côté `face` (+1 = vers +z, -1 = vers -z)."""
    pts = [(x + dx, z + dz) for dx in (-1.6, 0, 1.6) for dz in (-1.6, 0, 1.6)] + [(x, z + face * (2 + k)) for k in range(7)]
    if any(not m.free(px, pz, 0.6, [], 0.8) for px, pz in pts):
        return False
    for px in (-1.4, 1.4):
        for pz in (-1.4, 1.4):
            m.box(x + px, z + pz, 0.5, 0.5, 3.7, "metal")
    m.box(x, z, 3.4, 3.4, 0.3, "metal", 3.7)
    m.box(x, z - face * 1.55, 3.4, 0.3, 0.9, "sand", 4.0)
    m.box(x - 1.55, z, 0.3, 3.4, 0.9, "sand", 4.0)
    m.box(x + 1.55, z, 0.3, 3.4, 0.9, "sand", 4.0)
    for i in range(10):
        m.box(x, z + face * (1.7 + 0.3 + (9 - i) * 0.6), 1.6, 0.6, (i + 1) * 0.4, "step")
    return True


def place_towers(m, cands, n=2):
    done = 0
    for x, z, f in cands:
        if done >= n:
            break
        if tower(m, x, z, f):
            done += 1


def place_chests(m, sp, n, seed):
    rnd = random.Random(seed)
    out = []
    cands = []
    for ring in (20, 27, 34, 14):
        for k in range(16):
            a = k / 16 * math.tau + rnd.uniform(-0.1, 0.1)
            cands.append((math.cos(a) * ring, math.sin(a) * ring))
    rnd.shuffle(cands)
    for x, z in cands:
        if len(out) >= n:
            break
        if any(math.hypot(x - cx, z - cz) < 18 for cx, cz, _ in out):
            continue
        # place devant le coffre (là où les armes s'étalent) aussi libre
        ry = math.atan2(-x, -z)
        fx, fz = x + math.sin(ry) * 2.3, z + math.cos(ry) * 2.3
        if not m.free(x, z, 1.0, sp, 0.6) or not m.free(fx, fz, 1.8, sp, 0.3):
            continue
        out.append((x, z, ry))
        m.box(x, z, 1.2, 0.8, 0.75, "chest")
    return [{"id": i, "x": round(x, 2), "z": round(z, 2), "ry": round(ry, 3)} for i, (x, z, ry) in enumerate(out)]


def map_desert():
    sp = [(-44, -44), (44, -44), (-44, 44), (44, 44), (0, -44), (0, 44), (-44, 0), (44, 0),
          (-22, -20), (22, -20), (-22, 22), (22, 22), (-20, 0), (20, 0), (0, -20), (0, 20)]
    m = MapBuilder(1337)
    m.perimeter("wall", 6)
    for args in [(-22, -20, 12, 9), (22, -20, 10, 12), (-22, 22, 10, 12), (22, 22, 12, 9)]:
        m.building(*args)
    m.box(0, 0, 7, 7, 0.4, "metal", 2.0)
    for px in (-3.3, 3.3):
        for pz in (-3.3, 3.3):
            m.box(px, pz, 0.4, 0.4, 2.0, "metal")
    for i in range(6):
        m.box(0, 3.8 + (5 - i) * 0.6, 2, 0.6, (i + 1) * 0.4, "step")
    m.box(0, -3.2, 6, 0.5, 0.7, "sand", 2.4)
    m.box(-3.2, -1, 0.5, 4, 0.7, "sand", 2.4)
    m.box(3.2, -1, 0.5, 4, 0.7, "sand", 2.4)
    for x, z, w, d in [(-8, -34, 6, 2.4), (8, 34, 6, 2.4), (-36, 0, 2.4, 6), (36, 0, 2.4, 6), (-10, 12, 6, 2.4),
                       (10, -12, 6, 2.4), (0, -28, 2.4, 6), (0, 28, 2.4, 6), (-34, -14, 2.4, 6), (34, 14, 2.4, 6)]:
        m.box(x, z, w, d, 2.6, "cont")
    for x, z, w, d in [(-14, 0, 0.6, 5), (14, 0, 0.6, 5), (0, -14, 5, 0.6), (0, 14, 5, 0.6),
                       (-30, -36, 6, 0.6), (30, 36, 6, 0.6), (-38, 30, 0.6, 6), (38, -30, 0.6, 6)]:
        m.box(x, z, w, d, 1.0, "sand")
    for x, z, w, d in [(-30, 10, 0.6, 8), (30, -10, 0.6, 8), (6, 21, 8, 0.6), (-6, -21, 8, 0.6)]:
        m.box(x, z, w, d, 3.0, "wall")
    place_towers(m, [(-38, 22, -1), (38, -22, 1), (-24, 38, -1), (24, -38, 1)])
    ch = place_chests(m, sp, 5, 11)
    m.scatter("crate", 42, sp, stack=0.3)
    return m.boxes, sp, ch


def map_ville():
    sp = [(15, 15), (-15, 15), (15, -15), (-15, -15), (15, 44), (-15, 44), (15, -44), (-15, -44),
          (44, 15), (-44, 15), (44, -15), (-44, -15), (0, 12), (0, -12), (12, 0), (-12, 0)]
    m = MapBuilder(2024)
    m.perimeter("wall", 7)
    for bx_, bz in [(-30, -30), (0, -30), (30, -30), (-30, 0), (30, 0), (-30, 30), (0, 30), (30, 30)]:
        m.building(bx_, bz, 14, 14, H=5.5, k="bld")
    # place centrale avec fontaine
    m.box(0, 0, 1.2, 1.2, 2.6, "stone")
    for x, z, w, d in [(0, -3, 6, 0.5), (0, 3, 6, 0.5), (-3, 0, 0.5, 6), (3, 0, 0.5, 6)]:
        m.box(x, z, w, d, 0.8, "stone")
    # voitures dans les rues
    rnd = m.rnd
    cars = 0
    for _ in range(400):
        if cars >= 12:
            break
        if rnd.random() < 0.5:
            x, z, w, d = rnd.choice([-15, 15, -44, 44]) + rnd.uniform(-3, 3), rnd.uniform(-44, 44), 2.0, 4.4
        else:
            x, z, w, d = rnd.uniform(-44, 44), rnd.choice([-15, 15, -44, 44]) + rnd.uniform(-3, 3), 4.4, 2.0
        if abs(x) > 46 or abs(z) > 46 or not m.free(x, z, 2.4, sp, 1.2):
            continue
        m.box(x, z, w, d, 1.0, "car")
        m.box(x, z, w * (0.85 if w < 3 else 0.5), d * (0.5 if d > 3 else 0.85), 0.65, "cabin", 1.0)
        cars += 1
    for x, z in [(-22, 15), (22, -15), (-22, -15), (22, 15), (8, 44), (-8, -44), (44, 8), (-44, -8)]:
        m.box(x, z, 0.25, 0.25, 4.5, "lamp")
    place_towers(m, [(-7, -7, -1), (7, 7, 1), (-44, -30, 1), (44, 30, -1)])
    ch = place_chests(m, sp, 4, 12)
    m.scatter("sand", 10, sp, size=(0.6, 3.5), h=(1.0, 1.0))
    m.scatter("crate", 22, sp, stack=0.25)
    return m.boxes, sp, ch


def map_arctique():
    sp = [(-44, -44), (44, -44), (-44, 44), (44, 44), (0, -44), (0, 44), (-44, 0), (44, 0),
          (-20, 0), (20, 0), (0, -20), (0, 20), (-28, -26), (28, 26), (0, 0), (28, -26)]
    m = MapBuilder(77)
    m.perimeter("wall", 6)
    m.building(0, 0, 18, 12, H=4.2, k="bld")
    for args in [(-28, -26, 8, 8), (28, 26, 8, 8), (-28, 26, 8, 6), (28, -26, 8, 6)]:
        m.building(*args, H=3.4, k="bld")
    for x, z in [(-12, 25), (-16.5, 25), (12, -25), (16.5, -25)]:
        m.box(x, z, 3.4, 3.4, 4.5, "tank")
    for x, z, w, d in [(-36, 12, 2.4, 6), (36, -12, 2.4, 6), (-10, -36, 6, 2.4), (10, 36, 6, 2.4), (-40, -20, 6, 2.4), (40, 20, 6, 2.4)]:
        m.box(x, z, w, d, 2.6, "cont")
    place_towers(m, [(-38, -8, 1), (38, 8, -1), (14, 38, -1), (-14, -38, 1)])
    ch = place_chests(m, sp, 4, 13)
    m.scatter("ice", 10, sp, size=(1.5, 6), h=(1.0, 1.0))
    m.scatter("ice", 8, sp, size=(2, 4), h=(2.2, 3.4))
    m.scatter("crate", 22, sp, stack=0.3)
    return m.boxes, sp, ch


def map_jungle():
    sp = [(-44, -44), (44, -44), (-44, 44), (44, 44), (0, -44), (0, 44), (-44, 0), (44, 0),
          (-22, 0), (22, 0), (0, -22), (0, 22), (-26, -24), (26, 24), (-26, 24), (26, -24)]
    m = MapBuilder(9)
    m.perimeter("rock", 9)
    # temple à étages (on saute de palier en palier)
    m.box(0, 0, 18, 18, 1.0, "stone")
    m.box(0, 0, 13, 13, 1.0, "stone", 1.0)
    m.box(0, 0, 8, 8, 1.0, "stone", 2.0)
    for px in (-2.6, 2.6):
        for pz in (-2.6, 2.6):
            m.box(px, pz, 0.8, 0.8, 3.0, "stone", 3.0)
    m.box(0, 0, 6.6, 6.6, 0.5, "stone", 6.0)
    for args in [(-26, -24, 10, 8), (26, 24, 10, 8), (-26, 24, 8, 10), (26, -24, 8, 10)]:
        m.building(*args, H=3.0, k="stone")
    place_towers(m, [(-40, 10, -1), (40, -10, 1), (10, 40, -1), (-10, -40, 1)])
    ch = place_chests(m, sp, 4, 14)
    m.scatter("rock", 12, sp, size=(1.6, 3.4), h=(1.2, 2.6))
    m.scatter("log", 8, sp, size=(0.9, 5), h=(0.8, 0.8))
    m.scatter("trunk", 46, sp, size=(0.8, 0.8), h=(7, 9))
    m.scatter("crate", 12, sp, stack=0.2)
    return m.boxes, sp, ch


MAPDEFS = {}
for key, name, theme, fn in [("desert", "Base du désert", "desert", map_desert),
                             ("ville", "Ville en ruine", "ville", map_ville),
                             ("arctique", "Station arctique", "arctique", map_arctique),
                             ("jungle", "Temple de la jungle", "jungle", map_jungle)]:
    boxes, spawns, chests = fn()
    MAPDEFS[key] = {
        "key": key, "name": name, "theme": theme, "boxes": boxes, "spawns": spawns, "chests": chests,
        "solid": [(b["x"] - b["w"] / 2, b["x"] + b["w"] / 2, b["y"], b["y"] + b["h"], b["z"] - b["d"] / 2, b["z"] + b["d"] / 2) for b in boxes],
        "block": [(b["x"] - b["w"] / 2, b["x"] + b["w"] / 2, b["z"] - b["d"] / 2, b["z"] + b["d"] / 2)
                  for b in boxes if b["y"] < 1.7 and b["y"] + b["h"] > 0.35],
    }
MAPS = list(MAPDEFS)


def map_payload(m):
    return {"key": m["key"], "name": m["name"], "theme": m["theme"], "boxes": m["boxes"], "chests": m["chests"]}


def seg_blocked(a, b, solid):
    ax, ay, az = a
    dx, dy, dz = b[0] - ax, b[1] - ay, b[2] - az
    lox, hix = min(ax, b[0]), max(ax, b[0])
    loz, hiz = min(az, b[2]), max(az, b[2])
    for x0, x1, y0, y1, z0, z1 in solid:
        if x1 < lox or x0 > hix or z1 < loz or z0 > hiz:
            continue
        tmin, tmax = 0.0, 1.0
        for o, d, lo, hi in ((ax, dx, x0, x1), (ay, dy, y0, y1), (az, dz, z0, z1)):
            if abs(d) < 1e-9:
                if o < lo or o > hi:
                    break
            else:
                t1, t2 = (lo - o) / d, (hi - o) / d
                if t1 > t2:
                    t1, t2 = t2, t1
                tmin, tmax = max(tmin, t1), min(tmax, t2)
                if tmin > tmax:
                    break
        else:
            return True
    return False


# ================================================================ état de jeu (une partie par salle)
MAX_HP = int(os.environ.get("MAX_HP", 150))
BOT_DMG = float(os.environ.get("BOT_DMG", 0.6))
REGEN_DELAY, REGEN_RATE = 3.0, 55.0
MAX_ROOMS, ROOM_MAX_HUMANS = 30, 10
CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
STREAKS = {3: "uav", 5: "air", 7: "rain"}
UAV_TIME, AIR_DELAY, AIR_RADIUS = 20, 2.5, 8.0


class Player:
    def __init__(self, pid, ws, name, color, profile=None, bot=False):
        self.id, self.ws, self.name, self.color, self.profile, self.is_bot = pid, ws, name, color, profile, bot
        self.p = [0.0, 0.0, 0.0]
        self.ry = self.rx = 0.0
        self.c = 0
        self.w = "ar"
        self.hp = float(MAX_HP)
        self.alive = False
        self.k = self.d = self.streak = 0
        self.last_dmg = 0.0
        self.last_hit = {}
        self.chest_w = set()
        self.respawn_at = time.monotonic()
        self.prot_until = 0.0
        self.brain = None
        self.team = 0
        self.room = None
        self.ks = {"uav": 0, "air": 0, "rain": 0}
        self.last_chat = 0.0
        self.lean = 0.0
        self.maxhp = float(MAX_HP)
        self.loadout = {}

    def info(self):
        return {"id": self.id, "name": self.name, "color": self.color, "alive": self.alive,
                "p": self.p, "ry": self.ry, "c": self.c, "w": self.w, "bot": self.is_bot, "team": self.team}


def enemies_of(a, b):
    """Vrai si a et b peuvent se blesser (pas de tir ami en équipe)."""
    return a.id != b.id and (a.team == 0 or a.team != b.team)


class Room:
    def __init__(self, code, private, mode="ffa", bots=6, skill_key="normal"):
        self.code, self.private, self.host = code, private, None
        self.players, self.nades, self.drops, self.airs, self.uav = {}, {}, {}, [], {}
        self.smokes = []
        self.i = random.randrange(len(MAPS)) if private else 0
        if os.environ.get("FL_MAP") in MAPS:  # pour les tests : carte de départ imposée
            self.i = MAPS.index(os.environ["FL_MAP"])
        self.cur = MAPDEFS[MAPS[self.i]]
        self.match = {"state": "play", "end_at": time.monotonic() + MATCH_TIME, "restart_at": 0.0,
                      "mode": mode if mode in MODES else "ffa", "bots": max(1, min(12, bots)),
                      "skill": skill_key if skill_key in SKILLS else "normal", "ts": {1: 0, 2: 0}}
        self.drop_id = 0
        self.chests, self.items, self.item_seq = {}, {}, 0
        self.reset_chests()

    @property
    def humans(self):
        return [p for p in self.players.values() if not p.is_bot]

    def skill(self):
        return SKILLS.get(self.match["skill"], 1.0) * BOT_SKILL

    def kill_limit(self):
        return KILL_LIMIT if self.match["mode"] == "ffa" else TEAM_KILL_LIMIT

    def reset_chests(self):
        self.chests = {c["id"]: {"ready": True, "reset_at": 0} for c in self.cur["chests"]}
        self.items = {}

    def add_item(self, w, x, z, ry, now):
        self.item_seq += 1
        iid = str(self.item_seq)
        it = {"iid": iid, "w": w, "r": RARITY.get(w, 0), "p": [round(x, 2), 0.0, round(z, 2)], "ry": round(ry, 3), "t": now}
        self.items[iid] = it
        return {k: v for k, v in it.items() if k != "t"}

    def loot_state(self):
        return {"open": [cid for cid, st in self.chests.items() if not st["ready"]],
                "items": [{k: v for k, v in it.items() if k != "t"} for it in self.items.values()]}

    def mode_info(self):
        m = self.match
        return {"mode": m["mode"], "modeName": MODES[m["mode"]], "bots": m["bots"], "skill": m["skill"],
                "kl": self.kill_limit(), "ts": {"1": m["ts"][1], "2": m["ts"][2]}}

    def room_info(self):
        host = self.players.get(self.host)
        return {"code": self.code, "private": self.private, "host": self.host, "hostName": host.name if host else "",
                "humans": len(self.humans)}

    async def broadcast(self, msg, exclude=None):
        data = json.dumps(msg)
        await asyncio.gather(*(send(p, data) for p in list(self.players.values()) if p.id != exclude and p.ws is not None))

    def scoreboard(self):
        return [{"id": p.id, "name": p.name, "color": p.color, "k": p.k, "d": p.d, "bot": p.is_bot,
                 "lvl": p.profile.level if p.profile else 0, "team": p.team}
                for p in sorted(self.players.values(), key=lambda q: (-q.k, q.d))]

    def time_left(self):
        return max(0, int(self.match["end_at"] - time.monotonic())) if self.match["state"] == "play" else 0


ROOMS = {"PUBLIC": Room("PUBLIC", False, os.environ.get("MODE", "ffa"))}
next_id = 1
active_tokens = set()


def new_code():
    while True:
        c = "".join(random.choice(CODE_CHARS) for _ in range(5))
        if c not in ROOMS:
            return c


async def send_ws(ws, msg):
    try:
        await ws.send_str(msg if isinstance(msg, str) else json.dumps(msg))
    except Exception:
        pass


async def send(p, msg):
    if p.ws is not None:
        await send_ws(p.ws, msg)


async def spawn(R, p):
    now = time.monotonic()
    enemies = [q for q in R.players.values() if q.alive and enemies_of(p, q)]
    mates = [q for q in R.players.values() if q.alive and q.id != p.id and not enemies_of(p, q)]
    scored = []
    for sx, sz in R.cur["spawns"]:
        dmin = min((math.hypot(sx - q.p[0], sz - q.p[2]) for q in enemies), default=999)
        dmate = min((math.hypot(sx - q.p[0], sz - q.p[2]) for q in mates), default=0)
        scored.append((min(dmin, 80) - 0.35 * min(dmate, 60), sx, sz))
    scored.sort(reverse=True)
    _, sx, sz = random.choice(scored[:3])
    p.p = [float(sx), 0.0, float(sz)]
    p.maxhp = float(MAX_HP + (50 if (not p.is_bot and p.profile and p.profile.data["loadout"].get("k") == "vest") else 0))
    p.hp, p.alive, p.respawn_at, p.streak = p.maxhp, True, None, 0
    p.chest_w = set()
    p.held = None
    p.prot_until = now + SPAWN_PROTECTION
    p.ry = math.atan2(sx, sz)
    if p.brain:
        p.brain.reset()
    await R.broadcast({"t": "spawn", "id": p.id, "p": p.p, "ry": p.ry, "prot": SPAWN_PROTECTION, "hp": int(p.maxhp)})


async def grant(p, events):
    """Ajoute de l'XP à un joueur humain, gère défis et montées de niveau."""
    prof = p.profile
    if not prof:
        return
    old = prof.level
    prof.xp += sum(x for _, x in events)
    done = prof.check_challenges()
    for _, _, x in done:
        prof.xp += x
    new = prof.level
    if events:
        await send(p, {"t": "xp", "ev": events})
    for name, tier, x in done:
        await send(p, {"t": "challenge", "name": name, "tier": tier, "xp": x})
    if new > old:
        unlocked = [w for w, c in WEAPONS.items() if old < c["lvl"] <= new]
        await send(p, {"t": "levelup", "level": new, "rank": rank_name(new), "unlocked": unlocked})
    await send(p, prof.payload())
    await prof.save()


async def on_kill(R, att, tgt, w, head):
    if tgt.profile:
        tgt.profile.stats["deaths"] += 1
        if att.id == tgt.id or att.is_bot:
            await tgt.profile.save()
    tgt.streak = 0
    if att.id == tgt.id:
        return
    att.streak += 1
    if not att.is_bot and att.streak in STREAKS:
        k = STREAKS[att.streak]
        att.ks[k] += 1
        await send(att, {"t": "ks", "ks": att.ks, "earned": k})
    prof = att.profile
    if not prof:
        return
    st = prof.stats
    ev = [("Élimination", 100)]
    st["kills"] += 1
    st["wkills"][w] = st["wkills"].get(w, 0) + 1
    if head:
        st["headshots"] += 1
        ev.append(("Tir à la tête", 50))
    if w in ("nade", "frag", "semtex", "molotov", "rpg"):
        st["nade_kills"] += 1
        ev.append(({"rpg": "Roquette", "molotov": "Brûlé", "semtex": "Semtex"}.get(w, "Grenade"), 25))
    elif w in ("air", "rain"):
        ev.append(("Frappe aérienne" if w == "air" else "Pluie de missiles", 25))
    elif w == "knife":
        st["knife_kills"] += 1
        ev.append(("Couteau", 50))
    elif w in ("sniper", "barrett"):
        st["sniper_kills"] += 1
    elif w in ("pistol", "deagle"):
        st["pistol_kills"] += 1
    if w not in ("air", "rain", "nade", "frag", "semtex", "molotov", "rpg") and math.hypot(att.p[0] - tgt.p[0], att.p[2] - tgt.p[2]) >= 40:
        st["long_kills"] += 1
        ev.append(("Longue distance", 50))
    bonus = {3: 150, 5: 300, 10: 600, 15: 1000}.get(att.streak)
    if bonus:
        ev.append((f"Série de {att.streak}", bonus))
    st["best_streak"] = max(st["best_streak"], att.streak)
    if tgt.is_bot:
        st["bot_kills"] = st.get("bot_kills", 0) + 1
    await grant(att, ev)
    if tgt.profile and not tgt.is_bot:
        await tgt.profile.save()


async def apply_damage(R, att, tgt, dmg, w, head):
    now = time.monotonic()
    tgt.hp -= dmg
    tgt.last_dmg = now
    if tgt.brain and att.id != tgt.id:
        tgt.brain.hurt_by = att.id
    if tgt.hp <= 0:
        tgt.hp, tgt.alive = 0, False
        tgt.d += 1
        tgt.respawn_at = now + RESPAWN_DELAY
        if att.id != tgt.id:
            att.k += 1
            if att.team:
                R.match["ts"][att.team] += 1
        await R.broadcast({"t": "kill", "killer": att.id, "victim": tgt.id, "w": w, "head": head})
        # ravitaillement laissé au sol
        if len(R.drops) < 12:
            R.drop_id += 1
            did = R.drop_id
            R.drops[did] = {"p": [tgt.p[0], tgt.p[2]], "until": now + 25}
            await R.broadcast({"t": "drop", "id": did, "p": [round(tgt.p[0], 2), round(tgt.p[1], 2), round(tgt.p[2], 2)]})
        await on_kill(R, att, tgt, w, head)
        await R.broadcast({"t": "scores", "list": R.scoreboard(), **R.mode_info()})
        if R.match["state"] == "play":
            if R.match["mode"] == "ffa" and att.k >= KILL_LIMIT:
                await end_match(R)
            elif R.match["mode"] != "ffa" and max(R.match["ts"].values()) >= TEAM_KILL_LIMIT:
                await end_match(R)
    else:
        await R.broadcast({"t": "dmg", "target": tgt.id, "hp": int(tgt.hp), "from": att.id})


async def end_match(R):
    M = R.match
    M["state"] = "end"
    M["restart_at"] = time.monotonic() + 14
    board = R.scoreboard()
    nxt = MAPDEFS[MAPS[(R.i + 1) % len(MAPS)]]
    team_mode = M["mode"] != "ffa"
    ts = M["ts"]
    win_team = (1 if ts[1] > ts[2] else 2 if ts[2] > ts[1] else 0) if team_mode else 0
    winner = (TEAM_NAMES[win_team] if win_team else "Égalité") if team_mode else (board[0]["name"] if board else "")
    await R.broadcast({"t": "end", "winner": winner, "winTeam": win_team, "board": board, "next": nxt["name"], **R.mode_info()})
    for i, e in enumerate(board):
        p = R.players.get(e["id"])
        if not p or not p.profile:
            continue
        st = p.profile.stats
        st["matches"] += 1
        if R.cur["key"] not in st["maps"]:
            st["maps"].append(R.cur["key"])
        ev = [("Manche terminée", 100)]
        if team_mode:
            if win_team and p.team == win_team:
                st["wins"] += 1
                st["team_wins"] = st.get("team_wins", 0) + 1
                ev.append(("Victoire d'équipe !", 500))
            mates = [x for x in board if x["team"] == p.team]
            if mates and mates[0]["id"] == p.id and e["k"] > 0:
                ev.append(("Meilleur de l'équipe", 200))
        elif i == 0 and e["k"] > 0:
            st["wins"] += 1
            ev.append(("Victoire !", 500))
        elif i == 1:
            ev.append(("2e place", 250))
        elif i == 2:
            ev.append(("3e place", 150))
        await grant(p, ev)


async def restart_match(R, next_map=True):
    if next_map:
        R.i = (R.i + 1) % len(MAPS)
    R.cur = MAPDEFS[MAPS[R.i]]
    M = R.match
    M["state"] = "play"
    M["end_at"] = time.monotonic() + MATCH_TIME
    M["ts"] = {1: 0, 2: 0}
    R.nades.clear(); R.drops.clear(); R.airs.clear(); R.uav.clear(); R.smokes.clear(); R.reset_chests()
    for p in R.players.values():
        p.k = p.d = p.streak = 0
        p.ks = {"uav": 0, "air": 0, "rain": 0}
        p.alive = False
    await sync_bots(R, quiet=True)
    await R.broadcast({"t": "start", "tl": MATCH_TIME, "map": map_payload(R.cur), "loot": R.loot_state(),
                       "teams": {str(p.id): p.team for p in R.players.values()}, **R.mode_info()})
    for p in list(R.players.values()):
        await spawn(R, p)
    await R.broadcast({"t": "scores", "list": R.scoreboard(), **R.mode_info()})


def chest_roll(rnd=random):
    def pick(pool):
        ws = [RARITY_W[RARITY[w]] for w in pool]
        return rnd.choices(pool, ws)[0]
    items = [pick(STYLE_LONG), pick(STYLE_ASSAULT), pick(STYLE_CLOSE)]
    rest = [w for w in RARITY if w not in items]
    for _ in range(rnd.randint(1, 3)):
        w = pick(rest)
        items.append(w)
        rest.remove(w)
    rnd.shuffle(items)
    return items


async def open_chest(R, player, cid):
    c = R.cur["chests"][cid] if 0 <= cid < len(R.cur["chests"]) else None
    st = R.chests.get(cid)
    if not c or not st or not st["ready"] or not player.alive or R.match["state"] != "play":
        return
    if math.hypot(player.p[0] - c["x"], player.p[2] - c["z"]) > 3.6:
        return
    now = time.monotonic()
    st["ready"], st["reset_at"] = False, now + random.uniform(*CHEST_RESET)
    ws = chest_roll()
    n = len(ws)
    out = []
    for i, w in enumerate(ws):
        a = c["ry"] + (i - (n - 1) / 2) * (2.3 / max(1, n - 1)) if n > 1 else c["ry"]
        x, z = c["x"] + math.sin(a) * 2.5, c["z"] + math.cos(a) * 2.5
        out.append(R.add_item(w, x, z, a + math.pi / 2, now))
    if player.profile:
        player.profile.stats["chests"] = player.profile.stats.get("chests", 0) + 1
    await R.broadcast({"t": "chest_items", "id": cid, "by": player.id, "items": out})


async def pickup_item(R, player, iid):
    it = R.items.get(iid)
    if not it or not player.alive or R.match["state"] != "play":
        return
    if math.hypot(player.p[0] - it["p"][0], player.p[2] - it["p"][2]) > 3.0:
        return
    del R.items[iid]
    w = it["w"]
    slot = WEAPONS[w]["slot"]
    lo = player.profile.data["loadout"] if player.profile else {"p": "ar", "s": "pistol"}
    held = getattr(player, "held", None) or {"p": lo.get("p", "ar"), "s": lo.get("s", "pistol")}
    old = held.get(slot)
    held[slot] = w
    player.held = held
    player.chest_w.add(w)
    drop = None
    if old and old != w:
        drop = R.add_item(old, it["p"][0], it["p"][2], it["ry"], time.monotonic())
    await R.broadcast({"t": "weapon_pickup", "iid": iid, "by": player.id, "w": w, "r": it["r"], "slot": slot, "drop": drop})


async def handle_hit(R, att, m):
    if R.match["state"] != "play":
        return
    now = time.monotonic()
    tgt = R.players.get(m.get("target"))
    w = m.get("w")
    if not tgt or not tgt.alive:
        return
    if tgt.id != att.id and not enemies_of(att, tgt):
        return  # tir ami désactivé
    head = False
    if w in EXPLOSIVES:
        n = R.nades.get(str(m.get("nade")))
        if not n or n["owner"] != att.id or n["kind"] != w:
            return
        if w == "molotov":  # le feu brûle par petites touches pendant quelques secondes
            if now - n["t"] > 14 or now - n["hit"].get(tgt.id, 0) < 0.4:
                return
            n["hit"][tgt.id] = now
        else:
            if now - n["t"] > 8 or tgt.id in n["hit"]:
                return
            n["hit"][tgt.id] = now
        try:
            dmg = max(0, min(EXPLOSIVES[w], int(m.get("dmg", 0))))
        except (TypeError, ValueError):
            return
    elif w in WEAPONS and w != "rpg":
        if tgt.id == att.id or not att.alive or (att.profile and not att.profile.unlocked(w) and w not in att.chest_w):
            return
        c = WEAPONS[w]
        key = (w, tgt.id)
        if now - att.last_hit.get(key, 0) < c["cd"] * 0.8:
            return
        att.last_hit[key] = now
        if w == "knife" and math.hypot(att.p[0] - tgt.p[0], att.p[2] - tgt.p[2]) > 3.5:
            return
        try:
            n = max(1, min(c["pel"], int(m.get("n", 1))))
            h = max(0, min(n, int(m.get("h", 1 if m.get("head") else 0))))
        except (TypeError, ValueError):
            return
        head = h > 0
        dmg = round(c["dmg"] * (n - h) + c["dmg"] * c["hm"] * h)
        if w == "knife":
            dmg = int(tgt.maxhp)  # le couteau tue toujours
    else:
        return
    if now < tgt.prot_until or dmg <= 0:
        return
    await apply_damage(R, att, tgt, dmg, w, head)


async def run_airstrike(R, s):
    owner = R.players.get(s["owner"])
    if not owner:
        return
    bx0, bz0 = s["p"]
    w = s.get("w", "air")
    for k in range(s.get("n", 3)):
        ang = random.uniform(0, math.tau)
        r = 0 if k == 0 else random.uniform(2.5, 5) * (0.6 if w == "rain" else 1)
        bx, bz = bx0 + math.cos(ang) * r, bz0 + math.sin(ang) * r
        await R.broadcast({"t": "blast", "p": [round(bx, 2), 0.3, round(bz, 2)]})
        for q in list(R.players.values()):
            if not q.alive or not enemies_of(owner, q) or time.monotonic() < q.prot_until:
                continue
            d = math.hypot(q.p[0] - bx, q.p[2] - bz)
            if d > AIR_RADIUS or seg_blocked((bx, 1.2, bz), (q.p[0], q.p[1] + 1.0, q.p[2]), R.cur["solid"]):
                continue
            await apply_damage(R, owner, q, round(120 * (1 - d / AIR_RADIUS) + 30), w, False)
        await asyncio.sleep(0.35)


# ================================================================ bots
BOT_NAMES = ["Viper", "Ghost", "Raptor", "Cobra", "Falcon", "Wolf", "Kodiak", "Havoc", "Spectre", "Mamba", "Bison", "Orca"]
BOT_COLORS = ["#6b7a3a", "#8a4b2a", "#4a5a6a", "#7a2a2a", "#3a5a4a", "#5a4a7a"]


class Brain:
    def __init__(self):
        self.reset()

    def reset(self):
        self.target = None
        self.react = 0.0
        self.next_think = 0.0
        self.next_shot = 0.0
        self.burst = 0
        self.wp = None
        self.strafe = random.choice((-1, 1))
        self.strafe_t = 0.0
        self.check_t = 0.0
        self.check_p = None
        self.hurt_by = None


def random_point(R):
    for _ in range(40):
        x, z = random.uniform(-44, 44), random.uniform(-44, 44)
        if not any(x0 - 0.8 < x < x1 + 0.8 and z0 - 0.8 < z < z1 + 0.8 for x0, x1, z0, z1 in R.cur["block"]):
            return [x, z]
    return [0.0, 0.0]


def bot_move(R, b, dx, dz, speed, dt):
    l = math.hypot(dx, dz)
    if l < 1e-6:
        return
    x = b.p[0] + dx / l * speed * dt
    z = b.p[2] + dz / l * speed * dt
    r = 0.45
    for x0, x1, z0, z1 in R.cur["block"]:
        if x0 - r < x < x1 + r and z0 - r < z < z1 + r:
            pen = [(x - (x0 - r), "l"), ((x1 + r) - x, "r"), (z - (z0 - r), "d"), ((z1 + r) - z, "u")]
            _, side = min(pen)
            if side == "l":
                x = x0 - r
            elif side == "r":
                x = x1 + r
            elif side == "d":
                z = z0 - r
            else:
                z = z1 + r
    b.p = [round(max(-47, min(47, x)), 2), 0.0, round(max(-47, min(47, z)), 2)]


def smoke_blocks(R, a, b):
    now = time.monotonic()
    for (sx, sz, until) in R.smokes:
        if now > until:
            continue
        dx, dz = b[0] - a[0], b[2] - a[2]
        L2 = dx * dx + dz * dz or 1e-9
        u = max(0.0, min(1.0, ((sx - a[0]) * dx + (sz - a[2]) * dz) / L2))
        if math.hypot(a[0] + u * dx - sx, a[2] + u * dz - sz) < 4.2:
            return True
    return False


def can_see(R, a, t):
    if R.smokes and smoke_blocks(R, a.p, t.p):
        return False
    return not seg_blocked((a.p[0], 1.55, a.p[2]), (t.p[0], t.p[1] + (0.35 if t.c == 2 else 0.9 if t.c else 1.3), t.p[2]), R.cur["solid"])


async def bot_update(R, b, dt, now):
    br = b.brain
    if not b.alive or R.match["state"] != "play":
        return
    if now >= br.next_think:
        br.next_think = now + 0.35
        best, bd = None, 50.0
        for e in R.players.values():
            if not e.alive or not enemies_of(b, e):
                continue
            d = math.hypot(e.p[0] - b.p[0], e.p[2] - b.p[2])
            if e.id == br.hurt_by:
                d *= 0.6
            if d < bd and can_see(R, b, e):
                best, bd = e, d
        if best and (not br.target or br.target != best.id):
            br.react = now + random.uniform(0.55, 0.95) / max(0.4, R.skill())
        br.target = best.id if best else None
    tgt = R.players.get(br.target) if br.target else None
    if tgt and not tgt.alive:
        tgt, br.target = None, None
    if tgt:
        dx, dz = tgt.p[0] - b.p[0], tgt.p[2] - b.p[2]
        d = math.hypot(dx, dz) or 0.01
        b.ry = math.atan2(-dx, -dz)
        if now > br.strafe_t:
            br.strafe, br.strafe_t = random.choice((-1, 1)), now + random.uniform(0.8, 2.0)
        mx, mz = -dz / d * br.strafe, dx / d * br.strafe
        if d > 20:
            mx, mz = mx * 0.5 + dx / d, mz * 0.5 + dz / d
        elif d < 7:
            mx, mz = mx * 0.5 - dx / d, mz * 0.5 - dz / d
        bot_move(R, b, mx, mz, 3.4, dt)
        if now >= br.react and now >= br.next_shot:
            if br.burst <= 0:
                br.burst = random.randint(3, 5)
            br.burst -= 1
            br.next_shot = now + (WEAPONS[b.w]["cd"] * 1.25 if br.burst > 0 else random.uniform(0.75, 1.25))
            if not can_see(R, b, tgt):
                br.target = None
                return
            chance = min(0.8, R.skill() * max(0.08, 0.42 - d / 110)) * (0.45 if tgt.c == 2 else 0.7 if tgt.c else 1.0)
            hit = random.random() < chance
            a = [round(b.p[0] - math.sin(b.ry) * 0.6, 2), 1.4, round(b.p[2] - math.cos(b.ry) * 0.6, 2)]
            off = 0 if hit else 1
            end = [round(tgt.p[0] + random.uniform(-1, 1) * off, 2), round(tgt.p[1] + 1.2 + random.uniform(-0.6, 0.8) * off, 2),
                   round(tgt.p[2] + random.uniform(-1, 1) * off, 2)]
            await R.broadcast({"t": "shot", "id": b.id, "w": b.w, "a": a, "b": end})
            if hit and now >= tgt.prot_until:
                head = random.random() < 0.08
                c = WEAPONS[b.w]
                await apply_damage(R, b, tgt, round(c["dmg"] * (c["hm"] if head else 1) * BOT_DMG), b.w, head)
    else:
        if not br.wp or math.hypot(br.wp[0] - b.p[0], br.wp[1] - b.p[2]) < 1.5:
            foes = [p for p in R.players.values() if p.alive and enemies_of(b, p)]
            if R.match["mode"] == "coop":
                foes = [p for p in foes if not p.is_bot] or foes
            if foes and random.random() < (0.75 if R.match["mode"] == "coop" else 0.5):
                h = random.choice(foes)
                br.wp = [h.p[0] + random.uniform(-8, 8), h.p[2] + random.uniform(-8, 8)]
            else:
                br.wp = random_point(R)
        dx, dz = br.wp[0] - b.p[0], br.wp[1] - b.p[2]
        b.ry = math.atan2(-dx, -dz)
        bot_move(R, b, dx, dz, 4.4, dt)
        if now > br.check_t:
            if br.check_p and math.hypot(br.check_p[0] - b.p[0], br.check_p[1] - b.p[2]) < 0.6:
                br.wp = random_point(R)
            br.check_p, br.check_t = [b.p[0], b.p[2]], now + 1.5


def assign_human_teams(R):
    humans = R.humans
    mode = R.match["mode"]
    if mode == "ffa":
        for p in humans:
            p.team = 0
    elif mode == "coop":
        for p in humans:
            p.team = 1
    else:
        for p in humans:
            if p.team not in (1, 2):
                p.team = 0
        for p in humans:
            if p.team == 0:
                c1 = sum(1 for q in humans if q.team == 1)
                c2 = sum(1 for q in humans if q.team == 2)
                p.team = 1 if c1 <= c2 else 2
        c1 = [p for p in humans if p.team == 1]
        c2 = [p for p in humans if p.team == 2]
        while len(c1) - len(c2) > 1:
            q = c1.pop(); q.team = 2; c2.append(q)
        while len(c2) - len(c1) > 1:
            q = c2.pop(); q.team = 1; c1.append(q)


def wanted_bots(R, humans):
    if not humans:
        return {}
    mode = R.match["mode"]
    room = MAX_ENTITIES - len(humans)
    if mode == "ffa":
        return {0: max(0, min(room, BOT_FILL - len(humans)))}
    if mode == "coop":
        return {2: max(1, min(room, R.match["bots"]))}
    per_team = max(math.ceil(BOT_FILL / 2), sum(1 for h in humans if h.team == 1), sum(1 for h in humans if h.team == 2))
    want = {t: max(0, per_team - sum(1 for h in humans if h.team == t)) for t in (1, 2)}
    while sum(want.values()) > room:
        t = 1 if want[1] >= want[2] else 2
        want[t] -= 1
    return want


async def sync_bots(R, quiet=False):
    global next_id
    assign_human_teams(R)
    want = wanted_bots(R, R.humans)
    used = {b.name for b in R.players.values() if b.is_bot}
    for b in [p for p in R.players.values() if p.is_bot]:
        t_bots = [x for x in R.players.values() if x.is_bot and x.team == b.team]
        if b.team not in want or len(t_bots) > want[b.team]:
            R.players.pop(b.id, None)
            await R.broadcast({"t": "leave", "id": b.id})
    for team, n in want.items():
        while sum(1 for x in R.players.values() if x.is_bot and x.team == team) < n and len(R.players) < MAX_ENTITIES:
            name = next((nm for nm in BOT_NAMES if f"{nm} [IA]" not in used), f"Bot{next_id}") + " [IA]"
            used.add(name)
            b = Player(next_id, None, name, TEAM_COLORS.get(team) or random.choice(BOT_COLORS), bot=True)
            b.team, b.room = team, R
            b.w = random.choice(["ar", "smg", "ak", "uzi", "scar", "vector"])
            b.brain = Brain()
            next_id += 1
            R.players[b.id] = b
            await R.broadcast({"t": "join", **b.info()})
            if R.match["state"] == "play" and not quiet:
                await spawn(R, b)
    await R.broadcast({"t": "teams", "teams": {str(p.id): p.team for p in R.players.values()}, **R.mode_info()})
    await R.broadcast({"t": "scores", "list": R.scoreboard(), **R.mode_info()})


async def change_mode(R, by, mode, bots, skill_key):
    R.match["mode"] = mode
    R.match["bots"] = max(1, min(12, bots))
    R.match["skill"] = skill_key
    for b in [p for p in R.players.values() if p.is_bot]:
        R.players.pop(b.id, None)
        await R.broadcast({"t": "leave", "id": b.id})
    for p in R.players.values():
        p.team = 0
    extra = f" · {R.match['bots']} ennemis, difficulté {skill_key}" if mode == "coop" else ""
    await R.broadcast({"t": "toast", "k": "MODE DE JEU", "v": MODES[mode], "s": f"choisi par {by.name}{extra}"})
    print(f"[{R.code}] mode {mode}{extra} par {by.name}")
    await restart_match(R, next_map=False)


# ================================================================ réseau
def vec3(v):
    if not isinstance(v, list) or len(v) != 3:
        return None
    try:
        return [max(-500.0, min(500.0, round(float(a), 2))) for a in v]
    except (TypeError, ValueError):
        return None


def server_info():
    pub = ROOMS["PUBLIC"]
    return {"t": "server", "players": len(pub.humans), "map": pub.cur["name"], **pub.mode_info(),
            "rooms": sum(1 for r in ROOMS.values() if r.private), "maxHp": MAX_HP}


async def ws_handler(request):
    global next_id
    ws = web.WebSocketResponse(heartbeat=20, max_msg_size=1 << 16)
    await ws.prepare(request)
    player = None
    profile = None
    R = None
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            try:
                m = json.loads(msg.data)
            except ValueError:
                continue
            if not isinstance(m, dict):
                continue
            t = m.get("t")

            if t == "hello" and profile is None:
                token = str(m.get("token", ""))
                if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token):
                    token = secrets.token_hex(16)
                    await send_ws(ws, {"t": "token", "token": token})
                if token in active_tokens:
                    profile = Profile(secrets.token_hex(16), "Invité", guest=True)
                else:
                    profile = await asyncio.to_thread(Profile.load, token)
                    active_tokens.add(token)
                await send_ws(ws, profile.payload())
                await send_ws(ws, server_info())
                try:
                    await send_ws(ws, {"t": "top", "list": await asyncio.to_thread(STORE.top)})
                except Exception as e:
                    print("Classement indisponible :", e)
                rc = str(m.get("room", "")).upper()
                if rc:
                    r = ROOMS.get(rc)
                    await send_ws(ws, {"t": "roomcheck", "code": rc, "ok": bool(r and r.private),
                                       "humans": len(r.humans) if r else 0, "modeName": MODES[r.match["mode"]] if r else ""})
                continue

            if t == "loadout" and profile:
                p_, s_ = m.get("p"), m.get("s")
                if p_ in WEAPONS and WEAPONS[p_]["slot"] == "p" and profile.unlocked(p_):
                    profile.data["loadout"]["p"] = p_
                if s_ in WEAPONS and WEAPONS[s_]["slot"] == "s" and profile.unlocked(s_):
                    profile.data["loadout"]["s"] = s_
                for sl in ("l", "t", "k"):
                    v_ = m.get(sl)
                    if v_ in EQUIP and EQUIP[v_]["slot"] == sl and profile.unlocked(v_):
                        profile.data["loadout"][sl] = v_
                await profile.save()
                await send_ws(ws, profile.payload())
                continue

            if t == "join" and player is None:
                if profile is None:
                    profile = Profile(secrets.token_hex(16), "Invité", guest=True)
                create = m.get("create") if isinstance(m.get("create"), dict) else None
                code = str(m.get("room") or "").upper().strip()
                if create:
                    if len(ROOMS) >= MAX_ROOMS:
                        await send_ws(ws, {"t": "joinerr", "msg": "Trop de salles ouvertes, réessaie plus tard."})
                        continue
                    try:
                        nb = int(create.get("bots", 6))
                    except (TypeError, ValueError):
                        nb = 6
                    R = Room(new_code(), True, create.get("mode", "coop"), nb, create.get("skill", "normal"))
                    ROOMS[R.code] = R
                elif code and code != "PUBLIC":
                    R = ROOMS.get(code)
                    if not R:
                        await send_ws(ws, {"t": "joinerr", "msg": f"La salle {code} n'existe pas ou est fermée."})
                        continue
                else:
                    R = ROOMS["PUBLIC"]
                if len(R.humans) >= (ROOM_MAX_HUMANS if R.private else MAX_PLAYERS):
                    await send_ws(ws, {"t": "joinerr", "msg": "Cette salle est pleine."})
                    R = None
                    continue
                name = re.sub(r"[\x00-\x1f<>\[\]]", "", str(m.get("name", ""))).strip()[:16] or f"Soldat{next_id}"
                color = str(m.get("color", ""))
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                    color = "#3fa34d"
                profile.name = name
                await profile.save()
                if len(R.players) >= MAX_ENTITIES:
                    bot = next((p for p in R.players.values() if p.is_bot), None)
                    if bot:
                        R.players.pop(bot.id)
                        await R.broadcast({"t": "leave", "id": bot.id})
                player = Player(next_id, ws, name, color, profile)
                player.room = R
                next_id += 1
                R.players[player.id] = player
                if R.private and R.host is None:
                    R.host = player.id
                assign_human_teams(R)
                await send_ws(ws, {"t": "welcome", "id": player.id, "map": map_payload(R.cur), "loot": R.loot_state(), "team": player.team,
                                   "players": [p.info() for p in R.players.values() if p.id != player.id],
                                   "tl": R.time_left(), "state": R.match["state"], "maxHp": MAX_HP,
                                   "room": R.room_info(), **R.mode_info()})
                await R.broadcast({"t": "join", **player.info()}, exclude=player.id)
                await R.broadcast({"t": "room", "room": R.room_info()})
                print(f"[+] {name} (niv. {profile.level}) -> salle {R.code} ({len(R.humans)} joueur(s))")
                if R.match["state"] == "play":
                    await spawn(R, player)
                await sync_bots(R)
                continue

            if player is None:
                continue

            if t == "s":
                p = vec3(m.get("p"))
                if p:
                    p[0] = max(-60, min(60, p[0]))
                    p[2] = max(-60, min(60, p[2]))
                    player.p = p
                try:
                    player.ry = round(float(m.get("ry", 0)), 3)
                    player.rx = round(float(m.get("rx", 0)), 3)
                except (TypeError, ValueError):
                    pass
                try:
                    player.c = max(0, min(2, int(m.get("c", 0))))
                    player.lean = max(-1.0, min(1.0, round(float(m.get("l", 0)), 2)))
                except (TypeError, ValueError):
                    player.c, player.lean = 0, 0.0
                if m.get("w") in WEAPONS:
                    player.w = m["w"]
            elif t == "shot":
                a, b = vec3(m.get("a")), vec3(m.get("b"))
                if a and b and player.alive and m.get("w") in WEAPONS:
                    await R.broadcast({"t": "shot", "id": player.id, "w": m["w"], "a": a, "b": b}, exclude=player.id)
            elif t == "hit":
                await handle_hit(R, player, m)
            elif t == "mode":
                if R.private and player.id != R.host:
                    await send(player, {"t": "toast", "k": "SALLE PRIVÉE", "v": "Seul l'hôte change le mode", "s": ""})
                    continue
                mode, sk = m.get("mode"), m.get("skill", "normal")
                try:
                    nb = int(m.get("bots", 6))
                except (TypeError, ValueError):
                    nb = 6
                if mode in MODES and sk in SKILLS:
                    await change_mode(R, player, mode, nb, sk)
            elif t == "nade":
                nid = str(m.get("id", ""))[:32]
                kind = m.get("kind", "frag")
                if kind == "nade":
                    kind = "frag"
                p, v = vec3(m.get("p")), vec3(m.get("v"))
                ok_kind = kind in ("frag", "semtex", "molotov", "smoke", "flash", "rpg")
                if kind == "rpg" and player.profile and not player.profile.unlocked("rpg") and "rpg" not in player.chest_w:
                    ok_kind = False
                if player.alive and p and v and nid and nid not in R.nades and ok_kind:
                    R.nades[nid] = {"owner": player.id, "t": time.monotonic(), "hit": {}, "kind": kind}
                    await R.broadcast({"t": "nade", "id": nid, "owner": player.id, "p": p, "v": v, "kind": kind}, exclude=player.id)
            elif t == "boom":
                nid = str(m.get("id", ""))[:32]
                n = R.nades.get(nid)
                p = vec3(m.get("p"))
                if n and n["owner"] == player.id and p and not n.get("boom"):
                    n["boom"] = True
                    if n["kind"] == "smoke":
                        R.smokes = [x for x in R.smokes if x[2] > time.monotonic()] + [(p[0], p[2], time.monotonic() + 11)]
                    await R.broadcast({"t": "boom", "id": nid, "p": p, "kind": n["kind"], "owner": player.id}, exclude=player.id)
            elif t == "chest_open":
                try:
                    await open_chest(R, player, int(m.get("id", -1)))
                except (TypeError, ValueError):
                    pass
            elif t == "weapon_pickup":
                await pickup_item(R, player, str(m.get("iid", ""))[:12])
            elif t == "chat":
                now = time.monotonic()
                text = re.sub(r"[\x00-\x1f]", "", str(m.get("text", ""))).strip()[:120]
                if text and now - player.last_chat > 0.8:
                    player.last_chat = now
                    await R.broadcast({"t": "chat", "id": player.id, "name": player.name, "team": player.team,
                                       "text": text, "toTeam": bool(m.get("team")) and player.team != 0},
                                      exclude=None)
            elif t == "ks":
                k = m.get("k")
                if k not in ("uav", "air", "rain") or player.ks.get(k, 0) <= 0 or R.match["state"] != "play" or not player.alive:
                    continue
                player.ks[k] -= 1
                now = time.monotonic()
                if k == "rain":
                    foes = [q for q in R.players.values() if q.alive and enemies_of(player, q)]
                    random.shuffle(foes)
                    targets = [[q.p[0], q.p[2]] for q in foes[:5]] or [[random.uniform(-30, 30), random.uniform(-30, 30)] for _ in range(3)]
                    for i, (x, z) in enumerate(targets):
                        R.airs.append({"owner": player.id, "at": now + AIR_DELAY + i * 0.4, "p": [x, z], "n": 2, "w": "rain"})
                        await R.broadcast({"t": "air", "owner": player.id, "p": [round(x, 2), round(z, 2)], "delay": AIR_DELAY + i * 0.4})
                    if player.profile:
                        player.profile.stats["rains"] = player.profile.stats.get("rains", 0) + 1
                    await R.broadcast({"t": "toast", "k": "⚠ PLUIE DE MISSILES", "v": f"Lancée par {player.name}", "s": "À couvert !"})
                elif k == "uav":
                    key = ("t", player.team) if player.team else ("p", player.id)
                    R.uav[key] = now + UAV_TIME
                    await R.broadcast({"t": "uav", "owner": player.id, "team": player.team, "dur": UAV_TIME})
                else:
                    try:
                        x, z = [max(-47.0, min(47.0, float(c))) for c in m.get("p", [])[:2]]
                    except (TypeError, ValueError):
                        player.ks[k] += 1
                        continue
                    R.airs.append({"owner": player.id, "at": now + AIR_DELAY, "p": [x, z]})
                    if player.profile:
                        player.profile.stats["airstrikes"] = player.profile.stats.get("airstrikes", 0) + 1
                    await R.broadcast({"t": "air", "owner": player.id, "p": [round(x, 2), round(z, 2)], "delay": AIR_DELAY})
                await send(player, {"t": "ks", "ks": player.ks})
    finally:
        if profile and not profile.guest:
            active_tokens.discard(profile.token)
            await profile.save()
        if player and R and player.id in R.players:
            del R.players[player.id]
            await R.broadcast({"t": "leave", "id": player.id})
            print(f"[-] {player.name} a quitté la salle {R.code}")
            if R.private and not R.humans:
                ROOMS.pop(R.code, None)
                print(f"[x] salle {R.code} fermée")
            else:
                if R.private and R.host == player.id:
                    R.host = R.humans[0].id
                    await R.broadcast({"t": "toast", "k": "SALLE", "v": f"{R.humans[0].name} devient l'hôte", "s": ""})
                await R.broadcast({"t": "room", "room": R.room_info()})
                await sync_bots(R)
    return ws


async def room_tick(R, dt, now):
    M = R.match
    for nid in [k for k, n in R.nades.items() if now - n["t"] > 16]:
        del R.nades[nid]
    if M["state"] == "play" and now >= M["end_at"]:
        await end_match(R)
    elif M["state"] == "end" and now >= M["restart_at"]:
        await restart_match(R)
    for s in [s for s in R.airs if now >= s["at"]]:
        R.airs.remove(s)
        asyncio.create_task(run_airstrike(R, s))
    for key in [k for k, u in R.uav.items() if now > u]:
        del R.uav[key]
    gone = [iid for iid, it in R.items.items() if now - it["t"] > CHEST_ITEM_LIFE]
    for iid in gone:
        del R.items[iid]
    if gone:
        await R.broadcast({"t": "weapon_gone", "ids": gone})
    for cid, st in R.chests.items():
        if not st["ready"] and now >= st["reset_at"]:
            st["ready"] = True
            await R.broadcast({"t": "chest_reset", "id": cid})
    for did, d in list(R.drops.items()):
        if now > d["until"]:
            del R.drops[did]
            await R.broadcast({"t": "dropgone", "id": did})
            continue
        for p in R.players.values():
            if p.alive and math.hypot(p.p[0] - d["p"][0], p.p[2] - d["p"][1]) < 1.7:
                del R.drops[did]
                p.hp = min(p.maxhp, p.hp + 50)
                if p.profile:
                    p.profile.stats["pickups"] = p.profile.stats.get("pickups", 0) + 1
                await R.broadcast({"t": "pick", "id": did, "by": p.id})
                break
    for p in list(R.players.values()):
        if p.alive and p.hp < p.maxhp and now - p.last_dmg > REGEN_DELAY:
            p.hp = min(p.maxhp, p.hp + REGEN_RATE * dt)
        if not p.alive and p.respawn_at and now >= p.respawn_at and M["state"] == "play":
            await spawn(R, p)
        if p.is_bot and p.id in R.players:
            await bot_update(R, p, dt, now)
    if R.players:
        ps = [[p.id, *p.p, round(p.ry, 3), p.rx, p.c, p.w, int(p.hp), 1 if p.alive else 0, p.team, p.lean] for p in R.players.values()]
        await R.broadcast({"t": "snap", "tl": R.time_left(), "ps": ps})


async def game_loop(app):
    last = time.monotonic()
    while True:
        await asyncio.sleep(TICK)
        now = time.monotonic()
        dt = min(0.2, now - last)
        last = now
        for R in list(ROOMS.values()):
            if not R.humans:
                continue  # salle vide : rien à simuler
            try:
                await room_tick(R, dt, now)
            except Exception as e:  # une erreur ne doit jamais arrêter la partie
                print(f"Erreur boucle de jeu ({R.code}) :", repr(e))


@web.middleware
async def cache_assets(request, handler):
    resp = await handler(request)
    if request.path.startswith("/static/assets/"):
        resp.headers["Cache-Control"] = "public, max-age=2592000, immutable"
    return resp


async def index(request):
    return web.FileResponse(os.path.join(HERE, "static", "index.html"), headers={"Cache-Control": "no-cache"})


async def health(request):
    return web.json_response({"ok": True, "players": sum(len(r.humans) for r in ROOMS.values()),
                              "rooms": sum(1 for r in ROOMS.values() if r.private), "db": STORE.kind if STORE else "?"})


async def on_startup(app):
    app["loop_task"] = asyncio.create_task(game_loop(app))


def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main():
    global STORE
    print("=" * 58)
    print("  FRONT LINE — serveur lancé")
    STORE = Store()
    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/health", health)
    app.router.add_static("/static", os.path.join(HERE, "static"))
    app.middlewares.append(cache_assets)
    app.on_startup.append(on_startup)
    print(f"  Toi              : http://localhost:{PORT}")
    print(f"  Amis (même Wi-Fi): http://{local_ip()}:{PORT}")
    print(f"  Salle publique : {MODES[ROOMS['PUBLIC'].match['mode']]} · PV {MAX_HP} · bots : {BOT_FILL} visés")
    print("  (Ctrl+C pour arrêter)")
    print("=" * 58)
    web.run_app(app, host="0.0.0.0", port=PORT, print=None)


if __name__ == "__main__":
    main()
