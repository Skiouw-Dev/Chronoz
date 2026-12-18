# -*- coding: utf-8 -*-
"""
Chronoz (anciennement Wakfu Chrono Donjons) — thème Speedrun
Lit uniquement wakfu.log (aucune interaction avec le client du jeu).

- Le chrono ne compte que le temps passé EN COMBAT dans le donjon.
- Chaque combat = une « salle » (split), comparée à ton record.
- Le nom du donjon s'affiche dès l'entrée une fois que l'outil a appris l'entrée
  (après ton premier passage dans ce donjon).
- Onglet « Donjons » : tri par palier puis par type, avec records et derniers runs.
"""
import csv
import glob
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta

FROZEN = getattr(sys, "frozen", False)
# Fichiers fournis avec l'outil (dans le .exe : dossier temporaire de PyInstaller)
RES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.argv[0])))
# Tes données : %LOCALAPPDATA%\Chronoz en version .exe, sinon à côté du script
APP_DIR = (os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Chronoz")
           if FROZEN else os.path.dirname(os.path.abspath(sys.argv[0])))
os.makedirs(APP_DIR, exist_ok=True)
DONJONS_FILE = os.path.join(RES_DIR, "donjons.json")
DONJONS_PERSO_FILE = os.path.join(APP_DIR, "donjons_perso.json")
APPRIS_FILE = os.path.join(APP_DIR, "entrees_apprises.json")
RUNS_CSV = os.path.join(APP_DIR, "runs.csv")
REGLAGES_FILE = os.path.join(APP_DIR, "reglages.json")
MONDES_CSV = os.path.join(APP_DIR, "tous_les_mondes.csv")
SUBLI_FILE = os.path.join(APP_DIR, "sublimations.json")   # catalogue (gamedata publique Ankama), mis à jour au démarrage

GITHUB_REPO = "Skiouw-Dev/Chronoz"
try:
    with open(os.path.join(RES_DIR, "version.txt"), encoding="utf-8") as _f:
        VERSION = _f.read().strip().lstrip("v") or "1.0.0"
except OSError:
    VERSION = "1.0.0"


def _vtuple(v):
    out = []
    for part in str(v).lstrip("vV").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out + [0] * (3 - len(out)))


PALIERS = [20, 35, 50, 65, 80, 95, 110, 125, 140, 155, 170, 185, 200, 215, 230, 245]
TYPES = ["Classique", "3 joueurs", "Brèche", "Boss Ultime", "Néo-donjon", "Quête"]

RE_TIME = re.compile(r"^\s*[A-Z]+\s+(\d{2}):(\d{2}):(\d{2}),(\d{3})\s")
RE_LEAVE = re.compile(r"on quitte le monde (\d+)\s*$")
RE_SESSION = re.compile(r"Chargement de la configuration depuis le fichier")
RE_FIGHT_START = re.compile(r"CREATION DU COMBAT")
RE_FIGHT_END = re.compile(r"NetInFight Removed")
RE_FIGHT_GO = re.compile(r"Unserializing effects for fighter")  # fin du placement : le vrai combat commence
RE_XP = re.compile(r"\[Information \(combat\)\] .+ : \+[\d\s\u202f\xa0]+ points d'XP")  # présent seulement en cas de victoire
RE_CENTER = re.compile(r"initialisé, centré sur \((-?\d+),(-?\d+)\)")
RE_NATION = re.compile(r"Update de la satisfaction du protecteur")
RE_FIGHTER = re.compile(r"fightId=\d+ (.+?) breed : \d+ \[(-?\d+)\] isControlledByAI=true")
RE_LOOT = re.compile(r"Vous avez ramassé (\d+)x (.+?)\s*\.?\s*$")
RE_ROMAN = re.compile(r"\s+(I|II|III|IV|V|VI)$")


def subli_base(name):
    """« Influence lente II » -> « Influence lente » (toutes les raretés d'une même sublimation)."""
    return RE_ROMAN.sub("", (name or "").strip())


_SUBLIS = None
# Les seules sublimations que peut donner un mimic (donné par le joueur)
MIMIC_SUBLIS = ["Longueur I", "Longueur II", "Longueur III", "Influence I", "Influence II", "Influence III", "Réprobation II"]


def sublis_names():
    global _SUBLIS
    if _SUBLIS is None:
        d = load_json(SUBLI_FILE)
        _SUBLIS = set(d.get("noms") or [])
    return _SUBLIS


def is_subli(name):
    return name in MIMIC_SUBLIS or name in sublis_names()


def stele_sublis(name):
    """Sublimations que donne la stèle de ce donjon : liste connue + celles apprises (tombées avec la stèle)."""
    known = load_json(os.path.join(RES_DIR, "stele_sublis.json")).get(name) or []
    learned = (load_json(REGLAGES_FILE).get("stele_appris") or {}).get(name) or []
    out = []
    for n in list(known) + list(learned):
        if n not in out:
            out.append(n)
    return out


def learn_stele_subli(name, base):
    r = load_json(REGLAGES_FILE)
    ap = r.get("stele_appris") if isinstance(r.get("stele_appris"), dict) else {}
    lst = ap.get(name) or []
    if base and base not in lst and base not in (load_json(os.path.join(RES_DIR, "stele_sublis.json")).get(name) or []):
        lst.append(base)
        ap[name] = lst
        r["stele_appris"] = ap
        save_json(REGLAGES_FILE, r)


def subli_level(name):
    m = RE_ROMAN.search(name or "")
    return m.group(1) if m else ""


def update_sublis():
    """Télécharge la liste des sublimations (objets de type 812) depuis les données publiques d'Ankama."""
    global _SUBLIS
    import urllib.request
    hdr = {"User-Agent": "Chronoz"}
    base = "https://wakfu.cdn.ankama.com/gamedata/"
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "config.json", headers=hdr), timeout=20) as r:
            ver = json.loads(r.read().decode("utf-8")).get("version")
        if not ver or load_json(SUBLI_FILE).get("version") == ver:
            return
        with urllib.request.urlopen(urllib.request.Request(base + ver + "/items.json", headers=hdr), timeout=180) as r:
            items = json.loads(r.read().decode("utf-8"))
        noms = sorted({(it.get("title") or {}).get("fr", "").strip() for it in items
                       if ((it.get("definition") or {}).get("item") or {}).get("baseParameters", {}).get("itemTypeId") == 812}
                      - {""})
        if noms:
            save_json(SUBLI_FILE, {"version": ver, "noms": noms})
            _SUBLIS = set(noms)
    except Exception:
        pass


RE_BREED = re.compile(r"breed : (\d+) \[[^\]]*\] isControlledByAI=true")

RUNS_HEADER = ["Date", "Début", "Donjon", "Monde ID", "Palier", "Type",
               "Temps combat", "Combat (s)", "Combats", "Temps total (s)", "Splits (s)", "Record", "Stasis",
               "Mimics", "Sublimations", "Stèle", "Prospection"]


# ---------------------------------------------------------------- utilitaires
def find_log():
    override = os.path.join(APP_DIR, "chemin_log.txt")
    if os.path.exists(override):
        with open(override, encoding="utf-8-sig") as f:
            p = f.read().strip().strip('"')
        return os.path.join(p, "wakfu.log") if os.path.isdir(p) else p
    roaming = os.environ.get("APPDATA", "")
    local = os.environ.get("LOCALAPPDATA", "")
    found = set()
    for pat in [os.path.join(roaming, "zaap*", "**", "wakfu.log"),
                os.path.join(roaming, "Ankama*", "**", "wakfu.log"),
                os.path.join(local, "Ankama*", "**", "wakfu.log")]:
        found.update(glob.glob(pat, recursive=True))
    found = [f for f in found if "beta" not in f.lower()] or list(found)
    if not found:
        return os.path.join(roaming, "zaap2", "repositories", "production", "wakfu", "main",
                            "windows", "logs", "logs", "wakfu.log")
    return max(found, key=os.path.getmtime)


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_json(path, data):
    """Écriture atomique : un fichier à moitié écrit ne peut plus être lu (et effacer les réglages)."""
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except OSError:
        pass


