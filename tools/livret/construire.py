#!/usr/bin/env python3
"""Données du « Livret de chant » : toutes les messes du missel de 1962 avec leurs partitions grégoriennes.

Produit, dans data/livret/ :
  messes.json            index des messes (id, titres latin et français, catégorie, classe, temps)
  messes/<id>.json       une messe : règles (Gloria, Credo, préface), textes latin + français,
                         et pour chaque pièce chantée les partitions GregoBase candidates, classées
  chants/index.json      toutes les partitions GregoBase utiles (id, fonction, mode, version, incipit, sources)
  chants/<n>.json        GABC des partitions, par paquets de 250 identifiants (n = id // 250)
  bibliotheque.json      Kyriale (I–XVIII), Credo, Ite / Benedicamus, préfaces, antiennes mariales

Sources : Divinum Officium (version figée, comme pour la Messe et le bréviaire) et le dump SQL public de
GregoBase (gregorio-project/GregoBase). Aucun choix fait à la main : les pièces sont rapprochées des textes
du missel (fonction, incipit, puis texte complet) et l'appli laisse choisir quand deux mélodies se valent.

  python3 tools/livret/construire.py --do-root _do/web --gregobase _gb/gregobase_online.sql
"""
import argparse, collections, difflib, json, os, pathlib, re, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gregobase_sql  # noqa: E402

RACINE = pathlib.Path(__file__).resolve().parents[2]
SORTIE = RACINE / "data" / "livret"
PAQUET = 250

# ── Texte ─────────────────────────────────────────────────────────────────────

