#!/usr/bin/env python3
"""Messes votives proposées au choix dans l'ordo du secrétariat (rubriques 1960).

data/messe/votives/AAAA/MM-JJ.json : { date, messes: [{ cle, titre, titre_fr, lignes }] }
  - rorate         : messe de la Sainte Vierge au temps de l'Avent (Rorate), du lundi au samedi de l'Avent ;
  - sacre-coeur    : messe votive du Sacré-Cœur, 1er vendredi du mois (sans Credo) ;
  - coeur-immacule : messe votive du Cœur immaculé de Marie, 1er samedi du mois (sans Credo).
Le secrétariat décide (règles de l'ordo) les jours où elles sont proposées ; ici, on les calcule toutes.
"""
import argparse, concurrent.futures as fu, datetime as dt, json, os, pathlib, re, subprocess, sys, urllib.parse
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "breviaire"))
import generate as g

VOTIVES = {
    "rorate": ("C10a", "Missa Rorate (de Beata Maria in Adventu)", "Messe Rorate (de la Sainte Vierge en Avent)"),
    "sacre-coeur": ("../Tempora/Pent02-5", "Missa votiva de Sacratissimo Corde Iesu", "Messe votive du Sacré-Cœur"),
    "coeur-immacule": ("../Sancti/08-22", "Missa votiva de Immaculato Corde B.M.V.", "Messe votive du Cœur immaculé de Marie"),
}
CREDO_OMIS = ['<span class="do-titre"><b><i>Credo</i></b></span> <br> <span class="do-rubr"><i>omit.</i></span>',
              '<span class="do-titre"><b><i>Credo </i></b></span> <br> <span class="do-rubr"><i>omit.</i></span>']


def premier_avent(annee):
    noel = dt.date(annee, 12, 25)
    return noel - dt.timedelta(days=(noel.isoweekday() % 7 or 7) + 21)


def cles(d):
    """Votives à calculer ce jour-là."""
    res = []
    if d.weekday() != 6 and premier_avent(d.year) <= d <= dt.date(d.year, 12, 23):
        res.append("rorate")
    if d.day <= 7 and d.weekday() == 4:
        res.append("sacre-coeur")
    if d.day <= 7 and d.weekday() == 5:
        res.append("coeur-immacule")
    return res


def perl(root, date, votive, lang1="Latin", lang2="Francais"):
    q = {"command": "praySanctaMissa", "date": date.strftime("%m-%d-%Y"), "version": g.VERSION, "votive": votive,
         "lang1": lang1, "lang2": lang2, "langfb": "Latin", "content": "1", "Propers": "1"}
    env = dict(os.environ, REQUEST_METHOD="GET", QUERY_STRING=urllib.parse.urlencode(q),
               SCRIPT_NAME="/cgi-bin/missa/missa.pl", LC_ALL="C.UTF-8")
    p = subprocess.run(["perl", "missa.pl"], cwd=pathlib.Path(root) / "cgi-bin" / "missa", env=env, capture_output=True, timeout=180)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf-8", "replace")[-300:])
    return p.stdout.decode("utf-8", "replace")


def jour(args, d):
    messes = []
    for cle in cles(d):
        votive, titre, titre_fr = VOTIVES[cle]
        o = g.parse_office(perl(args.do_root, d, votive))
        if len(o["lignes"]) < g.MIN_ROWS:
            raise RuntimeError(f"{cle} : seulement {len(o['lignes'])} lignes")
        lignes = [CREDO_OMIS if cle != "rorate" and re.search(r'<i>Credo\s*</i>', a) else [a, b] for a, b in o["lignes"]]
        messes.append({"cle": cle, "titre": titre, "titre_fr": titre_fr, "lignes": lignes})
    if not messes:
        return None
    path = pathlib.Path(args.out) / d.strftime("%Y") / (d.strftime("%m-%d") + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"date": d.isoformat(), "messes": messes}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return d.isoformat()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--do-root", required=True)
    ap.add_argument("--out", default="data/messe/votives")
    ap.add_argument("--from", dest="start", required=True)
    ap.add_argument("--to", dest="end", required=True)
    a = ap.parse_args()
    s, e = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    dates = [s + dt.timedelta(n) for n in range((e - s).days + 1)]
    dates = [d for d in dates if cles(d)]
    echecs, n = [], 0
    with fu.ThreadPoolExecutor(os.cpu_count() or 2) as pool:
        jobs = {pool.submit(jour, a, d): d for d in dates}
        for j in fu.as_completed(jobs):
            try:
                n += bool(j.result())
            except Exception as err:
                echecs.append(f"{jobs[j]}: {err}")
    print(n, "jours avec messes votives,", len(echecs), "échecs")
    for x in sorted(echecs)[:30]:
        print("ÉCHEC", x, file=sys.stderr)
    sys.exit(1 if echecs else 0)


if __name__ == "__main__":
    main()
