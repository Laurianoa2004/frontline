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
SPAWN_PROTECTION = 1.5
MAX_PLAYERS = 12
TICK = 1 / 20

# ================================================================ armes
# dmg = dégâts par balle (ou par plomb), hm = multiplicateur tête, cd = cadence mini (s),
# pel = plombs max par tir, lvl = niveau de déblocage
WEAPONS = {
    "ar":      dict(dmg=25,  hm=1.8,  cd=0.088, pel=1, lvl=1,  slot="p"),
    "smg":     dict(dmg=20,  hm=1.6,  cd=0.07,  pel=1, lvl=1,  slot="p"),
    "sniper":  dict(dmg=100, hm=2.0,  cd=0.9,   pel=1, lvl=3,  slot="p"),
    "ak":      dict(dmg=31,  hm=1.8,  cd=0.1,   pel=1, lvl=5,  slot="p"),
    "shotgun": dict(dmg=14,  hm=1.3,  cd=0.75,  pel=8, lvl=7,  slot="p"),
    "lmg":     dict(dmg=26,  hm=1.6,  cd=0.075, pel=1, lvl=13, slot="p"),
    "barrett": dict(dmg=110, hm=2.0,  cd=0.38,  pel=1, lvl=18, slot="p"),
    "pistol":  dict(dmg=34,  hm=1.75, cd=0.11,  pel=1, lvl=1,  slot="s"),
    "deagle":  dict(dmg=55,  hm=2.0,  cd=0.27,  pel=1, lvl=10, slot="s"),
    "knife":   dict(dmg=150, hm=1.0,  cd=0.45,  pel=1, lvl=1,  slot="k"),
}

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
    ("nade", "Artificier", "Élimine {n} ennemis à la grenade", "nade_kills", [3, 15, 50]),
    ("knife", "Lame silencieuse", "Élimine {n} ennemis au couteau", "knife_kills", [1, 10, 30]),
    ("wins", "Champion", "Gagne {n} manches", "wins", [1, 5, 20]),
    ("matches", "Vétéran", "Termine {n} manches", "matches", [3, 15, 50]),
    ("teamwins", "Frères d'armes", "Gagne {n} manches en équipe", "team_wins", [1, 5, 20]),
    ("bots", "Chasseur de robots", "Élimine {n} bots [IA]", "bot_kills", [25, 100, 400]),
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
                      "wins": 0, "matches": 0, "maps": [], "wkills": {}, "team_wins": 0, "bot_kills": 0},
            "ch": {}, "loadout": {"p": "ar", "s": "pistol"}}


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
        return w in WEAPONS and (UNLOCK_ALL or self.level >= WEAPONS[w]["lvl"])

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
                "unlocks": {w: (1 if UNLOCK_ALL else c["lvl"]) for w, c in WEAPONS.items()},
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
    m.scatter("crate", 42, sp, stack=0.3)
    return m.boxes, sp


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
    m.scatter("sand", 10, sp, size=(0.6, 3.5), h=(1.0, 1.0))
    m.scatter("crate", 22, sp, stack=0.25)
    return m.boxes, sp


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
    m.scatter("ice", 10, sp, size=(1.5, 6), h=(1.0, 1.0))
    m.scatter("ice", 8, sp, size=(2, 4), h=(2.2, 3.4))
    m.scatter("crate", 22, sp, stack=0.3)
    return m.boxes, sp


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
    m.scatter("rock", 12, sp, size=(1.6, 3.4), h=(1.2, 2.6))
    m.scatter("log", 8, sp, size=(0.9, 5), h=(0.8, 0.8))
    m.scatter("trunk", 46, sp, size=(0.8, 0.8), h=(7, 9))
    m.scatter("crate", 12, sp, stack=0.2)
    return m.boxes, sp


MAPDEFS = {}
for key, name, theme, fn in [("desert", "Base du désert", "desert", map_desert),
                             ("ville", "Ville en ruine", "ville", map_ville),
                             ("arctique", "Station arctique", "arctique", map_arctique),
                             ("jungle", "Temple de la jungle", "jungle", map_jungle)]:
    boxes, spawns = fn()
    MAPDEFS[key] = {
        "key": key, "name": name, "theme": theme, "boxes": boxes, "spawns": spawns,
        "solid": [(b["x"] - b["w"] / 2, b["x"] + b["w"] / 2, b["y"], b["y"] + b["h"], b["z"] - b["d"] / 2, b["z"] + b["d"] / 2) for b in boxes],
        "block": [(b["x"] - b["w"] / 2, b["x"] + b["w"] / 2, b["z"] - b["d"] / 2, b["z"] + b["d"] / 2)
                  for b in boxes if b["y"] < 1.7 and b["y"] + b["h"] > 0.35],
    }