def plat(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.replace("æ", "ae").replace("œ", "oe").replace("ǽ", "ae").replace("j", "i").replace("y", "i")


def mots(s):
    s = plat(s).replace("coel", "cael").replace("caeli", "caeli")
    return re.findall(r"[a-z]+", s)


# ── Divinum Officium ──────────────────────────────────────────────────────────

VRAI = {"196", "1960", "1962"}


def condition(c):
    """Évalue une condition de Divinum Officium pour les rubriques de 1960 (approximation suffisante pour la messe)."""
    c = c.strip().lower()
    neg = False
    for mot in ("sed non ", "nisi "):
        if c.startswith(mot):
            neg, c = True, c[len(mot):]
    c = re.sub(r"^(sed|deinde)\s+", "", c)
    vrai = False
    for terme in re.split(r"\s+aut\s+", c):
        m = re.match(r"rubrica\s+(\S+)", terme)
        if m and m.group(1) in VRAI:
            vrai = True
        n = re.search(r"\bnisi\s+rubrica\s+(\S+)", terme)
        if n and n.group(1) in VRAI:
            vrai = False
    return vrai != neg


COMPLEMENTS = pathlib.Path(__file__).resolve().parent / "complements"
# messes votives complètes : le trait et le second alléluia pascal sont gardés, l'app choisit selon le temps
VOTIVES_COMPLETES = {"Commune/Nuptialis"}


class DO:
    def __init__(self, racine):
        self.www = pathlib.Path(racine) / "www"
        self._c = {}

    def chemin(self, lang, f):
        p = COMPLEMENTS / lang / (f + ".txt")  # messes absentes de Divinum Officium (ex. messe de mariage)
        if p.exists():
            return p
        for dos in ("missa", "horas"):
            p = self.www / dos / lang / (f + ".txt")
            if p.exists():
                return p
        return None

    def fichier(self, lang, f):
        k = (lang, f)
        if k in self._c:
            return self._c[k]
        p = self.chemin(lang, f)
        secs, cond, cur, entete = {}, {}, None, []
        if p:
            for l in p.read_text(encoding="utf-8", errors="replace").splitlines():
                m = re.match(r"^\[([^\]]+)\]\s*(\((.*)\))?\s*$", l)
                if m:
                    cur = m.group(1)
                    if m.group(3):  # [Rank] (rubrica 196) : variante ; [Oratio] (ad missam) : version de la messe
                        if m.group(3).strip().lower().startswith("ad missam") or condition(m.group(3)):
                            secs[cur] = []; cond[cur] = True
                        else:
                            cur = None
                        continue
                    if cond.get(cur):
                        cur = None; continue
                    secs[cur] = []
                elif cur is None and not secs:
                    entete.append(l)
                elif cur is not None:
                    secs[cur].append(l)
        parent = next((l[1:].strip() for l in entete if l.startswith("@")), None)
        r = ({k: self.conditions(v) for k, v in secs.items()}, parent)
        self._c[k] = r
        return r

    @staticmethod
    def conditions(lignes):
        """Applique les « (sed rubrica 196) » : remplace, omet ou ajoute le bloc qui précède."""
        out, bloc_debut, mode = [], 0, "garder"
        for l in lignes:
            s = l.strip()
            m = re.match(r"^\((sed|deinde|nisi|rubrica)\b([^)]*)\)\s*(.*)$", s)
            if m and m.group(3) and m.group(1) in ("nisi", "rubrica"):
                # condition en tête de ligne : ne vaut que pour cette ligne
                if condition((m.group(1) + m.group(2)).strip()) and mode == "garder":
                    out.append(m.group(3))
                continue
            if m:
                mot, reste = m.group(1), (m.group(1) + m.group(2)).strip()
                if mot == "deinde":
                    mode = "garder"; bloc_debut = len(out); continue
                vrai = condition(reste.replace("omittuntur", "").replace("dicitur", "").replace("dicuntur", ""))
                if mot == "sed":
                    if vrai:
                        del out[bloc_debut:]
                        mode = "omettre" if "omittuntur" in reste else "garder"
                    else:
                        mode = "sauter"
                else:
                    mode = "garder" if vrai else "sauter"
                bloc_debut = len(out)
                continue
            if not s:
                mode = "garder"; bloc_debut = len(out); out.append(l); continue
            if mode == "garder":
                out.append(l)
        return out

    def section(self, lang, f, nom, prof=0, commune=True):
        if prof > 10 or not f:
            return []
        secs, parent = self.fichier(lang, f)
        if nom in secs:
            r = self.developper(lang, f, secs[nom], prof, nom)
            if any(x.strip() for x in r):
                return r
        if lang != "Latin":
            lsecs, _ = self.fichier("Latin", f)
            if nom in lsecs and any(x.strip().startswith(("@", "$")) for x in lsecs[nom]):
                r = self.developper(lang, f, lsecs[nom], prof, nom)
                if r:
                    return r
        if parent:
            r = self.section(lang, parent, nom, prof + 1)
            if r:
                return r
        if commune:
            c = self.commune(f)
            if (not c or c == f) and re.match(r"Commune/C10", f):
                c = "Commune/C11"  # messes de la Sainte Vierge : ce qui manque vient du commun des fêtes
            if c and c != f:
                return self.section(lang, c, nom, prof + 1)
        return []

    def commune(self, f):
        secs, parent = self.fichier("Latin", f)
        for l in secs.get("Rule", []) + secs.get("Rank", []):
            m = re.search(r"(?:^|;;|\s)(?:ex|vide)\s+((?:C|Sancti/|Tempora/|Commune/)[\w/-]+)", l)
            if m:
                c = m.group(1)
                return c if "/" in c else "Commune/" + c
        return None

    def developper(self, lang, f, lignes, prof, nom=None):
        out = []
        for l in lignes:
            s = l.strip()
            if s.startswith("@"):
                m = re.match(r"^@([^:]*)(?::([^:]*))?(?::(.*))?$", s)
                fic, sec, reste = (m.group(1) or f), (m.group(2) or nom), m.group(3)
                if not sec or (fic == f and sec == nom):
                    continue
                sub = self.section(lang, fic, sec, prof + 1)
                for r in (reste or "").split(":"):
                    if re.fullmatch(r"\d+(-\d+)?", r):
                        a, _, b = r.partition("-"); sub = sub[int(a) - 1:int(b or a)]
                    elif r.startswith("s/"):
                        x = r.split("/")
                        if len(x) >= 3:
                            sub = [re.sub(x[1], x[2], t) for t in sub]
                out += sub
            elif s.startswith("$"):
                p = self.section(lang, "Ordo/Prayers", s[1:].strip(), prof + 1, commune=False) or \
                    self.section(lang, "Psalterium/Common/Prayers", s[1:].strip(), prof + 1, commune=False)
                out += p
            else:
                out.append(l)
        return out


def nettoyer(lignes):
    """Texte DO → lignes propres : références (!…) à part, marques v. r. retirées, ℣ ℟."""
    out = []
    for l in lignes:
        s = l.strip()
        if not s or s == "_":
            continue
        if s.startswith("&Gloria"):
            out.append({"gloria": True}); continue
        if s.startswith("!"):
            out.append({"ref": s[1:].strip()}); continue
        s = re.sub(r"^[vr]\.\s*", "", s)
        s = re.sub(r"^R\.br\.\s*", "℟. ", s)
        s = re.sub(r"^R\.\s*", "℟. ", s)
        s = re.sub(r"^V\.\s*", "℣. ", s)
        s = s.replace("+", "").strip()
        if s:
            out.append({"t": s})
    return out


def joindre(items):
    return " ".join(i["t"] for i in items if "t" in i).strip()


def references(items):
    return " ; ".join(i["ref"] for i in items if "ref" in i)


# ── GregoBase ─────────────────────────────────────────────────────────────────

PARTIES = {"in", "gr", "al", "tr", "se", "of", "co", "ky", "pr", "an", "hy", "or", "va", "rb", "re", "ca", "ps", "tp"}
PREFERES = ["Solesmes 1961", "Solesmes", "Vatican", "Missale Romanum 1962", "Solesmes 1934", "Solesmes 1957",
            "Offertoriale 1935", "Solesmes 1974", "Triplex"]
# éditions du rite romain retenues pour le propre (les autres : autres rites, adaptations, Graduale simplex…)
ROMAINES = set(PREFERES)
EXCLUS = re.compile(r"English|Graece|Annamitice|Italice|Lusitanice|French|Novum|Polish|Seraphic|Hartker|Gregofacsimil|Sandhofe|Hildegard", re.I)
LIVRES = {(1961, "Graduale Romanum"): "GR 1961", (1961, "The Liber Usualis"): "LU", (1962, "Missale Romanum"): "Missel 1962",
          (1960, "Liber antiphonarius"): "Antiphonale 1960", (1934, "Antiphonale Monasticum"): "AM 1934"}


def gabc_de(champ):
    try:
        el = json.loads(champ)
        if isinstance(el, str):
            return el
        return "\n".join(e[1] for e in el if isinstance(e, list) and e and e[0] == "gabc")
    except Exception:
        return champ or ""


def paroles(gabc):
    corps = re.sub(r"^.*?%%", "", gabc, flags=re.S) if "%%" in gabc else gabc
    t = re.sub(r"\([^)]*\)", "", corps)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"[{}]", "", t)
    t = re.sub(r"\*|\bV/|\bR/", " ", t)
    return mots(t)


