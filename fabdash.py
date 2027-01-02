#!/usr/bin/env python3
"""fab-dash : tableau de bord web pour une machine d'IA locale (GPU NVIDIA, llama-swap, services Docker Compose).

Un seul fichier, bibliothèque standard uniquement (Python 3.9+). Inspiré de RigUp (MIT) : https://github.com/guscanales/rigup
Licence : GPL-3.0-or-later. https://github.com/Vidub2001/Fab-Dash

Vue d'ensemble
--------------
fab-dash est un petit serveur web : il sert la page index.html, et répond à quelques routes /api/* en JSON.
La page interroge ces routes en boucle (toutes les secondes pour les métriques, toutes les 4 s pour l'état)
et envoie des POST quand on clique sur un bouton.

Le fichier est organisé en blocs, de haut en bas :
  1. configuration      valeurs par défaut, lecture de config.json, contrôles de cohérence ;
  2. utilitaires        lancer une commande, faire une requête HTTP, parler à llama-swap ;
  3. tâches             une seule action longue à la fois (charger un modèle, démarrer un service…),
                        exécutée dans un thread, annulable, avec un journal en mémoire ;
  4. GPU / métriques    nvidia-smi, /proc (CPU, RAM, disques, swap), échantillonnage à 1 Hz ;
  5. llama-swap         liste des modèles, modèle chargé, lecture de config.yaml ;
  6. services           état et pilotage des projets docker compose (ComfyUI…), services à moteurs ;
  7. actions            ce que font les boutons (charger, bench, démarrer, arrêter, libérer) ;
  8. état               le « snapshot » envoyé à la page (/api/state) ;
  9. mises à jour       onglet Updates : images Docker, dépôts git, paquets npm ;
 10. HTTP               le serveur lui-même : routes, sécurité, réponses ;
 11. main               démarrage des threads de fond et du serveur.

Principes
---------
- Rien n'est stocké dans une base : l'état est relu à la demande (avec de petits caches de quelques
  secondes), seuls quelques fichiers JSON sont gardés dans data/ (bench, dernier modèle, mises à jour).
- Aucune donnée venant du navigateur n'atteint un shell : les commandes sont des listes d'arguments fixes.
- Le serveur est « multi-thread » : chaque requête HTTP a son thread ; les actions longues ont le leur.

Configuration : config.json (voir config.example.json) + variables d'environnement
  DASH_PASSWORD   mot de passe (auth HTTP Basic, n'importe quel nom d'utilisateur)
  LLAMA_SWAP_KEY  clé API de llama-swap si elle est activée
  DASH_CONFIG     chemin de config.json (défaut : à côté du script)
  DASH_ALLOW_OPEN=1  autorise l'écoute hors loopback sans mot de passe (déconseillé)
  DASH_SETTINGS_PASSWORD  mot de passe exigé pour enregistrer dans l'onglet Paramètres
  DASH_SETTINGS_OPEN=1    enregistrer dans l'onglet Paramètres sans mot de passe
"""
import base64, hmac, json, os, pwd, re, shutil, signal, subprocess, sys, threading, time
import urllib.error, urllib.parse, urllib.request
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# ================================================================ 1. configuration
# HERE : dossier du script (index.html et config.json sont à côté).
# DEFAULTS : configuration utilisée quand config.json ne précise rien. config.json n'a donc besoin de
# contenir que ce qui change (dossiers des services, disques, onglets…).
HERE = Path(__file__).resolve().parent

# Traduction (français par défaut) : _("texte français", args…) cherche le texte dans locales/<langue>.json
# (section "server") et remplace {0}, {1}… par les arguments. Langue : clé "lang" de config.json (fr, en, es).
LANGS = ("fr", "en", "es")
_CATALOGS = {}


def _catalog(lang):
    if lang not in _CATALOGS:
        try:
            _CATALOGS[lang] = json.loads((HERE / "locales" / f"{lang}.json").read_text()).get("server", {})
        except (OSError, ValueError):
            _CATALOGS[lang] = {}
    return _CATALOGS[lang]


def _(msg, *args):
    lang = (globals().get("CFG") or {}).get("lang", "fr")
    text = msg if lang == "fr" else _catalog(lang).get(msg, msg)
    return text.format(*args) if args else text


DEFAULTS = {
    "title": "",                         # nom affiché en haut à gauche et dans l'onglet du navigateur ("" = nom de la machine)
    "subtitle": "",                      # sous-titre sous le nom (présentation Néon) ; "" = aucun
    "bind": "127.0.0.1",
    "port": 8095,
    "data_dir": str(HERE / "data"),
    "llama_swap": {
        "url": "http://127.0.0.1:8080",
        "config": "~/docker/llama-swap-config/config.yaml",
        "container": "llama-swap",
        "dir": "~/docker/llama-swap",   # dossier du docker-compose.yml (bouton Démarrer quand llama-swap est arrêté)
        "order": 0,                     # place de la case llama-swap dans le bloc Services (0 = première)
    },
    "services": [],                     # services docker compose pilotables (onglet Paramètres)
    "disks": ["/"],
    "links": [],
    # onglets intégrés (iframe) : id, name, port + path (sur l'hôte du navigateur) ou url complète
    "tabs": [{"id": "llama-swap", "name": "llama-swap", "port": 8080, "path": "/ui/"}],
    "lang": "fr",                        # langue de l'interface et des messages : fr, en ou es
    # Bench : réponse longue (comme les mesures de la doc, ~1 500 mots), plusieurs essais dont le premier sert
    # d'échauffement ; seul le dernier compte. llama-swap peut imposer son propre max_tokens par modèle.
    "bench_prompt": "",                  # vide = texte par défaut dans la langue choisie
    "bench_max_tokens": 2000,
    "bench_runs": 2,
    # Modèles annexes (embeddings, audio…) : motifs cherchés dans l'id, sans casse. Affichés à part,
    # sans boutons, et jamais retenus comme « dernier modèle ».
    "aux_models": ["embed", "bge", "whisper", "rerank", "tts", "higgs"],
    # Onglet Disques : analyse nocturne de l'espace disque (volumes de « disks », dossiers, modèles, Docker)
    "disk_scan": {
        "enabled": True,
        "hour": 3,                       # heure de l'analyse (0-23)
        "alert": 85,                     # seuil d'alerte en % d'occupation d'un volume
        "top_dirs": ["~"],               # dossiers dont on mesure chaque sous-dossier
        "model_dirs": [],                # [{"path": "~/models", "label": "llama.cpp", "orphans": true}]
        "ref_files": [],                 # fichiers de configuration où les modèles sont cités, en plus des automatiques
        "min_mb": 100,                   # taille minimale d'un fichier de modèle (Mo)
        "docker": True,                  # analyser Docker (images, volumes, cache de build)
    },
}


# Fusion des réglages : on part d'une copie profonde de DEFAULTS (aller-retour JSON), puis chaque clé de
# config.json remplace la valeur par défaut. Exception : pour un dictionnaire (ex. "llama_swap"), on fusionne
# clé par clé, pour pouvoir ne changer que l'URL sans tout recopier.
CONFIG_FILE = Path(os.environ.get("DASH_CONFIG", HERE / "config.json"))


def merge_config(user):
    """DEFAULTS complétés par les réglages de l'utilisateur (dictionnaires fusionnés clé par clé)."""
    cfg = json.loads(json.dumps(DEFAULTS))
    for k, v in (user or {}).items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def read_user_config():
    """Contenu de config.json tel qu'écrit par l'utilisateur ({} s'il n'existe pas)."""
    return json.loads(CONFIG_FILE.read_text()) if CONFIG_FILE.exists() else {}


def load_config():
    return merge_config(read_user_config())


# Constantes globales calculées au démarrage. L'onglet Paramètres les recalcule après un enregistrement
# (apply_config) ; seuls bind, port et data_dir demandent un redémarrage.
CFG = load_config()
DATA = Path(CFG["data_dir"]).expanduser()
DATA.mkdir(parents=True, exist_ok=True)
PASSWORD = os.environ.get("DASH_PASSWORD", "")
LS_URL = CFG["llama_swap"]["url"].rstrip("/")
LS_KEY = os.environ.get("LLAMA_SWAP_KEY", "")


# Contrôle de cohérence de la liste des services : un id en double ou un « includes » vers un service
# inconnu ferait des actions imprévisibles. On préfère refuser de démarrer avec un message clair
# (visible dans « journalctl -u fab-dash »).
# PROFILE_RE : forme autorisée d'un nom de profil (« llm-strata ») : il sert de nom de fichier et de valeur
# écrite dans un .env, donc lettres, chiffres, point, tiret et souligné seulement.
PROFILE_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class ConfigError(ValueError):
    """Configuration invalide : message destiné à l'utilisateur (journal au démarrage, onglet Paramètres ensuite)."""


def check_services(services):
    """Refuse une config ambiguë : id manquant ou en double, « includes » vers un id inconnu, moteurs invalides."""
    ids = [s.get("id") for s in services]
    if not all(isinstance(i, str) and i for i in ids):
        raise ConfigError(_("config.json : chaque service doit avoir un « id » non vide"))
    if LS_SID in ids:
        raise ConfigError(_("config.json : l'id « {0} » est réservé à la ligne llama-swap du bloc Services", LS_SID))
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise ConfigError("config.json : id de service en double : " + ", ".join(dup))
    for s in services:
        bad = [i for i in s.get("includes", []) if i not in ids]
        if bad:
            raise ConfigError(_("config.json : le service « {0} » inclut un id inconnu : ", s['id']) + ", ".join(bad))
        be = s.get("build_env", {})
        if not isinstance(be, dict) or not all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k) and isinstance(v, str) for k, v in be.items()):
            raise ConfigError(_("config.json : service « {0} » : « build_env » doit être un objet {{NOM: valeur}}", s['id']))
        st = s.get("update_steps", [])
        if not isinstance(st, list) or not all(isinstance(x, str) for x in st):
            raise ConfigError(_("config.json : service « {0} » : « update_steps » doit être une liste de lignes de commande", s['id']))
        ur = s.get("update_repos", [])
        if not isinstance(ur, list) or not all(isinstance(x, str) and x and not x.startswith("/") and ".." not in x for x in ur):
            raise ConfigError(_("config.json : service « {0} » : « update_repos » doit être une liste de chemins relatifs à « dir »", s['id']))
        uh = s.get("update_hold", [])
        if not isinstance(uh, list) or not all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", x) for x in uh):
            raise ConfigError(_("config.json : service « {0} » : « update_hold » doit être une liste de noms de services compose", s['id']))
        if not isinstance(s.get("update_replace", False), bool):
            raise ConfigError(_("config.json : service « {0} » : « update_replace » doit valoir true ou false", s['id']))
        if "bench_model" in s and not (isinstance(s["bench_model"], str) and s["bench_model"]):
            raise ConfigError(_("config.json : service « {0} » : « bench_model » doit être le nom du modèle côté llama-swap (ex. \"strata\")", s['id']))
        if s.get("update_replace") and not st:
            raise ConfigError(_("config.json : service « {0} » : « update_replace » demande des « update_steps »", s['id']))
        check_engines(s, ids)
    return {s["id"]: s for s in services}


# Service à moteurs (CloudCLI) : liste "engines", chaque moteur ayant un id, un nom, un profil (fichier
# <profil>.env à côté du docker-compose.yml) et soit un service fab-dash (Strata, Maya…), soit un modèle
# llama-swap. Ses commandes de démarrage et ses liens sont calculés : start_cmd, stop_cmd et includes
# n'ont pas de sens ici et sont refusés.
def check_engines(s, ids):
    eng = s.get("engines")
    if eng is None:
        return
    where = _("config.json : service « {0} »", s['id'])
    if not isinstance(eng, list) or not eng:
        raise ConfigError(_("{0} : « engines » doit être une liste non vide", where))
    bad = [k for k in ("start_cmd", "stop_cmd", "includes") if k in s]
    if bad:
        raise ConfigError(_("{0} : « engines » est incompatible avec ", where) + ", ".join(bad))
    eids = []
    for e in eng:
        if not isinstance(e, dict) or not e.get("id") or not e.get("name"):
            raise ConfigError(_("{0} : chaque moteur doit avoir un « id » et un « name »", where))
        if not PROFILE_RE.match(str(e.get("profile", ""))):
            raise ConfigError(_("{0} : moteur « {1} » : « profile » manquant ou invalide", where, e['id']))
        if e.get("service"):
            if e["service"] not in ids or e["service"] == s["id"]:
                raise ConfigError(_("{0} : moteur « {1} » : service inconnu « {2} »", where, e['id'], e['service']))
        elif not e.get("model"):
            raise ConfigError(_("{0} : moteur « {1} » : il faut un « service » ou un « model » (llama-swap)", where, e['id']))
        eids.append(e["id"])
    dup = sorted({i for i in eids if eids.count(i) > 1})
    if dup:
        raise ConfigError(f"{where} : id de moteur en double : " + ", ".join(dup))


# LS_SID : identifiant réservé de la case « llama-swap » du bloc Services (ce n'est pas un vrai service compose).
# AUX_MODELS : expression régulière construite à partir de "aux_models" (ex. embed|bge|whisper…) qui repère
#   les modèles annexes ; re.escape protège les caractères spéciaux ; "(?!)" ne trouve jamais rien (liste vide).
# SERVICES : dictionnaire {id: service} pour retrouver un service par son identifiant.
LS_SID = "llama-swap"  # ligne « llama-swap » du bloc Services (pseudo-service, pilote le dernier modèle utilisé)
AUX_MODELS = re.compile("|".join(re.escape(p) for p in CFG["aux_models"]) or r"(?!)", re.I)  # modèles annexes
try:
    SERVICES = check_services(CFG["services"])
except ConfigError as _e:
    sys.exit(str(_e))
ERROR_TTL = 600  # une erreur d'action reste affichée 10 min au plus (ou jusqu'à « × »)


# ================================================================ 1 bis. onglet Paramètres
# La page lit config.json (GET /api/config), le modifie et le renvoie (POST /api/config). Avant d'écrire, tout est
# vérifié (types, services, moteurs) ; la version précédente est gardée dans config.json.bak-ui ; puis les
# constantes globales sont recalculées : la nouvelle configuration s'applique sans redémarrer le service.
# Enregistrer exige par défaut le mot de passe DASH_SETTINGS_PASSWORD (.env) : un service peut déclarer des commandes
# (start_cmd, stop_cmd, update_steps) exécutées par un compte du groupe docker, c'est-à-dire avec un accès équivalent
# à root. DASH_SETTINGS_OPEN=1 désactive cette protection (réseau local de confiance).
SETTINGS_PASSWORD = os.environ.get("DASH_SETTINGS_PASSWORD", "")
SETTINGS_OPEN = os.environ.get("DASH_SETTINGS_OPEN", "") == "1"
RESTART_KEYS = ("bind", "port", "data_dir")  # lus une seule fois au démarrage
KNOWN_KEYS = set(DEFAULTS)


def bench_prompt():
    """Prompt du bench : celui de config.json, sinon le texte par défaut dans la langue choisie."""
    return CFG.get("bench_prompt") or _("Écris 1500 mots sur l'histoire de l'informatique.")


def _is_url(v):
    return isinstance(v, str) and re.match(r"^https?://[^\s]+$", v) is not None


def _port_ok(v):
    return isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 65535


def _cmd_ok(v):
    return isinstance(v, str) or (isinstance(v, list) and v and all(isinstance(x, str) for x in v))


def validate_user_config(user):
    """Vérifie un config.json proposé par la page ; renvoie la configuration complète ou lève ConfigError."""
    if not isinstance(user, dict):
        raise ConfigError(_("la configuration doit être un objet JSON"))
    unknown = sorted(set(user) - KNOWN_KEYS)
    if unknown:
        raise ConfigError(_("clé(s) inconnue(s) : ") + ", ".join(unknown))
    cfg = merge_config(user)
    for k in ("title", "subtitle"):
        if not isinstance(cfg[k], str) or len(cfg[k]) > 60:
            raise ConfigError(_("« {0} » doit être un texte de 60 caractères au plus", k))
    if not isinstance(cfg["bind"], str) or not cfg["bind"]:
        raise ConfigError(_("« bind » doit être une adresse (127.0.0.1, 0.0.0.0…)"))
    if not _port_ok(cfg["port"]):
        raise ConfigError(_("« port » doit être un nombre entre 1 et 65535"))
    ls_ = cfg["llama_swap"]
    if not isinstance(ls_, dict) or not (ls_.get("url") == "" or _is_url(ls_.get("url"))):
        raise ConfigError(_("llama-swap : « url » doit commencer par http:// ou https://"))
    if not isinstance(ls_.get("order", 0), int) or isinstance(ls_.get("order"), bool) or ls_.get("order", 0) < 0:
        raise ConfigError(_("llama-swap : « order » doit être un entier positif ou nul (place de la case dans le bloc Services)"))
    for k in ("config", "container", "dir"):
        if not isinstance(ls_.get(k, ""), str):
            raise ConfigError(_("llama-swap : « {0} » doit être un texte", k))
    for d in cfg["disks"]:
        if not (isinstance(d, str) and d.startswith(("/", "~"))) and not (
                isinstance(d, dict) and isinstance(d.get("path"), str) and d["path"].startswith(("/", "~"))):
            raise ConfigError(_("disques : chaque entrée doit être un chemin absolu (/…) ou {path, label}"))
    ids = []
    for t in cfg["tabs"]:
        if not isinstance(t, dict) or not t.get("id") or not t.get("name"):
            raise ConfigError(_("onglets : chaque onglet doit avoir un « id » et un « name »"))
        if not (_is_url(t.get("url")) or _port_ok(t.get("port"))):
            raise ConfigError(_("onglet « {0} » : il faut un « port » (1-65535) ou une « url » complète", t['name']))
        ids.append(t["id"])
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise ConfigError("onglets : id en double : " + ", ".join(dup))
    for l in cfg["links"]:
        if not isinstance(l, dict) or not l.get("name"):
            raise ConfigError(_("liens : chaque lien doit avoir un « name »"))
    if not isinstance(cfg["aux_models"], list) or not all(isinstance(x, str) and x for x in cfg["aux_models"]):
        raise ConfigError(_("« aux_models » doit être une liste de motifs (textes)"))
    if not isinstance(cfg["bench_prompt"], str):
        raise ConfigError(_("« bench_prompt » ne doit pas être vide"))
    if cfg["lang"] not in LANGS:
        raise ConfigError(_("« lang » doit valoir fr, en ou es"))
    for k, lo, hi in (("bench_max_tokens", 16, 32768), ("bench_runs", 1, 10)):
        v = cfg[k]
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise ConfigError(_("« {0} » doit être un entier entre {1} et {2}", k, lo, hi))
    if not isinstance(cfg["services"], list):
        raise ConfigError(_("« services » doit être une liste"))
    for sv in cfg["services"]:
        if not isinstance(sv, dict):
            raise ConfigError(_("chaque service doit être un objet"))
        w = _("service « {0} »", sv.get('id') or '?')
        if not isinstance(sv.get("name"), str) or not sv["name"].strip():
            raise ConfigError(_("{0} : « name » manquant", w))
        if not isinstance(sv.get("dir"), str) or not sv["dir"].startswith(("/", "~")):
            raise ConfigError(_("{0} : « dir » doit être un chemin absolu (/…) ou commençant par ~", w))
        if "port" in sv and not _port_ok(sv["port"]):
            raise ConfigError(_("{0} : « port » doit être un nombre entre 1 et 65535", w))
        if "health" in sv and not _is_url(sv["health"]):
            raise ConfigError(_("{0} : « health » doit être une URL http(s)", w))
        for k in ("gpu", "update_replace", "web"):
            if k in sv and not isinstance(sv[k], bool):
                raise ConfigError(_("{0} : « {1} » doit valoir true ou false", w, k))
        if "start_timeout" in sv and not (isinstance(sv["start_timeout"], int) and 5 <= sv["start_timeout"] <= 7200):
            raise ConfigError(_("{0} : « start_timeout » doit être un nombre de secondes (5 à 7200)", w))
        for k in ("start_cmd", "stop_cmd"):
            if k in sv and not _cmd_ok(sv[k]):
                raise ConfigError(_("{0} : « {1} » doit être une commande (texte) ou une liste d'arguments", w, k))
        if "compose_service" in sv and not (isinstance(sv["compose_service"], str) and re.fullmatch(r"[A-Za-z0-9_.-]+", sv["compose_service"])):
            raise ConfigError(_("{0} : « compose_service » doit être un nom de service compose", w))
        if "compose_profiles" in sv and not (isinstance(sv["compose_profiles"], list) and all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", x) for x in sv["compose_profiles"])):
            raise ConfigError(_("{0} : « compose_profiles » doit être une liste de noms de profils", w))
        if "includes" in sv and not (isinstance(sv["includes"], list) and all(isinstance(x, str) for x in sv["includes"])):
            raise ConfigError(_("{0} : « includes » doit être une liste d'identifiants", w))
    for sv in cfg["services"]:
        vs = sv.get("variants")
        if vs is None:
            continue
        w = _("service « {0} »", sv.get('id') or '?')
        if not isinstance(vs, list) or not vs or any(k in sv for k in ("engines", "start_cmd", "stop_cmd", "compose_service")):
            raise ConfigError(_("{0} : « variants » doit être une liste non vide, sans engines, start_cmd, stop_cmd ni compose_service", w))
        vids = []
        for v in vs:
            if not (isinstance(v, dict) and v.get("id") and v.get("name") and isinstance(v.get("compose_service"), str)
                    and re.fullmatch(r"[A-Za-z0-9_.-]+", v["compose_service"])):
                raise ConfigError(_("{0} : chaque variante doit avoir un « id », un « name » et un « compose_service »", w))
            if "port" in v and not _port_ok(v["port"]):
                raise ConfigError(_("{0} : « port » doit être un nombre entre 1 et 65535", w))
            if "health" in v and not _is_url(v["health"]):
                raise ConfigError(_("{0} : « health » doit être une URL http(s)", w))
            for k in ("vision", "draft"):
                if k in v and not isinstance(v[k], bool):
                    raise ConfigError(_("{0} : « {1} » doit valoir true ou false", w, k))
            if v.get("ctx") not in (None, "") and not parse_ctx(v["ctx"]):
                raise ConfigError(_("{0} : « ctx » doit être un nombre de tokens (262144) ou une taille comme 256k", w))
            vids.append(v["id"])
        if len(set(vids)) != len(vids):
            raise ConfigError(_("{0} : id de variante en double", w))
    ds = cfg["disk_scan"]
    if not isinstance(ds, dict) or set(ds) - set(DEFAULTS["disk_scan"]):
        raise ConfigError(_("« disk_scan » : clé(s) inconnue(s) : ") + ", ".join(sorted(set(ds) - set(DEFAULTS["disk_scan"])) if isinstance(ds, dict) else ["?"]))
    for k in ("enabled", "docker"):
        if not isinstance(ds[k], bool):
            raise ConfigError(_("« disk_scan.{0} » doit valoir true ou false", k))
    for k, lo, hi in (("hour", 0, 23), ("alert", 50, 99), ("min_mb", 1, 100000)):
        if not isinstance(ds[k], int) or isinstance(ds[k], bool) or not lo <= ds[k] <= hi:
            raise ConfigError(_("« disk_scan.{0} » doit être un entier entre {1} et {2}", k, lo, hi))
    for k in ("top_dirs", "ref_files"):
        if not isinstance(ds[k], list) or not all(isinstance(x, str) and x.startswith(("/", "~")) for x in ds[k]):
            raise ConfigError(_("« disk_scan.{0} » doit être une liste de chemins absolus (/…) ou commençant par ~", k))
    if not isinstance(ds["model_dirs"], list) or not all(
            isinstance(m, dict) and isinstance(m.get("path"), str) and m["path"].startswith(("/", "~"))
            and isinstance(m.get("label", ""), str) and isinstance(m.get("orphans", True), bool) and not set(m) - {"path", "label", "orphans"}
            for m in ds["model_dirs"]):
        raise ConfigError(_("« disk_scan.model_dirs » : chaque entrée doit être {path, label, orphans} (path absolu, orphans true ou false)"))
    check_services(cfg["services"])
    re.compile("|".join(re.escape(x) for x in cfg["aux_models"]) or r"(?!)")
    return cfg


def apply_config(user):
    """Vérifie, enregistre (avec sauvegarde) et applique sans redémarrage. Renvoie les clés qui attendent un redémarrage."""
    global CFG, LS_URL, AUX_MODELS, SERVICES
    cfg = validate_user_config(user)
    services = check_services(cfg["services"])
    text = json.dumps(user, ensure_ascii=False, indent=2) + "\n"
    if CONFIG_FILE.exists():
        shutil.copy2(CONFIG_FILE, CONFIG_FILE.with_name(CONFIG_FILE.name + ".bak-ui"))
    tmp = CONFIG_FILE.with_name(CONFIG_FILE.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, CONFIG_FILE)  # écriture atomique : jamais de config.json à moitié écrit
    pending = [k for k in RESTART_KEYS if cfg[k] != CFG[k]]  # CFG garde les valeurs du démarrage pour ces clés
    new_cfg = dict(cfg)
    for k in RESTART_KEYS:  # bind, port, data_dir : valeurs actuelles gardées jusqu'au redémarrage
        new_cfg[k] = CFG[k]
    CFG, LS_URL, SERVICES = new_cfg, cfg["llama_swap"]["url"].rstrip("/"), services
    AUX_MODELS = re.compile("|".join(re.escape(x) for x in cfg["aux_models"]) or r"(?!)", re.I)
    Settings.pending = pending
    _cache.clear()
    return pending


class Settings:
    pending = []      # clés modifiées qui attendent un redémarrage du service
    fails = 0         # mots de passe faux consécutifs (ralentit les essais)


# Projets docker compose présents sur la machine (conteneurs lancés ou arrêtés), pour proposer de les ajouter
# comme services : nom du projet, dossier, services compose, ports publiés, et s'il est déjà déclaré.
def compose_projects():
    rc, out = run(["docker", "ps", "-aq"])
    if rc != 0:
        raise RuntimeError(out.strip()[-200:] or _("docker ps a échoué"))
    ids = out.split()
    if not ids:
        return []
    rc, out = run(["docker", "inspect", *ids], timeout=30)
    if rc != 0:
        raise RuntimeError(out.strip()[-200:] or _("docker inspect a échoué"))
    known = {str(Path(s["dir"]).expanduser().resolve()) for s in SERVICES.values()}
    known.add(str(Path(CFG["llama_swap"].get("dir", "~/docker/llama-swap")).expanduser().resolve()))
    proj = {}
    for c in json.loads(out):
        lab = (c.get("Config") or {}).get("Labels") or {}
        d = lab.get("com.docker.compose.project.working_dir")
        if not d:
            continue
        p = proj.setdefault(d, {"project": lab.get("com.docker.compose.project", Path(d).name), "dir": d,
                                "services": [], "containers": [], "ports": [], "running": False, "gpu": False})
        p["services"].append(lab.get("com.docker.compose.service", ""))
        p["containers"].append((c.get("Name") or "").lstrip("/"))
        p["running"] |= (c.get("State") or {}).get("Status") == "running"
        hc = c.get("HostConfig") or {}
        p["gpu"] |= any("gpu" in (cap or []) for r in (hc.get("DeviceRequests") or []) for cap in (r.get("Capabilities") or [[]]))
        for binds in (hc.get("PortBindings") or {}).values():
            for b in binds or []:
                if b.get("HostPort", "").isdigit():
                    p["ports"].append(int(b["HostPort"]))
    home = str(Path.home())
    res = []
    for d, p in sorted(proj.items(), key=lambda x: x[1]["project"]):
        p["ports"] = sorted(set(p["ports"]))
        p["services"] = sorted(set(p["services"]))
        p["known"] = str(Path(d).resolve()) in known
        p["dir_display"] = "~" + d[len(home):] if d.startswith(home + "/") else d
        res.append(p)
    return res


# ================================================================ 2. utilitaires
# run() lance une commande et renvoie (code de retour, sortie texte). Elle ne lève jamais d'exception
# « commande introuvable » ou « trop longue » : elle renvoie 127 ou 124, comme le ferait un shell.
#   - version simple : subprocess.run, qui attend la fin de la commande ;
#   - version « cancellable » (actions longues) : Popen + attente par tranches de 0,5 s, pour pouvoir
#     réagir au bouton « Annuler » ; start_new_session=True place la commande dans son propre groupe
#     de processus, afin de pouvoir tuer aussi ses enfants (docker compose lance d'autres programmes).
def run(cmd, cwd=None, timeout=15, cancellable=False):
    if not cancellable:
        try:
            r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
            return r.returncode, (r.stdout or "") + (r.stderr or "")
        except FileNotFoundError:
            return 127, _("commande introuvable : {0}", cmd[0])
        except subprocess.TimeoutExpired:
            return 124, _("délai dépassé : {0}", ' '.join(cmd[:3]))
    # Variante annulable (actions longues) : vérifie « Annuler » toutes les 0,5 s et tue
    # tout le groupe de processus (docker compose, scripts et leurs enfants).
    try:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             start_new_session=True)
    except FileNotFoundError:
        return 127, _("commande introuvable : {0}", cmd[0])
    deadline = time.time() + timeout
    while True:
        try:
            out, _err = p.communicate(timeout=0.5)
            return p.returncode, out or ""
        except subprocess.TimeoutExpired:
            if Task.cancel.is_set() or time.time() > deadline:
                kill_group(p)
                if Task.cancel.is_set():
                    raise Cancelled()
                return 124, _("délai dépassé : {0}", ' '.join(cmd[:3]))