MAPS = list(MAPDEFS)


def map_payload(m):
    return {"key": m["key"], "name": m["name"], "theme": m["theme"], "boxes": m["boxes"]}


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


# ================================================================ état de jeu
class Player:
    def __init__(self, pid, ws, name, color, profile=None, bot=False):
        self.id, self.ws, self.name, self.color, self.profile, self.is_bot = pid, ws, name, color, profile, bot
        self.p = [0.0, 0.0, 0.0]
        self.ry = self.rx = 0.0
        self.c = 0
        self.w = "ar"
        self.hp = 100.0
        self.alive = False
        self.k = self.d = self.streak = 0
        self.last_dmg = 0.0
        self.last_hit = {}
        self.respawn_at = time.monotonic()
        self.prot_until = 0.0
        self.brain = None
        self.team = 0

    def info(self):
        return {"id": self.id, "name": self.name, "color": self.color, "alive": self.alive,
                "p": self.p, "ry": self.ry, "c": self.c, "w": self.w, "bot": self.is_bot, "team": self.team}


def enemies_of(a, b):
    """Vrai si a et b peuvent se blesser (pas de tir ami en équipe)."""
    return a.id != b.id and (a.team == 0 or a.team != b.team)


players = {}
nades = {}
active_tokens = set()
next_id = 1
match = {"state": "play", "end_at": time.monotonic() + MATCH_TIME, "restart_at": 0.0, "i": 0,
         "mode": os.environ.get("MODE", "ffa") if os.environ.get("MODE", "ffa") in MODES else "ffa",
         "bots": 6, "skill": "normal", "ts": {1: 0, 2: 0}}


def skill():
    return SKILLS.get(match["skill"], 1.0) * BOT_SKILL


def kill_limit():
    return KILL_LIMIT if match["mode"] == "ffa" else TEAM_KILL_LIMIT


def mode_info():
    return {"mode": match["mode"], "modeName": MODES[match["mode"]], "bots": match["bots"], "skill": match["skill"],
            "kl": kill_limit(), "ts": {"1": match["ts"][1], "2": match["ts"][2]}}
CUR = MAPDEFS[MAPS[0]]


async def send_ws(ws, msg):
    try:
        await ws.send_str(msg if isinstance(msg, str) else json.dumps(msg))
    except Exception:
        pass


async def send(p, msg):
    if p.ws is not None:
        await send_ws(p.ws, msg)


async def broadcast(msg, exclude=None):
    data = json.dumps(msg)
    await asyncio.gather(*(send(p, data) for p in list(players.values()) if p.id != exclude and p.ws is not None))


def scoreboard():
    return [{"id": p.id, "name": p.name, "color": p.color, "k": p.k, "d": p.d, "bot": p.is_bot,
             "lvl": p.profile.level if p.profile else 0, "team": p.team}
            for p in sorted(players.values(), key=lambda q: (-q.k, q.d))]


def time_left():
    return max(0, int(match["end_at"] - time.monotonic())) if match["state"] == "play" else 0


async def spawn(p):
    now = time.monotonic()
    enemies = [q for q in players.values() if q.alive and enemies_of(p, q)]
    mates = [q for q in players.values() if q.alive and q.id != p.id and not enemies_of(p, q)]
    scored = []
    for sx, sz in CUR["spawns"]:
        dmin = min((math.hypot(sx - q.p[0], sz - q.p[2]) for q in enemies), default=999)
        dmate = min((math.hypot(sx - q.p[0], sz - q.p[2]) for q in mates), default=0)
        scored.append((min(dmin, 80) - 0.35 * min(dmate, 60), sx, sz))
    scored.sort(reverse=True)
    _, sx, sz = random.choice(scored[:3])
    p.p = [float(sx), 0.0, float(sz)]
    p.hp, p.alive, p.respawn_at, p.streak = 100.0, True, None, 0
    p.prot_until = now + SPAWN_PROTECTION
    p.ry = math.atan2(sx, sz)
    if p.brain:
        p.brain.reset()
    await broadcast({"t": "spawn", "id": p.id, "p": p.p, "ry": p.ry})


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