def charger_gregobase(chemin):
    T = gregobase_sql.tables(chemin)
    sources = {int(s["id"]): s for s in T.get("gregobase_sources", [])}
    pages = collections.defaultdict(list)
    for cs in T.get("gregobase_chant_sources", []):
        s = sources.get(int(cs["source"]))
        if not s:
            continue
        cle = LIVRES.get((int(s["year"] or 0), s["title"]))
        if cle:
            pages[int(cs["chant_id"])].append(f"{cle}{'' if cle == 'LU' else ','} p. {cs['page']}" if cle != "LU" else f"LU p. {cs['page']}")
    chants = {}
    for c in T["gregobase_chants"]:
        part = c.get("office-part") or ""
        if part not in PARTIES or str(c.get("copyrighted")) == "1":
            continue
        v = c.get("version") or ""
        if EXCLUS.search(v):
            continue
        g = gabc_de(c.get("gabc"))
        if "(" not in g:
            continue
        i = int(c["id"])
        chants[i] = dict(id=i, p=part, m=(c.get("mode") or "").strip(), v=v, i=c["incipit"], g=g,
                         tr=c.get("transcriber") or "", s=" · ".join(sorted(set(pages[i]), key=lambda x: (not x.startswith("GR"), x))[:2]),
                         mots=paroles(g))
    return chants


def rang_version(v):
    return PREFERES.index(v) if v in PREFERES else len(PREFERES)


class Rapprocheur:
    def __init__(self, chants):
        self.par = collections.defaultdict(list)
        for c in chants.values():
            if len(c["mots"]) >= 2 and (c["v"] in ROMAINES or c["p"] not in ("in", "gr", "al", "tr", "se", "of", "co")):
                self.par[(c["p"], c["mots"][0][:4])].append(c)

    def candidats(self, part, texte_mots, n=4, saut_alleluia=False, seuil=0.55):
        if not texte_mots:
            return []
        res = []
        tm = texte_mots[:40]
        cles = {(part, tm[0][:4])}
        if saut_alleluia:
            cles |= {(part, "alle"), (part, "alel")}
        vus = []
        for k in cles:
            vus += self.par.get(k, [])
        for c in vus:
            cm = c["mots"]
            if saut_alleluia:
                while cm and cm[0] in ("alleluia", "alleluia", "ii", "iii"):
                    cm = cm[1:]
            cm = cm[:40]
            if not cm or cm[0][:4] != tm[0][:4]:
                continue
            r = difflib.SequenceMatcher(None, tm[:len(cm) + 3], cm).ratio()
            # le début doit vraiment coïncider
            debut = sum(1 for a, b in zip(tm[:4], cm[:4]) if a == b) / min(4, len(tm), len(cm))
            score = 0.7 * r + 0.3 * debut
            if score >= seuil:
                res.append((score, c))
        # regrouper les doublons (même mélodie dans plusieurs éditions) : garder la meilleure version.
        # Même mode et même incipit, ou même mode et mêmes six premiers mots chantés : même pièce.
        groupes, cles_vues = {}, {}
        for score, c in sorted(res, key=lambda x: (-x[0], rang_version(x[1]["v"]), x[1]["id"])):
            sans_all = [w for w in c["mots"] if w not in ("alleluia", "ii", "iii")]
            cles = [(c["m"], re.sub(r"\s*\([^)]*\)\s*", " ", plat(c["i"])).strip(" .…")), (c["m"], " ".join(sans_all[:6]))]
            g_id = next((cles_vues[k] for k in cles if k in cles_vues), None)
            if g_id is None:
                g_id = len(groupes)
                groupes[g_id] = [score, c]
            else:
                g = groupes[g_id]
                if rang_version(c["v"]) < rang_version(g[1]["v"]) and score >= g[0] - 0.15:
                    groupes[g_id] = [max(score, g[0]), c]
            for k in cles:
                cles_vues.setdefault(k, g_id)
        tri = sorted(groupes.values(), key=lambda g: (-round(g[0], 2), rang_version(g[1]["v"])))[:n]
        return [{"id": c["id"], "score": round(s, 3), "v": c["v"], "m": c["m"], "i": c["i"]} for s, c in tri]


# ── Messes ────────────────────────────────────────────────────────────────────

ROMAIN = {"I": 1, "II": 2, "III": 3, "IV": 4}


def classe(rank):
    if not rank:
        return 3
    champs = rank.split(";;")
    t = champs[1] if len(champs) > 1 else ""
    m = re.search(r"\b(I{1,3}|IV)\.?\s+classis", t)
    if m:
        return ROMAIN[m.group(1)]
    try:
        n = float(champs[2])
    except Exception:
        n = 2
    return 1 if n >= 6 else 2 if n >= 5 else 3 if n >= 2 else 4


def temps_de(fid):
    m = re.match(r"Tempora/(Adv|Nat|Epi|Quadp|Quad|Pasc|Pent)(\d*)-?(\d*)", fid)
    if not m:
        return None
    t, sem, j = m.group(1), int(m.group(2) or 0), m.group(3)
    if t == "Quad" and sem >= 5:
        return "Passion"
    if t == "Pasc" and (sem >= 7):
        return "Pentecote"
    return {"Adv": "Avent", "Nat": "Noel", "Epi": "Epiphanie", "Quadp": "Septuagesime", "Quad": "Careme",
            "Pasc": "Paques", "Pent": "Pentecote"}[t]