def fmt(seconds, tenths=False):
    seconds = max(0.0, seconds)
    m, s = divmod(seconds, 60)
    h, m = divmod(int(m), 60)
    base = f"{h}:{m:02d}:{int(s):02d}" if h else f"{m:d}:{int(s):02d}"
    return base + (f".{int((s % 1) * 10)}" if tenths else "")


def fmt_delta(d):
    return ("−" if d < 0 else "+") + fmt(abs(d))


def append_csv(path, header, row):
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if new:
            w.writerow(header)
        w.writerow(row)


DATA_FILES = ["runs.csv", "runs_ancienne_version.csv", "tous_les_mondes.csv", "entrees_apprises.json",
              "reglages.json", "donjons_perso.json", "chemin_log.txt"]


def import_old_data():
    """Version .exe : reprend les données des anciens dossiers (script) si elles n'existent pas encore."""
    if not FROZEN:
        return
    import shutil
    home = os.path.expanduser("~")
    local = os.environ.get("LOCALAPPDATA", "")
    for old in [os.path.join(local, "Krono Donjon"), os.path.join(local, "Timeur Wakfu"), os.path.join(home, "Desktop", "Timeur Wakfu"), os.path.join(home, "Desktop", "Nouveau dossier (2)"),
                os.path.join(home, "OneDrive", "Desktop", "Timeur Wakfu"),
                os.path.join(home, "OneDrive", "Bureau", "Timeur Wakfu")]:
        for name in DATA_FILES:
            src, dst = os.path.join(old, name), os.path.join(APP_DIR, name)
            if os.path.isfile(src) and not os.path.exists(dst):
                try:
                    shutil.copy2(src, dst)
                except OSError:
                    pass


def migrate_runs():
    """Ancien runs.csv : colonnes ajoutées en fin -> complétées (vides) ; format inconnu -> renommé."""
    if not os.path.exists(RUNS_CSV):
        return
    with open(RUNS_CSV, encoding="utf-8-sig") as f:
        cols = f.readline().strip().split(";")
    if cols == RUNS_HEADER:
        return
    if len(cols) < len(RUNS_HEADER) and RUNS_HEADER[:len(cols)] == cols:
        try:
            with open(RUNS_CSV, encoding="utf-8-sig") as f:
                rows = list(csv.reader(f, delimiter=";"))
            pad = len(RUNS_HEADER) - len(cols)
            tmp = RUNS_CSV + ".tmp"
            with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(RUNS_HEADER)
                for r in rows[1:]:
                    if r:
                        w.writerow(r + [""] * pad)
            os.replace(tmp, RUNS_CSV)
        except OSError:
            pass
        return
    dst = os.path.join(APP_DIR, "runs_ancienne_version.csv")
    try:
        if os.path.exists(dst):
            os.remove(dst)
        os.rename(RUNS_CSV, dst)
    except OSError:
        pass


# ---------------------------------------------------------------- logique
class Run:
    def __init__(self, start, world=None, name=None, meta=None):
        self.start = start
        self.world = world
        self.name = name
        self.meta = meta or {}
        self.splits = []          # durée de chaque combat (s)
        self.won = []             # victoire (True/False) de chaque combat
        self.fight_won = False
        self.fight_start = None
        self.placing = False      # phase de placement : le chrono ne tourne pas
        self.dur_total = 0.0
        self.mimics = []          # [{"name", "salle"}]
        self.sublis = []          # [{"name", "salle"}]
        self._mimic_ids = set()   # 2 clients Wakfu : le même mimic est écrit deux fois

    def salle(self):
        return len(self.splits) + (1 if self.fight_start else 0) or 1

    @property
    def combat_time(self):
        return sum(self.splits)

    def live_combat(self, now):
        extra = (now - self.fight_start).total_seconds() if self.fight_start and not self.placing else 0.0
        return self.combat_time + max(0.0, extra)