async def on_kill(att, tgt, w, head):
    if tgt.profile:
        tgt.profile.stats["deaths"] += 1
        if att.id == tgt.id or att.is_bot:
            await tgt.profile.save()
    tgt.streak = 0
    if att.id == tgt.id:
        return
    att.streak += 1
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
    if w == "nade":
        st["nade_kills"] += 1
        ev.append(("Grenade", 25))
    elif w == "knife":
        st["knife_kills"] += 1
        ev.append(("Couteau", 50))
    elif w in ("sniper", "barrett"):
        st["sniper_kills"] += 1
    elif w in ("pistol", "deagle"):
        st["pistol_kills"] += 1
    if math.hypot(att.p[0] - tgt.p[0], att.p[2] - tgt.p[2]) >= 40:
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


async def apply_damage(att, tgt, dmg, w, head):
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
                match["ts"][att.team] += 1
        await broadcast({"t": "kill", "killer": att.id, "victim": tgt.id, "w": w, "head": head})
        await on_kill(att, tgt, w, head)
        await broadcast({"t": "scores", "list": scoreboard(), **mode_info()})
        if match["state"] == "play":
            if match["mode"] == "ffa" and att.k >= KILL_LIMIT:
                await end_match()
            elif match["mode"] != "ffa" and max(match["ts"].values()) >= TEAM_KILL_LIMIT:
                await end_match()
    else:
        await broadcast({"t": "dmg", "target": tgt.id, "hp": int(tgt.hp), "from": att.id})


async def end_match():
    match["state"] = "end"
    match["restart_at"] = time.monotonic() + 14
    board = scoreboard()
    nxt = MAPDEFS[MAPS[(match["i"] + 1) % len(MAPS)]]
    team_mode = match["mode"] != "ffa"
    ts = match["ts"]
    win_team = (1 if ts[1] > ts[2] else 2 if ts[2] > ts[1] else 0) if team_mode else 0
    winner = (TEAM_NAMES[win_team] if win_team else "Égalité") if team_mode else (board[0]["name"] if board else "")
    await broadcast({"t": "end", "winner": winner, "winTeam": win_team, "board": board, "next": nxt["name"], **mode_info()})
    for i, e in enumerate(board):
        p = players.get(e["id"])
        if not p or not p.profile:
            continue
        st = p.profile.stats
        st["matches"] += 1
        if CUR["key"] not in st["maps"]:
            st["maps"].append(CUR["key"])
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


async def restart_match(next_map=True):
    global CUR
    if next_map:
        match["i"] = (match["i"] + 1) % len(MAPS)
    CUR = MAPDEFS[MAPS[match["i"]]]
    match["state"] = "play"
    match["end_at"] = time.monotonic() + MATCH_TIME
    match["ts"] = {1: 0, 2: 0}
    nades.clear()
    for p in players.values():
        p.k = p.d = p.streak = 0
        p.alive = False
    await sync_bots(quiet=True)
    await broadcast({"t": "start", "tl": MATCH_TIME, "map": map_payload(CUR), "teams": {str(p.id): p.team for p in players.values()}, **mode_info()})
    for p in list(players.values()):
        await spawn(p)
    await broadcast({"t": "scores", "list": scoreboard(), **mode_info()})


async def handle_hit(att, m):
    if match["state"] != "play":
        return
    now = time.monotonic()
    tgt = players.get(m.get("target"))
    w = m.get("w")
    if not tgt or not tgt.alive:
        return
    if tgt.id != att.id and not enemies_of(att, tgt):
        return  # tir ami désactivé
    head = False
    if w == "nade":
        n = nades.get(str(m.get("nade")))
        if not n or n["owner"] != att.id or now - n["t"] > 6 or tgt.id in n["hit"]:
            return
        n["hit"].add(tgt.id)
        try:
            dmg = max(0, min(130, int(m.get("dmg", 0))))
        except (TypeError, ValueError):
            return
    elif w in WEAPONS:
        if tgt.id == att.id or not att.alive or (att.profile and not att.profile.unlocked(w)):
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
    else:
        return
    if now < tgt.prot_until or dmg <= 0:
        return
    await apply_damage(att, tgt, dmg, w, head)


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


def random_point():
    for _ in range(40):
        x, z = random.uniform(-44, 44), random.uniform(-44, 44)
        if not any(x0 - 0.8 < x < x1 + 0.8 and z0 - 0.8 < z < z1 + 0.8 for x0, x1, z0, z1 in CUR["block"]):
            return [x, z]
    return [0.0, 0.0]


