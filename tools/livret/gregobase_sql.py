"""Lecture du dump SQL de GregoBase (gregorio-project/GregoBase, gregobase_online.sql) sans MySQL."""
import re

ESC = {"n": "\n", "r": "\r", "t": "\t", "0": "\0", "Z": "\x1a", "\\": "\\", "'": "'", '"': '"'}


def tuples(valeurs, debut=0):
    """Découpe « (a, 'b', NULL), (…) ; » en listes Python (chaînes, int/float, None), jusqu'au « ; » final."""
    i, n, out = debut, len(valeurs), []
    while i < n:
        while i < n and valeurs[i] not in "(;":
            i += 1
        if i >= n or valeurs[i] == ";":
            break
        i += 1
        row, champ = [], None
        while i < n:
            c = valeurs[i]
            if c == "'":
                i += 1; buf = []
                while i < n:
                    c = valeurs[i]
                    if c == "\\":
                        buf.append(ESC.get(valeurs[i + 1], valeurs[i + 1])); i += 2; continue
                    if c == "'":
                        if i + 1 < n and valeurs[i + 1] == "'":
                            buf.append("'"); i += 2; continue
                        i += 1; break
                    buf.append(c); i += 1
                champ = "".join(buf)
            elif c in ",)":
                row.append(champ); champ = None; i += 1
                if c == ")":
                    break
            elif c in " \n\r\t":
                i += 1
            else:
                j = i
                while valeurs[j] not in ",)":
                    j += 1
                brut = valeurs[i:j].strip(); i = j
                champ = None if brut == "NULL" else (int(brut) if re.fullmatch(r"-?\d+", brut) else
                                                     float(brut) if re.fullmatch(r"-?\d+\.\d*", brut) else brut)
        out.append(row)
    return out


def tables(chemin):
    sql = open(chemin, encoding="utf8").read()
    res = {}
    for m in re.finditer(r"INSERT INTO `(\w+)` \(([^)]*)\) VALUES\s*", sql):
        nom, cols = m.group(1), [c.strip(" `") for c in m.group(2).split(",")]
        for row in tuples(sql, m.end()):
            res.setdefault(nom, []).append(dict(zip(cols, row)))
    return res