PREF_TEMPS = {"Noel": "Nat", "Careme": "Quad", "Passion": "Quad5", "Paques": "Pasch", "Pentecote": "Trinitate"}


def regles(do, fid):
    lignes = do.section("Latin", fid, "Rule")
    r = " \n".join(lignes)
    gloria = None if not re.search(r"\bGloria\b", r) else not re.search(r"no Gloria", r)
    credo = None if not re.search(r"\bCredo", r) else not re.search(r"no Credo", r)
    pm = re.search(r"Prefatio=([A-Za-z0-9]+)(?:=([^;\n]+))?", r)
    pref, pref_mot = (pm.group(1), (pm.group(2) or "").strip()) if pm else (None, "")
    return gloria, credo, pref, pref_mot


def calendrier_1960(do):
    """Fêtes du sanctoral en vigueur en 1960 : les Kalendaria de DO s'empilent (1570 → … → 1960)."""
    jours = {}
    for k in ("1570", "1888", "1906", "1939", "1954", "1955", "1960"):
        p = do.www / "Tabulae" / "Kalendaria" / f"{k}.txt"
        for l in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^(\d\d-\d\d)=([^=]*)=", l)
            if m:
                fichiers = m.group(2).strip()
                if fichiers.startswith("XXXXX") or not fichiers:
                    jours.pop(m.group(1), None)
                else:
                    jours[m.group(1)] = fichiers.split("~")[0]
    return sorted(set(jours.values()))


def liste_fichiers(do):
    out = []
    d = do.www / "missa" / "Latin" / "Tempora"
    for p in sorted(d.glob("*.txt")):
        n = p.stem
        if re.search(r"(o|r|t|tt|a|Feria\w*|rm\d)$", n) or not re.match(r"(Adv|Nat|Epi|Quadp|Quad|Pasc|Pent)\d", n):
            continue
        out.append(f"Tempora/{n}")
    sancti = calendrier_1960(do)
    for n in sancti:
        out.append(f"Sancti/{n}")
        for x in ("m1", "m2", "m3"):  # messes multiples (Noël, 2 novembre)
            if (do.www / "missa" / "Latin" / "Sancti" / f"{n}{x}.txt").exists():
                out.append(f"Sancti/{n}{x}")
    d = do.www / "horas" / "Latin" / "Commune"
    for p in sorted(d.glob("C*.txt")):
        out.append(f"Commune/{p.stem}")
    for v in ("Commune/Votiva/V4", "Commune/Votiva/V6", "Commune/Coronatio", "Commune/Propaganda", "Commune/Nuptialis"):
        if do.chemin("Latin", v):
            out.append(v)
    return out