class Tracker:
    def __init__(self, donjons, appris, record=True):
        self.donjons = donjons            # world -> {nom, palier, type}
        if not isinstance(appris.get("entrees"), dict):   # ancien format
            appris = {"entrees": {}, "combats": {}}
        appris.setdefault("combats", {})
        self.appris = appris              # entrees: "prev|x|y" -> {monde: n} ; combats: "prev|breeds" -> {monde: n}
        self.record = record
        self.cur = None                   # Run en cours (monde actuel)
        self.prev_world = None            # monde quitté pour entrer dans le monde actuel
        self.signature = None
        self.breeds = set()               # monstres du 1er combat
        self.nation = False               # le monde actuel est une zone de nation
        self.history = {}                 # nom -> liste de dicts (runs)
        self.on_run = None
        self.stasis_of = lambda name: None   # niveau de Stasis choisi par le joueur pour ce donjon
        self.suivi_of = lambda name: {}       # stèle / sublimations visées (réglages du joueur)
        self.prospection_of = lambda: 0

    @staticmethod
    def line_time(line, now):
        m = RE_TIME.match(line)
        if not m:
            return None
        h, mi, s, ms = map(int, m.groups())
        t = now.replace(hour=h, minute=mi, second=s, microsecond=ms * 1000)
        if t > now + timedelta(minutes=5):
            t -= timedelta(days=1)
        return t

    def fight_keys(self):
        return [f"{self.prev_world}|{b}" for b in sorted(self.breeds)]

    @staticmethod
    def _clean(key, d):
        """Retire le monde de départ (X → X n'existe pas : c'était un doublon du 2e client Wakfu)."""
        prev = key.split("|")[0] if key else None
        return {w: n for w, n in (d or {}).items() if w != prev}

    @staticmethod
    def _pick(d):
        """Un seul monde, ou un monde ultra-majoritaire (≥ 95 %, au moins 3 passages)."""
        if not d:
            return None
        if len(d) == 1:
            return next(iter(d))
        w, n = max(d.items(), key=lambda kv: kv[1])
        return w if n >= 3 and n >= 0.95 * sum(d.values()) else None

    def _from_fight(self):
        tot = {}
        for k in self.fight_keys():
            for w, n in self._clean(k, self.appris["combats"].get(k)).items():
                tot[w] = tot.get(w, 0) + n
        return self._pick(tot)

    def _unique(self, table, key):
        return self._pick(self._clean(key, table.get(key) if key else None))

    def guess(self):
        """Monde actuel deviné dès l'entrée, sinon dès le 1er combat (appris lors des passages précédents)."""
        if not self.cur:
            return None
        return (self._unique(self.appris["entrees"], self.signature)
                or self._from_fight())

    def probable(self):
        """Entrée partagée par plusieurs mondes (ex. Astrub (0,0) → Mère Michou ou zaap) :
        si un seul de ces mondes est un donjon, on l'affiche en attendant le 1er combat."""
        if not self.cur or self.nation or self.cur.splits or self.breeds:
            return None
        d = self._clean(self.signature, self.appris["entrees"].get(self.signature) if self.signature else None)
        cands = [w for w in d if w in self.donjons]
        return cands[0] if len(cands) == 1 else None

    def _learn(self, table, key, world):
        if not key or key.split("|")[0] == world:
            return False
        d = self.appris[table].setdefault(key, {})
        new = world not in d
        d[world] = d.get(world, 0) + 1
        return new

    def feed(self, line, now):
        if RE_SESSION.search(line):
            self.cur = None
            return
        if self.cur is not None:
            if self.cur.world is None and self.signature is None:
                c = RE_CENTER.search(line)
                if c and self.prev_world:
                    self.signature = f"{self.prev_world}|{c.group(1)}|{c.group(2)}"
            if RE_NATION.search(line):
                self.nation = True
            if not self.cur.splits:
                b = RE_BREED.search(line)
                if b:
                    self.breeds.add(b.group(1))
            if "isControlledByAI=true" in line and "Mimic" in line:
                m = RE_FIGHTER.search(line)
                if m and m.group(1).startswith("Mimic") and m.group(2) not in self.cur._mimic_ids:
                    self.cur._mimic_ids.add(m.group(2))
                    self.cur.mimics.append({"name": m.group(1), "salle": self.cur.salle()})
            if "Vous avez ramassé" in line:
                m = RE_LOOT.search(line)
                if m and is_subli(m.group(2).strip()):
                    self.cur.sublis.append({"name": m.group(2).strip(), "salle": self.cur.salle()})
                    return
            if RE_FIGHT_START.search(line):
                if self.cur.fight_start:  # 2e client Wakfu ouvert : même combat écrit deux fois
                    return
                t = self.line_time(line, now)
                if t:
                    self.cur.fight_start = t   # chrono lancé dès la création du combat (placement compris)
                    self.cur.placing = False
                    self.cur.fight_won = False
                return
            if self.cur.fight_start and RE_XP.search(line):
                self.cur.fight_won = True
                return
            if RE_FIGHT_END.search(line) and self.cur.fight_start:
                t = self.line_time(line, now)
                if t:
                    self.cur.splits.append(max(0.0, (t - self.cur.fight_start).total_seconds()))
                    self.cur.won.append(self.cur.fight_won)
                self.cur.fight_start = None
                self.cur.placing = False
                return
        leave = RE_LEAVE.search(line)
        if not leave:
            return
        t = self.line_time(line, now)
        if t is None:
            return
        world = leave.group(1)
        # 2 clients Wakfu ouverts : chacun écrit « on quitte le monde X » ; le 2e est un doublon
        if (self.cur is not None and world == self.prev_world and not self.cur.splits
                and not self.cur.fight_start and (t - self.cur.start).total_seconds() < 20):
            return
        if self.cur is not None:
            if self.cur.fight_start:  # combat interrompu par un changement de monde (défaite, abandon…)
                self.cur.splits.append(max(0.0, (t - self.cur.fight_start).total_seconds()))
                self.cur.won.append(False)
                self.cur.fight_start = None
                self.cur.placing = False
            self.cur.world = world
            self.cur.dur_total = (t - self.cur.start).total_seconds()
            if self.record:
                self._finish(self.cur)
            changed = self._learn("entrees", self.signature, world)
            for k in self.fight_keys():
                changed = self._learn("combats", k, world) or changed
            if changed or self.record:
                save_json(APPRIS_FILE, self.appris)
        self.cur = Run(t)
        self.prev_world = world
        self.signature = None
        self.breeds = set()
        self.nation = False

    def expected_fights(self, name, meta):
        """Nombre de combats d'un donjon complet : salles connues, sinon le plus long run déjà enregistré."""
        if meta.get("salles"):
            return int(meta["salles"])
        runs = self.history.get(name) or []
        return max((len(r["splits"]) for r in runs), default=1)

    def status(self, run, meta):
        """None si le run est terminé à 100 % et gagné, sinon la raison."""
        if not run.splits:
            return "aucun combat"
        if not all(run.won):
            return "combat perdu ou abandonné"
        need = self.expected_fights(meta["nom"], meta)
        if len(run.splits) < need:
            return f"donjon incomplet ({len(run.splits)}/{need} salles)"
        return None

    def _finish(self, run):
        meta = self.donjons.get(run.world)
        why = self.status(run, meta) if meta else None
        append_csv(MONDES_CSV, ["Date", "Entrée", "Monde ID", "Nom", "Durée (s)", "Combats", "Combat (s)", "Statut"],
                   [run.start.strftime("%Y-%m-%d"), run.start.strftime("%H:%M:%S"), run.world,
                    meta["nom"] if meta else "", int(run.dur_total), len(run.splits), round(run.combat_time, 1),
                    ("non enregistré : " + why) if (meta and why) else ("enregistré" if meta else "")])
        if not meta or not run.splits:
            return
        if why:  # seuls les donjons terminés à 100 % et gagnés sont enregistrés
            if self.on_fail:
                self.on_fail(meta["nom"], {"date": run.start, "combat": run.combat_time, "splits": list(run.splits),
                                           "total": run.dur_total, "why": why})
            return
        st = self.stasis_of(meta["nom"])
        cfg = self.suivi_of(meta["nom"])
        stele = bool(cfg.get("stele"))
        last = len(run.splits)
        stl = set(stele_sublis(meta["nom"]))
        boss = [x for x in run.sublis if x["salle"] >= last and x["name"] not in MIMIC_SUBLIS]
        if any(subli_base(x["name"]) in stl for x in boss):
            stele = True   # une sublimation de la stèle est tombée sur le boss : la stèle était active
        if stele:
            for x in boss:   # sublimation tombée sur le boss avec la stèle : on l'ajoute à la liste du donjon
                learn_stele_subli(meta["nom"], subli_base(x["name"]))
        pp = self.prospection_of()
        best = self.best(meta["nom"], st)
        is_record = best is None or run.combat_time < best["combat"]
        entry = {"date": run.start, "world": run.world, "combat": run.combat_time,
                 "splits": list(run.splits), "total": run.dur_total, "record": is_record, "stasis": st,
                 "mimics": list(run.mimics), "sublis": list(run.sublis), "stele": stele, "pp": pp}
        self.history.setdefault(meta["nom"], []).append(entry)
        append_csv(RUNS_CSV, RUNS_HEADER,
                   [run.start.strftime("%Y-%m-%d"), run.start.strftime("%H:%M:%S"), meta["nom"], run.world,
                    meta.get("palier") or "", meta.get("type", ""), fmt(run.combat_time),
                    round(run.combat_time, 1), len(run.splits), int(run.dur_total),
                    "|".join(f"{s:.1f}" for s in run.splits), "oui" if is_record else "", st or "",
                    "|".join(f"{x['name']}@{x['salle']}" for x in run.mimics),
                    "|".join(f"{x['name']}@{x['salle']}" for x in run.sublis),
                    "oui" if stele else "", pp])
        if self.on_run:
            self.on_run(meta["nom"], entry)

    def runs(self, name, stasis="tous"):
        runs = self.history.get(name) or []
        return runs if stasis == "tous" else [r for r in runs if r.get("stasis") == stasis]

    def best(self, name, stasis="tous"):
        runs = self.runs(name, stasis)
        return min(runs, key=lambda r: r["combat"]) if runs else None

    def load_history(self):
        if not os.path.exists(RUNS_CSV):
            return
        salles = {m["nom"]: m.get("salles") for m in self.donjons.values()}
        with open(RUNS_CSV, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f, delimiter=";"):
                try:
                    splits = [float(x) for x in row["Splits (s)"].split("|") if x]
                    if salles.get(row["Donjon"]) and len(splits) < int(salles[row["Donjon"]]):
                        continue  # ancien run incomplet : ignoré
                    self.history.setdefault(row["Donjon"], []).append({
                        "date": datetime.strptime(row["Date"] + " " + row["Début"], "%Y-%m-%d %H:%M:%S"),
                        "world": row["Monde ID"], "combat": float(row["Combat (s)"]), "splits": splits,
                        "total": float(row["Temps total (s)"]), "record": row["Record"] == "oui",
                        "stasis": int(row.get("Stasis") or 0) or None,
                        "mimics": _parse_at(row.get("Mimics")), "sublis": _parse_at(row.get("Sublimations")),
                        "stele": row.get("Stèle") == "oui", "pp": int(row.get("Prospection") or 0)})
                except (KeyError, ValueError):
                    continue


def _parse_at(txt):
    out = []
    for part in (txt or "").split("|"):
        if "@" in part:
            n, _, sl = part.rpartition("@")
            try:
                out.append({"name": n, "salle": int(sl)})
            except ValueError:
                pass
    return out


class LogFollower:
    def __init__(self, path, tracker):
        self.path, self.tracker = path, tracker
        self.pos, self.buf = 0, ""

    def prime(self):
        if os.path.exists(self.path):
            self.tracker.record = False
            self._read()
            self.tracker.record = True

    def poll(self):
        if not os.path.exists(self.path):
            return
        if os.path.getsize(self.path) < self.pos:
            self.pos, self.buf = 0, ""
        self._read()

    def _read(self):
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            data = f.read()
            self.pos = f.tell()
        if not data:
            return
        lines = (self.buf + data.decode("utf-8", errors="replace")).split("\n")
        self.buf = lines.pop()
        now = datetime.now()
        for line in lines:
            self.tracker.feed(line.rstrip("\r"), now)


