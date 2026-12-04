# Livret de chant — données

`construire.py` fabrique `data/livret/`, lu par l'app secrétariat (page « Livret de chant ») :

| Fichier | Contenu |
|---|---|
| `messes.json` | index des messes : `id` (fichier Divinum Officium), titres latin `la` et français `fr`, catégorie `c`, classe `k`, temps `t`, messe mariale `v` |
| `messes/<id>.json` | une messe : Gloria, Credo, préface (`prefatio`, `prefatio_mot` pour *Et te in …*), pièces chantées avec texte latin/français et **partitions candidates** classées (`candidats`), oraisons latin/français |
| `bibliotheque.json` | Kyriale I–XVIII (Kyrie, Gloria, Sanctus, Agnus, Ite), Credo I–VI, préfaces (3 tons), antiennes mariales (ton simple), messe des défunts |
| `chants/index.json` | `[id, fonction, mode, édition, incipit, sources, transcripteur]` pour toutes les partitions utiles |
| `chants/<n>.json` | GABC par paquets de 250 identifiants (`n = id // 250`) |
| `rapport.json` | pièces sans partition trouvée, pièces à choisir entre deux mélodies |

Sources : Divinum Officium à la version figée des autres générateurs (rubriques 1960, calendrier 1960 empilé depuis
`Tabulae/Kalendaria`) et le dump public de GregoBase. Le rapprochement est automatique : fonction (introït, graduel…),
puis texte (premiers mots et texte complet, psaume de l'introït compris) ; les éditions d'une même mélodie sont
regroupées (Solesmes 1961 > Solesmes > Vatican…). Quand deux mélodies différentes conviennent, les deux sont gardées :
l'appli fait choisir, et retient le choix.

Relancer : Actions → « Générer le livret de chant » (ou en local :
`python3 tools/livret/construire.py --do-root <divinum-officium>/web --gregobase <GregoBase>/gregobase_online.sql`).

Messes absentes de Divinum Officium : `complements/<Latin|Francais>/Commune/*.txt`, au même format, lues avant DO.
C'est le cas de la messe de mariage (`Commune/Nuptialis`, *Missa pro sponso et sponsa*) : propre, trait et alléluia pascal
(l'appli choisit selon la date), bénédiction nuptiale et bénédiction *Deus Abraham* (oraisons `Benedictio`, `BenedictioFinalis`).
`bibliotheque.json › autres` donne aussi l'aspersion (*Asperges me*, *Vidi aquam*) et les chants que l'on peut ajouter
(motets, hymnes, antiennes : liste `AJOUTS`).