COMMUNS = {  # titres des communs et messes votives : (latin, français)
    "C1v": ("Vigilia Apostolorum : Ego autem", "Vigile d’un Apôtre : Ego autem"),
    "Nuptialis": ("Missa pro sponso et sponsa", "Messe de mariage (pour l’époux et l’épouse)"),
    "C2": ("Commune Martyris Pontificis : Statuit", "Commun d’un martyr pontife : Statuit"),
    "C2-1": ("Commune Martyris Pontificis : Sacerdotes Dei", "Commun d’un martyr pontife : Sacerdotes Dei"),
    "C2a": ("Commune unius Martyris : In virtute", "Commun d’un martyr : In virtute"),
    "C2a-1": ("Commune unius Martyris : Lætabitur", "Commun d’un martyr : Lætabitur"),
    "C2b": ("Commune Summi Pontificis et Martyris : Si diligis", "Commun d’un souverain pontife martyr : Si diligis"),
    "C2b-1": ("Commune Summi Pontificis et Martyris (altera)", "Commun d’un souverain pontife martyr (autre messe)"),
    "C2b-1p": ("Commune Summi Pontificis et Martyris T. P. (altera)", "Commun d’un souverain pontife martyr, temps pascal (autre messe)"),
    "C2bp": ("Commune Summi Pontificis et Martyris T. P.", "Commun d’un souverain pontife martyr, temps pascal"),
    "C2p": ("Commune unius Martyris T. P. : Protexisti", "Commun d’un martyr au temps pascal : Protexisti"),
    "C3": ("Commune plurimorum Martyrum Pontificum : Intret", "Commun de plusieurs martyrs pontifes : Intret"),
    "C3a": ("Commune plurimorum Martyrum : Sapientiam", "Commun de plusieurs martyrs : Sapientiam"),
    "C3a-1": ("Commune plurimorum Martyrum : Salus autem", "Commun de plusieurs martyrs : Salus autem"),
    "C3b": ("Commune plurium Summorum Pontificum Martyrum", "Commun de plusieurs souverains pontifes martyrs"),
    "C3bp": ("Commune plurium Summorum Pontificum Martyrum T. P.", "Commun de plusieurs souverains pontifes martyrs, temps pascal"),
    "C3p": ("Commune plurimorum Martyrum T. P. : Sancti tui", "Commun de plusieurs martyrs au temps pascal : Sancti tui"),
    "C4": ("Commune Confessoris Pontificis : Statuit", "Commun d’un confesseur pontife : Statuit"),
    "C4-1": ("Commune Confessoris Pontificis : Sacerdotes", "Commun d’un confesseur pontife : Sacerdotes"),
    "C4a": ("Commune Doctoris Pontificis : In medio", "Commun d’un docteur pontife : In medio"),
    "C4b": ("Commune Summorum Pontificum : Si diligis", "Commun des souverains pontifes : Si diligis"),
    "C4b-1": ("Commune Summorum Pontificum (altera I)", "Commun des souverains pontifes (autre messe I)"),
    "C4b-2": ("Commune Summorum Pontificum (altera II)", "Commun des souverains pontifes (autre messe II)"),
    "C4b-3": ("Commune Summorum Pontificum (altera III)", "Commun des souverains pontifes (autre messe III)"),
    "C5": ("Commune Confessoris non Pontificis : Os justi", "Commun d’un confesseur non pontife : Os justi"),
    "C5-1": ("Commune Confessoris non Pontificis : Justus", "Commun d’un confesseur non pontife : Justus"),
    "C5a": ("Commune Doctoris non Pontificis : In medio", "Commun d’un docteur non pontife : In medio"),
    "C5b": ("Commune Abbatis : Os justi", "Commun d’un abbé : Os justi"),
    "C6": ("Commune Virginis et Martyris : Loquebar", "Commun d’une vierge martyre : Loquebar"),
    "C6-1": ("Commune Virginis et Martyris : Me exspectaverunt", "Commun d’une vierge martyre : Me exspectaverunt"),
    "C6a": ("Commune Virginis tantum : Dilexisti", "Commun d’une vierge : Dilexisti"),
    "C6a-1": ("Commune Virginis tantum : Vultum tuum", "Commun d’une vierge : Vultum tuum"),
    "C7": ("Commune non Virginis Martyris : Me exspectaverunt", "Commun d’une sainte martyre non vierge : Me exspectaverunt"),
    "C7a": ("Commune non Virginis nec Martyris : Cognovi", "Commun d’une sainte femme : Cognovi"),
    "C8": ("Dedicatio Ecclesiæ : Terribilis", "Dédicace d’une église : Terribilis"),
    "C9": ("Missa Defunctorum quotidiana : Requiem", "Messe des défunts (Requiem)"),
    "C10": ("Missa de Sancta Maria : Salve Sancta Parens (a Trinitate ad Adventum)",
            "Messe de la Sainte Vierge : Salve Sancta Parens (de la Trinité à l’Avent)"),
    "C10a": ("Missa Rorate : de Sancta Maria in Adventu", "Messe Rorate (Sainte Vierge en Avent)"),
    "C10b": ("Missa de Sancta Maria : Vultum tuum (a Nativitate ad Purificationem)",
             "Messe de la Sainte Vierge : Vultum tuum (de Noël à la Purification)"),
    "C10c": ("Missa de Sancta Maria : Salve Sancta Parens (post Purificationem)",
             "Messe de la Sainte Vierge : Salve Sancta Parens (après la Purification)"),
    "C10Pasc": ("Missa de Sancta Maria tempore paschali", "Messe de la Sainte Vierge au temps pascal"),
    "C11": ("In Festis Beatæ Mariæ Virginis : Salve Sancta Parens", "Commun des fêtes de la Sainte Vierge : Salve Sancta Parens"),
    "Votiva/V4": ("Missa votiva de S. Joseph", "Messe votive de saint Joseph"),
    "Votiva/V6": ("Missa votiva de Passione D. N. J. C.", "Messe votive de la Passion"),
    "Coronatio": ("Missa in anniversario Creationis et Coronationis Papæ", "Messe pour l’anniversaire de l’élection du pape"),
    "Propaganda": ("Missa pro Propagatione Fidei", "Messe pour la propagation de la foi"),
}


def titre(do, lang, fid):
    if fid.startswith("Commune/"):
        c = COMMUNS.get(fid[len("Commune/"):])
        if c:
            return c[0 if lang == "Latin" else 1]
    t = do.section(lang, fid, "Officium", commune=False)
    t = next((x.strip() for x in t if x.strip()), "")
    if not t:
        rk = do.section(lang, fid, "Rank", commune=False)
        t = (rk[0].split(";;")[0].strip() if rk else "")
    return re.sub(r"\s+", " ", t)


def piece(do, fid, nom):
    la = nettoyer(do.section("Latin", fid, nom))
    fr = nettoyer(do.section("Francais", fid, nom))
    return la, fr


RX_ALL2 = re.compile(r"All[eé]l[uú][ij]a,\s*all[eé]l[uú][ij]a\.?", re.I)


def decouper_graduel(items):
    """Graduale de DO → (graduel, [versets d'alléluia], trait).

    « Allelúja, allelúja » (en début ou en fin de ligne) ouvre l'alléluia ; une ligne « !Tractus » ouvre le trait ;
    au temps pascal, chaque verset suivi de « Allelúja » forme une pièce."""
    grad, alls, trait, cur = [], [], [], "grad"
    for it in items:
        if "ref" in it and re.match(r"^Tractus\b", it["ref"], re.I):
            cur = "trait"; continue
        if "t" in it and it["t"].strip().lower() == "tractus":
            cur = "trait"; continue
        if cur == "trait":
            trait.append(it); continue
        if "t" in it and RX_ALL2.search(it["t"]):
            avant, apres = RX_ALL2.split(it["t"], 1)
            if avant.strip():
                (grad if cur == "grad" else alls[-1]).append({"t": avant.strip()})
            alls.append([])
            cur = "all"
            if apres.strip():
                alls[-1].append({"t": apres.strip()})
            continue
        if cur == "grad":
            grad.append(it)
        else:
            alls[-1].append(it)
    alls = [a for a in alls if joindre(a)]
    return grad, alls, trait


