"""M1 CLI proof of concept: python search.py "a dog on a beach at sunset"

Embeds the query text with the CLIP text encoder and prints the top-K most
similar indexed photos by cosine similarity (via sqlite-vec KNN search).
"""
from __future__ import annotations

import argparse

from app.db import repository as repo
from app.ml.clip_model import ClipEngine


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("query", help="Free-text search query")
    parser.add_argument("-k", "--limit", type=int, default=10)
    args = parser.parse_args()

    conn = repo.connect()

    engine = ClipEngine()
    engine.load()

    query_embedding = engine.embed_text([args.query])[0].tolist()
    results = repo.search(conn, query_embedding, limit=args.limit)

    if not results:
        print("No results (is the index empty? run index.py first)")
        return

    print(f"Top {len(results)} results for: {args.query!r}\n")
    for i, r in enumerate(results, 1):
        print(f"{i:>2}. distance={r['distance']:.4f}  {r['path']}  (taken: {r['date_taken']})")


if __name__ == "__main__":
    main()
