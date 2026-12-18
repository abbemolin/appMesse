#!/usr/bin/env python3
"""Relevé automatique de l'ordo : jours douteux du calendrier calculé (rubriques 1960), pour les prêtres.

data/messe/releve.json : { calcule, du, au, jours: [{ date, fete, probleme }] }
Lu par la page « Règles de l'ordo » du secrétariat (bouton « Corriger ») et par son entretien de nuit (notification).
Les jours déjà corrigés dans propre/ordo.json ne sont pas signalés.
"""
import datetime as dt, json, pathlib, re, sys

RACINE = pathlib.Path(__file__).resolve().parents[2]
LATIN = re.compile(r"\b(Confessoris|Martyris|Martyrum|Episcopi|Virginis|Virginum|Abbatis|Papæ|Doctoris|Viduæ|Sociorum|infra|Hebdomadam)\b")
SEIGNEUR = re.compile(r"Domini|Iesu|Jesu|Christi|Cruc|Transfiguratione|Trinitat|Corporis|Cordis Domini|Sanguinis|Nominis", re.I)
CREDO_PERMIS = re.compile(r"Domini|Iesu|Jesu|Christi|Cruc|Mariæ|Mariae|Apostol|Evangelist|Dedicatione|Cathedra|Pauli|Petri|Barnab|Matthi|Marci|Lucæ|Lucae|Joseph|Ioseph|Michaël|Michael|Omnium Sanctorum|Joannis Baptistæ|Ioannis Baptistae", re.I)


def date_paques(y):
    a = y % 19; b, c = divmod(y, 100); d, e = divmod(b, 4); f = (b + 8) // 25; g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30; i, k = divmod(c, 4); l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451; mois, jour = divmod(h + l - 7 * m + 114, 31)
    return dt.date(y, mois, jour + 1)


def messe_du_jour(racine, iso):
    p = racine / "data" / "messe" / iso[:4] / (iso[5:] + ".json")
    if not p.exists():
        return None
    f = json.loads(p.read_text(encoding="utf-8"))
    m = f["messes"][f.get("principal") or 0]
    res = {}
    for la, _ in m["lignes"]:
        t = re.match(r'\s*<span class="do-titre"><b><i>\s*(Gloria|Credo)\s*</i>', la)
        if t and t.group(1) not in res:
            res[t.group(1)] = "omit." not in re.sub(r"<[^>]+>", " ", la)
    return res


def main(racine=RACINE):
    cal = json.loads((racine / "data" / "messe" / "calendrier.json").read_text(encoding="utf-8"))
    ordo = json.loads((racine / "propre" / "ordo.json").read_text(encoding="utf-8"))
    corriges = {c["date"] for c in ordo.get("corrections", [])}
    debut = dt.date.today()
    fin = debut + dt.timedelta(days=400)
    jours = []
    d = debut
    while d <= fin:
        iso = d.isoformat()
        e = cal.get(iso)
        signaler = lambda pb: jours.append({"date": iso, "fete": (e or {}).get("titre_fr", ""), "probleme": pb})
        if iso in corriges or iso[5:] in corriges:
            d += dt.timedelta(days=1); continue
        if not e:
            if d.year <= max(int(k[:4]) for k in cal if k[:1].isdigit()):
                signaler("Jour absent du calendrier calculé")
            d += dt.timedelta(days=1); continue
        titre, fr, rang = e.get("titre", ""), e.get("titre_fr", ""), e.get("rang", 4)
        ecart = (d - date_paques(d.year)).days
        if iso[5:] == "01-01" and rang != 1:
            signaler("1er janvier : l'Octave de la Nativité est de 1re classe")
        if iso[5:] == "12-28" and "Innocent" not in titre and d.weekday() != 6:
            signaler("28 décembre : Saints Innocents (2e classe, rouge) au missel de 1962")
        if d.weekday() == 6 and rang == 2 and not titre.startswith("Dominica") and "Dominica" in e.get("comm", "") and not SEIGNEUR.search(titre):
            signaler("Dimanche de 2e classe remplacé par une fête de 2e classe qui n'est pas du Seigneur")
        if 49 <= ecart <= 55:
            m = messe_du_jour(racine, iso)
            if m and m.get("Gloria") is False:
                signaler("Octave de la Pentecôte : Gloria omis")
        octave_noel = iso[5:] >= "12-25" or iso[5:] == "01-01"
        if rang == 2 and not octave_noel and not titre.startswith(("Dominica", "Feria", "Sabbato", "Vigilia", "Die", "Diei")) and not CREDO_PERMIS.search(titre):
            m = messe_du_jour(racine, iso)
            if m and m.get("Credo"):
                signaler("Credo à une fête de 2e classe qui n'est ni du Seigneur, ni de la Vierge, ni d'un Apôtre")
        if fr and (LATIN.search(fr) or re.search(r"\b[A-ZÀ-Ý]{4,}\b.*\b[A-ZÀ-Ý]{4,}\b", fr)):
            signaler("Titre français à revoir (latin ou majuscules)")
        d += dt.timedelta(days=1)
    out = {"calcule": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "du": debut.isoformat(), "au": fin.isoformat(), "jours": jours}
    (racine / "data" / "messe" / "releve.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(jours), "jours à vérifier")
    for j in jours:
        print(" ", j["date"], "—", j["fete"], "—", j["probleme"])


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else RACINE)