def construire_messe(do, fid, rap):
    titre_la, titre_fr = titre(do, "Latin", fid), titre(do, "Francais", fid)
    rank = (do.section("Latin", fid, "Rank") or [""])[0]
    if not titre_la:
        titre_la = rank.split(";;")[0].strip()
    intro_la, intro_fr = piece(do, fid, "Introitus")
    if not joindre(intro_la):
        return None
    gloria, credo, pref, pref_mot = regles(do, fid)
    t = temps_de(fid)
    cat = fid.split("/")[0]
    if gloria is None:
        gloria = not (t in ("Avent", "Septuagesime", "Careme", "Passion") or fid.endswith("C9"))
    if credo is None:
        credo = bool(re.search(r"-0$", fid)) and cat == "Tempora"
    if not pref:
        pref = PREF_TEMPS.get(t, "Communis")
        if t == "Pentecote" and not fid.endswith("-0"):
            pref = "Communis"
        if t in ("Avent", "Epiphanie", "Septuagesime") and fid.endswith("-0"):  # dimanches : préface de la Trinité
            pref = "Trinitate"
    if re.match(r"R[eé]qui[eé]m", joindre(intro_la)):  # messes des défunts
        gloria, credo, pref = False, False, "Defunctorum"
    if pref == "Maria" and not pref_mot:
        pref_mot = "Veneratióne"

    pieces, textes = [], {}
    # Introït : antienne + psaume
    ant = next((i["t"] for i in intro_la if "t" in i), "")
    ps_idx = next((k for k, i in enumerate(intro_la) if "ref" in i and re.match(r"Ps", i["ref"]) and k > 0), None)
    ps = next((i["t"] for i in intro_la[ps_idx:] if "t" in i), "") if ps_idx is not None else ""
    pieces.append(("Introitus", "in", mots(ant) + mots(ps)[:10], intro_la, intro_fr, False))
    # Graduel / Alléluia / Trait / Séquence
    gl, gf = piece(do, fid, "Graduale")
    if t == "Paques":
        gp_la, gp_fr = piece(do, fid, "GradualeP")
        if joindre(gp_la):
            gl, gf = gp_la, gp_fr
    gr_la, al_la, trg_la = decouper_graduel(gl)
    gr_fr, al_fr, trg_fr = decouper_graduel(gf)
    if joindre(gr_la):
        pieces.append(("Graduale", "gr", mots(joindre(gr_la)), gr_la, gr_fr, False))
    for k, a in enumerate(al_la):
        pieces.append(("Alleluia", "al", mots(joindre(a)), a, al_fr[k] if k < len(al_fr) else [], True))
    tr_la, tr_fr = piece(do, fid, "Tractus")
    if joindre(trg_la):
        tr_la, tr_fr = trg_la, trg_fr
    complete = fid in VOTIVES_COMPLETES
    if complete:  # alléluia pascal supplémentaire, marqué « tp »
        gp_la, gp_fr = piece(do, fid, "GradualeP")
        _, gpa_la, _ = decouper_graduel(gp_la)
        _, gpa_fr, _ = decouper_graduel(gp_fr)
        for k, a in enumerate(gpa_la):
            pieces.append(("Alleluia", "al", mots(joindre(a)), a, gpa_fr[k] if k < len(gpa_fr) else [], True, "tp"))
    if joindre(tr_la) and (t in ("Septuagesime", "Careme", "Passion") or not al_la or complete):
        pieces.append(("Tractus", "tr", mots(joindre(tr_la)), tr_la, tr_fr, False))
    se_la, se_fr = piece(do, fid, "Sequentia")
    if joindre(se_la):
        pieces.append(("Sequentia", "se", mots(joindre(se_la)), se_la, se_fr, False))
    for nom, part in (("Offertorium", "of"), ("Communio", "co")):
        la, fr = piece(do, fid, nom)
        if joindre(la):
            pieces.append((nom, part, mots(joindre(la)), la, fr, False))

    def avant_gloria(items):  # l'antienne de l'introït est répétée après le Gloria Patri : on ne la garde qu'une fois
        k = next((i for i, x in enumerate(items) if x.get("gloria")), None)
        return items if k is None else items[:k]

    sortie = []
    for nom, part, tm, la, fr, saut, *marque in pieces:
        if nom == "Introitus":
            la, fr = avant_gloria(la), avant_gloria(fr)
        cands = rap.candidats(part, tm, saut_alleluia=saut)
        if not cands and part == "co":
            cands = rap.candidats("an", tm)
        sortie.append({"partie": nom, "ref": references(la), "la": joindre(la), "fr": joindre(fr), "candidats": cands,
                       **({"tp": True} if "tp" in marque else {})})
    for nom in ("Oratio", "Secreta", "Postcommunio", "Benedictio", "BenedictioFinalis"):
        la, fr = piece(do, fid, nom)
        if nom.startswith("Benedictio") and (fid not in VOTIVES_COMPLETES or not joindre(la)):  # bénédiction nuptiale
            continue
        textes[nom] = {"la": joindre(la), "fr": joindre(fr)}
    k = classe(rank)
    if cat == "Commune":
        k = 3
    marial = bool(re.match(r"Commune/C1[01]", fid)) or pref == "Maria"
    return {
        "id": fid, "la": titre_la, "marial": marial, "fr": titre_fr or titre_la, "categorie": cat, "classe": k, "temps": t,
        "gloria": gloria, "credo": credo, "prefatio": pref, "prefatio_mot": pref_mot,
        "pieces": sortie, "oraisons": textes,
    }


# ── Bibliothèque (ordinaire, préfaces, antiennes) ─────────────────────────────

