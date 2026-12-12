# src/index.py
# Retrieval: embeds every document, stores the vectors in FAISS, and for one deal returns
#   lane 1: that deal's own contact roles + its most risk-relevant call notes
#   lane 2: the most similar CLOSED deals (precedent)
import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from src.entities import deal_header

RISK_QUERY = ("budget concerns, pricing pushback, competitor discount, champion left, "
              "no decision maker, delays, close date pushed, no response")


class Retriever:
    def __init__(self, docs, model_name="all-MiniLM-L6-v2"):
        self.docs = docs  # never re-sort or filter this list: row i in FAISS is docs[i]
        self.model = SentenceTransformer(model_name)
        self.vecs = self._embed([d["text"] for d in docs])
        self.index = faiss.IndexFlatIP(self.vecs.shape[1])  # inner product on unit vectors = cosine
        self.index.add(self.vecs)
        self.risk_vec = self._embed([RISK_QUERY])[0]

    def _embed(self, texts):
        vecs = self.model.encode(texts, normalize_embeddings=True)
        return np.asarray(vecs, dtype="float32")

    def retrieve(self, opp, k_notes=6, k_similar=3):
        # Lane 1: structured filter by the deal's Id, then rank its notes by similarity to RISK_QUERY.
        mine = [i for i, d in enumerate(self.docs) if d["opp_id"] == opp["Id"]]
        roles = [self.docs[i] for i in mine if self.docs[i]["type"] == "ContactRole"]
        note_idx = [i for i in mine if self.docs[i]["type"] == "Activity"]
        note_idx.sort(key=lambda i: -float(self.vecs[i] @ self.risk_vec))  # explain this @
        notes = [self.docs[i] for i in note_idx[:k_notes]]

        # Lane 2: semantic search over closed deals. The query is this deal's header with the
        # outcome hidden, so a closed deal being evaluated doesn't "find itself" by its stage.
        query = self._embed([deal_header(opp, hide_outcome=True)])
        _, hits = self.index.search(query, min(50, len(self.docs)))
        similar = []
        for i in hits[0]:
            d = self.docs[i]
            if d["type"] == "Opportunity" and d["is_closed"] and d["opp_id"] != opp["Id"]:
                similar.append(d)
            if len(similar) == k_similar:
                break
        return roles + notes, similar


if __name__ == "__main__":
    from src.crm_data import load_all
    from src.entities import build_docs
    from src.sf_client import SalesforceClient

    data = load_all(SalesforceClient())
    retriever = Retriever(build_docs(data))
    opp = next(o for o in data["opportunities"] if o["Name"].endswith("Fleet Tracking Expansion"))
    deal_docs, similar = retriever.retrieve(opp)
    print("Lane 1 - this deal's evidence:")
    for d in deal_docs:
        print("  ", d["text"])
    print("\nLane 2 - similar closed deals:")
    for d in similar:
        print("  ", d["text"])