# ---------------------------------------------------------------- état pour l'interface HTML
class Core:
    def __init__(self):
        import_old_data()
        migrate_runs()
        self.log_path = find_log()
        try:
            with open(os.path.join(APP_DIR, "log_utilise.txt"), "w", encoding="utf-8") as f:
                f.write(self.log_path + "\n")
        except OSError:
            pass
        self.donjons = load_json(DONJONS_FILE)
        for k, v in load_json(DONJONS_PERSO_FILE).items():
            self.donjons[str(k)] = v if isinstance(v, dict) else {"nom": v, "palier": 0, "type": "Classique"}
        self.tracker = Tracker(self.donjons, load_json(APPRIS_FILE))
        self.tracker.stasis_of = self.stasis
        self.tracker.suivi_of = self.suivi
        self.tracker.prospection_of = self.prospection
        self.tracker.load_history()
        self.follower = LogFollower(self.log_path, self.tracker)
        self._learn_old_logs()
        self.follower.prime()
        self.last = {"name": None, "entry": None, "fail": None}
        self.tracker.on_run = lambda n, e: self.last.update(name=n, entry=e, fail=None)
        self.tracker.on_fail = lambda n, e: self.last.update(name=n, entry=None, fail=e)

    def stasis(self, name):
        try:
            return max(1, min(10, int((load_json(REGLAGES_FILE).get("stasis") or {}).get(name, 1))))
        except (TypeError, ValueError):
            return 1

    @staticmethod
    def suivi(name):
        d = load_json(REGLAGES_FILE).get("suivi")
        return (d or {}).get(name) or {} if isinstance(d, dict) else {}

    @staticmethod
    def prospection():
        try:
            return max(0, int(load_json(REGLAGES_FILE).get("prospection") or 0))
        except (TypeError, ValueError):
            return 0

    def suivi_stats(self, name):
        """Mimics et sublimations d'un donjon, à partir des runs enregistrés."""
        runs = self.tracker.history.get(name) or []
        cfg = self.suivi(name)
        cm, cs = cfg.get("cible_mimic") or "", subli_base(cfg.get("cible_stele"))
        mhit = (lambda n: n in MIMIC_SUBLIS) if cm == "*" else (lambda n: n == cm)
        types, last_m, mim_runs, mim_total = {}, [], 0, 0
        got_m, since_m, since_m_runs = 0, 0, 0
        for i, r in enumerate(runs):
            ms = r.get("mimics") or []
            if ms:
                mim_runs += 1
            for m in ms:
                mim_total += 1
                types[m["name"]] = types.get(m["name"], 0) + 1
                hit = bool(cm) and any(mhit(x["name"]) and x["salle"] == m["salle"] for x in r.get("sublis") or [])
                last_m.append({"date": f"{r['date']:%d/%m}", "run": i + 1, "name": m["name"], "salle": m["salle"], "hit": hit})
                if hit:
                    got_m += 1
                    since_m = 0
                else:
                    since_m += 1
            since_m_runs = 0 if (cm and ms and any(mhit(x["name"]) for x in r.get("sublis") or [])) else since_m_runs + 1
        niv = cfg.get("niv_stele") or ""
        st_runs = [r for r in runs if r.get("stele")]
        hit_of = lambda r: bool(cs) and any(subli_base(x["name"]) == cs and (not niv or subli_level(x["name"]) == niv)
                                            for x in r.get("sublis") or [] if x["name"] not in MIMIC_SUBLIS)
        st_hits = sum(1 for r in st_runs if hit_of(r))
        since = 0
        for r in st_runs:
            since = 0 if hit_of(r) else since + 1
        mult = [1 + min(r.get("pp") or 0, 200) / 100 for r in st_runs]
        base = (st_hits / len(st_runs)) / (sum(mult) / len(mult)) if st_runs and st_hits else None
        hist = [{"date": f"{r['date']:%d/%m}", "run": i + 1, "name": x["name"], "stele": bool(r.get("stele"))}
                for i, r in enumerate(runs) for x in (r.get("sublis") or []) if x["name"] not in MIMIC_SUBLIS]
        pp = self.prospection()
        try:
            persos = max(1, min(6, int(load_json(REGLAGES_FILE).get("persos") or 6)))
        except (TypeError, ValueError):
            persos = 6
        return {"persos": persos, "runs": len(runs), "cfg": {"stele": bool(cfg.get("stele")), "cible_mimic": cfg.get("cible_mimic") or "",
                                           "cible_stele": cfg.get("cible_stele") or "",
                                           "niv_stele": cfg.get("niv_stele") or "",
                                           "pct_mimic": cfg.get("pct_mimic") or 0, "pct_stele": cfg.get("pct_stele") or 0},
                "mimics": {"total": mim_total, "runs": mim_runs, "types": sorted(types.items(), key=lambda kv: -kv[1]),
                           "last": last_m[-4:][::-1], "got": got_m, "since": since_m if cm else None,
                           "since_runs": since_m_runs if cm else None},
                "stele": {"runs": len(st_runs), "hits": st_hits, "since": since if cs else None,
                          "base": base, "obs": (st_hits / len(st_runs)) if st_runs else None,
                          "liste": stele_sublis(name)},
                "sublis": hist[-5:][::-1], "pp": pp, "mult": 1 + min(pp, 200) / 100}

    def _stats(self, name, stasis="tous"):
        runs = self.tracker.runs(name, stasis)
        if not runs:
            return ["—", "—", "—"]
        best = self.tracker.best(name, stasis)
        n = max(len(r["splits"]) for r in runs)
        sob = sum(min(r["splits"][i] for r in runs if len(r["splits"]) > i) for i in range(n))
        avg = sum(r["combat"] for r in runs) / len(runs)
        return [fmt(best["combat"]), fmt(sob), f"{fmt(avg)} ({len(runs)} runs)"]

    def _learn_old_logs(self):
        """Apprend les entrées de donjon depuis les anciens logs (wakfu.log.1, .2…) une seule fois chacun."""
        appris = self.tracker.appris
        lus = appris.setdefault("_lus", {})
        base = self.log_path
        old = sorted(glob.glob(base + ".*"), key=lambda p: -os.path.getmtime(p))[::-1]  # du plus ancien au plus récent
        changed = False
        for path in old:
            try:
                st = os.stat(path)
            except OSError:
                continue
            key = f"{st.st_size}|{int(st.st_mtime)}"
            if lus.get(os.path.basename(path)) == key:
                continue
            tr = Tracker(self.donjons, appris, record=False)
            ref = datetime.fromtimestamp(st.st_mtime)
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        tr.feed(line.rstrip("\r\n"), ref)
            except OSError:
                continue
            lus[os.path.basename(path)] = key
            changed = True
        if changed:
            save_json(APPRIS_FILE, appris)

    def live(self):
        t = self.tracker
        now = datetime.now()
        run = t.cur
        w = t.guess()
        sure = w is not None
        if w is None:
            w = t.probable()
        meta = self.donjons.get(w) if w else None
        unknown = run is not None and w is None and not t.nation and bool(run.splits or run.fight_start)
        if meta and run:
            name = meta["nom"]
            st = self.stasis(name)
            best = t.best(name, st)
            rec = best["splits"] if best else []
            rows, cum = [], 0.0
            for i, s in enumerate(run.splits):
                cum += s
                rc = sum(rec[:i + 1]) if i < len(rec) else None
                rows.append({"label": f"Combat {i + 1}", "delta": (cum - rc) if rc is not None else None, "cum": cum, "cur": False,
                             "dur": s, "sdelta": (s - rec[i]) if i < len(rec) else None})
            msal = {m["salle"] for m in run.mimics}
            for i, r_ in enumerate(rows):
                r_["mimic"] = (i + 1) in msal
            live = run.live_combat(now)
            if run.fight_start:
                k = len(run.splits)
                rows.append({"label": f"Combat {k + 1}", "delta": None, "cum": None, "cur": True, "mimic": (k + 1) in msal,
                             "dur": live - cum, "sdelta": (live - cum - rec[k]) if k < len(rec) else None})
            nxt = sum(rec[:len(run.splits) + 1]) if rec else None
            color = "#ffffff" if nxt is None else ("#4ade80" if live <= nxt else "#f87171")
            return {"mode": "live", "delta": (live - nxt) if nxt is not None else None,
                    "progress": (live / best["combat"]) if best and best["combat"] > 0 else None,
                    "name": name, "sub": (f"Run n°{len(t.history.get(name, [])) + 1} · palier {meta.get('palier') or '?'} · {meta.get('type')}"
                            + ("" if sure else " · à confirmer")),
                    "chrono": live, "color": color, "fighting": bool(run.fight_start),
                    "state": ("PLACEMENT · CHRONO EN ATTENTE" if run.placing else "EN COMBAT") if run.fight_start else "HORS COMBAT · CHRONO EN PAUSE",
                    "splits": rows, "stats": self._stats(name, st), "record_splits": rec, "stasis": st}
        f = self.last.get("fail")
        if f and run and not run.splits and not run.fight_start:
            rows, cum = [], 0.0
            for i, s_ in enumerate(f["splits"]):
                cum += s_
                rows.append({"label": f"Combat {i + 1}", "delta": None, "cum": cum, "cur": False, "dur": s_, "sdelta": None})
            return {"mode": "done", "delta": None, "progress": None, "name": self.last["name"],
                    "sub": "Non enregistré : " + f["why"], "chrono": f["combat"], "color": "#404040", "fighting": False,
                    "state": "SEULS LES DONJONS FINIS ET GAGNÉS COMPTENT", "splits": rows,
                    "stats": self._stats(self.last["name"])}
        e = self.last["entry"]
        if e and run and not run.splits and not run.fight_start:
            name, rows, cum = self.last["name"], [], 0.0
            msal = {m["salle"] for m in e.get("mimics") or []}
            for i, s in enumerate(e["splits"]):
                cum += s
                rows.append({"label": f"Combat {i + 1}", "delta": None, "cum": cum, "cur": False, "dur": s, "sdelta": None,
                             "mimic": (i + 1) in msal})
            st = e.get("stasis")
            prev = [r for r in t.runs(name, st) if r is not e]
            pbest = min((r["combat"] for r in prev), default=None)
            return {"mode": "done", "delta": (e["combat"] - pbest) if pbest is not None else None, "progress": None,
                    "name": name, "sub": "Run terminé" + (f" · Stasis {st}" if st else "") + (" · ★ NOUVEAU RECORD" if e["record"] else ""),
                    "chrono": e["combat"], "color": "#facc15" if e["record"] else "#ffffff", "fighting": False,
                    "state": f"{len(e['splits'])} COMBATS · {fmt(e['total'])} AU TOTAL", "splits": rows,
                    # le réglage affiché est celui du PROCHAIN run (sinon il revenait à la Stasis du run fini)
                    "stats": self._stats(name, self.stasis(name)), "stasis": self.stasis(name),
                    "mimics": e.get("mimics") or [], "sublis": e.get("sublis") or [], "stele": e.get("stele")}
        if unknown:
            rows, cum = [], 0.0
            for i, s in enumerate(run.splits):
                cum += s
                rows.append({"label": f"Combat {i + 1}", "delta": None, "cum": cum, "cur": False, "dur": s, "sdelta": None})
            return {"mode": "unknown", "delta": None, "progress": None, "name": "Donjon en cours…", "sub": "Nom affiché à la sortie (premier passage)",
                    "chrono": run.live_combat(now), "color": "#ffffff", "fighting": bool(run.fight_start),
                    "state": "EN COMBAT" if run.fight_start else "", "splits": rows, "stats": ["—", "—", "—"]}
        return {"mode": "idle", "delta": None, "progress": None, "name": "Hors donjon", "sub": "Entre dans un donjon pour lancer le chrono", "chrono": 0,
                "color": "#404040", "fighting": False, "state": "", "splits": [], "stats": ["—", "—", "—"]}

    def dungeons(self):
        out, seen = [], set()
        for m in self.donjons.values():
            if m["nom"] in seen:
                continue
            seen.add(m["nom"])
            runs = self.tracker.history.get(m["nom"]) or []
            best = self.tracker.best(m["nom"])
            out.append({"name": m["nom"], "palier": m.get("palier") or 0, "type": m.get("type", ""),
                        "runs": len(runs), "best": best["combat"] if best else None,
                        "avg": (sum(r["combat"] for r in runs) / len(runs)) if runs else None,
                        "last": [{"date": f"{r['date']:%d/%m %H:%M}", "n": len(r["splits"]), "t": r["combat"],
                                  "rec": r is best} for r in runs[-5:][::-1]],
                        "suivi": self.suivi_stats(m["nom"]) if runs else None})
        return out

    def state(self):
        self.follower.poll()
        if not os.path.exists(self.log_path):
            status = "⚠ wakfu.log introuvable — voir LISEZMOI (chemin_log.txt)"
        else:
            age = time.time() - os.path.getmtime(self.log_path)
            status = ("⚠ log inactif depuis " + fmt(age) + " — " if age > 3600 else "Log OK — ") + self.log_path
        return {"live": self.live(), "dungeons": self.dungeons(), "paliers": PALIERS, "types": TYPES, "status": status,
                "settings": load_json(REGLAGES_FILE), "version": VERSION}