ROM = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII"]
PREFACES = {"Communis": "communis", "Nat": "de Nativitate Domini", "Epi": "de Epiphania Domini", "Quad": "de Quadragesima",
            "Quad5": "de sancta Cruce", "Pasch": "paschalis", "Asc": "de Ascensione Domini", "Cord": "de sacratissimo Corde Iesu",
            "Regis": "de D. N. Iesu Christo Rege", "Spiritu": "de Spiritu Sancto", "Pent": "de Spiritu Sancto",
            "Trinitate": "de sanctissima Trinitate", "Maria": "de beata Maria Virgine", "Joseph": "de sancto Ioseph Sponso B. M. V.",
            "Apostolis": "de Apostolis", "Defunctorum": "defunctorum", "Sacramento": "de sanctissima Eucharistia",
            "Dedicatio": "de Ecclesiae Dedicatione", "Sanctis": "de Omnibus Sanctis et Patronis", "Baptista": "de sancto Joanne Baptista",
            # préfaces propres (Avent, usage de France) et décret Quo magis (2020)
            "Adv": "de Adventu", "Angelis": "de Angelis", "Martyribus": "de Martyribus", "Nuptiis": "de nuptiis"}


# Aspersion et chants que l'on peut ajouter au livret (motets, hymnes, antiennes) : (clé, incipit GregoBase, pièce, édition)
AJOUTS = [
    ("asperges", r"Asperges me", "an", "Solesmes"), ("vidi_aquam", r"Vidi aquam", "an", "Solesmes"),
    ("adoro_te", r"Adoro te devote", "hy", "Solesmes"), ("o_salutaris", r"O salutaris Hostia I", "hy", "Solesmes"),
    ("ave_verum", r"Ave verum", "va", "Solesmes"), ("tantum_ergo", r"Tantum ergo", "hy", "Solesmes"),
    ("pange_lingua", r"Pange lingua\.\.\. Corporis", "hy", "Solesmes"), ("panis_angelicus", r"Panis angelicus I", "hy", "Solesmes"),
    ("ecce_panis", r"Ecce panis Angelorum", "hy", "Solesmes"), ("jesu_dulcis", r"Jesu dulcis memoria", "hy", "Solesmes 1961"),
    ("cor_jesu", r"Cor Jesu", "va", "Solesmes"), ("veni_creator", r"Veni Creator Spiritus", "hy", "Solesmes"),
    ("veni_sancte", r"Veni Sancte Spiritus reple", "an", "Solesmes 1961"), ("ubi_caritas", r"Ubi caritas et amor", "va", "Solesmes 1957"),
    ("te_deum", r"Te Deum \(Simple tone\)", "hy", "Solesmes"), ("christus_vincit", r"Christus vincit", "va", "Solesmes"),
    ("ave_maria", r"Ave Maria \(Salutatio Angelica\)", "va", "Solesmes 1961"), ("sub_tuum", r"Sub tuum praesidium", "an", "Solesmes"),
    ("ave_maris_stella", r"Ave maris stella \(in sollemnitatis\)", "hy", "Solesmes 1961"), ("inviolata", r"Inviolata", "se", "Solesmes"),
    ("salve_regina", r"Salve Regina", "an", "Solesmes 1961"), ("regina_caeli", r"Regina caeli", "an", "Solesmes"),
    ("alma_solennel", r"Alma Redemptoris Mater", "an", "Solesmes 1961"), ("ave_regina_solennel", r"Ave Regina caelorum", "an", "Solesmes 1961"),
    ("rorate_caeli", r"Rorate caeli desuper", "va", "Solesmes"), ("attende_domine", r"Attende Domine", "va", "Solesmes"),
    ("parce_domine", r"Parce Domine", "an", "Solesmes"),
]