def bot_move(b, dx, dz, speed, dt):
    l = math.hypot(dx, dz)
    if l < 1e-6:
        return
    x = b.p[0] + dx / l * speed * dt
    z = b.p[2] + dz / l * speed * dt
    r = 0.45
    for x0, x1, z0, z1 in CUR["block"]:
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


def can_see(a, t):
    return not seg_blocked((a.p[0], 1.55, a.p[2]), (t.p[0], t.p[1] + (0.9 if t.c else 1.3), t.p[2]), CUR["solid"])


async def bot_update(b, dt, now):
    br = b.brain
    if not b.alive or match["state"] != "play":
        return
    if now >= br.next_think:
        br.next_think = now + 0.3
        best, bd = None, 55.0
        for e in players.values():
            if not e.alive or not enemies_of(b, e):
                continue
            d = math.hypot(e.p[0] - b.p[0], e.p[2] - b.p[2])
            if e.id == br.hurt_by:
                d *= 0.6
            if d < bd and can_see(b, e):
                best, bd = e, d
        if best and (not br.target or br.target != best.id):
            br.react = now + random.uniform(0.35, 0.7) / max(0.4, skill())
        br.target = best.id if best else None
    tgt = players.get(br.target) if br.target else None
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
        bot_move(b, mx, mz, 3.6, dt)
        if now >= br.react and now >= br.next_shot:
            if br.burst <= 0:
                br.burst = random.randint(3, 6)
            br.burst -= 1
            br.next_shot = now + (WEAPONS[b.w]["cd"] * 1.15 if br.burst > 0 else random.uniform(0.5, 0.9))
            if not can_see(b, tgt):
                br.target = None
                return
            chance = min(0.92, skill() * max(0.1, 0.55 - d / 100)) * (0.75 if tgt.c else 1.0)
            hit = random.random() < chance
            a = [round(b.p[0] - math.sin(b.ry) * 0.6, 2), 1.4, round(b.p[2] - math.cos(b.ry) * 0.6, 2)]
            off = 0 if hit else 1
            end = [round(tgt.p[0] + random.uniform(-1, 1) * off, 2), round(tgt.p[1] + 1.2 + random.uniform(-0.6, 0.8) * off, 2),
                   round(tgt.p[2] + random.uniform(-1, 1) * off, 2)]
            await broadcast({"t": "shot", "id": b.id, "w": b.w, "a": a, "b": end})
            if hit and now >= tgt.prot_until:
                head = random.random() < 0.12
                c = WEAPONS[b.w]
                await apply_damage(b, tgt, round(c["dmg"] * (c["hm"] if head else 1)), b.w, head)
    else:
        if not br.wp or math.hypot(br.wp[0] - b.p[0], br.wp[1] - b.p[2]) < 1.5:
            humans = [p for p in players.values() if p.alive and enemies_of(b, p)]
            if match["mode"] == "coop":
                humans = [p for p in humans if not p.is_bot] or humans
            if humans and random.random() < (0.8 if match["mode"] == "coop" else 0.5):
                h = random.choice(humans)
                br.wp = [h.p[0] + random.uniform(-8, 8), h.p[2] + random.uniform(-8, 8)]
            else:
                br.wp = random_point()
        dx, dz = br.wp[0] - b.p[0], br.wp[1] - b.p[2]
        b.ry = math.atan2(-dx, -dz)
        bot_move(b, dx, dz, 4.6, dt)
        if now > br.check_t:
            if br.check_p and math.hypot(br.check_p[0] - b.p[0], br.check_p[1] - b.p[2]) < 0.6:
                br.wp = random_point()
            br.check_p, br.check_t = [b.p[0], b.p[2]], now + 1.5


def assign_human_teams():
    humans = [p for p in players.values() if not p.is_bot]
    if match["mode"] == "ffa":
        for p in humans:
            p.team = 0
    elif match["mode"] == "coop":
        for p in humans:
            p.team = 1
    else:  # tdm : équilibre les humains entre les deux camps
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