THEME_BG = {"grimoire": "#241a12", "neon": "#0c1018", "bonta": "#f5f1e6", "brakmar": "#1a0d0c",
            "sufokia": "#0b2730", "stasis": "#150f26"}
MINI_W = 170  # mini « Splits » : largeur fixe, hauteur selon le nombre de salles


class Api:
    def __init__(self, core):
        import threading
        self._core = core
        self._window = None
        self._mini = None
        self._lock = threading.Lock()
        self._mini_shown = False

    # --- données
    def state(self):
        try:
            with self._lock:
                st = self._core.state()
            st["update"] = getattr(self, "_update", None)
            return st
        except Exception as e:  # l'interface ne doit jamais planter
            return {"live": {"mode": "idle", "delta": None, "progress": None, "name": "Erreur", "sub": str(e), "chrono": 0,
                             "color": "#f87171", "fighting": False, "state": "", "splits": [], "stats": ["—", "—", "—"]},
                    "dungeons": [], "paliers": PALIERS, "types": TYPES, "status": f"Erreur : {e}",
                    "settings": load_json(REGLAGES_FILE)}

    def settings(self):
        return load_json(REGLAGES_FILE)

    def _save(self, **kw):
        r = load_json(REGLAGES_FILE)
        r.update(kw)
        save_json(REGLAGES_FILE, r)

    def set_stasis(self, name, value):
        """Niveau de Stasis choisi pour un donjon (1 à 10), gardé pour les prochains passages."""
        try:
            v = max(1, min(10, int(value)))
        except (TypeError, ValueError):
            return
        r = load_json(REGLAGES_FILE)
        st = r.get("stasis") if isinstance(r.get("stasis"), dict) else {}
        st[str(name)] = v
        r["stasis"] = st
        save_json(REGLAGES_FILE, r)

    def set_persos(self, value):
        try:
            self._save(persos=max(1, min(6, int(value))))
        except (TypeError, ValueError):
            pass

    def set_prospection(self, value):
        try:
            self._save(prospection=max(0, int(value)))
        except (TypeError, ValueError):
            pass

    def set_suivi(self, name, key, value):
        """Réglages de suivi d'un donjon : stele (bool), cible_mimic / cible_stele (nom de sublimation)."""
        if key not in ("stele", "cible_mimic", "cible_stele", "niv_stele", "pct_mimic", "pct_stele"):
            return
        r = load_json(REGLAGES_FILE)
        su = r.get("suivi") if isinstance(r.get("suivi"), dict) else {}
        d = su.get(str(name)) or {}
        if key == "stele":
            d[key] = bool(value)
        elif key == "cible_mimic":   # nom exact (Longueur II…) ou « * » pour les 7
            d[key] = str(value or "") if (value in MIMIC_SUBLIS or value == "*") else ""
        elif key in ("pct_mimic", "pct_stele"):   # % de drop affiché en jeu (théorique)
            try:
                v = float(str(value).replace(",", ".").replace("%", "").strip())
                d[key] = v if 0 < v <= 100 else 0
            except ValueError:
                d[key] = 0
        elif key == "niv_stele":
            d[key] = value if value in ("I", "II", "III") else ""
        else:
            d[key] = subli_base(str(value or ""))
        su[str(name)] = d
        r["suivi"] = su
        save_json(REGLAGES_FILE, r)

    def mimic_sublis(self):
        return MIMIC_SUBLIS

    def sublis(self):
        """Noms de sublimations (sans le niveau I/II/III) pour la recherche."""
        return sorted({subli_base(n) for n in sublis_names()})

    def set_theme(self, name):
        self._save(theme=name)
        self._apply_mini_look()

    def set_on_top(self, value):
        self._window.on_top = bool(value)
        self._save(on_top=bool(value))

    def minimize(self):
        self._window.minimize()

    def close(self):
        try:
            self._tray(False)
        except Exception:
            pass
        for w in (self._mini, self._window):
            try:
                w.destroy()
            except Exception:
                pass
        # Le fil de surveillance (watch) n'est pas un fil « démon » : sans ça le processus
        # restait ouvert en arrière-plan après la fermeture des fenêtres.
        import threading
        threading.Timer(0.8, lambda: os._exit(0)).start()

    # --- mises à jour (GitHub Releases)
    def _check_update(self):
        """Regarde la dernière version publiée sur GitHub. Silencieux en cas d'erreur (pas d'Internet...)."""
        import json as _json
        import urllib.request
        try:
            req = urllib.request.Request(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
                                         headers={"User-Agent": "Chronoz", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                rel = _json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            self._update = None
            return {"ok": False, "error": str(e)}
        latest = str(rel.get("tag_name", "")).lstrip("vV")
        asset = next((a for a in rel.get("assets", []) if a.get("name", "").lower().endswith("setup.exe")), None)
        if latest and asset and _vtuple(latest) > _vtuple(VERSION):
            self._update = {"version": latest, "url": asset["browser_download_url"], "notes": (rel.get("body") or "")[:400]}
        else:
            self._update = None
        return {"ok": True, "latest": latest or VERSION, "update": self._update}

    def check_update_now(self):
        return self._check_update()

    def update_info(self):
        return getattr(self, "_update", None)

    def install_update(self):
        """Télécharge l'installateur de la nouvelle version, le lance en silencieux et ferme Chronoz."""
        import subprocess
        import tempfile
        import urllib.request
        up = getattr(self, "_update", None)
        if not up:
            return {"ok": False, "error": "Aucune mise à jour"}
        try:
            dst = os.path.join(tempfile.gettempdir(), f"Chronoz-Setup-{up['version']}.exe")
            req = urllib.request.Request(up["url"], headers={"User-Agent": "Chronoz"})
            with urllib.request.urlopen(req, timeout=120) as resp, open(dst, "wb") as f:
                f.write(resp.read())
            _launch_outside_job([dst, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                                 "/LOG=" + os.path.join(tempfile.gettempdir(), "Chronoz-mise-a-jour.log")])
        except Exception as e:
            return {"ok": False, "error": str(e)}
        import threading
        threading.Timer(1.5, self.close).start()
        return {"ok": True}

    # --- mini interface
    def set_mini_prefs(self, fmt=None, opacity=None, autohide=None):
        kw = {}
        if opacity is not None:
            kw["mini_opacity"] = max(0.3, min(1.0, float(opacity)))
        if autohide is not None:
            kw["mini_autohide"] = bool(autohide)
        self._save(**kw)
        self._apply_mini_look()

    def enter_mini(self):
        self._save(mini_mode=True)
        self._apply_mini_look()
        self._window.hide()
        self._tray(True)
        self._sync_mini(force=True)

    def exit_mini(self):
        self._save(mini_mode=False)
        try:
            self._mini.hide()
        except Exception:
            pass
        self._mini_shown = False
        self._manual_hidden = False
        self._tray(False)
        self._window.show()

    def _tray(self, visible):
        """Icône dans la zone de notification (icônes cachées) pendant le mode mini."""
        api = self

        def make(form):
            import threading
            import System.Drawing as D
            import System.Windows.Forms as F
            from System import EventHandler
            if getattr(api, "_notify", None) is None:
                n = F.NotifyIcon()
                n.Icon = D.Icon(os.path.join(RES_DIR, "chronoz.ico"))
                n.Text = "Chronoz"
                menu = F.ContextMenuStrip()

                def later(fn):
                    return EventHandler(lambda s, e: threading.Thread(target=fn, daemon=True).start())
                menu.Items.Add("Ouvrir Chronoz", None, later(api.exit_mini))
                menu.Items.Add("Afficher / cacher la mini", None, later(api.toggle_mini_visible))
                menu.Items.Add("-")
                menu.Items.Add("Quitter", None, later(api.close))
                n.ContextMenuStrip = menu
                n.DoubleClick += later(api.exit_mini)
                api._notify = n
            api._notify.Visible = bool(visible)
        self._native(self._window, make)

    def toggle_mini_visible(self):
        self._manual_hidden = not getattr(self, "_manual_hidden", False)
        self._sync_mini(force=True)

    def _apply_mini_look(self):
        if not self._mini:
            return
        r = load_json(REGLAGES_FILE)
        size = getattr(self, "_mini_px", None)  # (largeur, hauteur) en pixels réels, mesurés par la page
        # pas de window.resize() : il ré-affiche la fenêtre (bug de la mini qui apparaissait toute seule)
        self._native(self._mini, lambda f: _shape_form(f, r.get("mini_opacity", 0.92), size))

    def mini_height(self, h, dpr=1.0):
        """Appelé par la mini quand son contenu change : ajuste la fenêtre au pixel près (écrans 125 %, 150 %…)."""
        import math
        dpr = float(dpr or 1.0)
        size = (math.ceil(MINI_W * dpr), math.ceil(max(40, min(500, float(h))) * dpr))
        if size != getattr(self, "_mini_px", None):
            self._mini_px = size
            self._apply_mini_look()

    @staticmethod
    def _native(win, fn):
        try:
            from System import Action
            form = win.native
            form.Invoke(Action(lambda: fn(form)))
        except Exception:
            pass

    def _sync_mini(self, force=False):
        """Affiche ou cache la mini selon le mode et la présence en donjon."""
        r = load_json(REGLAGES_FILE)
        if not r.get("mini_mode"):
            return
        want = True
        if getattr(self, "_manual_hidden", False):
            want = False
        elif r.get("mini_autohide", False):
            with self._lock:
                mode = self._core.live().get("mode")
            want = mode in ("live", "done", "unknown")
        if want != self._mini_shown or force:
            try:
                (self._mini.show if want else self._mini.hide)()
                self._mini_shown = want
            except Exception:
                pass

    def watch(self):
        import time as _t
        _t.sleep(1.5)
        self._apply_mini_look()
        self._check_update()
        import threading
        threading.Thread(target=update_sublis, daemon=True).start()
        while True:
            _t.sleep(0.5)
            try:
                self._sync_mini()
            except Exception:
                pass


def _launch_outside_job(args):
    """Lance l'installateur pour qu'il survive à la fermeture de Chronoz.

    Le .exe (PyInstaller) place ses processus enfants dans un « job » Windows qui les tue
    quand Chronoz se ferme : c'est ce qui interrompait la mise à jour. On sort donc du job.
    """
    import subprocess
    DETACHED, NEW_GROUP, BREAKAWAY = 0x00000008, 0x00000200, 0x01000000
    # Environnement « propre » : sans ça, le Chronoz relancé après l'installation hérite des variables
    # PyInstaller de l'ancien et cherche python312.dll dans son dossier _MEI… déjà supprimé.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    try:
        subprocess.Popen(args, close_fds=True, env=env, creationflags=DETACHED | NEW_GROUP | BREAKAWAY)
        return
    except OSError:
        pass  # le job interdit d'en sortir : on passe par WMI (processus créé par Windows, hors du job)
    cmdline = subprocess.list2cmdline(args).replace("'", "''")
    ps = f"Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{{CommandLine='{cmdline}'}} | Out-Null"
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env,
                   creationflags=0x08000000, timeout=30, check=True)  # CREATE_NO_WINDOW


def _shape_form(form, opacity, size):
    """Redimensionne la fenêtre mini (pixels réels), arrondit ses coins et règle sa transparence."""
    import System.Drawing as D
    from System.Drawing.Drawing2D import GraphicsPath
    scale = form.DeviceDpi / 96.0
    try:  # la mini n'apparaît pas dans la barre des tâches (style "tool window", sans recréer la fenêtre)
        import ctypes
        hwnd = ctypes.c_void_p(form.Handle.ToInt64())
        u32 = ctypes.windll.user32
        ex = u32.GetWindowLongW(hwnd, -20)
        u32.SetWindowLongW(hwnd, -20, (ex | 0x80) & ~0x40000)
    except Exception:
        pass
    form.MinimumSize = D.Size(1, 1)
    w, h = size or (int(MINI_W * scale), int(110 * scale))
    form.Size = D.Size(w, h)
    form.ClientSize = D.Size(w, h)
    w, h = form.Width, form.Height
    r = int(16 * scale)
    path = GraphicsPath()
    path.AddArc(0, 0, r, r, 180, 90)
    path.AddArc(w - r - 1, 0, r, r, 270, 90)
    path.AddArc(w - r - 1, h - r - 1, r, r, 0, 90)
    path.AddArc(0, h - r - 1, r, r, 90, 90)
    path.CloseFigure()
    form.Region = D.Region(path)
    form.Opacity = float(opacity)


def run_webview():
    import webview
    if sys.platform == "win32":  # regroupe la fenêtre sous l'icône épinglée / du menu Démarrer
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Skiouw.Chronoz")
        except Exception:
            pass
    core = Core()
    api = Api(core)
    api._save(mini_mode=False)  # Chronoz s'ouvre toujours en grande fenêtre
    r = load_json(REGLAGES_FILE)
    win = webview.create_window("Chronoz", os.path.join(RES_DIR, "ui_speedrun.html"), js_api=api,
                                width=300, height=400, min_size=(260, 320),
                                on_top=r.get("on_top", True), frameless=True,
                                easy_drag=False, background_color=THEME_BG.get(r.get("theme"), "#241a12"))
    mw, mh = MINI_W, 110
    pos = r.get("mini_pos") or [None, None]
    mini = webview.create_window("Chronoz mini", os.path.join(RES_DIR, "ui_mini.html"), js_api=api,
                                 width=mw, height=mh, x=pos[0], y=pos[1], min_size=(20, 20), on_top=True, frameless=True, shadow=False,
                                 easy_drag=True, hidden=True, resizable=False, focus=False,
                                 background_color=THEME_BG.get(r.get("theme"), "#241a12"))
    api._window, api._mini = win, mini

    def on_moved(x, y):
        api._save(mini_pos=[int(x), int(y)])
    try:
        mini.events.moved += on_moved
    except Exception:
        pass

    try:  # fermeture par la barre des tâches / Alt+F4 : on ferme tout (mini + icône de notification)
        win.events.closed += lambda: api.close()
    except Exception:
        pass

    webview.start(api.watch, icon=os.path.join(RES_DIR, "chronoz.ico"))
    os._exit(0)


# ---------------------------------------------------------------- interface (secours, Tkinter)
BG, LINE, TXT, DIM = "#000000", "#262626", "#ffffff", "#a3a3a3"
GREEN, RED, BLUE, GOLD = "#4ade80", "#f87171", "#1e3a5f", "#facc15"


def run_gui():
    import tkinter as tk
    from tkinter import ttk

    migrate_runs()
    log_path = find_log()
    try:
        with open(os.path.join(APP_DIR, "log_utilise.txt"), "w", encoding="utf-8") as f:
            f.write(log_path + "\n")
    except OSError:
        pass

    donjons = load_json(DONJONS_FILE)
    for k, v in load_json(DONJONS_PERSO_FILE).items():  # {"1234": "Nom"} ou {"1234": {"nom":..,"palier":..,"type":..}}
        donjons[str(k)] = v if isinstance(v, dict) else {"nom": v, "palier": 0, "type": "Classique"}
    tracker = Tracker(donjons, load_json(APPRIS_FILE))
    tracker.load_history()
    follower = LogFollower(log_path, tracker)
    follower.prime()

    root = tk.Tk()
    root.title("Chronoz")
    root.geometry("360x560")
    root.minsize(320, 480)
    root.configure(bg=BG)
    root.attributes("-topmost", True)
    F = "Segoe UI"

    style = ttk.Style()
    style.theme_use("clam")
    style.configure("TCombobox", fieldbackground="#171717", background="#171717", foreground=TXT,
                    arrowcolor=TXT, bordercolor=LINE)
    style.map("TCombobox", fieldbackground=[("readonly", "#171717")], foreground=[("readonly", TXT)])
    root.option_add("*TCombobox*Listbox.background", "#171717")
    root.option_add("*TCombobox*Listbox.foreground", TXT)

    # --- onglets
    tabs = tk.Frame(root, bg=BG)
    tabs.pack(fill="x")
    live_f = tk.Frame(root, bg=BG)
    list_f = tk.Frame(root, bg=BG)
    tab_btns = {}

    def show(which):
        for f in (live_f, list_f):
            f.pack_forget()
        (live_f if which == "live" else list_f).pack(fill="both", expand=True)
        for k, b in tab_btns.items():
            b.configure(fg=TXT if k == which else DIM, bg="#171717" if k == which else BG)
        if which == "list":
            refresh_list()

    for key, label in (("live", "Chrono"), ("list", "Donjons")):
        b = tk.Button(tabs, text=label, relief="flat", bd=0, font=(F, 10, "bold"), padx=14, pady=6,
                      activebackground="#171717", activeforeground=TXT, command=lambda k=key: show(k))
        b.pack(side="left")
        tab_btns[key] = b
    top_var = tk.BooleanVar(value=True)
    tk.Checkbutton(tabs, text="Premier plan", variable=top_var, bg=BG, fg=DIM, selectcolor=BG,
                   activebackground=BG, activeforeground=TXT, font=(F, 8),
                   command=lambda: root.attributes("-topmost", top_var.get())).pack(side="right", padx=6)

    # --- vue Chrono
    title = tk.Label(live_f, text="", bg=BG, fg=TXT, font=(F, 14, "bold"), wraplength=330)
    title.pack(pady=(10, 0))
    sub = tk.Label(live_f, text="", bg=BG, fg=DIM, font=(F, 9))
    sub.pack()
    tk.Frame(live_f, bg=LINE, height=1).pack(fill="x", pady=(8, 0))
    splits_f = tk.Frame(live_f, bg=BG)
    splits_f.pack(fill="x")
    chrono = tk.Label(live_f, text="0:00", bg=BG, fg=TXT, font=(F, 46, "bold"), anchor="e")
    chrono.pack(fill="x", padx=14, pady=(6, 0))
    state_lbl = tk.Label(live_f, text="", bg=BG, fg=DIM, font=(F, 9), anchor="e")
    state_lbl.pack(fill="x", padx=14)
    stats_f = tk.Frame(live_f, bg=BG)
    stats_f.pack(fill="x", padx=14, pady=(8, 0))
    stat_vals = {}
    for key in ("Record personnel", "Meilleur possible", "Moyenne"):
        row = tk.Frame(stats_f, bg=BG)
        row.pack(fill="x", pady=1)
        tk.Label(row, text=key, bg=BG, fg=DIM, font=(F, 10)).pack(side="left")
        v = tk.Label(row, text="—", bg=BG, fg=TXT, font=(F, 10))
        v.pack(side="right")
        stat_vals[key] = v
    status = tk.Label(live_f, text="", bg=BG, fg="#737373", font=(F, 8), anchor="w", justify="left", wraplength=330)
    status.pack(side="bottom", fill="x", padx=10, pady=6)
    tk.Frame(live_f, bg=LINE, height=1).pack(side="bottom", fill="x")

    # --- vue Donjons (palier -> type -> donjon)
    flt = tk.Frame(list_f, bg=BG)
    flt.pack(fill="x", padx=10, pady=(10, 6))
    pal_var = tk.StringVar(value="Tous les paliers")
    typ_var = tk.StringVar(value="Tous les types")
    pal_cb = ttk.Combobox(flt, textvariable=pal_var, state="readonly", width=16,
                          values=["Tous les paliers"] + [f"Palier {p}" for p in PALIERS] + ["Sans palier"])
    typ_cb = ttk.Combobox(flt, textvariable=typ_var, state="readonly", width=14,
                          values=["Tous les types"] + TYPES)
    pal_cb.pack(side="left")
    typ_cb.pack(side="right")
    only_done = tk.BooleanVar(value=False)
    tk.Checkbutton(list_f, text="Seulement les donjons déjà faits", variable=only_done, bg=BG, fg=DIM,
                   selectcolor=BG, activebackground=BG, font=(F, 9), command=lambda: refresh_list()).pack(anchor="w", padx=8)
    lb = tk.Listbox(list_f, bg="#0a0a0a", fg=TXT, selectbackground=BLUE, highlightthickness=0, bd=0,
                    font=(F, 10), activestyle="none", height=10)
    lb.pack(fill="both", expand=True, padx=10, pady=4)
    detail = tk.Label(list_f, text="Choisis un donjon", bg=BG, fg=DIM, font=(F, 9), justify="left", anchor="w", wraplength=330)
    detail.pack(fill="x", padx=10, pady=(2, 10))
    shown = []

    def all_dungeons():
        seen = {}
        for w, m in donjons.items():
            seen.setdefault(m["nom"], m)
        return seen

    def refresh_list(*_):
        lb.delete(0, "end")
        shown.clear()
        p, ty = pal_var.get(), typ_var.get()
        items = []
        for name, m in all_dungeons().items():
            pal = m.get("palier") or 0
            if p.startswith("Palier") and pal != int(p.split()[1]):
                continue
            if p == "Sans palier" and pal:
                continue
            if ty != "Tous les types" and m.get("type") != ty:
                continue
            best = tracker.best(name)
            if only_done.get() and not best:
                continue
            items.append((pal or 999, name, best))
        for pal, name, best in sorted(items):
            lb.insert("end", f"{'★ ' if best else '   '}{name}" + (f"   {fmt(best['combat'])}" if best else ""))
            shown.append(name)
        detail.configure(text=f"{len(shown)} donjon(s)")

    def on_select(_):
        sel = lb.curselection()
        if not sel:
            return
        name = shown[sel[0]]
        m = all_dungeons()[name]
        runs = tracker.history.get(name, [])
        lines = [f"{name} — palier {m.get('palier') or '?'} · {m.get('type')}"]
        if runs:
            best = tracker.best(name)
            avg = sum(r["combat"] for r in runs) / len(runs)
            lines.append(f"Record {fmt(best['combat'])} · Moyenne {fmt(avg)} · {len(runs)} run(s)")
            for r in runs[-5:][::-1]:
                lines.append(f"  {r['date']:%d/%m %H:%M}   {fmt(r['combat'])}   ({len(r['splits'])} combats)"
                             + ("  ★" if r is best else ""))
        else:
            lines.append("Pas encore de run.")
        detail.configure(text="\n".join(lines), fg=TXT)

    lb.bind("<<ListboxSelect>>", on_select)
    pal_cb.bind("<<ComboboxSelected>>", refresh_list)
    typ_cb.bind("<<ComboboxSelected>>", refresh_list)

    # --- rendu de la vue Chrono
    split_rows = []
    last_done = {"name": None, "entry": None}

    def on_run(name, entry):
        last_done["name"], last_done["entry"] = name, entry
    tracker.on_run = on_run

    def draw_splits(rows):
        for w in split_rows:
            w.destroy()
        split_rows.clear()
        for label, delta, cum, highlight in rows[-6:]:
            r = tk.Frame(splits_f, bg=BLUE if highlight else BG)
            r.pack(fill="x")
            split_rows.append(r)
            tk.Label(r, text=label, bg=r["bg"], fg=TXT, font=(F, 10)).pack(side="left", padx=14, pady=3)
            tk.Label(r, text=cum, bg=r["bg"], fg=TXT, font=(F, 10), width=6, anchor="e").pack(side="right", padx=(0, 14))
            if delta is not None:
                tk.Label(r, text=fmt_delta(delta), bg=r["bg"], fg=GREEN if delta < 0 else RED,
                         font=(F, 10)).pack(side="right", padx=8)

    sig_cache = {"key": None}

    def render():
        now = datetime.now()
        run = tracker.cur
        w = tracker.guess()
        meta = donjons.get(w) if w else None
        in_unknown_dj = run is not None and w is None and not tracker.nation and bool(run.splits or run.fight_start)
        if meta:
            name = meta["nom"]
        elif last_done["entry"] and run and not run.splits and not run.fight_start:
            name = last_done["name"]  # on vient de sortir : on garde le dernier run affiché
        else:
            name = None

        if meta and run:
            best = tracker.best(name)
            rec = best["splits"] if best else []
            cum, rows = 0.0, []
            for i, s in enumerate(run.splits):
                cum += s
                rc = sum(rec[:i + 1]) if i < len(rec) else None
                rows.append((f"Combat {i + 1}", (cum - rc) if rc is not None else None, fmt(cum), False))
            if run.fight_start:
                rows.append((f"Combat {len(run.splits) + 1}", None, "…", True))
            live = run.live_combat(now)
            nxt = sum(rec[:len(run.splits) + 1]) if rec else None
            colour = TXT if nxt is None else (GREEN if live <= nxt else RED)
            title.configure(text=name)
            n = len(tracker.history.get(name, [])) + 1
            sub.configure(text=f"Run n°{n} · palier {meta.get('palier') or '?'} · {meta.get('type')}")
            chrono.configure(text=fmt(live, tenths=True), fg=colour)
            state_lbl.configure(text="EN COMBAT" if run.fight_start else "hors combat (chrono en pause)",
                                fg=GOLD if run.fight_start else DIM)
            key = (name, len(run.splits), bool(run.fight_start))
            if sig_cache["key"] != key:
                sig_cache["key"] = key
                draw_splits(rows)
            show_stats(name, best)
        elif name and last_done["entry"]:
            e = last_done["entry"]
            title.configure(text=name)
            sub.configure(text="Run terminé" + ("  ★ NOUVEAU RECORD" if e["record"] else ""))
            chrono.configure(text=fmt(e["combat"], tenths=True), fg=GOLD if e["record"] else TXT)
            state_lbl.configure(text=f"{len(e['splits'])} combats · {fmt(e['total'])} au total", fg=DIM)
            key = ("done", name, e["date"])
            if sig_cache["key"] != key:
                sig_cache["key"] = key
                cum, rows = 0.0, []
                for i, s in enumerate(e["splits"]):
                    cum += s
                    rows.append((f"Combat {i + 1}", None, fmt(cum), False))
                draw_splits(rows)
            show_stats(name, tracker.best(name))
        else:
            title.configure(text="Donjon en cours…" if in_unknown_dj else "Hors donjon")
            sub.configure(text="Nom affiché à la sortie (première fois)" if in_unknown_dj
                          else "Entre dans un donjon pour lancer le chrono")
            live = run.live_combat(now) if (run and in_unknown_dj) else 0
            chrono.configure(text=fmt(live, tenths=True), fg=TXT if in_unknown_dj else "#404040")
            state_lbl.configure(text="EN COMBAT" if run and run.fight_start and in_unknown_dj else "", fg=GOLD)
            if sig_cache["key"] != "idle":
                sig_cache["key"] = "idle"
                draw_splits([])
            for v in stat_vals.values():
                v.configure(text="—")

    def show_stats(name, best):
        runs = tracker.history.get(name, [])
        stat_vals["Record personnel"].configure(text=fmt(best["combat"]) if best else "—")
        if runs:
            n = max(len(r["splits"]) for r in runs)
            sob = 0.0
            for i in range(n):
                vals = [r["splits"][i] for r in runs if len(r["splits"]) > i]
                sob += min(vals)
            stat_vals["Meilleur possible"].configure(text=fmt(sob))
            stat_vals["Moyenne"].configure(text=f"{fmt(sum(r['combat'] for r in runs) / len(runs))} ({len(runs)} runs)")
        else:
            stat_vals["Meilleur possible"].configure(text="—")
            stat_vals["Moyenne"].configure(text="—")

    def tick():
        try:
            follower.poll()
            if not os.path.exists(log_path):
                status.configure(text="⚠ wakfu.log introuvable — voir LISEZMOI (chemin_log.txt)")
            else:
                age = time.time() - os.path.getmtime(log_path)
                status.configure(text=("⚠ log inactif depuis " + fmt(age) + " — " if age > 3600 else "Log OK — ") + log_path)
            render()
        except Exception as e:  # l'overlay ne doit jamais planter
            status.configure(text=f"Erreur : {e}")
        root.after(100, tick)

    show("live")
    tick()
    root.mainloop()


if __name__ == "__main__":
    try:
        import webview  # noqa: F401  (pywebview)
    except ImportError:
        run_gui()
    else:
        run_webview()