# Arrêt d'un groupe de processus : d'abord poliment (SIGTERM, 5 s pour se terminer), puis de force (SIGKILL).
def kill_group(p):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(p.pid, sig)
        except ProcessLookupError:
            return
        try:
            p.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            continue


# Petit client HTTP basé sur urllib (pas de dépendance externe). Le corps est envoyé en JSON.
# Une erreur HTTP (404, 500…) n'est pas une exception : on renvoie son code et son texte, pour que l'appelant
# décide. Une erreur réseau (connexion refusée, délai) renvoie le code 0.
def http(url, method="GET", body=None, headers=None, timeout=5):
    """Retourne (status, texte). status 0 = erreur réseau (texte = message)."""
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"} if data else {}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return 0, str(e)


# Raccourci pour appeler llama-swap : ajoute l'URL de base et la clé API si elle est définie.
def ls(path, method="GET", body=None, timeout=5):
    if not LS_URL:  # llama-swap désactivé (url vide dans config.json)
        return 0, _("llama-swap désactivé")
    h = {"Authorization": f"Bearer {LS_KEY}"} if LS_KEY else {}
    return http(LS_URL + path, method, body, h, timeout)


# Conversion tolérante d'un texte en nombre (nvidia-smi affiche parfois « [N/A] ») : None si impossible.
def num(s, cast=float):
    try:
        return cast(str(s).strip())
    except ValueError:
        return None


# ================================================================ 3. tâches (actions longues)
# Une action (charger un modèle, démarrer un service…) peut durer plusieurs minutes. Elle tourne dans un
# thread à part pendant que la page continue d'afficher les métriques. Règle simple : une seule action
# à la fois (verrou Task.lock) ; une 2e demande reçoit « occupé ».
#
# Annulation : le bouton « Annuler » positionne Task.cancel (un threading.Event). Les fonctions longues
# vérifient régulièrement ce drapeau (check_cancel, wait_c, in_thread, run cancellable) et lèvent
# l'exception Cancelled, qui remonte jusqu'à start_task().
class Cancelled(Exception):
    def __init__(self):
        super().__init__(_("action annulée"))


# État partagé de l'action en cours, consulté par /api/state :
#   busy / target  nom de l'action et objet visé (ex. "chargement", "gemma-4-26b-a4b") ;
#   error          dernier message d'erreur (effacé après ERROR_TTL secondes ou par « × ») ;
#   log            journal des 300 derniers messages (deque = file qui jette les plus anciens) ;
#   bench          derniers débits mesurés par modèle ; last_model : dernier modèle principal utilisé.
class Task:
    lock = threading.Lock()
    busy = None
    target = None
    error = None
    error_at = 0.0
    cancel = threading.Event()
    log = deque(maxlen=300)
    bench = {}
    last_model = None
    variants = {}     # dernière variante lancée par service (menu des services à variantes)


# Point de contrôle : lève Cancelled si l'utilisateur a demandé l'annulation.
def check_cancel():
    if Task.cancel.is_set():
        raise Cancelled()


# Pause interruptible : Event.wait() rend la main dès que l'événement est positionné, sans attendre la fin.
def wait_c(seconds):
    """time.sleep interruptible par « Annuler »."""
    if Task.cancel.wait(seconds):
        raise Cancelled()


# Une requête HTTP bloquante (urllib) ne peut pas être interrompue. On la lance donc dans un thread
# secondaire et on attend sa fin par tranches de 0,5 s : si « Annuler » arrive, on abandonne l'attente
# (le thread secondaire finira seul, c'est un « daemon »). Le résultat ou l'exception est rapporté via box.
def in_thread(fn, *args):
    """Exécute un appel bloquant (requête HTTP longue) dans un thread et rend la main dès « Annuler »."""
    box = {}

    def target():
        try:
            box["v"] = fn(*args)
        except Exception as e:  # noqa: BLE001
            box["e"] = e

    t = threading.Thread(target=target, daemon=True)
    t.start()
    while t.is_alive():
        wait_c(0.5)
    if "e" in box:
        raise box["e"]
    return box["v"]


# Ajoute une ligne horodatée au journal des actions (onglet Journaux, source « actions »).
def say(msg):
    Task.log.append(f"{datetime.now():%H:%M:%S}  {msg}")


# Persistance minimale dans data/ : les mesures de bench et le dernier modèle survivent à un redémarrage.
def load_bench():
    try:
        Task.bench = json.loads((DATA / "bench.json").read_text())
    except Exception:  # noqa: BLE001
        Task.bench = {}


def save_bench():
    (DATA / "bench.json").write_text(json.dumps(Task.bench, indent=1))


def load_last_model():
    try:
        Task.last_model = json.loads((DATA / "last_model.json").read_text()).get("model")
    except Exception:  # noqa: BLE001
        Task.last_model = None


# Appelée à chaque chargement réussi, et aussi quand on voit un modèle chargé par un autre client
# (Open WebUI, CloudCLI…). Les modèles annexes (embeddings, audio) sont ignorés.
def remember_model(model):
    """Mémorise le dernier modèle principal utilisé (chargé ici ou par un autre client de llama-swap)."""
    if not model or model == Task.last_model or AUX_MODELS.search(model):
        return
    Task.last_model = model
    try:
        (DATA / "last_model.json").write_text(json.dumps({"model": model, "date": f"{datetime.now():%Y-%m-%d %H:%M}"}))
    except OSError:
        pass


# Lance une action dans un thread. acquire(blocking=False) prend le verrou seulement s'il est libre :
# sinon on renvoie False (la route HTTP répondra 409 « occupé »). Le verrou est relâché dans le
# « finally » du thread, quoi qu'il arrive (succès, erreur ou annulation).
def start_task(name, target, fn, *args):
    if not Task.lock.acquire(blocking=False):
        return False
    # Posé avant de lancer le thread : une 2e requête voit déjà le nom (plus de « occupé : None »).
    Task.busy, Task.target, Task.error = name, target, None
    Task.cancel.clear()

    # Corps du thread : exécute l'action, transforme les exceptions en message d'erreur affiché sur la page.
    def worker():
        try:
            fn(*args)
        except Cancelled:
            say(_("{0} : annulé", name))
            Task.error, Task.error_at = _("{0} annulé", name), time.time()
        except Exception as e:  # noqa: BLE001
            Task.error, Task.error_at = str(e), time.time()
            say(f"ERREUR : {e}")
        finally:
            Task.busy = Task.target = None
            Task.cancel.clear()
            Task.lock.release()

    threading.Thread(target=worker, daemon=True).start()
    return True


# ================================================================ 4. GPU et métriques
# Petit cache mémoire : {clé: (instant, valeur)}. Il évite de relancer docker ou nvidia-smi à chaque requête
# quand plusieurs navigateurs sont ouverts.
_cache = {}
_cache_locks = {}
_cache_guard = threading.Lock()


# Renvoie la valeur en cache si elle a moins de ttl secondes, sinon la recalcule avec fn().
# Un verrou par clé garantit qu'un seul thread recalcule une même valeur ; les autres attendent puis
# réutilisent son résultat (« double vérification » après avoir obtenu le verrou).
def cached(key, ttl, fn):
    """Cache à durée de vie ; verrou par clé : deux requêtes simultanées ne relancent pas la même commande."""
    t, v = _cache.get(key, (0, None))
    if time.time() - t <= ttl:
        return v
    with _cache_guard:
        lk = _cache_locks.setdefault(key, threading.Lock())
    with lk:
        t, v = _cache.get(key, (0, None))  # un autre thread vient peut-être de le calculer
        if time.time() - t > ttl:
            v = fn()
            _cache[key] = (time.time(), v)
        return v


# Correspondance identifiant complet de conteneur -> nom, pour afficher « llama-swap » plutôt qu'un PID.
def container_names():
    rc, out = run(["docker", "ps", "--no-trunc", "--format", "{{.ID}} {{.Names}}"])
    return dict(l.split(" ", 1) for l in out.splitlines() if " " in l) if rc == 0 else {}


# Retrouve le conteneur d'un processus : Docker place chaque conteneur dans un « cgroup » dont le chemin
# contient l'identifiant du conteneur (64 caractères hexadécimaux), lisible dans /proc/<pid>/cgroup.
def pid_container(pid, names):
    try:
        txt = Path(f"/proc/{pid}/cgroup").read_text()
    except Exception:  # noqa: BLE001
        return ""
    m = re.search(r"([0-9a-f]{64})", txt)
    return names.get(m.group(1), "") if m else ""


# Une ligne CSV par carte (--format=csv,noheader,nounits) : index, uuid, nom, VRAM utilisée/totale (Mo),
# charge (%), température (°C), puissance consommée et limite (W).
def read_gpu_stats():
    rc, out = run(["nvidia-smi", "--query-gpu=index,uuid,name,memory.used,memory.total,utilization.gpu,"
                   "temperature.gpu,power.draw,power.limit", "--format=csv,noheader,nounits"], timeout=5)
    if rc != 0:
        Metrics.driver = driver_mismatch(out)
        if Metrics.driver:
            return [], _("Pilote NVIDIA mis à jour mais pas encore chargé (« Driver/library version mismatch ») : redémarrez la machine.")
        return [], out.strip()[:200]
    Metrics.driver = None
    gpus = []
    for line in out.strip().splitlines():
        f = [x.strip() for x in line.split(",")]
        if len(f) < 9:
            continue
        gpus.append({"index": num(f[0], int), "uuid": f[1], "name": f[2], "used": num(f[3]), "total": num(f[4]),
                     "util": num(f[5]), "temp": num(f[6]), "power": num(f[7]), "limit": num(f[8])})
    return gpus, None


# Pilote NVIDIA mis à jour (apt) alors que l'ancien module est encore chargé dans le noyau : nvidia-smi répond
# « Driver/library version mismatch » jusqu'au prochain redémarrage. fab-dash l'affiche avec les deux versions et
# propose de redémarrer : bouton si le compte du service a le droit (sudo sans mot de passe pour
# « systemctl reboot » seulement), sinon la commande à lancer. Le droit n'est pas vérifié à l'avance (« sudo -l »
# demande un mot de passe dès que le compte a d'autres règles sudo sans NOPASSWD) : le bouton tente la commande, et
# un refus de sudo bascule l'affichage sur la commande à copier.
REBOOT_CMD = ["sudo", "-n", "/usr/bin/systemctl", "reboot"]
REBOOT_OK = None  # None : pas encore essayé ; False : sudo a refusé


def driver_mismatch(out):
    if "version mismatch" not in (out or ""):
        return None
    lib = re.search(r"NVML library version:\s*([\d.]+)", out)
    mod = ""
    try:
        m = re.search(r"Kernel Module.*?\s(\d+\.\d+(?:\.\d+)?)\s", Path("/proc/driver/nvidia/version").read_text())
        mod = m.group(1) if m else ""
    except OSError:
        pass
    return {"kind": "driver_mismatch", "module": mod, "library": lib.group(1) if lib else "",
            "can_reboot": REBOOT_OK is not False, "user": pwd.getpwuid(os.getuid()).pw_name}


# Processus qui utilisent chaque GPU (nvidia-smi --query-compute-apps), rattachés à leur carte par l'uuid.
def read_gpu_procs():
    """{index GPU: [processus]} (avec le nom du conteneur quand on le retrouve)."""
    s = Metrics.latest  # réutilise le dernier échantillon (évite un 2e appel nvidia-smi)
    stats = s["gpus"] if s and s["gpus"] and time.time() - s["t"] < 5 else read_gpu_stats()[0]
    by_uuid = {g["uuid"]: g["index"] for g in stats}
    res = {g["index"]: [] for g in stats}
    rc, out = run(["nvidia-smi", "--query-compute-apps=gpu_uuid,pid,used_memory,process_name",
                   "--format=csv,noheader,nounits"], timeout=5)
    if rc == 0 and out.strip():
        names = cached("containers", 5, container_names)
        for line in out.strip().splitlines():
            f = [x.strip() for x in line.split(",")]
            if len(f) < 4 or f[0] not in by_uuid:
                continue
            res[by_uuid[f[0]]].append({"pid": num(f[1], int), "mb": num(f[2]), "name": os.path.basename(f[3]),
                                       "container": pid_container(f[1], names)})
    return res


# Échantillons système. last_req : heure de la dernière requête /api/metrics (sert à s'arrêter quand plus
# personne ne regarde). latest : dernier échantillon complet. prev_cpu / prev_io : compteurs précédents,
# nécessaires pour calculer des pourcentages et des débits (on mesure toujours une différence entre deux
# lectures). hist : historique des 300 derniers échantillons, d'où viennent les courbes « 2 min ».
class Metrics:
    lock = threading.RLock()  # réentrant : metrics() le tient pendant take_sample()
    last_req = 0.0
    latest = None
    prev_cpu = None
    prev_io = None  # (instant, compteurs disques, compteurs swap) pour les débits
    hist = deque(maxlen=300)  # ~5 min à 1 Hz
    driver = None  # pilote NVIDIA mis à jour mais pas encore chargé (driver_mismatch)


# Charge CPU depuis /proc/stat : pour chaque cœur, le noyau donne des compteurs cumulés de temps
# (utilisateur, système, inactif…). Entre deux lectures, charge = 1 - (temps inactif / temps total).
# Les colonnes 4 et 5 (idle + iowait) comptent comme inactives. Première lecture : pas encore de différence.
def read_cpu():
    cur = {}
    try:
        for line in open("/proc/stat"):
            if line.startswith("cpu"):
                f = line.split()
                v = [int(x) for x in f[1:9]]
                cur[f[0]] = (v[3] + v[4], sum(v))
    except OSError:
        return 0.0, []
    prev, Metrics.prev_cpu = Metrics.prev_cpu, cur
    if not prev:
        return 0.0, []

    def pct(n):
        di, dt = cur[n][0] - prev.get(n, (0, 0))[0], cur[n][1] - prev.get(n, (0, 0))[1]
        return round(100 * (1 - di / dt), 1) if dt > 0 else 0.0

    cores = sorted((n for n in cur if n != "cpu"), key=lambda x: int(x[3:]))
    return pct("cpu"), [pct(n) for n in cores]


# RAM et swap depuis /proc/meminfo (valeurs en Kio, converties en Go). « Utilisée » = total - disponible,
# comme dans « free » : le cache disque, récupérable, n'est pas compté comme utilisé.
def read_mem():
    m = {}
    try:
        for line in open("/proc/meminfo"):
            k, v = line.split(":", 1)
            m[k] = int(v.split()[0]) / 1048576  # Go
    except OSError:
        return {}
    tot, avail = m.get("MemTotal", 0), m.get("MemAvailable", 0)
    return {"total": round(tot, 1), "used": round(tot - avail, 1),
            "swap_total": round(m.get("SwapTotal", 0), 1),
            "swap_used": round(m.get("SwapTotal", 0) - m.get("SwapFree", 0), 1)}


# Pour mesurer les débits d'un disque, il faut son nom de périphérique (ex. nvme1n1p1) : on part du numéro
# de périphérique du dossier surveillé (os.stat -> st_dev) et on lit son nom dans /sys/dev/block/<maj>:<min>.
def disk_devices():
    """Périphérique bloc de chaque disque surveillé (config « disks ») : chemin -> nom dans /proc/diskstats."""
    out = []
    for d in CFG["disks"]:
        path, label = (d["path"], d.get("label")) if isinstance(d, dict) else (d, None)
        try:
            st = os.stat(os.path.expanduser(path))
            ue = Path(f"/sys/dev/block/{os.major(st.st_dev)}:{os.minor(st.st_dev)}/uevent").read_text()
            dev = next(l.split("=", 1)[1] for l in ue.splitlines() if l.startswith("DEVNAME="))
        except (OSError, StopIteration):
            continue  # pas un disque local (montage réseau, tmpfs…)
        out.append({"path": path, "label": label or path, "dev": dev})
    return out


# /proc/diskstats donne, par périphérique, le nombre cumulé de secteurs lus (colonne 6) et écrits (colonne 10),
# un secteur valant 512 octets. /proc/vmstat donne les pages (4 Kio) relues depuis le swap (pswpin) et envoyées
# vers le swap (pswpout). Débit = différence avec la lecture précédente / temps écoulé, en Mo/s.
def read_io():
    """Débits disques (Mo/s, lecture/écriture) et swap (Mo/s, entrées/sorties) depuis l'échantillon précédent."""
    devs = cached("diskdevs", 300, disk_devices)
    now, cnt, sw = time.time(), {}, {}
    try:
        for line in open("/proc/diskstats"):
            f = line.split()
            if len(f) >= 10:
                cnt[f[2]] = (int(f[5]), int(f[9]))  # secteurs lus, secteurs écrits (512 o)
        for line in open("/proc/vmstat"):
            k, v = line.split()
            if k in ("pswpin", "pswpout"):
                sw[k] = int(v)  # pages (4 Kio)
    except (OSError, ValueError):
        return None
    prev, Metrics.prev_io = Metrics.prev_io, (now, cnt, sw)
    if not prev or now - prev[0] <= 0:
        return None
    dt, mb = now - prev[0], 1048576

    def rate(a, b, unit):
        return round(max(0, a - b) * unit / mb / dt, 2)

    disks = []
    for d in devs:
        c, p = cnt.get(d["dev"]), prev[1].get(d["dev"])
        if c and p:
            disks.append({**d, "read": rate(c[0], p[0], 512), "write": rate(c[1], p[1], 512)})
    return {"disks": disks,
            "swap_in": rate(sw.get("pswpin", 0), prev[2].get("pswpin", 0), 4096),
            "swap_out": rate(sw.get("pswpout", 0), prev[2].get("pswpout", 0), 4096)}


# Nom lisible du processeur (« AMD Ryzen 9 9900X ») : on retire les ®/™, la fréquence et les mots inutiles.
def cpu_model():
    try:
        name = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
    except (OSError, StopIteration):
        return ""
    name = re.sub(r"\((?:R|TM)\)", "", name)
    name = re.sub(r"\s+@.*$", "", name)
    name = re.sub(r"\b(?:\d+-Core|Processor|CPU)\b", "", name)
    return re.sub(r"\s+", " ", name).strip()


CPU_MODEL = cpu_model()


# Température CPU : capteur k10temp (AMD) ou coretemp (Intel) dans /sys/class/hwmon, en millidegrés.
def read_cpu_temp():
    for d in Path("/sys/class/hwmon").glob("hwmon*"):
        try:
            if (d / "name").read_text().strip() in ("k10temp", "coretemp"):
                return round(int((d / "temp1_input").read_text()) / 1000, 1)
        except (OSError, ValueError):
            pass
    return None


