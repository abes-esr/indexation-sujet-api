import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import labels


def table(tmp_path, rows):
    p = tmp_path / "rameau_labels.tsv"
    p.write_text("".join(f"{k}\t{v}\n" for k, v in rows.items()), encoding="utf-8")
    labels.load_forms(p)


def test_preconstruite(tmp_path):
    table(tmp_path, {"027836576": "Peinture -- France -- 19e siècle"})
    assert labels.fix_label("Peinture", "027836576") == ("Peinture -- France -- 19e siècle", "027836576")


def test_chaine_sur_preconstruite_et_virgule(tmp_path):
    table(tmp_path, {"028985915": "Littoraux -- Utilisation pour les loisirs", "027966216": "-- Dans l'art",
                     "02732513X": "Impressionnisme (peinture)", "02778987X": "-- Thèmes, motifs"})
    assert labels.fix_label("Littoraux -- Dans l'art", "028985915--027966216") == (
        "Littoraux -- Utilisation pour les loisirs -- Dans l'art", "028985915--027966216")
    assert labels.fix_label("Impressionnisme (peinture) -- Thèmes  motifs", "02732513X--02778987X")[0] == (
        "Impressionnisme (peinture) -- Thèmes, motifs")


def test_ppn_repetes(tmp_path):
    table(tmp_path, {})
    assert labels.fix_label("Mathématiques -- Mathématiques", "02723875X--02723875X") == ("Mathématiques", "02723875X")
    assert labels.fix_label("Stimulation sensorielle -- Chez l'enfant -- Stimulation sensorielle -- Chez l'enfant",
                            "033204160--16719402X--033204160--16719402X") == (
        "Stimulation sensorielle -- Chez l'enfant", "033204160--16719402X")


def test_ppn_absent_de_la_table(tmp_path):
    table(tmp_path, {"027269892": "Agriculture"})
    # fragment d'origine gardé pour le PPN inconnu
    assert labels.fix_label("Climat -- Agriculture", "999999999--027269892") == ("Climat -- Agriculture",
                                                                                "999999999--027269892")
    assert labels.fix_label("Libellé seul", "999999999") == ("Libellé seul", "999999999")


def test_sans_table(tmp_path):
    labels.load_forms(tmp_path / "absente.tsv")
    assert labels.fix_label("Thèmes  motifs", "02778987X") == ("Thèmes  motifs", "02778987X")


def test_relabel_ne_change_que_le_libelle(tmp_path):
    table(tmp_path, {"027823563": "Histoire de l'art", "027836576": "Peinture -- France -- 19e siècle"})
    items = [{"label": "Art", "id": "027823563"}, {"label": "Histoire de l'art", "id": "027823563"},
             {"label": "Peinture", "id": "027836576"}, {"label": "Mathématiques -- Mathématiques", "id": "02723875X--02723875X"}]
    assert labels.relabel(items) == [{"label": "Histoire de l'art", "id": "027823563"},
                                     {"label": "Peinture -- France -- 19e siècle", "id": "027836576"},
                                     {"label": "Mathématiques", "id": "02723875X--02723875X"}]
    assert items[0]["label"] == "Art"  # la liste d'origine n'est pas modifiée


def test_intrus_avec_virgule():
    known = ["Art -- Thèmes, motifs", "Peinture", "Sol, Utilisation agricole du"]
    found = labels.intruders("Peinture, Art -- Thèmes, motifs, Sol, Utilisation agricole du", known)
    assert set(known) <= found
