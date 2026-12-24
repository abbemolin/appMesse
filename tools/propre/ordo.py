#!/usr/bin/env python3
"""Applique propre/ordo.json au calendrier calculé : corrections de jours et titres français corrigés.

propre/ordo.json (écrit par la page « Règles de l'ordo » du secrétariat) :
  corrections : [{ date: 'AAAA-MM-JJ' ou 'MM-JJ' (chaque année), fete, classe, couleur, gloria, credo, preface, note }]
  titres      : { titre du moteur : titre corrigé }
  remplacements : [{ date: 'AAAA-MM-JJ', messe: 'AAAA-MM-JJ', fete, classe, couleur, note }]
                ce jour-là, on célèbre la messe d'un autre jour (ex. Épiphanie le dimanche 3 janvier 2027) :
                en-tête corrigé comme une correction, et messes du jour remplacées par celles de « messe ».
                Clé à part : le secrétariat ne réécrit que « corrections ».

Modifié : data/messe/calendrier.json et calendrier.js (titre_fr, classe, rang, couleur, correction),
le haut des fichiers data/messe/AAAA/MM-JJ.json (mêmes champs) et les titres des messes et des offices.
Les valeurs du moteur sont gardées sous « _moteur » : relancer le script (ou retirer une correction) les rétablit.
Gloria, Credo et préface corrigés ne touchent pas aux textes : l'ordo du secrétariat les lit dans propre/ordo.json.
"""
import json, pathlib, re, sys

RACINE = pathlib.Path(__file__).resolve().parents[2]
CHAMPS = ("titre_fr", "classe", "rang", "couleur", "correction")


def retoucher(t):
    """Accents et abréviations courantes des titres du moteur (comme le secrétariat)."""
    t = re.sub(r"\bSt\. ", "St ", t); t = re.sub(r"\bSte\. ", "Ste ", t); t = re.sub(r"\bSts\. ", "Sts ", t)
    t = re.sub(r"\bEvêque", "Évêque", t); t = re.sub(r"l['’]Eglise", "l’Église", t); t = re.sub(r"\bEvangéliste", "Évangéliste", t)
    t = re.sub(r"\bEtienne", "Étienne", t); t = re.sub(r"\bEdouard", "Édouard", t); t = re.sub(r"\bElisabeth", "Élisabeth", t)
    return t


def titre(t, titres):
    if not t:
        return t
    return titres.get(t) or retoucher(t)


def corriger_entree(iso, e, corrections, titres):
    """Rétablit les valeurs du moteur, puis applique titres et correction du jour. Renvoie True si l'entrée change."""
    avant = json.dumps(e, ensure_ascii=False, sort_keys=True)
    m = e.pop("_moteur", None)
    if m:
        for k in CHAMPS:
            e.pop(k, None)
        e.update(m)
    origine = {k: e[k] for k in CHAMPS if k in e}
    t = titre(e.get("titre_fr"), titres)
    if t != e.get("titre_fr"):
        e["titre_fr"] = t
    k = corrections.get(iso) or corrections.get(iso[5:])
    if k:
        if k.get("fete"):
            e["titre_fr"] = k["fete"]
        if k.get("classe"):
            e["classe"] = k["classe"]
            e["rang"] = int(k["classe"][0])
        if k.get("couleur"):
            e["couleur"] = k["couleur"]
        e["correction"] = k.get("note") or "Jour corrigé"
    if any(e.get(c) != origine.get(c) for c in CHAMPS):
        e["_moteur"] = origine
    return json.dumps(e, ensure_ascii=False, sort_keys=True) != avant


def main(racine=RACINE):
    ordo = json.loads((racine / "propre" / "ordo.json").read_text(encoding="utf-8"))
    corrections = {c["date"]: c for c in ordo.get("corrections", []) if c.get("date")}
    remplacements = {r["date"]: r for r in ordo.get("remplacements", []) if r.get("date") and r.get("messe")}
    for d, r in remplacements.items():   # l'en-tête du jour suit la messe célébrée
        corrections[d] = {**corrections.get(d, {}), **{k: v for k, v in r.items() if k in ("fete", "classe", "couleur", "note")}}
    titres = ordo.get("titres", {})
    messe = racine / "data" / "messe"
    cal_path = messe / "calendrier.json"
    cal = json.loads(cal_path.read_text(encoding="utf-8"))
    n = 0
    for iso, e in cal.items():
        if iso[:1].isdigit() and isinstance(e, dict):
            n += corriger_entree(iso, e, corrections, titres)
    cal_path.write_text(json.dumps(cal, ensure_ascii=False, indent=0), encoding="utf-8")
    (messe / "calendrier.js").write_text("window.CALENDRIER_MESSE=" + json.dumps(cal, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    # Fichiers des jours : en-tête (comme le calendrier) et titres des messes
    for p in sorted(messe.glob("[0-9][0-9][0-9][0-9]/*.json")):
        f = json.loads(p.read_text(encoding="utf-8"))
        texte = json.dumps(f, ensure_ascii=False, separators=(",", ":"))
        if "_messes_moteur" in f:   # rétablir les messes calculées avant d'appliquer un remplacement
            f["messes"], f["principal"], f["comm"] = f.pop("_messes_moteur")
        r = remplacements.get(f.get("date", ""))
        if r:
            src = messe / r["messe"][:4] / (r["messe"][5:] + ".json")
            if src.exists():
                g = json.loads(src.read_text(encoding="utf-8"))
                f["_messes_moteur"] = [f.get("messes", []), f.get("principal", 0), f.get("comm", "")]
                f["messes"], f["principal"], f["comm"] = g.get("messes", []), g.get("principal", 0), g.get("comm", "")
        corriger_entree(f.get("date", ""), f, corrections, titres)
        for m in f.get("messes", []):
            m["titre_fr"] = titre(m.get("titre_fr"), titres)
        neuf = json.dumps(f, ensure_ascii=False, separators=(",", ":"))
        if neuf != texte:
            p.write_text(neuf, encoding="utf-8")
    # Offices : titre français
    for p in sorted((racine / "data" / "breviaire").glob("[0-9][0-9][0-9][0-9]/*/*.json")):
        f = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(f, dict) and f.get("titre_fr"):
            t = titre(f["titre_fr"], titres)
            if t != f["titre_fr"]:
                f["titre_fr"] = t
                p.write_text(json.dumps(f, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(n, "jours du calendrier modifiés ;", len(corrections), "corrections,", len(titres), "titres")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else RACINE)