def bibliotheque(chants):
    def cherche(rx, part=None, version=None):
        l = [c for c in chants.values() if re.fullmatch(rx, c["i"].strip(), re.I) and (not part or c["p"] == part)
             and (not version or c["v"] == version)]
        l.sort(key=lambda c: (rang_version(c["v"]), c["id"]))
        return l[0]["id"] if l else None

    ordi = {}
    for n in ROM:
        ordi[n] = {
            "kyrie": cherche(rf"Kyrie {n}\.?", "ky"), "gloria": cherche(rf"Gloria {n}\.?", "ky"),
            "sanctus": cherche(rf"Sanctus {n}\.?", "ky"), "agnus": cherche(rf"Agnus(?: Dei)? {n}\.?", "ky"),
            "ite": cherche(rf"Ite {n}\.?", "ky"), "benedicamus": cherche(rf"Benedicamus {n}\.?", "ky"),
        }
    ordi["I"]["ite"] = cherche(r"Ite Ib", "ky"); ordi["I"]["ite_tp"] = cherche(r"Ite Ia", "ky")
    ordi["II"]["ite"] = cherche(r"Ite IIa", "ky")
    simple = cherche(r"Ite XV/XVI", "ky")
    for n in ROM:
        if not ordi[n]["ite"]:
            ordi[n]["ite"] = ordi["IX"]["ite"] if n == "X" else simple
    credos = {n: cherche(rf"Credo {n}\.?", "ky") for n in ["I", "II", "III", "IV", "V", "VI"]}
    prefs = {}
    for k, nom in PREFACES.items():
        prefs[k] = {ton: cherche(rf"Praefatio {ton} {re.escape(nom)}", "pr", "Missale Romanum 1962")
                    or cherche(rf"Praefatio {ton} {re.escape(nom)}", "pr", "Quo magis (2020)")
                    for ton in ("solemnis", "ferialis", "solemnior")}
    if not prefs["Defunctorum"]["solemnis"]:
        prefs["Defunctorum"]["solemnis"] = cherche(r"Praefatio defunctorum", "pr")
    mariales = {
        "Alma": cherche(r"Alma Redemptoris \(simple tone\)", "an") or cherche(r"Alma Redemptoris.*simplex.*", "an"),
        "AveRegina": cherche(r"Ave Regina caelorum \(simple tone\)", "an") or cherche(r"Ave Regina c(ae|æ)lorum.*", "an"),
        "ReginaCaeli": cherche(r"Regina caeli \(simple tone\)", "an") or cherche(r"Regina c(ae|æ)li.*", "an"),
        "Salve": cherche(r"Salve Regina \(simple tone\)", "an") or cherche(r"Salve Regina.*simple.*", "an"),
    }
    defunts = {"kyrie": cherche(r"Kyrie XVIII B \(Missa pro defunctis\)", "ky") or ordi["XVIII"]["kyrie"],
               "sanctus": ordi["XVIII"]["sanctus"], "agnus": cherche(r"Agnus Dei \(in Miss\. def\.\)", "ky"),
               "requiescant": cherche(r"Requiescant", "ky")}
    autres = {"ecce_dominus_veniet": cherche(r"Ecce Dominus veniet", "an", "Solesmes 1961"), "dies_irae": cherche(r"Dies irae", "se")}
    for cle, rx, part, version in AJOUTS:
        autres[cle] = cherche(rx, part, version) or cherche(rx, part)
    return {"ordinaire": ordi, "credo": credos, "prefaces": prefs, "mariales": mariales, "defunts": defunts, "autres": autres}


# ── Écriture ──────────────────────────────────────────────────────────────────

def ecrire(chemin, obj):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--do-root", required=True, help="dossier web/ de Divinum Officium")
    ap.add_argument("--gregobase", required=True, help="gregobase_online.sql")
    ap.add_argument("--seulement", help="liste d'id de messes (essai), séparés par des virgules")
    a = ap.parse_args()

    print("GregoBase…", flush=True)
    chants = charger_gregobase(a.gregobase)
    rap = Rapprocheur(chants)
    do = DO(a.do_root)
    ids = a.seulement.split(",") if a.seulement else liste_fichiers(do)
    print(f"{len(chants)} partitions · {len(ids)} formulaires", flush=True)

    messes, index, signatures, utiles = [], [], {}, set()
    for fid in ids:
        try:
            m = construire_messe(do, fid, rap)
        except Exception as e:  # un fichier défectueux ne bloque pas le reste
            print(f"  ! {fid} : {e}")
            continue
        if not m:
            continue
        sig = (m["pieces"][0]["la"][:120], m["oraisons"]["Oratio"]["la"][:120])
        if fid.startswith("Tempora") and sig in signatures:  # férie qui reprend la messe du dimanche
            continue
        signatures[sig] = fid
        messes.append(m)
        for p in m["pieces"]:
            utiles.update(c["id"] for c in p["candidats"])
        index.append({"id": m["id"], "la": m["la"], "fr": m["fr"], "c": m["categorie"], "k": m["classe"], "t": m["temps"], "v": m["marial"]})

    lib = bibliotheque(chants)

    def ids_lib(o):
        if isinstance(o, dict):
            for v in o.values():
                yield from ids_lib(v)
        elif isinstance(o, int):
            yield o
    utiles.update(ids_lib(lib))

    if not a.seulement and SORTIE.exists():
        for p in (SORTIE / "messes").glob("**/*.json"):
            p.unlink()
    for m in messes:
        ecrire(SORTIE / "messes" / (m["id"].replace("/", "_") + ".json"), m)
    ecrire(SORTIE / "messes.json", index)
    ecrire(SORTIE / "bibliotheque.json", lib)

    # Toutes les partitions de messe (pour « ajouter une pièce ») + celles utilisées ailleurs
    garder = {i for i, c in chants.items() if c["p"] in ("in", "gr", "al", "tr", "se", "of", "co", "ky", "pr", "an", "hy", "va")} | utiles
    idx, paquets = [], collections.defaultdict(dict)
    for i in sorted(garder):
        c = chants[i]
        idx.append([i, c["p"], c["m"], c["v"], c["i"], c["s"], c["tr"]])
        paquets[i // PAQUET][str(i)] = c["g"]
    if not a.seulement:
        for p in (SORTIE / "chants").glob("*.json"):
            p.unlink()
    ecrire(SORTIE / "chants" / "index.json", idx)
    for n, d in paquets.items():
        ecrire(SORTIE / "chants" / f"{n}.json", d)

    sans = [(m["id"], p["partie"]) for m in messes for p in m["pieces"] if not p["candidats"]]
    doutes = [(m["id"], p["partie"]) for m in messes for p in m["pieces"]
              if len(p["candidats"]) > 1 and p["candidats"][1]["score"] >= p["candidats"][0]["score"] - 0.05]
    rapport = {"messes": len(messes), "partitions": len(idx), "pieces_sans_partition": len(sans),
               "pieces_a_choisir": len(doutes), "exemples_sans": sans[:60], "exemples_doutes": doutes[:60]}
    ecrire(SORTIE / "rapport.json", rapport)
    print(json.dumps({k: v for k, v in rapport.items() if not k.startswith("exemples")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