def wanted_bots(humans):
    """Nombre de bots voulus par équipe (0 = sans équipe)."""
    if not humans:
        return {}
    mode = match["mode"]
    room = MAX_ENTITIES - len(humans)
    if mode == "ffa":
        return {0: max(0, min(room, BOT_FILL - len(humans)))}
    if mode == "coop":
        return {2: max(1, min(room, match["bots"]))}
    per_team = max(math.ceil(BOT_FILL / 2), sum(1 for h in humans if h.team == 1), sum(1 for h in humans if h.team == 2))
    want = {t: max(0, per_team - sum(1 for h in humans if h.team == t)) for t in (1, 2)}
    while sum(want.values()) > room:
        t = 1 if want[1] >= want[2] else 2
        want[t] -= 1
    return want


async def sync_bots(quiet=False):
    global next_id
    assign_human_teams()
    humans = [p for p in players.values() if not p.is_bot]
    want = wanted_bots(humans)
    used = {b.name for b in players.values() if b.is_bot}
    # retire les bots en trop ou dans une équipe qui n'existe plus
    for b in [p for p in players.values() if p.is_bot]:
        t_bots = [x for x in players.values() if x.is_bot and x.team == b.team]
        if b.team not in want or len(t_bots) > want[b.team]:
            players.pop(b.id, None)
            await broadcast({"t": "leave", "id": b.id})
    for team, n in want.items():
        while sum(1 for x in players.values() if x.is_bot and x.team == team) < n and len(players) < MAX_ENTITIES:
            name = next((nm for nm in BOT_NAMES if f"{nm} [IA]" not in used), f"Bot{next_id}") + " [IA]"
            used.add(name)
            b = Player(next_id, None, name, TEAM_COLORS.get(team) or random.choice(BOT_COLORS), bot=True)
            b.team = team
            b.w = random.choice(["ar", "smg", "ak"])
            b.brain = Brain()
            next_id += 1
            players[b.id] = b
            await broadcast({"t": "join", **b.info()})
            if match["state"] == "play" and not quiet:
                await spawn(b)
    await broadcast({"t": "teams", "teams": {str(p.id): p.team for p in players.values()}, **mode_info()})
    await broadcast({"t": "scores", "list": scoreboard(), **mode_info()})


async def change_mode(by, mode, bots, skill_key):
    match["mode"] = mode
    match["bots"] = max(1, min(12, bots))
    match["skill"] = skill_key
    for b in [p for p in players.values() if p.is_bot]:
        players.pop(b.id, None)
        await broadcast({"t": "leave", "id": b.id})
    for p in players.values():
        p.team = 0
    extra = f" · {match['bots']} ennemis, difficulté {skill_key}" if mode == "coop" else ""
    await broadcast({"t": "toast", "k": "MODE DE JEU", "v": MODES[mode], "s": f"choisi par {by.name}{extra}"})
    print(f"[mode] {by.name} -> {mode}{extra}")
    await restart_match(next_map=False)


# ================================================================ réseau
def vec3(v):
    if not isinstance(v, list) or len(v) != 3:
        return None
    try:
        return [max(-500.0, min(500.0, round(float(a), 2))) for a in v]
    except (TypeError, ValueError):
        return None