# Construit un échantillon complet et l'ajoute à l'historique. nvidia-smi et /proc/meminfo sont lus hors
# verrou (nvidia-smi peut être lent) ; la mesure CPU/disques, qui modifie prev_cpu/prev_io, est faite sous
# verrou pour que deux threads ne calculent pas une différence sur les mêmes compteurs.
# L'historique ne garde que l'essentiel (charge/VRAM/temp/puissance par GPU, CPU, RAM, débits) pour rester léger.
def take_sample():
    gpus, err = read_gpu_stats()  # hors verrou : un nvidia-smi lent ne bloque pas /api/metrics
    mem = read_mem()
    with Metrics.lock:
        cpu, cores = read_cpu()
        io = read_io()
        s = {"t": round(time.time(), 2), "gpus": gpus, "gpu_error": err, "gpu_fix": Metrics.driver, "cpu": cpu, "cores": cores,
             "cpu_model": CPU_MODEL, "cpu_temp": read_cpu_temp(), "load": [round(x, 2) for x in os.getloadavg()], "mem": mem,
             "io": io}
        Metrics.latest = s
        Metrics.hist.append({"t": s["t"], "g": [[g["util"], g["used"], g["temp"], g["power"]] for g in gpus],
                             "cpu": cpu, "ram": mem.get("used"),
                             "io": [[d["read"], d["write"]] for d in io["disks"]] if io else None,
                             "sw": [io["swap_in"], io["swap_out"]] if io else None})
        return s


# Thread de fond : un échantillon par seconde tant qu'une page a demandé des métriques dans les 30 dernières
# secondes. Sans visiteur, il ne fait rien (pas d'appel à nvidia-smi) et oublie les compteurs précédents,
# pour ne pas calculer un débit sur une très longue période au retour d'un visiteur.
def sampler():
    """Échantillonne à 1 Hz, mais seulement tant qu'un navigateur interroge (sinon aucun appel nvidia-smi)."""
    while True:
        t0 = time.time()
        if t0 - Metrics.last_req < 30:
            try:
                take_sample()
            except Exception:  # noqa: BLE001
                pass
        else:
            with Metrics.lock:
                Metrics.prev_cpu = Metrics.prev_io = None
        time.sleep(max(0.05, 1.0 - (time.time() - t0)))


# Réponse de /api/metrics : dernier échantillon + historique depuis « since » (le navigateur ne redemande que
# les nouveaux points). Si l'échantillonneur dormait, on amorce une mesure CPU, on attend 0,4 s (hors verrou,
# pour ne pas bloquer les autres requêtes) puis on prend un échantillon tout de suite.
def metrics(since):
    Metrics.last_req = time.time()
    stale = lambda: Metrics.latest is None or time.time() - Metrics.latest["t"] > 3  # noqa: E731
    if stale():
        with Metrics.lock:  # amorce la mesure CPU (référence /proc/stat) sous verrou…
            primed = stale()
            if primed:
                read_cpu()
        if primed:
            time.sleep(0.4)  # …puis attend hors verrou : les autres requêtes ne sont pas bloquées
            take_sample()
    procs = cached("gpuprocs", 3, read_gpu_procs)
    return {"now": Metrics.latest, "procs": procs,
            "hist": [h for h in list(Metrics.hist) if h["t"] > since]}


# ================================================================ 5. llama-swap
# Lecture approximative de config.yaml de llama-swap, sans bibliothèque YAML : on découpe le fichier en blocs
# par clé, et un bloc qui contient « cmd: » est un modèle. Dans sa ligne de commande llama-server, on cherche
# par expressions régulières le fichier (--model), le contexte (--ctx-size), le split (--tensor-split), les GPU
# forcés (CUDA_VISIBLE_DEVICES), la vision (--mmproj) et un modèle brouillon (--model-draft / --spec-).
def parse_ls_config(path):
    """Extraction best-effort (sans PyYAML) de ctx, split, fichier, etc. par modèle."""
    try:
        lines = Path(path).expanduser().read_text().splitlines()
    except Exception:  # noqa: BLE001
        return {}
    key_re = re.compile(r'^(\s*)(?:"([^"]+)"|\'([^\']+)\'|([A-Za-z0-9_.\-:/]+)):\s*(?:#.*)?$')
    out, cur, ind, block = {}, None, 0, []

    def flush():
        txt = "\n".join(block)
        if cur and re.search(r"^\s*cmd:", txt, re.M):
            def g(rx):
                m = re.search(rx, txt)
                return m.group(1) if m else None
            out[cur] = {
                "file": os.path.basename(g(r"(?:--model|-m)\s+(\S+)") or "") or None,
                "ctx": num(g(r"(?:--ctx-size|-c)\s+(\d+)"), int),
                "split": g(r"--tensor-split\s+(\S+)"),
                "cuda": g(r"CUDA_VISIBLE_DEVICES=(\S+)"),
                "vision": bool(re.search(r"--mmproj", txt)),
                "draft": bool(re.search(r"--model-draft|--spec-|-md\s", txt)),
            }

    for ln in lines:
        m = key_re.match(ln)
        if m:
            name = m.group(2) or m.group(3) or m.group(4)
            if name == "models" and not m.group(1):
                continue
            if cur is None or len(m.group(1)) <= ind:
                flush()
                cur, ind, block = name, len(m.group(1)), []
                continue
        block.append(ln)
    flush()
    return out


# Modèle « peer » : servi par un autre serveur que llama-swap relaie (peers: dans config.yaml), toujours
# « unloaded » pour llama-swap ; on ne peut ni le charger ni le mesurer depuis le bloc LLM.
def is_peer(m):
    return ((m.get("meta") or {}).get("llamaswap") or {}).get("type") == "peer"


# Liste des modèles pour le bloc LLM : /v1/models (tous les modèles déclarés) + /running (ceux qui sont chargés),
# enrichie avec les infos de config.yaml (cache 30 s), le dernier bench et le drapeau « annexe ».
def read_ls():
    info = {"ok": False, "error": None, "url": LS_URL, "models": []}
    if not LS_URL:
        return {**info, "disabled": True}
    st, txt = ls("/v1/models")
    if st != 200:
        info["error"] = _("llama-swap injoignable ({0})", st or txt[:80])
        return info
    try:
        data = json.loads(txt).get("data", [])
    except Exception:  # noqa: BLE001
        data = []
    running = set()
    st, txt = ls("/running")
    if st == 200:
        try:
            j = json.loads(txt)
            items = j.get("running", j) if isinstance(j, dict) else j
            for it in items or []:
                if isinstance(it, dict):
                    if it.get("state", "ready") not in ("stopped", "shutdown"):
                        running.add(it.get("model") or it.get("id"))
                elif isinstance(it, str):
                    running.add(it)
        except Exception:  # noqa: BLE001
            pass
    for mid in sorted(running):  # un modèle chargé par Open WebUI, CloudCLI… compte aussi
        remember_model(mid)
    conf = cached("lsconf", 30, lambda: parse_ls_config(CFG["llama_swap"]["config"]))
    for m in data:
        if is_peer(m):  # Strata, Maya… relayés par llama-swap (peers) : pas de carte, ils se pilotent comme services
            continue
        mid = m.get("id")
        c = conf.get(mid, {})
        info["models"].append({"id": mid, "name": m.get("name") or mid, "running": mid in running,
                               "bench": Task.bench.get(mid), "aux": bool(AUX_MODELS.search(mid or "")), **c})
    info["ok"] = True
    return info


# Utilisée pour valider une demande de chargement : on ne passe à llama-swap qu'un id qu'il connaît.
# None (et non liste vide) quand llama-swap ne répond pas, pour distinguer « injoignable » de « inconnu ».
def model_ids():
    """Liste des modèles, ou None si llama-swap est injoignable / répond mal (mise en cache 5 s)."""
    def fetch():
        st, txt = ls("/v1/models")
        if st != 200:
            return None
        try:
            return [m["id"] for m in json.loads(txt).get("data", []) if not is_peer(m)]
        except Exception:  # noqa: BLE001
            return None
    return cached("model_ids", 5, fetch)


# Déchargement : selon les versions de llama-swap, la route diffère ; on essaie les trois connues.
def ls_unload():
    for method, path in (("POST", "/api/models/unload"), ("POST", "/unload"), ("GET", "/unload")):
        st, _body = ls(path, method, timeout=60)
        if 200 <= st < 300:
            return True
    return False


# Identifiants des modèles actuellement chargés (la réponse de /running varie un peu selon les versions).
def ls_running():
    st, txt = ls("/running")
    try:
        j = json.loads(txt)
        items = j.get("running", j) if isinstance(j, dict) else j
        return [(i.get("model") if isinstance(i, dict) else i) for i in items or []]
    except Exception:  # noqa: BLE001
        return []


# ================================================================ 6. services (docker compose)
# État d'un service : « docker compose ps » dans son dossier. Selon la version de Compose, la sortie JSON est
# un tableau ou une ligne JSON par conteneur : on accepte les deux. Un seul conteneur en marche suffit.
# Variantes (champ "variants") : un même service fab-dash (une case) qui peut lancer l'un ou l'autre de plusieurs
# services compose d'un projet, choisi dans un menu (ex. Strata « Normal » ou « Inkling »). Chaque variante donne
# son id, son nom, son compose_service (et compose_profiles, health, port, note, bench_model si besoin). Une seule
# tourne à la fois : démarrer une autre variante arrête d'abord celle qui tourne.
def variants(s):
    return s.get("variants") or []


def resolve_variant(s, v):
    """Le service vu à travers une variante : les champs de la variante remplacent ceux du service."""
    base = {k: x for k, x in s.items() if k != "variants"}
    return {**base, **{k: x for k, x in v.items() if k not in ("id", "name")}, "variant": v["id"], "variant_name": v["name"]}


def running_variant(s):
    for v in variants(s):
        r = resolve_variant(s, v)
        if cached(f"svcv:{s['id']}:{v['id']}", 3, lambda r=r: compose_state(r)) == "running":
            return v
    return None


def variant_of(s, vid=None):
    """Variante demandée (vid), sinon celle qui tourne, sinon la dernière lancée, sinon la première."""
    vs = variants(s)
    if not vs:
        return s
    v = next((x for x in vs if x["id"] == vid), None) if vid else None
    v = v or running_variant(s) or next((x for x in vs if x["id"] == Task.variants.get(s["id"])), None) or vs[0]
    return resolve_variant(s, v)


def parse_ctx(x):
    """« 256k », « 32K », « 262144 » -> nombre de tokens (k = 1024), sinon None."""
    m = re.fullmatch(r"\s*(\d+)\s*([kK])?\s*", str(x or ""))
    return int(m.group(1)) * (1024 if m.group(2) else 1) if m else None


def variant_ctx(s, v):
    """Contexte d'une variante : champ « ctx » de la variante, sinon variable CONTEXT (ou CTX_SIZE, CTX)
    de son service dans le docker-compose (« docker compose config »), relue au plus toutes les 5 min."""
    r = resolve_variant(s, v)
    if r.get("ctx"):
        return parse_ctx(r["ctx"])
    def read():
        d = Path(r["dir"]).expanduser()
        if not d.exists() or not r.get("compose_service"):
            return None
        rc, out = run(compose_base(r) + ["config", "--format", "json"], cwd=d)
        try:
            env = json.loads(out[out.index("{"):])["services"][r["compose_service"]].get("environment") or {}
        except (ValueError, KeyError, TypeError):
            return None
        if isinstance(env, list):
            env = dict(e.split("=", 1) for e in env if "=" in e)
        return next((parse_ctx(env[k]) for k in ("CONTEXT", "CTX_SIZE", "CTX") if env.get(k)), None)
    return cached(f"vctx:{s['id']}:{v['id']}", 300, read)


def compose_base(svc):
    """« docker compose » avec les profils du service (compose_profiles), pour viser un service sous profil."""
    return ["docker", "compose"] + [a for p in svc.get("compose_profiles", []) for a in ("--profile", p)]


def compose_target(svc):
    """Service compose visé (compose_service), ou [] pour tout le projet."""
    return [svc["compose_service"]] if svc.get("compose_service") else []


def compose_state(svc):
    if variants(svc):
        states = [compose_state(resolve_variant(svc, v)) for v in variants(svc)]
        return "running" if "running" in states else next((x for x in states if x in ("absent", "erreur")), "stopped")
    d = Path(svc["dir"]).expanduser()
    if not d.exists():
        return "absent"
    rc, out = run(compose_base(svc) + ["ps", "--all", "--format", "json"], cwd=d)
    if rc != 0:
        return "erreur"
    txt, items = out.strip(), []
    try:
        if txt.startswith("["):
            items = json.loads(txt)
        else:
            items = [json.loads(l) for l in txt.splitlines() if l.strip().startswith("{")]
    except Exception:  # noqa: BLE001
        return "erreur"
    if svc.get("compose_service"):  # plusieurs services fab-dash dans un même projet compose (ex. Strata et Strata · Inkling)
        items = [i for i in items if i.get("Service") == svc["compose_service"]]
    return "running" if any(i.get("State") == "running" for i in items) else "stopped"


# Santé applicative : un service peut être « lancé » sans être « prêt » (Strata charge son modèle pendant
# 1 à 2 minutes). On interroge l'URL "health" ; si la réponse JSON contient "loaded", on s'y fie.
def service_health(svc):
    if variants(svc):
        return service_health(variant_of(svc))
    url = svc.get("health")
    if not url:
        return True
    st, txt = http(url, timeout=2)
    if not (0 < st < 500):
        return False
    try:
        j = json.loads(txt)
        if isinstance(j, dict) and "loaded" in j:
            return bool(j["loaded"])
    except Exception:  # noqa: BLE001
        pass
    return True


# Commande de démarrage/arrêt : celle de la config (start_cmd/stop_cmd) si elle existe, sinon docker compose.
def svc_cmd(svc, kind):
    if variants(svc):
        if kind == "start":
            return svc_cmd(variant_of(svc), "start")
        vs = [resolve_variant(svc, v) for v in variants(svc)]
        profiles = sorted({p for v in vs for p in v.get("compose_profiles", [])})
        return ["docker", "compose"] + [a for p in profiles for a in ("--profile", p)] + ["stop"] + [v["compose_service"] for v in vs]
    custom = svc.get(f"{kind}_cmd")
    if custom:
        return custom if isinstance(custom, list) else ["bash", "-lc", custom]
    # --force-recreate : un conteneur resté dans un état cassé (réseau détaché après un démarrage échoué,
    # « docker compose stop » puis « up -d » le réutilisant tel quel) est recréé à chaque démarrage ;
    # avec compose_target, seuls les services ciblés le sont. Volumes et fichiers ne sont pas touchés.
    return compose_base(svc) + (["up", "-d", "--force-recreate"] if kind == "start" else ["stop"]) + compose_target(svc)


# Exécute la commande dans le dossier du service, en mode annulable, et lève une erreur si elle échoue.
def svc_exec(svc, kind):
    rc, out = run(svc_cmd(svc, kind), cwd=Path(svc["dir"]).expanduser(), timeout=180, cancellable=True)
    say(_("{0} : {1} {2}", svc['name'], _("démarrage") if kind == 'start' else _("arrêt"), 'OK' if rc == 0 else _("ÉCHEC")))
    if rc != 0:
        raise RuntimeError(out.strip()[-300:])


# ---------------------------------------------------------------- 6 bis. CloudCLI : choix du moteur
# CloudCLI (Claude Code) peut parler à plusieurs moteurs : llama-swap, Strata, Maya, Xolotl. Chaque moteur a
# son fichier de profil (<dossier>/<profil>.env : URL, clé API, nom du modèle), et le .env du projet compose
# contient une seule ligne LLM_PROFILE=<profil> qui choisit lequel est chargé (env_file du compose).
# fab-dash ne lit et n'écrit que cette ligne : il n'ouvre jamais les fichiers de profil (ils contiennent les
# clés) ; il vérifie seulement qu'ils existent.
def engines(svc):
    return svc.get("engines") or []


def engine_by_id(svc, eid):
    return next((e for e in engines(svc) if e["id"] == eid), None)


# Profil actif : la ligne LLM_PROFILE du .env ; sans elle, le premier moteur de la liste (valeur par défaut
# du compose, « ${LLM_PROFILE:-llm-llamaswap} »).
def read_profile(svc):
    try:
        txt = (Path(svc["dir"]).expanduser() / ".env").read_text()
    except OSError:
        txt = ""
    m = re.search(r"^LLM_PROFILE=(.*)$", txt, re.M)
    return m.group(1).strip().strip("\"'") if m else engines(svc)[0]["profile"]


def current_profile(svc):
    return cached("prof:" + svc["id"], 3, lambda: read_profile(svc))


def current_engine(svc):
    """Moteur correspondant au profil actif, ou None si le profil n'est pas dans la liste."""
    p = current_profile(svc)
    return next((e for e in engines(svc) if e["profile"] == p), None)


