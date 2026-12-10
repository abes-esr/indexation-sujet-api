"""Libellés Rameau tirés des notices d'autorité, et non des zones 6xx des notices bibliographiques.

Les collections Qdrant portent des libellés repris des notices bibliographiques : subdivisions perdues
d'une préconstruite (« Peinture » pour « Peinture -- France -- 19e siècle »), formes anciennes, virgules
supprimées à la vectorisation (« Thèmes  motifs »), sous-zones dupliquées (« Mathématiques -- Mathématiques »).
L'identifiant (PPN, ou « PPN--PPN » pour une chaîne) est juste : on reconstruit le libellé à partir de lui,
avec la table PPN -> forme retenue fournie dans INDEXATION_SUJET_LABELS_FILE
(par défaut /app/data/labels/rameau_labels.tsv) : UTF-8, sans en-tête, une ligne par PPN,
« PPN<TAB>forme retenue », subdivisions séparées par « -- » ; colonnes suivantes ignorées.

Le libellé n'est remplacé (relabel) que dans la liste envoyée au LLM et dans intersection2models une fois
calculée : requêtes Qdrant, scores et calcul des agrégations restent faits sur les libellés des collections. Sans table, les libellés envoyés sont ceux d'avant,
seuls les PPN répétés y sont retirés (« Mathématiques -- Mathématiques » -> « Mathématiques »).
"""
import csv
import os
from pathlib import Path

_FORMS = {}


def load_forms(path):
    """Charge la table « PPN<TAB>forme retenue » ; renvoie le nombre de formes chargées (0 si absente)."""
    global _FORMS
    path = Path(path)
    if not path.exists():
        print(f"[RAMEAU] Table des libellés absente ({path}) : libellés des collections conservés")
        _FORMS = {}
        return 0
    forms = {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(row) >= 2 and row[0] and row[1]:
                forms[row[0].strip()] = row[1].strip()
    _FORMS = forms
    print(f"[RAMEAU] Table des libellés : {len(forms)} formes retenues ({path})")
    return len(forms)


def fix_label(label, ident):
    """(libellé, identifiant) corrigés d'après les autorités.

    - PPN répétés dans une chaîne retirés (« A--A--B--B » -> « A--B ») ;
    - chaque PPN remplacé par sa forme retenue ; un PPN absent de la table garde son fragment d'origine
      quand le libellé se découpe en autant de fragments que l'identifiant, sinon tout le libellé est gardé.
    """
    ppns = [p.strip() for p in (ident or "").split("--") if p.strip()]
    if not ppns:
        return label, ident
    parts = [p.strip() for p in (label or "").split(" -- ")]
    aligned = len(parts) == len(ppns)
    seen, keep = set(), []
    for i, p in enumerate(ppns):
        if p not in seen:
            seen.add(p)
            keep.append((p, parts[i] if aligned else None))
    if not any(p in _FORMS for p, _ in keep):
        if len(keep) == len(ppns):
            return label, ident
        if all(frag for _, frag in keep):  # seulement des doublons à retirer
            return " -- ".join(frag for _, frag in keep), "--".join(p for p, _ in keep)
        return label, ident
    if not all(p in _FORMS or frag for p, frag in keep):
        return label, ident  # impossible de reconstruire proprement : on ne touche à rien
    # une subdivision seule (autorité Td) a une forme « -- Histoire » : on retire le tiret initial
    forms = [(_FORMS.get(p) or frag).strip(" -") for p, frag in keep]
    return " -- ".join(forms), "--".join(p for p, _ in keep)


def relabel(items):
    """Copie d'une liste {label, id} où seul le libellé est remplacé par la forme des autorités
    (identifiants inchangés) ; les couples devenus identiques ne sont gardés qu'une fois.
    Utilisée juste avant l'envoi au LLM : rien ne change en amont (requêtes, scores, agrégations)."""
    out, seen = [], set()
    for x in items:
        label = fix_label(x.get("label"), x.get("id"))[0]
        if (label, x.get("id")) not in seen:
            seen.add((label, x.get("id")))
            out.append(dict(x, label=label))
    return out


def intruders(llm_resu, known_labels):
    """Libellés désignés comme intrus dans la réponse du LLM (liste séparée par des virgules).
    Un libellé qui contient lui-même une virgule (« Thèmes, motifs ») est retrouvé en recollant
    jusqu'à 4 morceaux consécutifs."""
    pieces = [p.strip() for p in (llm_resu or "").split(",")]
    known = set(known_labels)
    found = set(pieces)
    for n in range(2, 5):
        for i in range(len(pieces) - n + 1):
            joined = ", ".join(pieces[i:i + n])
            if joined in known:
                found.add(joined)
    return found


def default_path(data_dir):
    return Path(os.getenv("INDEXATION_SUJET_LABELS_FILE", str(Path(data_dir) / "labels" / "rameau_labels.tsv")))