async def ws_handler(request):
    global next_id
    ws = web.WebSocketResponse(heartbeat=20, max_msg_size=1 << 16)
    await ws.prepare(request)
    player = None
    profile = None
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
                await send_ws(ws, {"t": "server", **mode_info(), "players": sum(1 for p in players.values() if not p.is_bot), "map": CUR["name"]})
                continue

            if t == "loadout" and profile:
                p_, s_ = m.get("p"), m.get("s")
                if p_ in WEAPONS and WEAPONS[p_]["slot"] == "p" and profile.unlocked(p_):
                    profile.data["loadout"]["p"] = p_
                if s_ in WEAPONS and WEAPONS[s_]["slot"] == "s" and profile.unlocked(s_):
                    profile.data["loadout"]["s"] = s_
                await profile.save()
                await send_ws(ws, profile.payload())
                continue

            if t == "join" and player is None:
                if profile is None:
                    profile = Profile(secrets.token_hex(16), "Invité", guest=True)
                humans = sum(1 for p in players.values() if not p.is_bot)
                if humans >= MAX_PLAYERS:
                    await send_ws(ws, {"t": "full"})
                    break
                assign_human_teams()
                name = re.sub(r"[\x00-\x1f<>\[\]]", "", str(m.get("name", ""))).strip()[:16] or f"Soldat{next_id}"
                color = str(m.get("color", ""))
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                    color = "#3fa34d"
                profile.name = name
                await profile.save()
                # libère une place si le serveur est plein de bots
                if len(players) >= MAX_ENTITIES:
                    bot = next((p for p in players.values() if p.is_bot), None)
                    if bot:
                        players.pop(bot.id)
                        await broadcast({"t": "leave", "id": bot.id})
                player = Player(next_id, ws, name, color, profile)
                next_id += 1
                players[player.id] = player
                assign_human_teams()
                await send_ws(ws, {"t": "welcome", "id": player.id, "map": map_payload(CUR), "team": player.team,
                                   "players": [p.info() for p in players.values() if p.id != player.id],
                                   "tl": time_left(), "state": match["state"], **mode_info()})
                await broadcast({"t": "join", **player.info()}, exclude=player.id)
                print(f"[+] {name} (niv. {profile.level}) a rejoint — {sum(1 for p in players.values() if not p.is_bot)} joueur(s)")
                if match["state"] == "play":
                    await spawn(player)
                await sync_bots()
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
                player.c = 1 if m.get("c") else 0
                if m.get("w") in WEAPONS:
                    player.w = m["w"]
            elif t == "shot":
                a, b = vec3(m.get("a")), vec3(m.get("b"))
                if a and b and player.alive and m.get("w") in WEAPONS:
                    await broadcast({"t": "shot", "id": player.id, "w": m["w"], "a": a, "b": b}, exclude=player.id)
            elif t == "hit":
                await handle_hit(player, m)
            elif t == "mode":
                mode, sk = m.get("mode"), m.get("skill", "normal")
                try:
                    nb = int(m.get("bots", 6))
                except (TypeError, ValueError):
                    nb = 6
                if mode in MODES and sk in SKILLS:
                    await change_mode(player, mode, nb, sk)
            elif t == "nade":
                nid = str(m.get("id", ""))[:32]
                p, v = vec3(m.get("p")), vec3(m.get("v"))
                if player.alive and p and v and nid and nid not in nades:
                    nades[nid] = {"owner": player.id, "t": time.monotonic(), "hit": set()}
                    await broadcast({"t": "nade", "id": nid, "owner": player.id, "p": p, "v": v}, exclude=player.id)
    finally:
        if profile and not profile.guest:
            active_tokens.discard(profile.token)
            await profile.save()
        if player and player.id in players:
            del players[player.id]
            await broadcast({"t": "leave", "id": player.id})
            print(f"[-] {player.name} est parti")
            await sync_bots()
    return ws


async def game_loop(app):
    last = time.monotonic()
    while True:
        await asyncio.sleep(TICK)
        now = time.monotonic()
        dt = min(0.2, now - last)
        last = now
        try:
            for nid in [k for k, n in nades.items() if now - n["t"] > 10]:
                del nades[nid]
            if match["state"] == "play" and now >= match["end_at"]:
                await end_match()
            elif match["state"] == "end" and now >= match["restart_at"]:
                await restart_match()
            for p in list(players.values()):
                if p.alive and p.hp < 100 and now - p.last_dmg > 4:
                    p.hp = min(100.0, p.hp + 40 * dt)
                if not p.alive and p.respawn_at and now >= p.respawn_at and match["state"] == "play":
                    await spawn(p)
                if p.is_bot and p.id in players:
                    await bot_update(p, dt, now)
            if players:
                ps = [[p.id, *p.p, round(p.ry, 3), p.rx, p.c, p.w, int(p.hp), 1 if p.alive else 0, p.team] for p in players.values()]
                await broadcast({"t": "snap", "tl": time_left(), "ps": ps})
        except Exception as e:  # une erreur ne doit jamais arrêter la partie
            print("Erreur boucle de jeu :", repr(e))


async def index(request):
    return web.FileResponse(os.path.join(HERE, "static", "index.html"), headers={"Cache-Control": "no-cache"})


async def health(request):
    return web.json_response({"ok": True, "players": sum(1 for p in players.values() if not p.is_bot), "map": CUR["name"],
                              "db": STORE.kind if STORE else "?"})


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
    app.on_startup.append(on_startup)
    print(f"  Toi              : http://localhost:{PORT}")
    print(f"  Amis (même Wi-Fi): http://{local_ip()}:{PORT}")
    print(f"  Mode : {MODES[match['mode']]} · bots : {BOT_FILL} combattants visés")
    print("  (Ctrl+C pour arrêter)")
    print("=" * 58)
    web.run_app(app, host="0.0.0.0", port=PORT, print=None)


if __name__ == "__main__":
    main()