# Écrit LLM_PROFILE dans le .env en gardant les autres lignes éventuelles. Écriture dans un fichier temporaire
# (droits 600) puis renommage : le .env n'est jamais à moitié écrit.
def write_profile(svc, profile):
    path = Path(svc["dir"]).expanduser() / ".env"
    try:
        lines = path.read_text().splitlines()
    except FileNotFoundError:
        lines = []
    lines = [l for l in lines if not l.startswith("LLM_PROFILE=")] + [f"LLM_PROFILE={profile}"]
    tmp = path.with_name(".env.fab-dash.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    if path.exists():
        os.chmod(tmp, path.stat().st_mode & 0o777)
    os.replace(tmp, path)
    _cache.pop("prof:" + svc["id"], None)


# Un service à moteurs n'occupe les GPU qu'à travers son moteur : il compte comme service GPU (arrêté par
# le mode exclusif) seulement si son moteur est un service (Strata, Maya, Xolotl). Branché sur llama-swap,
# il survit au chargement d'un modèle, comme n'importe quel client de llama-swap.
def svc_gpu(svc):
    if engines(svc):
        e = current_engine(svc)
        return bool(e and e.get("service"))
    return bool(svc.get("gpu"))


# Services liés : le moteur actif pour un service à moteurs, le champ "includes" sinon.
def svc_links(svc):
    if engines(svc):
        e = current_engine(svc)
        return [e["service"]] if e and e.get("service") else []
    return svc.get("includes", [])


# « Prêt » = le moteur répond : santé du service moteur, ou llama-swap joignable (il charge le modèle à la
# première requête).
def engine_health(svc):
    e = current_engine(svc)
    if not e:
        return False
    if e.get("service"):
        es = SERVICES[e["service"]]
        return (cached("svc:" + es["id"], 3, lambda: compose_state(es)) == "running"
                and cached("h:" + es["id"], 3, lambda: service_health(es)))
    return bool(cached("ls", 2, read_ls).get("ok"))


# ================================================================ 7. actions (boutons)
# Les fonctions act_* sont exécutées par start_task() dans un thread. Elles écrivent leur progression avec say()
# et signalent un échec en levant une exception (message affiché dans le bandeau d'erreur).
#
# free_gpu : libère les GPU avant de démarrer un service exclusif (décharge llama-swap, arrête les autres
# services GPU), en épargnant le service lui-même et les services qui lui sont liés (champ "includes").
def free_gpu(except_id=None):
    if ls_running():
        say(_("llama-swap : déchargement du modèle…"))
        say("llama-swap : " + (_("déchargé") if ls_unload() else _("déchargement non confirmé (API ?)")))
    # Services liés (champ "includes") : un service composite qui pilote aussi d'autres services
    # (ex. « CloudCLI + Strata ») ne doit pas arrêter ceux qu'il inclut, ni être arrêté par eux.
    keep = {except_id} if except_id else set()
    if except_id:
        keep |= set(svc_links(SERVICES[except_id]))
        keep |= {s["id"] for s in SERVICES.values() if except_id in svc_links(s)}
    stop_gpu_services(keep, _("arrêt pour libérer le GPU"))


def stop_gpu_services(keep, why):
    """Arrête les services GPU en marche (sauf `keep`) ; continue après un échec et signale tout à la fin."""
    failed = []
    for s in SERVICES.values():
        if svc_gpu(s) and s["id"] not in keep and compose_state(s) == "running":
            say(_("{0} : {1}…", s['name'], why))
            check_cancel()
            try:
                svc_exec(s, "stop")
            except Cancelled:
                raise
            except Exception:  # noqa: BLE001  (détail déjà dans le journal)
                failed.append(s["name"])
    if failed:
        raise RuntimeError(_("arrêt impossible : ") + ", ".join(failed) + _(" (GPU peut-être encore occupés)"))


# Chargement d'un modèle : en mode exclusif, on arrête d'abord les services GPU. Puis on appelle
# /upstream/<modèle>/health : llama-swap démarre alors le modèle et ne répond qu'une fois prêt (jusqu'à 15 min).
# On vérifie ensuite dans /running que le modèle est bien chargé. Si l'utilisateur annule, on décharge.
def act_load(model, exclusive):
    if exclusive:
        stop_gpu_services(set(), _("arrêt (GPU exclusif)"))
    say(_("Chargement de {0}… (peut prendre plusieurs minutes)", model))
    try:
        st, txt = in_thread(ls, f"/upstream/{urllib.parse.quote(model)}/health", "GET", None, 900)
    except Cancelled:
        say(_("{0} : chargement interrompu, déchargement…", model))
        ls_unload()
        raise
    ok = model in ls_running()
    say(f"{model} : " + (_("prêt") if ok else _("réponse HTTP {0} mais absent de /running", st)))
    if not ok:
        raise RuntimeError(_("{0} non chargé : ", model) + (txt[:200] if st == 0 else f"HTTP {st}"))
    remember_model(model)


# Conteneur llama-swap arrêté (docker compose stop, ou arrêt à la main) : « Démarrer » le relance avec
# docker compose up -d --force-recreate dans son dossier, puis attend que l'API réponde (2 min au plus). Aucun modèle n'est
# chargé : llama-swap les charge à la demande, comme après un reboot ; un second « Démarrer » recharge le
# dernier modèle utilisé.
def act_ls_up():
    d = Path(CFG["llama_swap"].get("dir", "~/docker/llama-swap")).expanduser()
    if not (d / "docker-compose.yml").exists() and not (d / "compose.yaml").exists():
        raise RuntimeError(_("pas de docker-compose.yml dans {0} (réglage llama_swap.dir de config.json)", d))
    say(_("llama-swap : démarrage du conteneur…"))
    rc, out = run(["docker", "compose", "up", "-d", "--force-recreate"], cwd=d, timeout=180, cancellable=True)
    if rc != 0:
        raise RuntimeError("docker compose up : " + (out.strip()[-200:] or f"code {rc}"))
    deadline = time.time() + 120
    while time.time() < deadline:
        wait_c(2)
        st, _body = ls("/v1/models")
        if st == 200:
            _cache.pop("ls", None)
            say(_("llama-swap : en marche (aucun modèle chargé, chargement à la demande)"))
            return
    raise RuntimeError(_("llama-swap ne répond pas 2 min après le démarrage du conteneur (voir l'onglet Journaux)"))


# Bouton Démarrer de la case llama-swap : relance le conteneur s'il est arrêté, sinon recharge le dernier
# modèle utilisé, après quelques vérifications.
def act_ls_start(exclusive):
    """Ligne llama-swap du bloc Services : relance le conteneur s'il ne répond pas, sinon recharge le dernier modèle."""
    st, _body = ls("/v1/models")
    if st != 200:
        return act_ls_up()
    model = Task.last_model
    if not model:
        raise RuntimeError(_("aucun modèle utilisé jusqu'ici : chargez-en un depuis le bloc LLM"))
    ids = model_ids()
    if ids is None:
        raise RuntimeError(_("llama-swap injoignable"))
    if model not in ids:
        raise RuntimeError(_("le dernier modèle ({0}) n'existe plus dans config.yaml", model))
    act_load(model, exclusive)


def act_unload():
    say(_("llama-swap : déchargement…"))
    if not ls_unload():
        raise RuntimeError(_("aucun endpoint de déchargement n'a répondu"))
    say(_("llama-swap : déchargé"))


# Démarrage d'un service : libération des GPU si besoin, commande de démarrage, puis attente (toutes les 3 s,
# interruptible) que le service réponde « prêt », dans la limite de start_timeout.
def act_svc_start(sid, exclusive, variant=None):
    s = SERVICES[sid]
    if exclusive and s.get("gpu"):  # un service sans GPU (ex. CloudCLI) ne libère rien : il a besoin de llama-swap
        free_gpu(except_id=sid)
    if variants(s):  # une seule variante à la fois : on arrête celle qui tourne si on en lance une autre
        cur, s = running_variant(s), variant_of(s, variant)
        if cur and cur["id"] != s["variant"]:
            say(_("{0} : arrêt de la variante {1}…", s['name'], cur['name']))
            svc_exec(resolve_variant(SERVICES[sid], cur), "stop")
        Task.variants[sid] = s["variant"]
        _cache.clear()
    say(_("{0} : démarrage…", s['name']))
    svc_exec(s, "start")
    deadline = time.time() + s.get("start_timeout", 300)
    while time.time() < deadline:
        if service_health(s):
            say(_("{0} : prêt", s['name']))
            return
        wait_c(3)
    say(_("{0} : démarré, pas encore prêt après {1} s", s['name'], s.get('start_timeout', 300)))


def act_svc_stop(sid):
    svc_exec(SERVICES[sid], "stop")


# Démarrage (ou bascule) de CloudCLI sur un moteur :
#   1. mode exclusif : libère les GPU en épargnant le moteur choisi (et CloudCLI s'il y est déjà branché) ;
#      pour llama-swap, arrête les services GPU (Strata, Maya, Xolotl, ComfyUI…) ;
#   2. démarre le service moteur s'il est arrêté (ou vérifie que llama-swap connaît le modèle) ;
#   3. écrit LLM_PROFILE puis « docker compose up -d --force-recreate » (conteneur toujours recréé) ;
#   4. llama-swap : précharge le modèle ; puis attend que le moteur soit prêt.
def act_engine_start(sid, eid, exclusive):
    s = SERVICES[sid]
    e = engine_by_id(s, eid)
    if not (Path(s["dir"]).expanduser() / f"{e['profile']}.env").exists():
        raise RuntimeError(_("profil absent : {0}.env dans {1}", e['profile'], s['dir']))
    es = SERVICES.get(e.get("service"))
    if not es:
        ids = model_ids()
        if ids is None:
            raise RuntimeError(_("llama-swap injoignable"))
        if e["model"] not in ids:
            raise RuntimeError(_("modèle inconnu de llama-swap : {0}", e['model']))
    if exclusive:
        if es:
            free_gpu(except_id=es["id"])
        else:
            stop_gpu_services(set(), _("arrêt (GPU exclusif)"))
    if es and compose_state(es) != "running":
        say(_("{0} : démarrage…", es['name']))
        svc_exec(es, "start")
        _cache.pop("svc:" + es["id"], None)
    say(f"{s['name']} : moteur {e['name']}")
    write_profile(s, e["profile"])
    svc_exec(s, "start")
    _cache.pop("svc:" + sid, None)
    if not es:
        act_load(e["model"], False)
    timeout = max(s.get("start_timeout", 300), es.get("start_timeout", 300) if es else 0)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if engine_health(s):
            say(_("{0} : prêt ({1})", s['name'], e['name']))
            return
        wait_c(3)
    say(_("{0} : démarré, {1} pas encore prêt après {2} s", s['name'], e['name'], timeout))


# Arrêt : CloudCLI, puis son moteur (service arrêté, ou modèle llama-swap déchargé s'il est chargé).
def act_engine_stop(sid):
    s = SERVICES[sid]
    e = current_engine(s)
    svc_exec(s, "stop")
    if e and e.get("service"):
        es = SERVICES[e["service"]]
        if compose_state(es) == "running":
            svc_exec(es, "stop")
    elif e and e["model"] in ls_running():
        act_unload()


def act_free():
    free_gpu()
    say(_("GPU libérés"))


# Bench : charge le modèle si besoin, puis envoie « bench_runs » fois la même requête longue (prompt de la
# config, température 0, raisonnement « low ») ; le premier essai sert d'échauffement (lecture du prompt plus
# lente juste après le chargement), seul le dernier est retenu. llama.cpp renvoie « predicted_per_second »
# (génération seule) ; sinon on divise les tokens générés par la durée (qui inclut alors le prompt).
# Chaque mesure est aussi ajoutée à data/bench-history.jsonl (une ligne JSON par bench, avec l'image de
# llama-swap et la version de llama-server) et data/bench-report.md est regénéré : dernière mesure par modèle.
def ls_build():
    """Image du conteneur llama-swap et version de llama-server (pour dater une mesure)."""
    rc, img = run(["docker", "inspect", "-f", "{{.Config.Image}}", CFG["llama_swap"]["container"]])
    rc2, ver = run(["docker", "exec", CFG["llama_swap"]["container"], "/usr/local/bin/llama-server", "--version"], timeout=20)
    v = " ".join(l.strip() for l in (ver or "").splitlines() if l.strip().startswith(("version", "built"))) if rc2 == 0 else ""
    return (img.strip() if rc == 0 else ""), v[:160]


def bench_once(model):
    t0 = time.time()
    st, txt = in_thread(ls, "/v1/chat/completions", "POST",
                        {"model": model, "messages": [{"role": "user", "content": bench_prompt()}],
                         "max_tokens": CFG["bench_max_tokens"], "temperature": 0, "reasoning_effort": "low",
                         "stream": False}, 900)
    dt = time.time() - t0
    if st != 200:
        raise RuntimeError(f"bench HTTP {st} : {txt[:160]}")
    j = json.loads(txt)
    toks = (j.get("usage") or {}).get("completion_tokens")
    tps = (j.get("timings") or {}).get("predicted_per_second")
    src = "llama.cpp"
    if tps is None and toks is not None:
        tps, src = toks / dt, _("mur (inclut le prompt)")
    if tps is None:
        raise RuntimeError(_("réponse sans usage ni timings"))
    return round(tps, 1), toks, src, round(dt, 1)


def write_bench_report():
    """data/bench-report.md : dernière mesure de chaque modèle (lisible tel quel)."""
    lines = ["# Bench fab-dash", "", _("Prompt : « {0} » · max_tokens demandé {1} (llama-swap peut l'imposer) · température 0 · raisonnement low · {2} essais, le dernier retenu.", bench_prompt(), CFG['bench_max_tokens'], CFG.get('bench_runs', 2)), "",
             _("| Modèle | tok/s | Tokens | Essais (tok/s) | Date | Image llama-swap | llama-server |"), "|---|---:|---:|---|---|---|---|"]
    for m in sorted(Task.bench):
        b = Task.bench[m]
        lines.append(f"| {m} | {b.get('tps')} | {b.get('tokens') or ''} | {' / '.join(str(x) for x in b.get('runs', []))} | "
                     f"{b.get('date', '')} | {b.get('image', '')} | {b.get('server', '')} |")
    (DATA / "bench-report.md").write_text("\n".join(lines) + "\n")


# Onglet Aide : valeurs des bancs remplies à l'affichage. aide.md peut contenir des repères remplacés à chaque
# lecture de l'onglet (le fichier lui-même n'est pas modifié) :
#   {{tps:CLÉ}}     ~N tok/s du dernier bench fab-dash (data/bench.json ; CLÉ : modèle llama-swap, « strata »,
#                   « strata:qwen4 »…) ;
#   {{fiab:CLÉ}}, {{v32:CLÉ}}  score de data/bench-scores.json, que les bancs extérieurs tiennent à jour
#                   (bench-llm : bench_fiabilite.py et bench_agent32.py, module fabdash_scores.py) :
#                   {"fiab": {"strata-qwen4": {"score": 49, "max": 51, "date": "…", "fichier": "…"}}, "v32": {…}}
# Une valeur introuvable s'affiche « — ».
_AIDE_TAG = re.compile(r"\{\{([a-z0-9_]+):([^}]+)\}\}")


def _bench_scores():
    try:
        d = json.loads((DATA / "bench-scores.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def fill_aide(txt):
    if "{{" not in txt:
        return txt
    scores = _bench_scores()

    def rep(m):
        kind, key = m.group(1), m.group(2).strip()
        if kind == "tps":
            b = Task.bench.get(key) or {}
            return f"~{int(round(b['tps']))} tok/s" if b.get("tps") else "—"
        v = (scores.get(kind) or {}).get(key) or {}
        return str(v["score"]) if v.get("score") is not None else "—"
    return _sort_aide_tables(_AIDE_TAG.sub(rep, txt))


def _sort_aide_tables(txt):
    """Tableaux de l'Aide ayant des colonnes « Fiab. » et « Banc v3.2 » : lignes triées par fiabilité puis par
    banc v3.2, meilleur score en tête ; une case sans score (« — ») passe après les autres."""
    lines, out, i = txt.split("\n"), [], 0

    def cells(line):
        return [c.strip() for c in line.strip().strip("|").split("|")]

    def num(c):
        m = re.match(r"-?\d+(?:[.,]\d+)?", c)
        return float(m.group(0).replace(",", ".")) if m else None
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            head = cells(line)
            fi = next((k for k, c in enumerate(head) if c.lower().startswith("fiab")), None)
            bi = next((k for k, c in enumerate(head) if c.lower().startswith("banc v3.2")), None)
            j = i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            rows = lines[i + 2:j]
            if fi is not None and bi is not None:
                def key(r):
                    c = cells(r)
                    f = num(c[fi]) if fi < len(c) else None
                    v = num(c[bi]) if bi < len(c) else None
                    return (f is None, -(f or 0), v is None, -(v or 0))
                rows = sorted(rows, key=key)  # tri stable : à égalité, l'ordre d'aide.md est gardé
            out += [line, lines[i + 1]] + rows
            i = j
            continue
        out.append(line)
        i += 1
    return "\n".join(out)


# Onglet Aide : après un bench, le débit du modèle est reporté dans aide.md (sauvegarde aide.md.bak-auto
# avant chaque écriture). Deux endroits seulement, sans toucher au reste du texte :
#   - la ligne du tableau dont la 1re cellule est exactement le nom du modèle (« Les moteurs en bref ») :
#     premier « ~N tok/s » de la ligne ;
#   - les remarques « **modèle** : … ~N tok/s » : le premier « ~N tok/s » qui suit le nom en gras, dans la même
#     cellule et avant le prochain nom en gras.
def update_aide(model, tps, table_prefix=False):
    """Reporte le débit mesuré dans aide.md ; renvoie (ancien, nouveau) si le texte a changé, sinon None.
    table_prefix : service (Strata) ; seule la ligne du tableau dont la 1re cellule est « nom » ou « nom (…) »
    est modifiée, jamais les remarques (« **Strata** lit ~1 460 tok/s » est une vitesse de lecture du prompt)."""
    f = HERE / "aide.md"
    try:
        txt = f.read_text()
    except OSError:
        return None
    new = str(int(round(tps)))
    olds = []

    def sub(m):
        olds.append(m.group(2))
        return m.group(1) + new + m.group(3)
    lines = []
    for line in txt.split("\n"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.lstrip().startswith("|") else []
        if cells and (cells[0] == model or (table_prefix and cells[0].startswith(model + " ("))):
            line = re.sub(r"(~)(\d+)( tok/s)", sub, line, count=1)
        lines.append(line)
    out = "\n".join(lines)
    if not table_prefix:
        out = re.sub(r"(\*\*" + re.escape(model) + r"\*\*[^|*]*?~)(\d+)( tok/s)", sub, out)
    if out == txt:
        return None
    try:
        (HERE / "aide.md.bak-auto").write_text(txt)
        f.write_text(out)
    except OSError as e:
        say(_("Aide : débit non reporté ({0})", e))
        return None
    return "/".join(sorted(set(olds))), new


# Bench d'un service hors llama-swap (Strata) : même mesure que pour un modèle, envoyée par llama-swap au nom
# « bench_model » du service (peer : llama-swap ajoute la clé, fab-dash ne la lit jamais). Le service doit être
# démarré et prêt (on ne libère pas les GPU pour un bench). Version notée : tag ou commit du dépôt git du
# service (ex. Strata/) et date de construction de l'image du conteneur.
def svc_build(svc):
    d = Path(svc["dir"]).expanduser()
    repos = [p for p in [d, *sorted(x for x in d.iterdir() if x.is_dir())] if (p / ".git").exists()] if d.is_dir() else []
    ver = ""
    if repos:
        rc, o = run(["git", "-C", str(repos[0]), "describe", "--tags", "--always"])
        ver = f"{repos[0].name} {o.strip()}" if rc == 0 else ""
    rc, cid = run(["docker", "compose", "ps", "-q"], cwd=d)
    img = ""
    if rc == 0 and cid.strip():
        rc, o = run(["docker", "inspect", "-f", "{{.Config.Image}}", cid.split()[0]])
        if rc == 0:
            img = o.strip()
            rc, c = run(["docker", "image", "inspect", "-f", "{{.Created}}", img])
            if rc == 0:
                img += _(" (construite le {0})", c.strip()[:10])
    return img, ver


def act_bench_svc(sid):
    svc = variant_of(SERVICES[sid])
    first = not variants(SERVICES[sid]) or svc["variant"] == variants(SERVICES[sid])[0]["id"]
    key = sid if first else f"{sid}:{svc['variant']}"
    if compose_state(svc) != "running" or not service_health(svc):
        raise RuntimeError(_("{0} doit être démarré et prêt pour le bench", svc['name']))
    n = max(1, int(CFG.get("bench_runs", 2)))
    runs = []
    for i in range(n):
        check_cancel()
        say(_("Bench de {0} : essai {1}/{2}", svc['name'], i + 1, n) + (_(" (échauffement)") if i < n - 1 else ""))
        tps, toks, src, dt = bench_once(svc["bench_model"])
        runs.append(tps)
        say(_("{0} : essai {1}/{2} : {3} tok/s sur {4} tokens ({5} s, {6})", svc['name'], i + 1, n, tps, toks, dt, src))
    img, ver = svc_build(svc)
    rec = {"tps": tps, "tokens": toks, "runs": runs, "date": f"{datetime.now():%Y-%m-%d %H:%M}", "source": src,
           "mode": "long", "image": img, "server": ver, "service": True}
    Task.bench[key] = rec
    save_bench()
    try:
        with open(DATA / "bench-history.jsonl", "a") as f:
            f.write(json.dumps({"model": key, **rec, "prompt": bench_prompt()}, ensure_ascii=False) + "\n")
        write_bench_report()
    except OSError as e:
        say(_("Bench : historique non écrit ({0})", e))
    say(_("{0} : {1} tok/s retenus ({2}, essais : {3})", svc['name'], tps, src, ' / '.join(map(str, runs))))
    # aide.md : ligne du tableau « nom du service » pour la variante principale (« Strata (…) »), « nom du service
    # nom de la variante » pour les autres (« Strata Qwen4 (…) ») ; clé « aide_row » d'une variante pour un autre nom.
    vdef = next((v for v in variants(SERVICES[sid]) if v.get("id") == svc.get("variant")), {})
    row = vdef.get("aide_row") or (SERVICES[sid]["name"] if first else f"{SERVICES[sid]['name']} {vdef.get('name', svc.get('variant'))}")
    ch = update_aide(row, tps, table_prefix=True)
    if ch:
        say(_("Aide : débit de {0} mis à jour dans aide.md (~{1} → ~{2} tok/s)", row, ch[0], ch[1]))


def act_bench(model, exclusive):
    if model not in ls_running():
        act_load(model, exclusive)
    n = max(1, int(CFG.get("bench_runs", 2)))
    runs = []
    for i in range(n):
        check_cancel()
        say(_("Bench de {0} : essai {1}/{2}", model, i + 1, n) + (_(" (échauffement)") if i < n - 1 else ""))
        tps, toks, src, dt = bench_once(model)
        runs.append(tps)
        say(_("{0} : essai {1}/{2} : {3} tok/s sur {4} tokens ({5} s)", model, i + 1, n, tps, toks, dt))
    img, ver = ls_build()
    rec = {"tps": tps, "tokens": toks, "runs": runs, "date": f"{datetime.now():%Y-%m-%d %H:%M}", "source": src,
           "mode": "long", "image": img, "server": ver}
    Task.bench[model] = rec
    save_bench()
    try:
        with open(DATA / "bench-history.jsonl", "a") as f:
            f.write(json.dumps({"model": model, **rec, "prompt": bench_prompt()}, ensure_ascii=False) + "\n")
        write_bench_report()
    except OSError as e:
        say(_("Bench : historique non écrit ({0})", e))
    say(_("{0} : {1} tok/s retenus ({2}, essais : {3})", model, tps, src, ' / '.join(map(str, runs))))
    ch = update_aide(model, tps)
    if ch:
        say(_("Aide : débit de {0} mis à jour dans aide.md (~{1} → ~{2} tok/s)", model, ch[0], ch[1]))


# ================================================================ 8. état envoyé à la page
# Case « llama-swap » du bloc Services : construite à partir des infos du bloc LLM, avec les mêmes champs
# qu'un vrai service pour que la page l'affiche de la même façon ("virtual" la distingue).
def ls_row(info):
    """Pseudo-service « llama-swap » affiché en tête du bloc Services."""
    running = [m["name"] for m in info.get("models", []) if m.get("running")]
    last = next((m["name"] for m in info.get("models", []) if m["id"] == Task.last_model), Task.last_model)
    # Trois états : injoignable (conteneur arrêté ou en démarrage), en marche sans modèle chargé (cas normal
    # juste après un reboot : llama-swap charge les modèles à la demande), en marche avec un modèle chargé.
    if not info.get("ok"):
        status, note = _("injoignable"), _("Démarrer relance le conteneur")
    elif running:
        status, note = _("prêt"), " + ".join(running)
    else:
        status, note = _("en marche · aucun modèle chargé"), _("dernier : {0}", last) if last else _("aucun modèle utilisé")
    port = urllib.parse.urlparse(LS_URL).port
    return {"id": LS_SID, "name": "llama-swap", "note": note, "gpu": True, "port": port, "path": "/ui/",
            "state": "running" if info.get("ok") else "erreur", "loaded": bool(running),
            "healthy": True, "status": status, "virtual": True,
            "down": not info.get("ok"),
            "can_start": bool(not info.get("ok") or (last and not running))}


# Case d'un service à moteurs (CloudCLI) : moteur actif en sous-titre, liste des moteurs pour le menu.
# « moteur arrêté » : CloudCLI tourne mais son service moteur a été arrêté à part.
def engine_row(s, state):
    e = current_engine(s)
    healthy = state == "running" and engine_health(s)
    row = {"id": s["id"], "name": s["name"], "gpu": svc_gpu(s), "port": s.get("port"), "state": state,
           "healthy": healthy, "engine": e["id"] if e else None,
           "note": _("moteur : {0}", e['name']) if e else _("profil inconnu : {0}", current_profile(s)),
           "engines": [{"id": x["id"], "name": x["name"]} for x in engines(s)]}
    if state == "running" and not healthy and e and e.get("service"):
        if cached("svc:" + e["service"], 3, lambda: compose_state(SERVICES[e["service"]])) != "running":
            row["status"] = _("moteur arrêté")
    return row


# Réponse de /api/state (toutes les 4 s) : tout ce que la page affiche hors métriques temps réel.
# Chaque information coûteuse est mise en cache quelques secondes (docker compose ps, santé, llama-swap).
# Les « lambda s=s » figent le service courant dans la fonction (sinon toutes verraient le dernier de la boucle).
def snapshot():
    ls_info = cached("ls", 2, read_ls)
    services = []
    for s in SERVICES.values():
        state = cached("svc:" + s["id"], 3, lambda s=s: compose_state(s))
        if engines(s):
            services.append(engine_row(s, state))
            continue
        row_s = s
        if variants(s):  # service à variantes : la case montre la variante en marche (ou celle qui sera lancée)
            row_s = variant_of(s)
        services.append({"id": s["id"], "name": s["name"], "note": row_s.get("note", ""), "gpu": s.get("gpu", False),
                         "port": row_s.get("port"), "web": s.get("web", True), "state": state, "can_bench": bool(row_s.get("bench_model")),
                         "bench": Task.bench.get(s["id"] if not variants(s) or row_s["variant"] == variants(s)[0]["id"] else f"{s['id']}:{row_s['variant']}"),
                         "healthy": state == "running" and cached("h:" + s["id"], 3, lambda s=s: service_health(s)),
                         **({"variant": row_s["variant"] if state == "running" else None,
                             "variant_last": row_s["variant"],
                             "variants": [{"id": v["id"], "name": v["name"], "note": v.get("note", ""), "can_bench": bool(v.get("bench_model")),
                                           "ctx": variant_ctx(s, v),
                                           "vision": bool(v.get("vision")),
                                           "draft": bool(v.get("draft")),
                                           "bench": Task.bench.get(s["id"] if k == 0 else f"{s['id']}:{v['id']}")}
                                          for k, v in enumerate(variants(s))]} if variants(s) else {})})
    if LS_URL:  # case llama-swap à la place choisie dans les Paramètres (llama_swap.order)
        services.insert(min(int(CFG["llama_swap"].get("order", 0) or 0), len(services)), ls_row(ls_info))
    disks = []
    for d in CFG["disks"]:
        path, label = (d["path"], d.get("label")) if isinstance(d, dict) else (d, None)
        try:
            u = shutil.disk_usage(os.path.expanduser(path))
            disks.append({"path": path, "label": label or path, "total_gb": round(u.total / 2**30),
                          "free_gb": round(u.free / 2**30)})
        except OSError:
            pass
    if Task.error and time.time() - Task.error_at > ERROR_TTL:
        Task.error = None
    return {"host": os.uname().nodename, "title": CFG.get("title") or "", "subtitle": CFG.get("subtitle") or "", "lang": CFG.get("lang", "fr"), "busy": Task.busy, "target": Task.target, "error": Task.error,
            "log": list(Task.log)[-40:], "ls": ls_info,
            "services": services, "disks": disks, "links": CFG["links"], "tabs": CFG["tabs"],
            "updates": cached("updates", 60, lambda: updates_view()["count"]) if Upd.data.get("checked") else None,
            "disks_alert": cached("dskalert", 60, disks_alert)}


# Onglet Journaux : journal des actions de fab-dash, journal de llama-swap (API /logs, sinon docker logs),
# ou les 120 dernières lignes de « docker compose logs » d'un service.
def get_logs(src):
    if src == "dash":
        return "\n".join(Task.log)
    sid, _sep, vid = src.partition(":")  # « service:variante » : journal d'une seule variante
    if vid and sid in SERVICES:
        v = next((x for x in variants(SERVICES[sid]) if x["id"] == vid), None)
        if not v:
            return ""
        r = resolve_variant(SERVICES[sid], v)
        rc, out = run(compose_base(r) + ["logs", "--tail", "120", "--no-color"] + compose_target(r),
                      cwd=Path(r["dir"]).expanduser(), timeout=20)
        return out
    if src == "llama-swap":
        st, txt = ls("/logs", timeout=5)
        if st == 200 and txt.strip():
            return "\n".join(txt.splitlines()[-120:])
        rc, out = run(["docker", "logs", "--tail", "120", CFG["llama_swap"]["container"]])
        return out
    if src in SERVICES:
        sv = SERVICES[src]
        if variants(sv):
            vs = [resolve_variant(sv, v) for v in variants(sv)]
            cmd = (["docker", "compose"] + [a for p in sorted({p for v in vs for p in v.get("compose_profiles", [])}) for a in ("--profile", p)]
                   + ["logs", "--tail", "120", "--no-color"] + [v["compose_service"] for v in vs])
        else:
            cmd = compose_base(sv) + ["logs", "--tail", "120", "--no-color"] + compose_target(sv)
        rc, out = run(cmd,
                      cwd=Path(SERVICES[src]["dir"]).expanduser(), timeout=20)
        return out
    return ""


# ================================================================ 9. mises à jour (onglet Updates)
# Au plus une fois par semaine, fab-dash demande aux registres (Docker Hub, ghcr.io, quay.io…) le digest actuel
# du tag de chaque image utilisée par un conteneur de la machine (requête HEAD anonyme, sans téléchargement ;
# ne compte pas dans les quotas Docker Hub). La comparaison avec les images locales est refaite à chaque
# affichage, sans réseau : l'alerte disparaît dès que l'image a été mise à jour. Les commandes de mise à jour
# sont seulement affichées, jamais exécutées par fab-dash.
UPD_FILE = DATA / "updates.json"
UPD_EVERY = 7 * 86400
_MANIFEST_ACCEPT = ", ".join([
    "application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json", "application/vnd.oci.image.manifest.v1+json"])


# État de l'onglet Updates. data est enregistré dans data/updates.json :
#   checked        horodatage de la dernière vérification « réseau » ;
#   images         {référence d'image: {"remote": digest du registre} ou {"error": …}} ;
#   sources        pour les images construites localement : {dossier: {"git", "bases", "npm"}} ;
#   npm_installed  {identifiant d'image: {paquet: version installée}} (lu une fois par image).
class Upd:
    lock = threading.Lock()
    running = False
    data = {}  # {"checked": horodatage, "images": {référence: {"remote": digest} | {"error": texte}}}


def load_updates():
    try:
        Upd.data = json.loads(UPD_FILE.read_text())
    except Exception:  # noqa: BLE001
        Upd.data = {}


# Décomposition d'une référence Docker. Exemples :
#   nginx                         -> docker.io, library/nginx, latest   (image « officielle » Docker Hub)
#   mintplexlabs/anythingllm      -> docker.io, mintplexlabs/anythingllm, latest
#   ghcr.io/mostlygeek/llama-swap:cuda -> ghcr.io, mostlygeek/llama-swap, cuda
# Le premier segment est un registre s'il contient un point, un « : » (port) ou vaut localhost.
def parse_ref(ref):
    """« image[:tag] » -> (registre, dépôt, tag) ; None si l'image est épinglée par digest."""
    if "@" in ref:
        return None
    name, tag = ref, "latest"
    if ":" in ref.rsplit("/", 1)[-1]:
        name, tag = ref.rsplit(":", 1)
    first = name.split("/", 1)[0]
    if "/" in name and ("." in first or ":" in first or first == "localhost"):
        reg, repo = name.split("/", 1)
    else:
        reg, repo = "docker.io", name
    if reg in ("docker.io", "index.docker.io"):
        reg = "docker.io"
        if "/" not in repo:
            repo = "library/" + repo
    return reg, repo, tag


# Requête vers l'API d'un registre (protocole « Docker Registry v2 »). L'en-tête Accept liste les formats de
# manifeste acceptés : sans lui, certains registres renvoient un ancien format avec un autre digest.
def _registry_req(url, method, token=None):
    h = {"Accept": _MANIFEST_ACCEPT, "User-Agent": "fab-dash"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.headers


# Le digest (empreinte sha256) identifie exactement une version d'image. On le lit dans l'en-tête
# Docker-Content-Digest d'une requête HEAD sur le manifeste du tag : aucun téléchargement de l'image.
# Authentification anonyme : le registre répond d'abord 401 avec un en-tête WWW-Authenticate qui indique où
# demander un jeton (realm, service, scope) ; on obtient ce jeton puis on refait la requête avec.
def remote_digest(reg, repo, tag):
    """Digest du tag sur le registre (en-tête Docker-Content-Digest), avec jeton anonyme si le registre l'exige."""
    host = "registry-1.docker.io" if reg == "docker.io" else reg
    url = f"https://{host}/v2/{repo}/manifests/{urllib.parse.quote(tag)}"
    token = None
    for _try in range(2):
        st, hd = _registry_req(url, "HEAD", token)
        if st == 405:
            st, hd = _registry_req(url, "GET", token)
        if st == 200 and hd.get("Docker-Content-Digest"):
            return hd["Docker-Content-Digest"]
        if st == 401 and token is None:
            ch = hd.get("WWW-Authenticate", "")
            prm = dict(re.findall(r'(\w+)="([^"]*)"', ch))
            if not ch.lower().startswith("bearer") or "realm" not in prm:
                raise RuntimeError(_("authentification requise (registre privé ?)"))
            q = {"service": prm.get("service", ""), "scope": prm.get("scope", f"repository:{repo}:pull")}
            st2, txt = http(prm["realm"] + "?" + urllib.parse.urlencode(q), timeout=15)
            if st2 != 200:
                raise RuntimeError(_("jeton refusé par le registre (HTTP {0})", st2))
            j = json.loads(txt)
            token = j.get("token") or j.get("access_token")
            continue
        if st in (401, 403):
            raise RuntimeError(_("accès refusé (image privée ?)"))
        raise RuntimeError(_("tag introuvable sur le registre") if st == 404 else f"registre : HTTP {st}")
    raise RuntimeError(_("accès refusé par le registre"))


# Tags datés (« unified-cuda-2026-10-25 ») : une image épinglée sur un tag daté ne change jamais, donc le
# contrôle par digest dit toujours « à jour ». Pour ces tags, on lit aussi la liste des tags du dépôt et on
# signale le plus récent de la même série (même préfixe, date postérieure). Le changement de tag reste un choix
# de l'utilisateur : fab-dash affiche la commande, sans compter ces cas dans le point rouge de l'onglet.
DATED_TAG = re.compile(r"^(?P<pre>.*?[-_.]?)(?P<date>20\d\d-\d\d-\d\d)$")


def remote_tags(reg, repo):
    """Liste des tags du dépôt sur le registre (API /v2/<dépôt>/tags/list, pages suivies, jeton anonyme)."""
    host = "registry-1.docker.io" if reg == "docker.io" else reg
    url, token, tags = f"https://{host}/v2/{repo}/tags/list?n=1000", None, []
    for _page in range(50):  # pages (en-tête Link: <…>; rel="next")
        h = {"User-Agent": "fab-dash", **({"Authorization": f"Bearer {token}"} if token else {})}
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=20) as r:
                tags += json.loads(r.read()).get("tags") or []
                link = r.headers.get("Link", "")
        except urllib.error.HTTPError as e:
            ch = e.headers.get("WWW-Authenticate", "") if e.code == 401 and token is None else ""
            prm = dict(re.findall(r'(\w+)="([^"]*)"', ch))
            if "realm" not in prm:
                raise RuntimeError(_("liste des tags : HTTP {0}", e.code))
            q = {"service": prm.get("service", ""), "scope": prm.get("scope", f"repository:{repo}:pull")}
            st, txt = http(prm["realm"] + "?" + urllib.parse.urlencode(q), timeout=15)
            if st != 200:
                raise RuntimeError(_("jeton refusé par le registre (HTTP {0})", st))
            j = json.loads(txt)
            token = j.get("token") or j.get("access_token")
            continue
        m = re.search(r"<([^>]+)>;\s*rel=\"next\"", link)
        if not m:
            return tags
        url = m.group(1) if m.group(1).startswith("http") else f"https://{host}{m.group(1)}"
    return tags


def newer_dated(tag, tags):
    """(tag le plus récent de la même série, nombre de versions plus récentes) ou (None, 0)."""
    m = DATED_TAG.match(tag)
    if not m:
        return None, 0
    later = sorted(t for t in tags if (n := DATED_TAG.match(t)) and n.group("pre") == m.group("pre")
                   and n.group("date") > m.group("date"))
    return (later[-1], len(later)) if later else (None, 0)


# Tags versionnés (« 0.2.27-cuda13 », « v1.4.2 ») : même logique que les tags datés. La série est le préfixe
# (« v » ou rien) et le suffixe (« -cuda13 ») : une version plus haute avec le même suffixe est signalée, une
# autre variante (« -cuda12 », « -rc1-cuda13 ») ou un tag mouvant (« latest-cuda13 ») ne l'est pas. Seulement
# dans la même version majeure (16.x pour postgres:16.4) : un changement de majeure demande souvent une migration.
VERSION_TAG = re.compile(r"^(?P<pre>v?)(?P<ver>\d+(?:\.\d+){1,3})(?P<suf>(?:-[A-Za-z0-9.]+)*)$")


def newer_version(tag, tags):
    """(tag de version la plus haute de la même série, nombre de versions plus hautes) ou (None, 0)."""
    m = VERSION_TAG.match(tag)
    if not m:
        return None, 0
    key = lambda v: tuple(int(x) for x in v.split("."))  # noqa: E731
    cur = key(m.group("ver"))
    later = sorted((t for t in tags if (n := VERSION_TAG.match(t)) and n.group("pre") == m.group("pre")
                    and n.group("suf") == m.group("suf") and key(n.group("ver"))[0] == cur[0]
                    and key(n.group("ver")) > cur),
                   key=lambda t: key(VERSION_TAG.match(t).group("ver")))
    return (later[-1], len(later)) if later else (None, 0)


def newer_tag(tag, tags):
    """Tag daté ou versionné : (tag plus récent de la même série, nombre) ou (None, 0)."""
    return newer_dated(tag, tags) if DATED_TAG.match(tag) else newer_version(tag, tags)


# Date ISO de Docker (« 2026-10-21T10:11:12.123456789Z ») -> horodatage Unix (on ignore les fractions).
def _iso_ts(v):
    try:
        return datetime.fromisoformat((v or "")[:19]).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return 0


def _norm_ref(ref):
    """Référence avec tag explicite, telle que l'affiche « docker images » (dépôt:tag)."""
    return ref if ":" in ref.rsplit("/", 1)[-1] else ref + ":latest"


# Inventaire de toutes les images utilisées par les conteneurs. Points clés :
#   - les étiquettes « com.docker.compose.* » d'un conteneur donnent son projet, son service et son dossier ;
#   - « current » est l'image actuellement associée au tag : après un « docker compose pull », elle diffère
#     de l'image du conteneur tant que celui-ci n'a pas été recréé ;
#   - « local » contient les digests de registre de l'image (RepoDigests) ; une image construite sur la
#     machine n'en a pas ;
#   - « stale » marque un conteneur en marche qui tourne encore sur l'ancienne image (état « à relancer »).
def docker_inventory():
    """Images utilisées par les conteneurs (lancés ou arrêtés) : digests de l'image actuelle du tag,
    conteneurs (compose ou non) et, pour chacun, s'il tourne encore sur une ancienne version de l'image."""
    rc, out = run(["docker", "ps", "-aq"])
    ids = out.split()
    if rc != 0:
        raise RuntimeError(out.strip()[-200:] or _("docker ps a échoué"))
    if not ids:
        return {}
    rc, out = run(["docker", "inspect", *ids], timeout=30)
    if rc != 0:
        raise RuntimeError(out.strip()[-200:] or _("docker inspect a échoué"))
    imgs = {}
    for c in json.loads(out):
        lab = (c.get("Config") or {}).get("Labels") or {}
        ref = (c.get("Config") or {}).get("Image", "")
        e = imgs.setdefault(ref, {"image": ref, "id": c.get("Image"), "containers": []})
        e["containers"].append({"name": c.get("Name", "").lstrip("/"), "state": (c.get("State") or {}).get("Status"),
                                "image_id": c.get("Image"),
                                "project": lab.get("com.docker.compose.project"),
                                "service": lab.get("com.docker.compose.service"),
                                "dir": lab.get("com.docker.compose.project.working_dir")})
    # Image actuellement associée à chaque tag (après un « pull », elle diffère de celle du conteneur)
    rc, out = run(["docker", "images", "--no-trunc", "--format", "{{.Repository}}:{{.Tag}} {{.ID}}"], timeout=30)
    current = dict(l.split(" ", 1) for l in out.splitlines() if " " in l) if rc == 0 else {}
    for e in imgs.values():
        e["current"] = current.get(_norm_ref(e["image"])) or e["id"]
    ids = sorted({e["current"] for e in imgs.values() if e["current"]})
    rc, out = run(["docker", "image", "inspect", *ids], timeout=30) if ids else (1, "")
    info = {i["Id"]: i for i in json.loads(out)} if rc == 0 else {}
    for e in imgs.values():
        i = info.get(e["current"], {})
        e["local"] = sorted({d.split("@", 1)[1] for d in i.get("RepoDigests") or [] if "@" in d})
        e["created"] = (i.get("Created") or "")[:10]
        e["created_ts"] = _iso_ts(i.get("Created"))
        for c in e["containers"]:
            c["stale"] = c["state"] == "running" and bool(e["current"]) and c["image_id"] != e["current"]
    return imgs


# ---- images construites localement : sources (dépôts git, image de base, paquets npm)
# Lecture simplifiée de docker-compose.yml (sans bibliothèque YAML) pour trouver, par service, le dossier
# de construction (« build: . » ou « build: / context: ./Strata ») et le Dockerfile. On suit l'indentation :
# niveau 0 = section (services:), niveau 2 = nom de service, puis la clé build et ses sous-clés.
def compose_builds(d):
    """Services construits par le compose du dossier d : {service: (contexte, Dockerfile)} (lecture simplifiée du YAML)."""
    d = Path(d)
    f = next((d / n for n in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml") if (d / n).exists()), None)
    out = {}
    if not f:
        return out
    svc, b_ind, ctx, dfile = None, None, None, None

    def flush():
        if svc and ctx is not None:
            c = (d / ctx).resolve()
            out[svc] = (c, c / (dfile or "Dockerfile"))
    in_services = False
    for line in f.read_text(errors="replace").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        ind = len(line) - len(line.lstrip())
        txt = line.strip()
        if ind == 0:
            flush(); svc = ctx = dfile = b_ind = None
            in_services = txt.startswith("services:")
            continue
        if not in_services:
            continue
        if ind == 2 and txt.endswith(":"):
            flush(); svc, ctx, dfile, b_ind = txt[:-1].strip("'\""), None, None, None
            continue
        m = re.match(r"build:\s*(\S+)?", txt)
        if m:
            b_ind = ind
            if m.group(1):
                ctx = m.group(1).strip("'\"")
            continue
        if b_ind is not None and ind > b_ind:
            m = re.match(r"(context|dockerfile):\s*(\S+)", txt)
            if m:
                if m.group(1) == "context":
                    ctx = m.group(2).strip("'\"")
                else:
                    dfile = m.group(2).strip("'\"")
        elif b_ind is not None and ind <= b_ind:
            b_ind = None
    flush()
    return out


# Dans un Dockerfile : les images de base (lignes FROM, sauf les étapes internes nommées par « AS » et les
# références à des variables $…) et les paquets npm installés en global (npm install -g …). Les lignes
# continuées par « \ » sont d'abord recollées.
def dockerfile_info(path):
    """Images de base (FROM, hors étapes internes et variables) et paquets npm installés en global (sans version figée)."""
    try:
        txt = Path(path).read_text(errors="replace")
    except OSError:
        return [], []
    txt = re.sub(r"\\\n", " ", txt)
    bases, stages, npm = [], set(), []
    for line in txt.splitlines():
        m = re.match(r"\s*FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", line, re.I)
        if m:
            img = m.group(1)
            if "$" not in img and img.lower() != "scratch" and img not in stages:
                bases.append(img)
            if m.group(2):
                stages.add(m.group(2))
        for m in re.finditer(r"npm\s+(?:install|i)\s+((?:\s*\S+)+?)\s*(?:&&|;|$)", line):
            toks = m.group(1).split()
            if "-g" in toks or "--global" in toks:
                for t in toks:
                    if not t.startswith("-") and re.match(r"^(@[\w.-]+/)?[\w.-]+$", t):
                        npm.append(t)  # un paquet avec @version figée est ignoré
    return sorted(set(bases)), sorted(set(npm))


# Pour un dépôt git local : commit actuel (HEAD), branche suivie (ex. origin/main) et date à laquelle HEAD a
# bougé localement (reflog), qui permet de savoir si l'image a été reconstruite après le dernier « git pull ».
def git_info(repo):
    """Commit local, branche suivie (distant, branche) et date du commit local."""
    rc, head = run(["git", "-C", str(repo), "rev-parse", "HEAD"])
    if rc != 0:
        return {"error": head.strip()[-160:] or _("git rev-parse a échoué")}
    rc, up = run(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
    remote, branch = up.strip().split("/", 1) if rc == 0 and "/" in up else ("origin", None)
    if not branch:
        rc, b = run(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"])
        branch = b.strip() if rc == 0 else "main"
    # date à laquelle HEAD a bougé localement (pull, checkout) d'après le reflog, sinon date du commit
    rc, ct = run(["git", "-C", str(repo), "log", "-g", "-1", "--format=%ct"])
    if rc != 0 or not ct.strip().isdigit():
        rc, ct = run(["git", "-C", str(repo), "log", "-1", "--format=%ct"])
    return {"head": head.strip(), "remote": remote, "branch": branch, "commit_ts": int(ct.strip() or 0) if rc == 0 else 0}


# Assemble les sources d'un projet construit localement : dépôts git présents dans le dossier ou ses
# sous-dossiers directs (en notant s'ils servent de contexte de build), images de base et paquets npm.
def local_sources(d, image_ids):
    """Sources d'un projet compose construit localement : dépôts git, bases, paquets npm (état local)."""
    d = Path(d)
    builds = compose_builds(d)
    contexts = {str(c) for c, _ in builds.values()}
    repos = [p for p in [d, *sorted(x for x in d.iterdir() if x.is_dir())] if (p / ".git").exists()] if d.is_dir() else []
    bases, npm = set(), set()
    for _, df in builds.values():
        b, n = dockerfile_info(df)
        bases |= set(b)
        npm |= set(n)
    return {"builds": {s: str(c) for s, (c, _) in builds.items()},
            "repos": [{"path": str(r), "rel": os.path.relpath(r, d), "context": str(r.resolve()) in contexts, **git_info(r)}
                      for r in repos],
            "bases": sorted(bases), "npm": sorted(npm)}


# Version installée d'un paquet npm dans une image : on lance un conteneur jetable (--rm), sans réseau, qui
# exécute « npm ls -g ». Coûteux, donc fait une seule fois par identifiant d'image (une reconstruction change
# l'identifiant et provoque une nouvelle lecture).
def npm_installed(image_id, pkgs):
    """Versions npm installées dans l'image (lues une fois par image, conteneur jetable sans réseau)."""
    cache = Upd.data.setdefault("npm_installed", {})
    if image_id in cache:
        return cache[image_id]
    rc, out = run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "npm", image_id, "ls", "-g", "--depth=0", "--json"],
                  timeout=90)
    try:
        deps = json.loads(out[out.index("{"):]).get("dependencies", {}) if rc == 0 else {}
    except ValueError:
        deps = {}
    cache[image_id] = {p: (deps.get(p) or {}).get("version") for p in pkgs}
    try:
        UPD_FILE.write_text(json.dumps(Upd.data, indent=1))
    except OSError:
        pass
    return cache[image_id]


# Dernière version publiée d'un paquet sur le registre npm (lecture anonyme). Les paquets « scopés »
# (@org/nom) gardent leur @ dans l'URL ; le / est encodé.
# Comparaison de versions npm (« 2.1.314 » >= « 2.1.311 ») : parties numériques, suffixe de préversion ignoré.
def ver_ge(a, b):
    def key(v):
        return [int(x) if x.isdigit() else 0 for x in re.split(r"[.+-]", str(v).split("-")[0])[:4]]
    try:
        return key(a) >= key(b)
    except Exception:  # noqa: BLE001
        return False


def npm_latest(pkg):
    st, txt = http("https://registry.npmjs.org/" + urllib.parse.quote(pkg, safe="@") + "/latest", timeout=15)
    if st != 200:
        raise RuntimeError(f"npm : HTTP {st}")
    return json.loads(txt).get("version")


# Dossiers compose dont l'image n'a pas de digest de registre (donc construite localement).
def local_build_dirs(inv):
    """Dossiers compose des images construites localement : {dossier: [références d'images]}."""
    dirs = {}
    for ref, e in inv.items():
        if e["local"] or not parse_ref(ref):
            continue
        for c in e["containers"]:
            if c["dir"]:
                dirs.setdefault(c["dir"], set()).add(ref)
    return dirs


# Partie réseau de la vérification hebdomadaire pour les images locales : dernier commit de chaque dépôt
# (git ls-remote, sans rien télécharger), digest des images de base, dernière version npm.
def check_sources(inv):
    """Partie « réseau » hebdomadaire pour les images locales : dernier commit des dépôts, digest des bases, version npm."""
    out = {}
    for d, refs in local_build_dirs(inv).items():
        try:
            src = local_sources(d, [inv[r]["current"] for r in refs])
        except OSError as ex:
            out[d] = {"error": str(ex)[:160]}
            continue
        res = {"git": {}, "bases": {}, "npm": {}}
        for r in src["repos"]:
            if r.get("error"):
                res["git"][r["rel"]] = {"error": r["error"]}
                continue
            if r["branch"] == "HEAD":
                res["git"][r["rel"]] = check_tag(r["path"], r["remote"])
                continue
            rc, o = run(["git", "-C", r["path"], "ls-remote", r["remote"], "refs/heads/" + r["branch"]], timeout=60)
            sha = o.split()[0] if rc == 0 and o.strip() else None
            res["git"][r["rel"]] = {"remote": sha} if sha else {"error": (o.strip()[-160:] or _("dépôt distant injoignable"))}
        for b in src["bases"]:
            pr = parse_ref(b)
            try:
                res["bases"][b] = {"remote": remote_digest(*pr)} if pr else {"pinned": True}
            except Exception as ex:  # noqa: BLE001
                res["bases"][b] = {"error": str(ex)[:160]}
        for n in src["npm"]:
            try:
                res["npm"][n] = {"latest": npm_latest(n)}
            except Exception as ex:  # noqa: BLE001
                res["npm"][n] = {"error": str(ex)[:160]}
        out[d] = res
    return out


# Dépôts git déclarés par un service (« update_repos », chemins relatifs à son dossier) : utile quand le code
# suivi n'est ni le contexte de build ni un sous-dossier direct, ou que l'image vient d'un registre (Hermes :
# image WebUI de ghcr.io + agent cloné dans data/hermes/hermes-agent). Une HEAD détachée (tag figé) n'est pas
# comparée à une branche.
def extra_repos():
    """{chemin absolu: (id du service, chemin relatif)} pour les dépôts déclarés dans « update_repos »."""
    out = {}
    for svc in SERVICES.values():
        base = Path(svc["dir"]).expanduser()
        for rel in svc.get("update_repos", []):
            out[str((base / rel).resolve())] = (svc["id"], rel)
    return out


# Dépôt figé sur un tag (HEAD détaché, par exemple « git checkout v0.7.1 ») : pas de branche à suivre, on compare
# le tag au plus récent tag de version du dépôt distant (git ls-remote --tags, sans rien télécharger).
_VER_TAG = re.compile(r"^v?(\d+(?:\.\d+)*)$")


def check_tag(path, remote):
    """{'tag', 'latest_tag', 'remote'} pour un dépôt figé sur un tag de version, {'detached': True} sinon."""
    rc, cur = run(["git", "-C", path, "describe", "--tags", "--exact-match"])
    cur = cur.strip()
    if rc != 0 or not _VER_TAG.match(cur):
        return {"detached": True}
    rc, o = run(["git", "-C", path, "ls-remote", "--tags", remote], timeout=60)
    if rc != 0:
        return {"error": o.strip()[-160:] or _("dépôt distant injoignable")}
    tags, peeled = {}, {}
    for line in o.splitlines():
        sha, _sep, ref = line.partition("\t")
        if not ref.startswith("refs/tags/"):
            continue
        name = ref[len("refs/tags/"):]
        (peeled if name.endswith("^{}") else tags)[name.removesuffix("^{}")] = sha
    vers = [(tuple(int(x) for x in _VER_TAG.match(n).group(1).split(".")), n) for n in tags if _VER_TAG.match(n)]
    if not vers:
        return {"detached": True}
    latest = max(vers)[1]
    return {"detached": True, "tag": cur, "latest_tag": latest, "remote": peeled.get(latest) or tags[latest]}


def check_repo(path):
    """Dernier commit distant de la branche suivie (git ls-remote, sans rien télécharger)."""
    if not (Path(path) / ".git").exists():
        return {"error": _("dépôt introuvable")}
    gi = git_info(path)
    if gi.get("error"):
        return {"error": gi["error"]}
    if gi["branch"] == "HEAD":
        return check_tag(path, gi["remote"])
    rc, o = run(["git", "-C", path, "ls-remote", gi["remote"], "refs/heads/" + gi["branch"]], timeout=60)
    sha = o.split()[0] if rc == 0 and o.strip() else None
    return {"remote": sha} if sha else {"error": (o.strip()[-160:] or _("dépôt distant injoignable"))}


# Paquets npm ajoutés à un Dockerfile depuis le relevé hebdomadaire (ex. mcp-searxng, firecrawl-mcp) :
# leur dernière version est demandée au passage horaire suivant, sans attendre la semaine.
def check_new_npm():
    """Dernière version npm des paquets des images locales absents du relevé (une requête par nouveau paquet)."""
    if not Upd.data.get("checked"):
        return
    sources = Upd.data.get("sources") or {}
    inv = docker_inventory()
    done = []
    for d, refs in local_build_dirs(inv).items():
        if d not in sources or sources[d].get("error"):
            continue
        try:
            pkgs = local_sources(d, [inv[r]["current"] for r in refs])["npm"]
        except OSError:
            continue
        npm = dict(sources[d].get("npm") or {})
        for n in pkgs:
            if n not in npm:
                try:
                    npm[n] = {"latest": npm_latest(n)}
                except Exception as ex:  # noqa: BLE001
                    npm[n] = {"error": str(ex)[:160]}
                done.append(n)
        sources = {**sources, d: {**sources[d], "npm": npm}}
    if not done:
        return
    Upd.data = {**Upd.data, "sources": sources}
    try:
        UPD_FILE.write_text(json.dumps(Upd.data, indent=1))
    except OSError:
        pass
    _cache.pop("updates", None)
    _cache.pop("updview", None)
    say(_("Mises à jour : paquet(s) npm vérifié(s) hors relevé hebdomadaire : ") + ", ".join(sorted(done)))


# Un dépôt mis à jour (git pull, hermes-update) APRÈS le relevé est plus récent que le commit distant relevé :
# HEAD diffère du relevé sans être en retard. On le reconnaît à la date du dernier mouvement de HEAD (reflog,
# « commit_ts » de git_info) postérieure à la date du relevé, et on relit le distant au passage horaire suivant.
def rec_ts(rec):
    """Date du relevé d'un dépôt (propre au dépôt s'il a été revérifié, sinon celle du relevé hebdomadaire)."""
    return rec.get("ts") or Upd.data.get("checked", 0)


def moved_after_check(gi, rec):
    """Vrai si HEAD a bougé localement après le relevé et ne correspond pas au commit distant relevé."""
    return bool(rec.get("remote")) and rec["remote"] != gi.get("head") and (gi.get("commit_ts") or 0) > rec_ts(rec)


def recheck_moved_repos(errors=False):
    """Relit le commit distant (git ls-remote) des dépôts dont HEAD a bougé après le relevé (un appel par dépôt) ;
    avec errors=True (bouton Rafraîchir), aussi ceux dont la dernière vérification a échoué."""
    if not Upd.data.get("checked"):
        return
    now, done = time.time(), []
    repos = dict(Upd.data.get("repos") or {})
    for path, rec in repos.items():
        if (Path(path) / ".git").exists() and ((errors and rec.get("error")) or moved_after_check(git_info(path), rec)):
            repos[path] = {**check_repo(path), "ts": now}
            done.append(os.path.basename(path))
    sources = dict(Upd.data.get("sources") or {})
    for d, res in sources.items():
        git = dict((res or {}).get("git") or {})
        changed = False
        for rel, rec in git.items():
            path = str(Path(d) / rel)
            if (Path(path) / ".git").exists() and ((errors and rec.get("error")) or moved_after_check(git_info(path), rec)):
                git[rel] = {**check_repo(path), "ts": now}
                done.append(os.path.basename(os.path.normpath(path)))
                changed = True
        if changed:
            sources[d] = {**res, "git": git}
    if not done:
        return
    Upd.data = {**Upd.data, "repos": repos, "sources": sources}
    try:
        UPD_FILE.write_text(json.dumps(Upd.data, indent=1))
    except OSError:
        pass
    _cache.pop("updates", None)
    _cache.pop("updview", None)
    say(_("Mises à jour : dépôt(s) revérifié(s) : ") + ", ".join(sorted(done)))


def check_new_repos():
    """Vérifie les dépôts de « update_repos » absents du dernier relevé (sans attendre la vérification hebdomadaire)."""
    if not Upd.data.get("checked"):
        return
    known = Upd.data.get("repos") or {}
    new = [p for p in extra_repos() if p not in known]
    if not new:
        return
    repos = dict(known)
    for p in new:
        repos[p] = check_repo(p)
    Upd.data = {**Upd.data, "repos": repos}
    try:
        UPD_FILE.write_text(json.dumps(Upd.data, indent=1))
    except OSError:
        pass
    _cache.pop("updates", None)
    _cache.pop("updview", None)
    say(_("Mises à jour : dépôt(s) vérifié(s) : ") + ", ".join(sorted(new)))


def repo_rows(svc):
    """Lignes « git » des dépôts déclarés par un service, comparés au relevé (local, sans réseau)."""
    rows = []
    base = Path(svc["dir"]).expanduser()
    for rel in svc.get("update_repos", []):
        path = str((base / rel).resolve())
        rr = (Upd.data.get("repos") or {}).get(path, {})
        gi = git_info(path) if (Path(path) / ".git").exists() else {"error": _("dépôt introuvable")}
        if gi.get("error") or rr.get("error"):
            st, det = "error", gi.get("error") or rr.get("error")
        elif rr.get("tag") and rr.get("latest_tag") and rr["latest_tag"] != rr["tag"]:
            st, det = "update", _("tag {0} · dernier tag {1}", rr['tag'], rr['latest_tag'])
        elif rr.get("tag"):
            st, det = "ok", _("tag {0} (dernier tag)", rr['tag'])
        elif gi["branch"] == "HEAD" or rr.get("detached"):
            st, det = "ok", _("figé sur {0} (tag ou commit détaché, non comparé)", gi['head'][:7])
        elif not rr.get("remote"):
            st, det = "unknown", _("pas encore vérifié")
        elif moved_after_check(gi, rr):
            st, det = "ok", _("{0} ({1}/{2}, mis à jour après le relevé ; distant relu dans l'heure)", gi['head'][:7], gi['remote'], gi['branch'])
        elif rr["remote"] != gi["head"]:
            st, det = "update", f"local {gi['head'][:7]} · distant {rr['remote'][:7]} ({gi['remote']}/{gi['branch']})"
        else:
            st, det = "ok", f"{gi['head'][:7]} ({gi['remote']}/{gi['branch']})"
        rows.append({"kind": "git", "name": rel, "rel": rel, "status": st, "detail": det, "context": False, "declared": True})
    return rows


# Partie locale (refaite à chaque affichage) : compare l'état actuel des sources au relevé hebdomadaire.
#   dépôt git : distant ≠ local -> « update » ; local à jour mais image construite avant le dernier
#               mouvement de HEAD -> « rebuild » (à reconstruire) ;
#   base      : digest du registre absent des digests de l'image de base locale -> « update » ;
#   npm       : version installée ≠ dernière publiée -> « update ».
def source_rows(g, inv):
    """État des sources d'un projet construit localement (comparaison locale avec le relevé hebdomadaire)."""
    remote = (Upd.data.get("sources") or {}).get(g["dir"], {})
    refs = sorted({r["image"] for r in g["rows"]})
    imgs = [inv[r] for r in refs if r in inv]
    created = min((e.get("created_ts") or 0 for e in imgs), default=0)
    src = local_sources(g["dir"], [e["current"] for e in imgs])
    rows = []
    for r in src["repos"]:
        rr = (remote.get("git") or {}).get(r["rel"], {})
        if r.get("error") or rr.get("error"):
            st, det = "error", r.get("error") or rr.get("error")
        elif rr.get("tag") and rr.get("latest_tag") and rr["latest_tag"] != rr["tag"]:
            st, det = "update", _("tag {0} · dernier tag {1}", rr['tag'], rr['latest_tag'])
        elif rr.get("tag"):
            st, det = "ok", _("tag {0} (dernier tag)", rr['tag'])
        elif r["branch"] == "HEAD" or rr.get("detached"):
            st, det = "ok", _("figé sur {0} (tag ou commit détaché, non comparé)", r['head'][:7])
        elif not rr.get("remote"):
            st, det = "unknown", _("pas encore vérifié")
        elif rr["remote"] != r["head"] and not moved_after_check(r, rr):
            st, det = "update", f"local {r['head'][:7]} · distant {rr['remote'][:7]} ({r['remote']}/{r['branch']})"
        elif r["context"] and created and r["commit_ts"] > created:
            st, det = "rebuild", _("à jour ({0}) mais l'image est antérieure au dernier commit", r['head'][:7])
        else:
            st, det = "ok", f"{r['head'][:7]} ({r['remote']}/{r['branch']}" + (_(", mis à jour après le relevé)") if moved_after_check(r, rr) else ")")
        rows.append({"kind": "git", "name": r["rel"] if r["rel"] != "." else os.path.basename(g["dir"]), "rel": r["rel"],
                     "status": st, "detail": det, "context": r["context"]})
    for b in src["bases"]:
        rb = (remote.get("bases") or {}).get(b, {})
        pr = parse_ref(b)
        rc, o = run(["docker", "image", "inspect", "-f", "{{json .RepoDigests}}", b])
        locd = {x.split("@", 1)[1] for x in (json.loads(o) if rc == 0 and o.strip().startswith("[") else []) or [] if "@" in x}
        if not pr:
            st, det = "ok", _("épinglée par digest")
        elif rb.get("error"):
            st, det = "error", rb["error"]
        elif not rb.get("remote"):
            st, det = "unknown", _("pas encore vérifiée")
        elif not locd:
            # Base non conservée après le build (BuildKit, prune) : rien à comparer, mais sans conséquence, car
            # les commandes proposées reconstruisent avec --pull, donc avec la dernière version publiée.
            st, det = "info", _("non conservée localement (le prochain build --pull prend la dernière version)")
        elif rb["remote"] in locd:
            st, det = "ok", _("à jour")
        elif created and created > Upd.data.get("checked", 0):
            # Image reconstruite (avec --pull) après le relevé : la base locale est plus récente que celle relevée.
            st, det = "ok", _("plus récente que le relevé (reconstruite depuis)")
        else:
            st, det = "update", _("nouvelle version publiée")
        rows.append({"kind": "base", "name": b, "status": st, "detail": det})
    if src["npm"]:
        inst = {}
        for e in imgs:
            inst.update({k: v for k, v in npm_installed(e["current"], src["npm"]).items() if v})
        for n in src["npm"]:
            rn = (remote.get("npm") or {}).get(n, {})
            cur = inst.get(n)
            if rn.get("error"):
                st, det = "error", rn["error"]
            elif not rn.get("latest") or not cur:
                st, det = "unknown", _("installé {0}", cur or '?') + ("" if rn.get("latest") else _(" · pas encore vérifié"))
            elif ver_ge(cur, rn["latest"]) and cur != rn["latest"]:
                # Version publiée après le relevé et déjà installée par une reconstruction : à jour.
                st, det = "ok", _("{0} (plus récent que le relevé : {1})", cur, rn['latest'])
            elif rn["latest"] != cur:
                st, det = "update", _("installé {0} · publié {1}", cur, rn['latest'])
            else:
                st, det = "ok", f"{cur}"
            rows.append({"kind": "npm", "name": n, "status": st, "detail": det})
    return src, rows


# Interroge le registre pour une référence d'image : digest du tag, et pour un tag daté, version plus récente.
def check_ref(pr, local_id=None):
    try:
        r = {"remote": remote_digest(*pr), "at": time.time()}
        if local_id:
            r["local_id"] = local_id  # image locale vue lors de ce relevé (sert à détecter un pull ultérieur)
    except Exception as ex:  # noqa: BLE001
        return {"error": str(ex)[:160]}
    if DATED_TAG.match(pr[2]) or VERSION_TAG.match(pr[2]):  # tag daté ou versionné : version plus récente ?
        try:
            newest, n = newer_tag(pr[2], remote_tags(pr[0], pr[1]))
            r["tags_at"] = time.time()  # liste des tags lue (sert à check_new_refs)
            if newest:
                r.update(newer=newest, newer_count=n)
        except Exception as ex:  # noqa: BLE001
            say(_("Mises à jour : tags de {0} non lus ({1})", pr[1], str(ex)[:80]))
    return r


# Entre deux vérifications hebdomadaires : une image apparue ou changée de tag (nouveau conteneur, tag daté
# changé dans un compose) resterait « pas encore vérifiée » jusqu'à la semaine suivante. On interroge donc,
# toutes les heures, le registre pour ces seules nouvelles références (rien si aucune n'est apparue).
def check_new_refs():
    """Vérifie seulement les images de registre absentes du dernier relevé (une requête par nouvelle image)."""
    if not Upd.data.get("checked"):
        return
    known = Upd.data.get("images") or {}
    inv = docker_inventory()
    new = {ref: parse_ref(ref) for ref, e in inv.items()
           if parse_ref(ref) and e["local"] and ref not in known}
    # Tag daté ou versionné dont la liste des tags n'a jamais été lue (relevé fait avant le suivi des tags
    # versionnés, ou lecture échouée) : on la lit sans attendre la vérification hebdomadaire.
    for ref, e in inv.items():
        pr = parse_ref(ref)
        r = known.get(ref) or {}
        if (pr and e["local"] and r.get("remote") and "tags_at" not in r
                and (DATED_TAG.match(pr[2]) or VERSION_TAG.match(pr[2]))):
            new[ref] = pr
    # Image téléchargée après le relevé et différente du digest relevé : le registre a publié une version plus
    # récente entre-temps (cas d'un pull fait à la main, ou par hermes-update). Sans nouvelle requête, l'onglet
    # afficherait « mise à jour disponible » jusqu'à la vérification hebdomadaire suivante : on la refait pour elle.
    # Le pull est détecté par le changement d'image locale (local_id noté au relevé), et non par la date de
    # création de l'image : les images officielles Docker Hub (caddy, alpine…) ont une date reproductible
    # (SOURCE_DATE_EPOCH), souvent antérieure au relevé même pour une version publiée après.
    for ref, e in inv.items():
        r = known.get(ref) or {}
        if (parse_ref(ref) and e["local"] and r.get("remote") and r["remote"] not in e["local"]
                and e.get("current") != r.get("local_id")):
            new[ref] = parse_ref(ref)
    if not new:
        return
    with Upd.lock:
        if Upd.running:
            return
        Upd.running = True
    try:
        imgs = dict(known)
        for ref, pr in new.items():
            imgs[ref] = check_ref(pr, inv[ref].get("current"))
        Upd.data = {**Upd.data, "images": imgs}
        try:
            UPD_FILE.write_text(json.dumps(Upd.data, indent=1))
        except OSError:
            pass
        _cache.pop("updates", None)
        _cache.pop("updview", None)
        say(_("Mises à jour : image(s) vérifiée(s) hors relevé hebdomadaire : ") + ", ".join(sorted(new)))
    finally:
        Upd.running = False


# Vérification « réseau » complète (au plus une fois par semaine) : digest de chaque image venant d'un registre,
# puis sources des images locales. Upd.running évite deux vérifications simultanées. Le résultat est enregistré
# et les caches de l'onglet sont vidés pour que la page voie tout de suite le nouvel état.
def check_updates():
    """Interroge les registres (une requête par image) et enregistre le résultat dans data/updates.json."""
    with Upd.lock:
        if Upd.running:
            return
        Upd.running = True
    try:
        say(_("Mises à jour : vérification des images Docker…"))
        res = {}
        for ref, e in docker_inventory().items():
            pr = parse_ref(ref)
            if not pr or not e["local"]:
                continue  # épinglée par digest ou construite localement : rien à comparer
            res[ref] = check_ref(pr, e.get("current"))
        try:
            sources = check_sources(docker_inventory())
        except Exception as ex:  # noqa: BLE001
            sources = {}
            say(_("Mises à jour : sources des images locales non vérifiées ({0})", ex))
        repos = {}
        for path in extra_repos():
            try:
                repos[path] = check_repo(path)
            except Exception as ex:  # noqa: BLE001
                repos[path] = {"error": str(ex)[:160]}
        Upd.data = {"checked": time.time(), "images": res, "sources": sources, "repos": repos,
                    "npm_installed": Upd.data.get("npm_installed", {})}
        try:
            UPD_FILE.write_text(json.dumps(Upd.data, indent=1))
        except OSError:
            pass
        _cache.pop("updates", None)
        _cache.pop("updview", None)
        n = sum(1 for ref, r in res.items() if r.get("remote"))
        say(_("Mises à jour : {0} images interrogées ({1} réponses)", len(res), n))
    finally:
        Upd.running = False


# Thread de fond : 30 s après le démarrage, puis toutes les heures, regarde si la dernière vérification date
# de plus de 7 jours ; sinon, vérifie seulement les images apparues depuis (check_new_refs). En cas d'échec, on note quand même la date, pour ne pas réessayer toutes les heures.
def update_scheduler():
    """Vérifie si la dernière vérification date de plus de 7 jours (au démarrage puis toutes les heures)."""
    time.sleep(30)
    while True:
        if time.time() - Upd.data.get("checked", 0) >= UPD_EVERY:
            try:
                check_updates()
            except Exception as e:  # noqa: BLE001
                say(_("Mises à jour : échec de la vérification ({0})", e))
                Upd.data = {**Upd.data, "checked": time.time(), "error": str(e)[:200]}  # nouvel essai dans 7 jours
        else:
            try:
                check_new_refs()
            except Exception as e:  # noqa: BLE001
                say(_("Mises à jour : nouvelles images non vérifiées ({0})", str(e)[:120]))
            try:
                check_new_repos()
            except Exception as e:  # noqa: BLE001
                say(_("Mises à jour : nouveaux dépôts non vérifiés ({0})", str(e)[:120]))
            try:
                check_new_npm()
            except Exception as e:  # noqa: BLE001
                say(_("Mises à jour : nouveaux paquets npm non vérifiés ({0})", str(e)[:120]))
            try:
                recheck_moved_repos()
            except Exception as e:  # noqa: BLE001
                say(_("Mises à jour : dépôts mis à jour localement non revérifiés ({0})", str(e)[:120]))
        time.sleep(3600)


# Réponse de /api/updates : l'état est recalculé à partir de Docker (local, sans réseau) et comparé au dernier
# relevé hebdomadaire. Étapes :
#   1. statut de chaque image : pinned (épinglée), local (construite ici), error, unknown, ok ou update ;
#   2. regroupement des conteneurs par projet compose (ou conteneur isolé) ;
#   3. pour chaque groupe : commandes à copier et notes explicatives ;
#   4. statut global du groupe (le plus « urgent » de ses lignes) et tri pour afficher l'urgent en premier.
def compose_indent(d):
    """Retrait des clés de services dans le docker-compose.yml du dossier d (deux espaces par défaut)."""
    try:
        lines = (Path(d) / "docker-compose.yml").read_text(encoding="utf-8").splitlines()
        i = next(k for k, l in enumerate(lines) if re.match(r"^services:\s*(#.*)?$", l))
        m = next(re.match(r"^( +)[A-Za-z0-9]", l) for l in lines[i + 1:] if l.strip() and not l.lstrip().startswith("#"))
        return m.group(1) if m else "  "
    except (OSError, StopIteration, AttributeError):
        return "  "


def updates_view():
    """État des mises à jour, groupé par projet compose (ou conteneur isolé), avec les commandes à lancer."""
    try:
        inv = docker_inventory()
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:200], "checked": Upd.data.get("checked"), "groups": [], "count": 0}
    remote = Upd.data.get("images", {})
    for ref, e in inv.items():
        pr, r = parse_ref(ref), remote.get(ref, {})
        e["status"] = ("pinned" if not pr else "local" if not e["local"] else "error" if r.get("error")
                       else "unknown" if not r.get("remote") else "update" if r["remote"] not in e["local"]
                       else "newer" if r.get("newer") else "ok")
        e["error"] = r.get("error")
        e["newer"], e["newer_count"] = r.get("newer"), r.get("newer_count", 0)
    groups = {}
    for e in inv.values():
        for c in e["containers"]:
            key = ("p", c["project"], c["dir"]) if c["project"] else ("c", c["name"], None)
            g = groups.setdefault(key, {"name": key[1], "dir": key[2], "compose": key[0] == "p", "rows": []})
            g["rows"].append({"container": c["name"], "service": c["service"], "state": c["state"], "image": e["image"],
                              "status": "restart" if e["status"] in ("ok", "local", "newer") and c["stale"] else e["status"],
                              "error": e["error"], "created": e["created"], "newer": e["newer"],
                              "newer_count": e["newer_count"]})
    out = []
    for g in groups.values():
        upd = [r for r in g["rows"] if r["status"] == "update"]
        loc = [r for r in g["rows"] if r["status"] == "local"]
        rst = [r for r in g["rows"] if r["status"] == "restart"]
        cmds, notes = [], []
        # Bloc shell généré : l'état du service est testé au moment où l'utilisateur lance la commande, pas au moment
        # de l'affichage. « --no-deps » évite de démarrer les autres services du projet.
        def restart_if_running(svc):
            # vérifié au moment de lancer la commande : relancé seulement s'il tourne, sinon laissé arrêté
            return (f'if [ -n "$(docker compose ps -q --status running {svc})" ]; then\n'
                    f'  docker compose up -d --no-deps {svc}\n'
                    'else\n  echo "' + _("{0} arrêté : laissé arrêté", svc) + '"\nfi')

        # Image d'un registre mise à jour : pull du service, puis relance conditionnelle.
        if upd and g["compose"]:
            svcs = sorted({r["service"] for r in upd})
            cmds += [f"cd {g['dir']}" if g["dir"] else _("# dossier du projet compose « {0} »", g['name']),
                     "docker compose pull " + " ".join(svcs)] + [restart_if_running(v) for v in svcs]
            notes.append(_("Un service en marche est relancé avec la nouvelle image (coupure de quelques secondes")
                         + (_(" ; le modèle chargé est déchargé)") if "llama-swap" in g["name"] else ")")
                         + _(" ; un service arrêté reste arrêté et utilisera la nouvelle image à son prochain démarrage."))
        elif upd:
            cmds += [f"docker pull {upd[0]['image']}"]
            notes.append(_("Conteneur hors compose : s'il tourne, le recréer avec ses options d'origine (voir docker inspect {0}) ; s'il est arrêté, la nouvelle image servira à sa prochaine création.", g['name']))
        # Image épinglée sur un tag daté ou versionné, version plus récente publiée : changer le tag dans le compose, télécharger,
        # relancer si le service tourne. Information seulement (pas dans le compteur de l'onglet).
        nwr = [r for r in g["rows"] if r["status"] == "newer"]
        # « update_hold » du service de config.json : services compose dont le tag ne change qu'à la main, après
        # validation (ex. strata-qwen4). Ils restent « à jour » avec la mention de la version publiée, et les
        # commandes ne touchent pas à leur ligne image: (sed limité au bloc des autres services).
        svc_h = next((x for x in SERVICES.values() if g["dir"]
                      and Path(x["dir"]).expanduser().resolve() == Path(g["dir"]).resolve()), None) if g["compose"] else None
        hold = set((svc_h or {}).get("update_hold") or [])
        held = [r for r in nwr if r["service"] in hold]
        for r in held:
            r["status"], r["held"] = "ok", True
        nwr = [r for r in nwr if r["service"] not in hold]
        if held:
            notes.append(_("Non inclus (« update_hold ») : {0} ; son tag ne change qu'à la main, après validation.",
                           ", ".join(sorted({r["service"] for r in held}))))
        if nwr and not upd and g["compose"]:
            r0 = nwr[0]
            new_ref = r0["image"].rsplit(":", 1)[0] + ":" + r0["newer"]
            svcs = sorted({r["service"] for r in nwr})
            if hold:
                # un service est déclaré dans « update_hold » (même déjà à jour) : une plage sed par service à mettre
                # à jour, de sa ligne « <service>: » à la clé suivante de même niveau, pour ne jamais toucher aux autres
                ind = compose_indent(g["dir"])
                sed = "sed -i " + " ".join(f"-e '/^{ind}{v}:/,/^{ind}[^ #]/ s#{r0['image']}#{new_ref}#'" for v in svcs) + " docker-compose.yml"
            else:
                sed = f"sed -i 's#{r0['image']}#{new_ref}#' docker-compose.yml"
            cmds += [f"cd {g['dir']}" if g["dir"] else _("# dossier du projet compose « {0} »", g['name']),
                     "cp docker-compose.yml docker-compose.yml.bak-tag",
                     sed,
                     "docker compose pull " + " ".join(svcs)] + [restart_if_running(v) for v in svcs]
            notes.append(_("Image épinglée sur {0} ; {1} version(s) plus récente(s), la dernière : {2}. À tester avant de l'adopter", r0['image'].rsplit(':', 1)[1], r0['newer_count'], r0['newer'])
                         + (_(" (relancer le Bench des modèles pour comparer)") if "llama-swap" in g["name"] else "")
                         + _(" ; retour arrière : remettre l'ancien tag (docker-compose.yml.bak-tag) puis docker compose up -d."))
        # Image déjà téléchargée mais conteneur en marche sur l'ancienne : il ne reste qu'à relancer.
        if rst and not upd:
            if g["compose"]:
                cmds += [f"cd {g['dir']}" if g["dir"] else _("# dossier du projet compose « {0} »", g['name'])] + \
                        [restart_if_running(v) for v in sorted({r["service"] for r in rst})]
            else:
                cmds += [_("# recréer le conteneur « {0} » avec ses options d'origine (voir docker inspect {0})", g['name'])]
            notes.append(_("La nouvelle image est téléchargée mais le conteneur tourne encore sur l'ancienne : il reste à le relancer."))
        # Image construite localement : on regarde ses sources (dépôt git, base, npm) pour savoir s'il faut
        # faire un git pull, reconstruire l'image (en gardant l'ancienne sous le tag :previous) et la relancer.
        g["sources"] = []
        if loc and g["compose"] and g["dir"]:
            try:
                src, srows = source_rows(g, inv)
            except Exception as ex:  # noqa: BLE001
                src, srows = {"builds": {}, "repos": []}, [{"kind": "erreur", "name": g["dir"], "status": "error",
                                                            "detail": str(ex)[:160]}]
            g["sources"] = srows
            sst = {r["status"] for r in srows}
            built = sorted(s for s in src["builds"] if s in {r["service"] for r in loc})
            if "update" in sst or "rebuild" in sst:
                cmds.append(f"cd {g['dir']}")
                for r in srows:
                    if r["kind"] == "git" and r["status"] == "update":
                        cmds.append(f"git -C {r['rel']} pull" if r["rel"] != "." else "git pull")
                needs_build = any(r["status"] in ("update", "rebuild") and (r["kind"] in ("base", "npm") or r.get("context"))
                                  for r in srows)
                if needs_build and built:
                    for e in sorted({r["image"] for r in loc}):
                        cmds.append(f"docker tag {e} {e.rsplit(':', 1)[0] if ':' in e.rsplit('/', 1)[-1] else e}:previous   " + _("# retour arrière possible"))
                    nc = " --no-cache" if any(r["kind"] == "npm" and r["status"] == "update" for r in srows) else ""
                    # « build_env » du service (config.json) : variables passées au build, ex. le commit des sources
                    # que le Dockerfile de Strata exige (.git n'est pas copié dans le build).
                    svc_b = next((x for x in SERVICES.values()
                                  if Path(x["dir"]).expanduser().resolve() == Path(g["dir"]).resolve()), None)
                    benv = " ".join(f"{k}={v}" for k, v in ((svc_b or {}).get("build_env") or {}).items())
                    cmds.append((benv + " " if benv else "") + f"docker compose build --pull{nc} " + " ".join(built))
                    cmds += [restart_if_running(v) for v in built]
                    notes.append("Reconstruction de l'image" + (" sans cache (paquets npm)" if nc else "")
                                 + _(" puis relance seulement si le service tourne ; l'ancienne image reste disponible sous le tag :previous."))
                if any(r["kind"] == "git" and r["status"] == "update" and not r.get("context") for r in srows):
                    # Code monté dans le conteneur (Maya) : la compilation se fait dans le conteneur, selon la procédure
                    # du projet. Si le service de config.json donne ses étapes (« update_steps »), on les ajoute à la
                    # suite ; elles sont placées en dernier car elles peuvent être interactives.
                    svc = next((x for x in SERVICES.values()
                                if Path(x["dir"]).expanduser().resolve() == Path(g["dir"]).resolve()), None)
                    steps = (svc or {}).get("update_steps") or []
                    if steps:
                        cmds += steps
                        notes.append(_("Le dépôt est monté dans le conteneur : après le git pull, le moteur se recompile avec la procédure du projet (dernières commandes, éventuellement interactives : les lancer en dernier). ")
                                     + ((svc or {}).get("update_note") or ""))
                    else:
                        notes.append(_("Le dépôt mis à jour n'est pas le contexte de build de l'image (code monté dans le conteneur) : après le git pull, refaire l'étape de compilation du projet comme à l'installation (voir sa documentation) avant de relancer le service. Les étapes peuvent être décrites dans config.json (« update_steps » du service) pour apparaître ici."))
        # Service de config.json correspondant au projet : dépôts supplémentaires suivis (« update_repos ») et,
        # avec « update_replace », sa propre procédure de mise à jour (« update_steps ») à la place du pull
        # + relance standard (Hermes : hermes-update ouvre le pare-feu, met à jour l'agent, réinstalle les dépendances).
        svc_u = next((x for x in SERVICES.values() if g["dir"]
                      and Path(x["dir"]).expanduser().resolve() == Path(g["dir"]).resolve()), None) if g["compose"] else None
        if svc_u and svc_u.get("update_repos"):
            try:
                g["sources"] = g["sources"] + repo_rows(svc_u)
            except Exception as ex:  # noqa: BLE001
                g["sources"] = g["sources"] + [{"kind": "erreur", "name": "update_repos", "status": "error", "detail": str(ex)[:160]}]
        repo_upd = any(r.get("declared") and r["status"] == "update" for r in g["sources"])
        if svc_u and svc_u.get("update_replace") and (upd or rst or repo_upd):
            cmds = [f"cd {g['dir']}"] + list(svc_u["update_steps"])
            notes = [n for n in notes if n.startswith(_("Image épinglée"))]
            notes.append((_("Mise à jour par la procédure du service (« update_steps ») au lieu du pull + relance standard. ")
                          + (svc_u.get("update_note") or "")).strip())
        elif repo_upd and svc_u and svc_u.get("update_steps"):
            cmds += [f"cd {g['dir']}"] + list(svc_u["update_steps"])
            notes.append((_("Dépôt suivi en retard : procédure du service (« update_steps »). ") + (svc_u.get("update_note") or "")).strip())
        if any(c.startswith(("docker compose pull", "docker compose build", "docker pull")) or "up -d" in c for c in cmds):
            cmds.append("docker image prune -f   " + _("# libère l'ancienne version"))
        # Statut du groupe : pour une image locale, on remplace « local » par le résultat de ses sources ; puis on garde
        # le statut le plus important selon l'ordre update > rebuild > restart > error > unknown > local > ok.
        st = [r["status"] for r in g["rows"]]
        if g["sources"] and "local" in st:
            sst = [r["status"] for r in g["sources"]]
            lst = ("update" if "update" in sst else "rebuild" if "rebuild" in sst else "error" if "error" in sst
                   else "unknown" if "unknown" in sst else "ok")
            st = [lst if x == "local" else x for x in st]
        dsr = [r["status"] for r in g["sources"] if r.get("declared")]
        if "update" in dsr:
            st.append("update")
        elif "error" in dsr:
            st.append("error")
        elif "unknown" in dsr:
            st.append("unknown")
        g["status"] = ("update" if "update" in st else "rebuild" if "rebuild" in st else "restart" if "restart" in st else "error" if "error" in st else
                       "unknown" if "unknown" in st else "local" if "local" in st else "newer" if "newer" in st else "ok")
        g["commands"], g["notes"] = cmds, notes
        out.append(g)
    order = {"update": 0, "rebuild": 1, "restart": 2, "error": 3, "unknown": 4, "newer": 5, "local": 6, "ok": 7, "pinned": 8}
    out.sort(key=lambda g: (order.get(g["status"], 9), g["name"]))
    checked = Upd.data.get("checked")
    return {"checked": checked, "next": checked + UPD_EVERY if checked else None, "running": Upd.running,
            "error": Upd.data.get("error"), "count": sum(g["status"] in ("update", "restart", "rebuild") for g in out), "groups": out}


# ================================================================ 9 bis. espace disque (onglet Disques)
# Une fois par nuit (heure « disk_scan.hour »), fab-dash mesure :
#   - les volumes de « disks » (occupation, évolution sur 7 jours, date estimée du seuil d'alerte) ;
#   - la taille des sous-dossiers de « disk_scan.top_dirs » (sans suivre les liens ni changer de système de fichiers,
#     un fichier à liens physiques multiples compté une seule fois) ;
#   - les fichiers de modèles des dossiers « disk_scan.model_dirs » (taille, dernier accès), signalés « orphelin »
#     quand aucun fichier de configuration ne les cite, « doublon » quand le même contenu existe ailleurs ;
#   - Docker (docker system df -v) : images sans conteneur, images pendantes, volumes, cache de build.
# Le résultat est enregistré dans data/disks.json. fab-dash affiche les commandes de nettoyage, il ne supprime rien.
DISK_FILE = DATA / "disks.json"
DISK_HIST = 60          # mesures gardées par volume et par dossier (une par nuit, soit deux mois)
DISK_REF_EXT = (".yml", ".yaml", ".json", ".env", ".toml", ".conf", ".ini", ".sh")


class Dsk:
    lock = threading.Lock()
    running = False
    data = {}


def load_disks():
    try:
        Dsk.data = json.loads(DISK_FILE.read_text())
    except Exception:  # noqa: BLE001
        Dsk.data = {}


def _dsk_cfg():
    return {**DEFAULTS["disk_scan"], **(CFG.get("disk_scan") or {})}


def _dsk_size(s):
    """« 9.83GB », « 512kB », « 0B » (unités décimales de Docker) -> octets."""
    m = re.match(r"^\s*([\d.]+)\s*([kKMGTP]?)i?B\s*$", s or "")
    if not m:
        return 0
    return int(float(m.group(1)) * {"": 1, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12, "P": 1e15}[m.group(2)])


def dir_size(root, seen, errs):
    """Taille occupée sur disque (blocs alloués) d'un dossier, sans suivre les liens ni sortir de son système de fichiers."""
    try:
        st = os.lstat(root)
    except OSError:
        errs.append(str(root))
        return 0
    dev, total, stack = st.st_dev, 0, [str(root)]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            if len(errs) < 20:
                errs.append(d)
            continue
        for e in entries:
            try:
                s = e.stat(follow_symlinks=False)
                is_dir = e.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if s.st_dev != dev:
                continue  # point de montage : autre disque
            if is_dir:
                stack.append(e.path)
                continue
            if s.st_nlink > 1:
                k = (s.st_dev, s.st_ino)
                if k in seen:
                    continue
                seen.add(k)
            total += s.st_blocks * 512
    return total


def _dsk_refs():
    """Texte des fichiers de configuration où un modèle peut être cité : config.yaml de llama-swap et son dossier,
    fichiers de configuration des dossiers des services et des dossiers de modèles (sans descendre), fichiers de
    « disk_scan.ref_files ». Il sert
    seulement à chercher des noms de fichiers ; son contenu n'est ni gardé ni affiché."""
    files = []
    if CFG["llama_swap"].get("config"):
        files.append(Path(CFG["llama_swap"]["config"]).expanduser())
    dirs = {Path(s["dir"]).expanduser() for s in SERVICES.values()}
    dirs |= {Path(m["path"]).expanduser() for m in _dsk_cfg()["model_dirs"]}  # ex. audiocpp-tts.json à côté des modèles
    if CFG["llama_swap"].get("dir"):
        dirs.add(Path(CFG["llama_swap"]["dir"]).expanduser())
    if CFG["llama_swap"].get("config"):
        dirs.add(Path(CFG["llama_swap"]["config"]).expanduser().parent)
    for d in dirs:
        try:
            files += [f for f in d.iterdir() if f.is_file() and (f.suffix in DISK_REF_EXT or f.name.startswith(".env"))]
        except OSError:
            pass
    files += [Path(f).expanduser() for f in _dsk_cfg()["ref_files"]]
    out = []
    for f in files:
        try:
            if f.stat().st_size < 2_000_000:
                out.append(f.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    return "\n".join(out)


COMPOSE_NAMES = ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")
IMAGE_LINE_RE = re.compile(r"""^\s*image:\s*["']?([^"'\s#]+)""")
ENV_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::?-([^}]*))?\}|\$([A-Za-z_][A-Za-z0-9_]*)")


def _img_norm(ref):
    """Référence d'image comparable à « dépôt:tag » de docker : sans digest, sans docker.io/ ni library/, tag latest par défaut."""
    ref = ref.split("@", 1)[0]
    for p in ("docker.io/", "index.docker.io/"):
        if ref.startswith(p):
            ref = ref[len(p):]
    if ref.startswith("library/"):
        ref = ref[len("library/"):]
    if ":" not in ref.rsplit("/", 1)[-1]:
        ref += ":latest"
    return ref


def _dsk_image_refs():
    """Images citées par une ligne « image: » active (hors commentaire) d'un fichier compose en service :
    docker-compose.yml (ou compose.yaml) des dossiers des services, de llama-swap et de chaque sous-dossier de
    « disk_scan.top_dirs », plus tout fichier de « disk_scan.ref_files » (ex. un compose de référence à garder). Les autres
    compose d'essai, de référence ou de sauvegarde (docker-compose.essai.yml, .bak…) et les commentaires ne comptent pas. ${VAR} est résolu par le .env
    du dossier, sinon par sa valeur par défaut."""
    dirs = {Path(s["dir"]).expanduser() for s in SERVICES.values() if s.get("dir")}
    if CFG["llama_swap"].get("dir"):
        dirs.add(Path(CFG["llama_swap"]["dir"]).expanduser())
    for top in _dsk_cfg()["top_dirs"]:
        try:
            dirs |= {Path(e.path) for e in os.scandir(Path(top).expanduser()) if e.is_dir(follow_symlinks=False)}
        except OSError:
            pass
    files = [d / n for d in dirs for n in COMPOSE_NAMES]
    files += [Path(f).expanduser() for f in _dsk_cfg()["ref_files"]]  # tout fichier listé, quel que soit son nom
    out = set()
    for f in files:
        try:
            if not f.is_file() or f.stat().st_size > 1_000_000:
                continue
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        env = {}
        try:
            for l in (f.parent / ".env").read_text(encoding="utf-8", errors="replace").splitlines():
                if "=" in l and not l.lstrip().startswith("#"):
                    k, v = l.split("=", 1)
                    env[k.strip()] = v.strip().strip('"').strip("'")
        except OSError:
            pass
        for l in lines:
            m = IMAGE_LINE_RE.match(l)
            if m:
                ref = ENV_VAR_RE.sub(lambda g: env.get(g.group(1) or g.group(3)) or (g.group(2) or ""), m.group(1))
                if ref and "$" not in ref:
                    out.add(_img_norm(ref))
    return out


SPLIT_RE = re.compile(r"-\d{5}-of-\d{5}(?=\.[^.]+$)")


def _dsk_cited(rel, refs):
    """Le fichier (ou un de ses dossiers, ou l'ensemble d'un modèle découpé) est-il cité dans refs ?"""
    p = Path(rel)
    names = [p.name, SPLIT_RE.sub("", p.name)] + list(p.parts[:-1])
    if SPLIT_RE.search(p.name):
        names.append(SPLIT_RE.split(p.name)[0])  # préfixe commun des morceaux
    return any(n and len(n) >= 4 and n in refs for n in names)


def _dsk_sig(path, size):
    import hashlib
    h = hashlib.sha1(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(1 << 20))
        if size > 2 << 20:
            f.seek(-(1 << 20), 2)
            h.update(f.read(1 << 20))
    return h.hexdigest()


def scan_models(cfg, refs):
    files, errs = [], []
    for md in cfg["model_dirs"]:
        root = Path(md["path"]).expanduser()
        stack = [root]
        while stack:
            d = stack.pop()
            try:
                with os.scandir(d) as sd:
                    it = list(sd)
            except OSError:
                errs.append(str(d))
                continue
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(Path(e.path))
                        continue
                    if not e.is_file(follow_symlinks=False):
                        continue
                    s = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if s.st_size < cfg["min_mb"] * 1_000_000:
                    continue
                rel = str(Path(e.path).relative_to(root))
                files.append({"path": e.path, "rel": rel, "dir": md["path"], "label": md.get("label") or root.name,
                              "size": s.st_blocks * 512 if s.st_blocks else s.st_size, "mtime": s.st_mtime, "atime": s.st_atime,
                              "ino": [s.st_dev, s.st_ino], "nlink": s.st_nlink,
                              "state": "used" if not md.get("orphans", True) or _dsk_cited(rel, refs) else "orphan"})
    # Doublons : même taille, puis même empreinte (début et fin du fichier) ; un lien physique n'est pas un doublon.
    by_size = {}
    for f in files:
        by_size.setdefault(f["size"], []).append(f)
    for group in by_size.values():
        if len(group) < 2:
            continue
        sigs = {}
        for f in group:
            try:
                sigs.setdefault(_dsk_sig(f["path"], f["size"]), []).append(f)
            except OSError:
                pass
        for same in sigs.values():
            first = same[0]
            for f in same[1:]:
                if f["ino"] == first["ino"]:
                    f["state"], f["dup_of"] = "hardlink", first["path"]
                else:
                    f["state"], f["dup_of"] = "dup", first["path"]
                    f["same_fs"] = f["ino"][0] == first["ino"][0]
    for f in files:
        f.pop("ino", None)
    files.sort(key=lambda f: (-f["size"]))
    return files, errs


def _df_table(lines, i):
    """Tableau texte de docker system df -v commençant à la ligne d'en-tête i -> liste de dictionnaires."""
    head = lines[i]
    cols = [(m.start(), m.group(0)) for m in re.finditer(r"\S+(?: \S+)*", head)]
    rows = []
    for l in lines[i + 1:]:
        if not l.strip():
            break
        f = re.split(r"\s{2,}", l.strip())
        if len(f) == len(cols):  # colonnes séparées par au moins deux espaces (cas normal)
            rows.append({name: f[k] for k, (_s, name) in enumerate(cols)})
        else:  # sinon, découpe aux positions des titres
            rows.append({name: l[start:(cols[k + 1][0] if k + 1 < len(cols) else None)].strip() for k, (start, name) in enumerate(cols)})
    return rows


def scan_docker():
    rc, out = run(["docker", "system", "df", "-v"], timeout=120)
    if rc != 0:
        raise RuntimeError(out.strip()[-200:] or "docker system df")
    lines = out.splitlines()
    res = {"images": [], "volumes": [], "cache": 0}
    for i, l in enumerate(lines):
        if l.startswith("REPOSITORY"):
            for r in _df_table(lines, i):
                res["images"].append({"repo": r.get("REPOSITORY", ""), "tag": r.get("TAG", ""), "id": r.get("IMAGE ID", ""),
                                      "size": _dsk_size(r.get("SIZE")), "unique": _dsk_size(r.get("UNIQUE SIZE")),
                                      "containers": int(r.get("CONTAINERS") or 0) if (r.get("CONTAINERS") or "0").isdigit() else 0})
        elif l.startswith("VOLUME NAME"):
            for r in _df_table(lines, i):
                res["volumes"].append({"name": r.get("VOLUME NAME", ""), "links": int(r.get("LINKS") or 0) if (r.get("LINKS") or "0").isdigit() else 0,
                                       "size": _dsk_size(r.get("SIZE"))})
        elif l.startswith("Build cache usage:"):
            res["cache"] = _dsk_size(l.split(":", 1)[1])
    rc, out = run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}\t{{.CreatedAt}}"], timeout=30)
    created = dict(x.split("\t", 1) for x in out.splitlines() if "\t" in x) if rc == 0 else {}
    for im in res["images"]:
        im["created"] = created.get(f"{im['repo']}:{im['tag']}", "")[:19]
    rc, out = run(["docker", "info", "--format", "{{.DockerRootDir}}"], timeout=15)
    root = out.strip() if rc == 0 else ""
    try:
        res["root"], res["root_dev"] = root, os.stat(root).st_dev
    except OSError:
        res["root"], res["root_dev"] = root, None
    return res


def _dsk_human(b):
    """Taille lisible (unités binaires, comme la page)."""
    for u in ("o", "Ko", "Mo", "Go", "To"):
        if b < 1024 or u == "To":
            return f"{b:.0f} {u}" if u in ("o", "Ko") else f"{b:.1f} {u}".replace(".", ",")
        b /= 1024


def _hist_add(h, key, ts, val):
    lst = h.setdefault(key, [])
    lst.append([ts, val])
    del lst[:-DISK_HIST]


def start_disk_scan():
    """Lance l'analyse en fond si aucune n'est en cours ; renvoie False sinon."""
    with Dsk.lock:
        if Dsk.running:
            return False
        Dsk.running = True
    _cache.pop("diskview", None)
    threading.Thread(target=_scan_disks, daemon=True).start()
    return True


def scan_disks():
    """Analyse complète dans le thread appelant (au plus une à la fois)."""
    with Dsk.lock:
        if Dsk.running:
            return
        Dsk.running = True
    _scan_disks()


def _scan_disks():
    """Analyse complète, enregistrée dans data/disks.json ; Dsk.running est déjà à True."""
    try:
        say(_("Disques : analyse en cours…"))
        cfg, now, old = _dsk_cfg(), time.time(), Dsk.data
        hist = old.get("hist", {})
        vols = []
        for d in CFG["disks"]:
            path, label = (d["path"], d.get("label")) if isinstance(d, dict) else (d, None)
            p = os.path.expanduser(path)
            try:
                u = shutil.disk_usage(p)
                vols.append({"path": path, "label": label or path, "total": u.total, "used": u.used, "free": u.free,
                             "dev": os.stat(p).st_dev})
                _hist_add(hist, "vol:" + path, now, u.used)
            except OSError:
                pass
        seen, errs, dirs = set(), [], []
        for top in cfg["top_dirs"]:
            tp = Path(top).expanduser()
            try:
                kids = [e for e in os.scandir(tp) if e.is_dir(follow_symlinks=False)]
            except OSError:
                errs.append(str(tp))
                continue
            for e in kids:
                size = dir_size(e.path, seen, errs)
                try:
                    dev = os.lstat(e.path).st_dev
                except OSError:
                    dev = None
                dirs.append({"top": top, "name": e.name, "path": e.path, "size": size, "dev": dev})
                _hist_add(hist, "dir:" + e.path, now, size)
        dirs.sort(key=lambda x: -x["size"])
        try:
            models, merr = scan_models(cfg, _dsk_refs()) if cfg["model_dirs"] else ([], [])
        except Exception as ex:  # noqa: BLE001
            models, merr = [], [str(ex)[:160]]
        dk, derr = None, None
        if cfg["docker"]:
            try:
                dk = scan_docker()
            except Exception as ex:  # noqa: BLE001
                derr = str(ex)[:200]
        Dsk.data = {"scanned": now, "volumes": vols, "dirs": dirs, "models": models, "docker": dk, "docker_error": derr,
                    "errors": (errs + merr)[:20], "hist": hist}
        try:
            DISK_FILE.write_text(json.dumps(Dsk.data))
        except OSError:
            pass
        _cache.pop("diskview", None)
        say(_("Disques : analyse terminée ({0} dossiers, {1} fichiers de modèles)", len(dirs), len(models)))
    finally:
        Dsk.running = False


def disk_scheduler():
    """Première analyse une minute après le démarrage si aucune n'existe, puis chaque nuit à l'heure choisie."""
    time.sleep(60)
    while True:
        cfg = _dsk_cfg()
        last = Dsk.data.get("scanned", 0)
        due = not last or (datetime.now().hour == cfg["hour"] and time.time() - last > 20 * 3600)
        if cfg["enabled"] and due:
            try:
                scan_disks()
            except Exception as e:  # noqa: BLE001
                say(_("Disques : échec de l'analyse ({0})", str(e)[:160]))
                Dsk.data = {**Dsk.data, "scanned": time.time()}
        time.sleep(600)


def _growth(hist, key, days=7):
    """Évolution sur « days » jours (par rapport à la plus ancienne mesure si l'historique est plus court)."""
    lst = hist.get(key) or []
    if len(lst) < 2:
        return None, None
    now_ts, now_v = lst[-1]
    ref = next((x for x in reversed(lst) if now_ts - x[0] >= days * 86400 - 3600), lst[0])
    span = (now_ts - ref[0]) / 86400
    return now_v - ref[1], span


def disks_view():
    """Réponse de /api/disks : mesures de la dernière analyse, alertes et commandes de nettoyage."""
    import shlex
    cfg, d = _dsk_cfg(), Dsk.data
    hist = d.get("hist", {})
    nxt = None
    if cfg["enabled"]:
        t = datetime.now().replace(minute=0, second=0, microsecond=0)
        t = t.replace(hour=cfg["hour"])
        nxt = t.timestamp() + (86400 if t.timestamp() <= time.time() else 0)
    vols = []
    for v in d.get("volumes", []):
        try:
            u = shutil.disk_usage(os.path.expanduser(v["path"]))  # occupation actuelle (sans attendre la nuit)
            v = {**v, "total": u.total, "used": u.used, "free": u.free}
        except OSError:
            pass
        pct = 100 * v["used"] / v["total"] if v["total"] else 0
        g, span = _growth(hist, "vol:" + v["path"])
        days = None
        if g and g > 0 and span and pct < cfg["alert"]:
            days = (cfg["alert"] / 100 * v["total"] - v["used"]) / (g / span)
        vols.append({"path": v["path"], "label": v["label"], "total": v["total"], "used": v["used"], "free": v["free"],
                     "pct": round(pct, 1), "growth": g, "span": span and round(span, 1), "days_to_alert": days and round(days),
                     "alert": pct >= cfg["alert"], "dev": v.get("dev")})
    dk = d.get("docker") or {}
    dirs = [{**x, "growth": _growth(hist, "dir:" + x["path"])[0]} for x in d.get("dirs", [])]
    # Répartition : pour chaque volume, ses dossiers mesurés (les 6 plus gros), Docker s'il est dessus, et le reste
    docker_total = sum(i["unique"] for i in dk.get("images", [])) + sum(x["size"] for x in dk.get("volumes", [])) + dk.get("cache", 0)
    devs = set()
    for v in vols:
        if v["dev"] in devs:  # deux chemins du même volume : une seule répartition
            v["parts"] = []
            continue
        devs.add(v["dev"])
        parts = [x for x in dirs if x["dev"] == v["dev"]]
        top = [{"name": x["name"], "size": x["size"], "model": any(Path(m["path"]).expanduser().resolve().is_relative_to(Path(x["path"]).resolve())
                                                                   or Path(x["path"]).resolve().is_relative_to(Path(m["path"]).expanduser().resolve())
                                                                   for m in cfg["model_dirs"])} for x in parts[:6]]
        rest = sum(x["size"] for x in parts[6:])
        if rest:
            top.append({"name": _("autres dossiers"), "size": rest})
        if dk and dk.get("root_dev") == v["dev"] and docker_total:
            top.append({"name": "Docker", "size": docker_total, "docker": True})
        other = v["used"] - sum(x["size"] for x in top)
        if other > 0:
            top.append({"name": _("reste du volume"), "size": other, "other": True})
        v["parts"] = top if parts or len(top) > 1 else []
    # Modèles : orphelins et doublons récupérables, avec leurs commandes
    models = d.get("models", [])
    mcmds = []
    for m in models:
        q = shlex.quote(m["path"])
        if m["state"] == "orphan":
            mcmds.append(f"rm -i -- {q}")
        elif m["state"] == "dup":
            mcmds.append(f"ln -f -- {shlex.quote(m['dup_of'])} {q}" if m.get("same_fs") else
                         _("# {0} : copie de {1} sur un autre disque (lien physique impossible)", m["path"], m["dup_of"]))
    mrec = sum(m["size"] for m in models if m["state"] in ("orphan", "dup"))
    # Docker : images sans conteneur. Gardées : celles citées par une ligne « image: » active d'un compose en service (ex. tag figé d'un
    # service arrêté) et, par dépôt encore utilisé, la plus récente des autres (retour arrière possible).
    imgs, dcmds, drec, notes = [], [], 0, []
    if dk:
        irefs = _dsk_image_refs()
        used_repos = {i["repo"] for i in dk["images"] if i["containers"]}
        cand = {}
        for i in dk["images"]:
            ref = f"{i['repo']}:{i['tag']}"
            row = {**i, "ref": ref}
            if i["containers"]:
                row["state"] = "used"
            elif i["repo"] == "<none>":
                row["state"] = "dangling"
            elif _img_norm(ref) in irefs:
                row["state"] = "cited"
            else:
                row["state"] = "unused"
                cand.setdefault(i["repo"], []).append(row)
            imgs.append(row)
        for repo, rows in cand.items():
            if repo in used_repos:
                keep = max(rows, key=lambda r: r["created"])
                keep["state"] = "rollback"
        rm = [r for r in imgs if r["state"] == "unused"]
        if rm:
            dcmds += [f"docker image rm {shlex.quote(r['ref'])}" for r in rm]
        dang = [r for r in imgs if r["state"] == "dangling"]
        if dang:
            dcmds.append("docker image prune -f")
        if dk.get("cache"):
            dcmds.append("docker builder prune -f --filter until=168h")
        drec = sum(r["unique"] for r in rm + dang)
        if any(r["state"] == "rollback" for r in imgs):
            notes.append(_("Gardée pour un retour arrière : l'image la plus récente d'un dépôt encore utilisé ; à supprimer à la main une fois la nouvelle version validée."))
        # Volumes sans conteneur : les anonymes (nom de 64 caractères hexadécimaux, restes d'anciens conteneurs) sont
        # proposés à la suppression par « docker volume prune » (qui, depuis Docker 23, ne touche qu'à eux) ; les volumes
        # nommés sans conteneur peuvent contenir des données voulues : signalés, jamais dans les commandes.
        dvols = dk.get("volumes", [])  # volumes Docker (ne pas confondre avec vols, les disques)
        anon = [x for x in dvols if x["links"] == 0 and re.fullmatch(r"[0-9a-f]{64}", x["name"])]
        named_free = [x for x in dvols if x["links"] == 0 and x not in anon]
        if anon:
            dcmds.insert(len(dcmds) - (1 if dk.get("cache") else 0), "docker volume prune -f")
            drec += sum(x["size"] for x in anon)
            notes.append(_("{0} volume(s) anonyme(s) sans conteneur ({1}) : restes d'anciens conteneurs. « docker volume prune -f » ne supprime que les volumes anonymes inutilisés (Docker 23 et plus ; avant, il supprime aussi les volumes nommés sans conteneur).",
                           len(anon), _dsk_human(sum(x["size"] for x in anon))))
        if named_free:
            notes.append(_("Volumes nommés sans conteneur : non inclus dans les commandes (ils peuvent contenir des données) ; docker volume rm <nom> après vérification."))
        imgs.sort(key=lambda r: ({"unused": 0, "dangling": 1, "rollback": 2, "cited": 3, "used": 4}[r["state"]], -r["unique"]))
    return {"enabled": cfg["enabled"], "scanned": d.get("scanned"), "next": nxt, "running": Dsk.running, "alert_pct": cfg["alert"],
            "volumes": vols, "dirs": dirs[:12], "models": models, "model_cmds": mcmds, "model_recoverable": mrec,
            "model_dirs": bool(cfg["model_dirs"]),
            "docker": {"images": imgs, "volumes": [x for x in dk.get("volumes", []) if not re.fullmatch(r"[0-9a-f]{64}", x["name"]) or x["links"]],
                       "anon_count": len([x for x in dk.get("volumes", []) if x["links"] == 0 and re.fullmatch(r"[0-9a-f]{64}", x["name"])]),
                       "anon_size": sum(x["size"] for x in dk.get("volumes", []) if x["links"] == 0 and re.fullmatch(r"[0-9a-f]{64}", x["name"])),
                       "cache": dk.get("cache", 0), "root": dk.get("root", ""),
                       "commands": dcmds, "recoverable": drec, "notes": notes} if dk else None,
            "docker_error": d.get("docker_error"), "errors": d.get("errors", []),
            "recoverable": mrec + drec + (dk.get("cache", 0) if dk else 0)}


def disks_alert():
    """Nombre de volumes au-dessus du seuil (point rouge de l'onglet) ; None tant qu'aucune analyse n'existe."""
    if not Dsk.data.get("scanned"):
        return None
    cfg = _dsk_cfg()
    n = 0
    for v in Dsk.data.get("volumes", []):
        try:
            u = shutil.disk_usage(os.path.expanduser(v["path"]))
            n += 100 * u.used / u.total >= cfg["alert"]
        except OSError:
            pass
    return n


# ================================================================ 10. serveur HTTP
# BaseHTTPRequestHandler : une instance par requête ; do_GET / do_POST sont appelées selon la méthode.
# ThreadingHTTPServer (voir main) traite chaque requête dans son propre thread.
#   timeout : un client qui ouvre une connexion sans rien envoyer est coupé au bout de 30 s ;
#   CSP     : « Content-Security-Policy » de la page, qui limite ce qu'elle peut charger (scripts et styles
#             de la page uniquement, appels réseau vers fab-dash seulement, iframes autorisées pour les onglets).
class H(BaseHTTPRequestHandler):
    server_version = "fab-dash"
    timeout = 30  # un client qui n'envoie pas son corps libère le thread au bout de 30 s
    CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
           "img-src 'self' data:; connect-src 'self'; frame-src http: https:; object-src 'none'; "
           "base-uri 'none'; form-action 'none'")

    # Désactive le journal d'accès par défaut (une ligne par requête, toutes les secondes : trop bavard).
    def log_message(self, *a):
        pass

    # Envoie une réponse : un dictionnaire devient du JSON. no-store : le navigateur ne doit pas mettre en cache
    # des données qui changent sans arrêt. nosniff : le navigateur respecte le type annoncé.
    def reply(self, code, body, ctype="application/json"):
        raw = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if ctype == "text/html":
            self.send_header("Content-Security-Policy", self.CSP)
        self.end_headers()
        self.wfile.write(raw)

    # Authentification HTTP Basic, seulement si DASH_PASSWORD est défini. Le navigateur envoie « Basic » + base64
    # de « utilisateur:mot de passe ». hmac.compare_digest compare en temps constant (une comparaison normale
    # s'arrête au premier caractère différent, ce qui laisserait deviner le mot de passe en mesurant le temps).
    def authed(self):
        if not PASSWORD:
            return True
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                pw = base64.b64decode(h[6:]).decode().split(":", 1)[1]
                if hmac.compare_digest(pw.encode(), PASSWORD.encode()):
                    return True
            except Exception:  # noqa: BLE001
                pass
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="fab-dash"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def do_GET(self):
        self._safe(self._get)

    # POST /api/config : {"config": {...}, "password": "...", "check": true|false}. « check » vérifie sans
    # enregistrer. Enregistrer exige DASH_SETTINGS_PASSWORD, sauf avec DASH_SETTINGS_OPEN=1 ; un mot de passe faux
    # retarde la réponse (1 s, puis plus), pour rendre les essais en série inutilisables.
    def _config(self, body):
        user = body.get("config")
        if body.get("check"):
            try:
                validate_user_config(user)
            except ConfigError as e:
                return self.reply(400, {"error": str(e)})
            return self.reply(200, {"ok": True})
        if not SETTINGS_OPEN and not SETTINGS_PASSWORD:
            return self.reply(403, {"error": _("enregistrement désactivé : ajoutez DASH_SETTINGS_PASSWORD=<mot de passe> (ou DASH_SETTINGS_OPEN=1 pour enregistrer sans mot de passe) dans .env, puis sudo systemctl restart fab-dash")})
        pw = body.get("password")
        if not SETTINGS_OPEN and (not isinstance(pw, str) or not hmac.compare_digest(pw.encode(), SETTINGS_PASSWORD.encode())):
            Settings.fails += 1
            time.sleep(min(10, Settings.fails))
            say(_("Paramètres : mot de passe refusé"))
            return self.reply(403, {"error": "mot de passe incorrect"})
        Settings.fails = 0
        if Task.busy:
            return self.reply(409, {"error": _("occupé : {0} ; réessayez à la fin de l'action", Task.busy)})
        try:
            pending = apply_config(user)
        except ConfigError as e:
            return self.reply(400, {"error": str(e)})
        say(_("Paramètres : configuration enregistrée et appliquée") + (_(" (redémarrage requis pour : {0})", ', '.join(pending)) if pending else ""))
        return self.reply(200, {"ok": True, "pending_restart": pending})

    def do_POST(self):
        self._safe(self._post)

    # Filet de sécurité : une exception imprévue renvoie une erreur 500 en JSON (affichée par la page) au lieu de
    # couper la connexion. Un client qui ferme la page pendant la réponse (BrokenPipe) n'est pas une erreur.
    def _safe(self, handler):
        """Exécute le handler ; toute exception donne une réponse 500 JSON au lieu d'une connexion coupée."""
        try:
            handler()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(_("fab-dash : erreur sur {0} {1} : {2!r}\n", self.command, self.path, e))
            try:
                self.reply(500, {"error": f"erreur interne : {e}"})
            except Exception:  # noqa: BLE001  (en-têtes déjà envoyés)
                pass

    # Routes en lecture (GET). Elles ne modifient rien.
    def _get(self):
        if not self.authed():
            return
        u = urllib.parse.urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self.reply(200, (HERE / "index.html").read_bytes(), "text/html")
        m = re.fullmatch(r"/locales/(fr|en|es)\.json", u.path)
        if m:  # traductions de l'interface (section "ui")
            f = HERE / "locales" / f"{m.group(1)}.json"
            return self.reply(200, f.read_bytes(), "application/json") if f.exists() else self.reply(200, {})
        if u.path == "/aide.md":  # onglet Aide, relu à chaque demande : aide.md (texte personnel) s'il existe, sinon aide.<langue>.md
            lang = CFG.get("lang", "fr")
            f = next((x for x in (HERE / "aide.md", HERE / f"aide.{lang}.md", HERE / "aide.fr.md") if x.exists()), None)
            return self.reply(200, fill_aide(f.read_text(encoding="utf-8")).encode("utf-8"), "text/markdown") if f else self.reply(404, {"error": _("aide.md absent")})
        if u.path == "/api/state":
            return self.reply(200, snapshot())
        if u.path == "/api/metrics":
            since = num(urllib.parse.parse_qs(u.query).get("since", ["0"])[0]) or 0
            return self.reply(200, metrics(since))
        if u.path == "/api/updates":
            return self.reply(200, cached("updview", 15, updates_view))
        if u.path == "/api/disks":
            return self.reply(200, cached("diskview", 10, disks_view))
        if u.path == "/api/config":
            return self.reply(200, {"config": read_user_config(), "effective": CFG, "defaults": DEFAULTS,
                                    "file": str(CONFIG_FILE), "protected": not SETTINGS_OPEN, "password_set": bool(SETTINGS_PASSWORD),
                                    "pending_restart": Settings.pending, "restart_keys": list(RESTART_KEYS)})
        if u.path == "/api/compose-projects":
            try:
                return self.reply(200, {"projects": compose_projects()})
            except Exception as e:  # noqa: BLE001
                return self.reply(200, {"projects": [], "error": str(e)[:200]})
        if u.path == "/api/logs":
            src = urllib.parse.parse_qs(u.query).get("src", ["dash"])[0]
            return self.reply(200, {"src": src, "text": get_logs(src)})
        self.reply(404, {"error": _("introuvable")})

    # Routes d'action (POST), avec des contrôles avant toute action :
    #   - X-Requested-With : un formulaire d'un autre site ne peut pas ajouter cet en-tête (protection CSRF) ;
    #   - Content-Length : valide, positif, 10 Ko au plus ; le corps doit être un objet JSON ;
    #   - les identifiants de modèle et de service doivent exister (jamais de valeur libre transmise plus loin).
    # Les actions longues passent par start_task() ; la réponse 200 signifie « action lancée », la page suit
    # ensuite sa progression via /api/state.
    def _post(self):
        if not self.authed():
            return
        if self.headers.get("X-Requested-With") != "fab-dash":
            return self.reply(403, {"error": _("en-tête X-Requested-With manquant")})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self.reply(400, {"error": "Content-Length invalide"})
        if n < 0:
            return self.reply(400, {"error": "Content-Length invalide"})
        limit = 65_536 if urllib.parse.urlparse(self.path).path == "/api/config" else 10_000
        if n > limit:
            return self.reply(413, {"error": f"corps trop volumineux ({limit // 1000} Ko max)"})
        try:
            raw = self.rfile.read(n)
        except TimeoutError:
            return self.reply(408, {"error": _("corps de requête non reçu (délai dépassé)")})
        try:
            body = json.loads(raw or b"{}")
        except Exception:  # noqa: BLE001
            return self.reply(400, {"error": "JSON invalide"})
        if not isinstance(body, dict):
            return self.reply(400, {"error": _("le corps doit être un objet JSON")})
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/config":
            return self._config(body)
        if path == "/api/cancel":
            if not Task.busy:
                return self.reply(409, {"error": "aucune action en cours"})
            Task.cancel.set()
            say(_("{0} : annulation demandée…", Task.busy))
            return self.reply(200, {"ok": True})
        if path == "/api/updates/refresh":
            # Relit l'état local des images, puis interroge le registre pour les seules images changées depuis le
            # relevé (pull, hermes-update…) ou apparues depuis : une requête par image concernée, aucune si rien n'a
            # changé. Le bloc repasse ainsi « à jour » dès le clic, sans attendre le passage horaire.
            for fn in (check_new_refs, check_new_npm, lambda: recheck_moved_repos(errors=True)):
                try:
                    fn()
                except Exception as e:  # noqa: BLE001
                    say(_("Rafraîchir : {0} a échoué ({1})", getattr(fn, "__name__", "recheck"), str(e)[:120]))
            for k in ("updates", "updview"):
                _cache.pop(k, None)
            return self.reply(200, cached("updview", 15, updates_view))
        if path == "/api/disks/scan":  # analyse lancée en fond ; la page suit « running » via /api/disks
            start_disk_scan()
            return self.reply(200, {"ok": True})
        if path == "/api/system/reboot":
            # Seulement quand un pilote NVIDIA attend d'être chargé : ce n'est pas un bouton de redémarrage général.
            if not Metrics.driver:
                return self.reply(409, {"error": _("aucun redémarrage nécessaire")})
            if Task.busy:
                return self.reply(409, {"error": _("occupé : {0} ; réessayez à la fin de l'action", Task.busy)})
            global REBOOT_OK
            say(_("Redémarrage de la machine demandé (pilote NVIDIA {0} à charger)", Metrics.driver.get("library") or "?"))
            try:
                p = subprocess.Popen(REBOOT_CMD, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                rc = p.wait(timeout=5)
                err = (p.stderr.read() or b"").decode(errors="replace").strip()
            except subprocess.TimeoutExpired:
                rc, err = 0, ""
            except OSError as e:
                rc, err = 1, str(e)
            if rc != 0:
                REBOOT_OK = False
                say(_("Redémarrage refusé ({0})", err[:160] or rc))
                return self.reply(403, {"error": _("redémarrage non autorisé pour ce compte (sudo) : lancez « sudo reboot »") + (f" [{err[:160]}]" if err else "")})
            REBOOT_OK = True
            return self.reply(200, {"ok": True})
        if path == "/api/dismiss":
            Task.error = None
            return self.reply(200, {"ok": True})
        excl = body.get("exclusive", True)
        if not isinstance(excl, bool):
            return self.reply(400, {"error": _("« exclusive » doit valoir true ou false")})
        model, sid = body.get("model"), body.get("service")
        svc_bench = path == "/api/bench" and sid is not None
        if svc_bench and not (sid in SERVICES and variant_of(SERVICES[sid]).get("bench_model")):  # variante en cours pour un service à variantes
            return self.reply(400, {"error": _("service inconnu ou sans « bench_model »")})
        if path == "/api/load" or (path == "/api/bench" and not svc_bench):
            ids = model_ids()
            if ids is None:
                return self.reply(503, {"error": _("llama-swap injoignable")})
            if model not in ids:
                return self.reply(400, {"error": _("modèle inconnu")})
        if path in ("/api/svc/start", "/api/svc/stop") and sid not in SERVICES and sid != LS_SID:
            return self.reply(400, {"error": _("service inconnu")})
        if sid == LS_SID:  # ligne llama-swap : démarrer = dernier modèle, arrêter = décharger
            act_start, act_stop = (act_ls_start, (excl,)), (act_unload, ())
        elif sid in SERVICES and engines(SERVICES[sid]):  # CloudCLI : moteur choisi dans le menu de la case
            eid = body.get("engine")
            if eid is None:
                cur = current_engine(SERVICES[sid])
                eid = (cur or engines(SERVICES[sid])[0])["id"]
            if path == "/api/svc/start" and not engine_by_id(SERVICES[sid], eid):
                return self.reply(400, {"error": _("moteur inconnu")})
            act_start, act_stop = (act_engine_start, (sid, eid, excl)), (act_engine_stop, (sid,))
        elif sid in SERVICES and variants(SERVICES[sid]):  # service à variantes : variante choisie dans le menu
            vid = body.get("variant")
            if vid is not None and not any(v["id"] == vid for v in variants(SERVICES[sid])):
                return self.reply(400, {"error": _("variante inconnue")})
            act_start, act_stop = (act_svc_start, (sid, excl, vid)), (act_svc_stop, (sid,))
        else:
            act_start, act_stop = (act_svc_start, (sid, excl)), (act_svc_stop, (sid,))
        # Table des actions : route -> (nom affiché, objet visé, fonction, arguments).
        jobs = {
            "/api/load": (_("chargement"), model, act_load, (model, excl)),
            "/api/bench": ("bench", sid, act_bench_svc, (sid,)) if svc_bench else ("bench", model, act_bench, (model, excl)),
            "/api/unload": (_("déchargement"), None, act_unload, ()),
            "/api/free": (_("libération des GPU"), None, act_free, ()),
            "/api/svc/start": (_("démarrage"), sid, *act_start),
            "/api/svc/stop": (_("arrêt"), sid, *act_stop),
        }
        if path not in jobs:
            return self.reply(404, {"error": _("introuvable")})
        name, target, fn, args = jobs[path]
        if not start_task(name, target, fn, *args):
            return self.reply(409, {"error": _("occupé : {0}", Task.busy or 'action en cours')})
        self.reply(200, {"ok": True})


# ================================================================ 11. démarrage
# Garde-fou : écouter sur le réseau sans mot de passe doit être un choix explicite (DASH_ALLOW_OPEN=1).
# Puis : rechargement des données persistées, lancement des threads de fond (vérification hebdomadaire des
# mises à jour, échantillonnage des métriques) et du serveur HTTP, qui tourne jusqu'à l'arrêt du service.
def main():
    bind, port = CFG["bind"], int(CFG["port"])
    loopback = bind in ("127.0.0.1", "::1", "localhost")
    if not PASSWORD and not loopback and os.environ.get("DASH_ALLOW_OPEN") != "1":
        sys.exit(_("Refus de démarrer : écoute sur %s sans DASH_PASSWORD. Définissez un mot de passe (ou DASH_ALLOW_OPEN=1 si vous acceptez le risque).") % bind)
    load_bench()
    load_last_model()
    load_updates()
    load_disks()
    threading.Thread(target=update_scheduler, daemon=True).start()
    threading.Thread(target=disk_scheduler, daemon=True).start()
    threading.Thread(target=sampler, daemon=True).start()
    say(_("fab-dash démarré"))
    print(_("fab-dash sur http://{0}:{1}  (auth : {2})", bind, port, _("oui") if PASSWORD else _("non")), flush=True)
    ThreadingHTTPServer((bind, port), H).serve_forever()


if __name__ == "__main__":
    main()
