import re
import threading

import pandas as pd
import simplemma
import nltk
from texthero import preprocessing as preprocessing2
import texthero as hero

_WHITESPACE_TOKENIZER = nltk.tokenize.WhitespaceTokenizer()
_CLEAN_PIPELINE = [
    preprocessing2.fillna,
    preprocessing2.lowercase,
    preprocessing2.remove_whitespace,
    preprocessing2.remove_diacritics,
]
_LOCKS_GUARD = threading.Lock()
_ENCODER_LOCKS: dict[int, threading.Lock] = {}


def get_encoder_lock(encoder) -> threading.Lock:
    """Retourne un verrou dédié à un encodeur pour sécuriser ses appels multi-threads (tokenizer Rust / CUDA)."""
    key = id(encoder)
    with _LOCKS_GUARD:
        lock = _ENCODER_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _ENCODER_LOCKS[key] = lock
        return lock


def clean_and_lemmatize(titre, resume):
    """Nettoie (minuscules, accents, espaces) et lemmatise en français le titre et le résumé."""
    def lemmatize_text(text):
        return ' '.join(simplemma.lemmatize(w, lang='fr') for w in _WHITESPACE_TOKENIZER.tokenize(text))

    descr = pd.Series([titre + ", " + resume])
    descr = hero.clean(descr, _CLEAN_PIPELINE)
    descr = descr.apply(lemmatize_text)
    return descr


def predict_qdrant(qdrant, encoder, text, collection, subjectsMaxCount):
    """
    Exécute une recherche vectorielle dans la collection Qdrant spécifiée.

    Utilise l'API Query (query_points) de qdrant-client.

    Args:
        qdrant: Client QdrantClient initialisé.
        encoder: Modèle SentenceTransformer pour vectoriser le texte.
        text (str): Texte nettoyé et lemmatisé à rechercher.
        collection (str): Nom de la collection vectorielle dans Qdrant.
        subjectsMaxCount (int): Nombre maximum de résultats retournés.

    Returns:
        list[dict]: Liste de dictionnaires contenant le score de similarité et le payload.
    """
    # Sérialise uniquement l'encodage (tokenizer Rust / CUDA) par encodeur, pas l'appel réseau Qdrant
    with get_encoder_lock(encoder):
        query_vector = encoder.encode(text).tolist()

    response = qdrant.query_points(
        collection_name=collection,
        query=query_vector,
        limit=subjectsMaxCount
    )

    return [{'score': hit.score, 'label': hit.payload} for hit in response.points]


def extract_json_qdrant(items):
    """Convertit les résultats bruts Qdrant en DataFrame local (thread-safe, sans variable globale)."""
    load_items = [{'label': item['label']['a'], 'score': item['score']} for item in items]
    return pd.DataFrame(load_items, columns=['label', 'score'])


def process_label(label):
    """Sépare un label 'mot#id [-- mot#id]' en tuple (mots, ids)."""
    regexppn = '[0-9]{8}([0-9]|X){1}'
    # Séparation en cas de plusieurs mots#id (collections chains_ : 'PPN#mot -- PPN#mot')
    mots_ids = [mot_id.strip() for mot_id in label.split('--')]
    # partition (et non split()[1]) : un fragment sans '#' ne fait plus planter toute la requête (erreur 500)
    mots = [mot_id.partition('#')[0] for mot_id in mots_ids]
    ids = [mot_id.partition('#')[2] for mot_id in mots_ids]
    # swap of ids and mots list because some models are built this way : 027229629#Bureaucratie
    if bool(re.fullmatch(regexppn, mots[0])):
        ids2switch = ids
        ids = mots
        mots = ids2switch
    return ' -- '.join(mots), '--'.join(ids)


def embedding_qdrant(titre, resume, qdrant, encoder, collection, subjectsMaxCount):
    """Nettoie/lemmatise la notice, interroge Qdrant et retourne un DataFrame local (label, id, score)."""
    descr = clean_and_lemmatize(titre, resume or '')
    query_text = str(descr.iloc[0])

    hits = predict_qdrant(qdrant, encoder, query_text, collection, subjectsMaxCount)
    df_res = extract_json_qdrant(hits)
    if df_res.empty:
        return pd.DataFrame(columns=['label', 'id', 'score'])

    df_res['label'] = (
        df_res['label']
        .replace('#u#', '_', regex=True)
        .replace('#d#', '"', regex=True)
        .replace('#c#', "'", regex=True)
        .replace('_', ' ', regex=True)
    )
    df_res['label'], df_res['id'] = zip(*df_res['label'].apply(process_label))
    return df_res[['label', 'id', 'score']]



