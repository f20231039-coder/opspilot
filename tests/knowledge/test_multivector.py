from helpers import FakeEmbedder
from test_retriever import ReverseReranker, client, ids  # noqa: F401  (fixture re-export)

from opspilot.knowledge.retriever import HybridRetriever


class FakeM3:
    def __init__(self):
        self.calls = []

    def compute_score(self, pairs, *, weights_for_different_modes, max_passage_length, batch_size):
        self.calls.append((pairs, weights_for_different_modes, max_passage_length))
        return {"colbert+sparse+dense": [float(len(p[1])) for p in pairs], "dense": [0.0] * len(pairs)}


def test_m3_rescorer_uses_the_weighted_fusion_of_all_three_modes():
    from opspilot.knowledge.rerank import M3Rescorer

    model = FakeM3()
    scores = M3Rescorer(model, weights=(0.4, 0.2, 0.4), max_length=256).score("q", ["aa", "a", "aaa"])
    assert scores == [2.0, 1.0, 3.0]
    pairs, weights, max_len = model.calls[0]
    assert pairs == [("q", "aa"), ("q", "a"), ("q", "aaa")] and weights == [0.4, 0.2, 0.4] and max_len == 256


def test_m3_rescorer_with_no_texts_does_not_call_the_model():
    from opspilot.knowledge.rerank import M3Rescorer

    model = FakeM3()
    assert M3Rescorer(model).score("q", []) == [] and model.calls == []


def test_only_the_top_n_candidates_are_rescored_the_rest_keep_their_order(client):  # noqa: F811
    plain = HybridRetriever(client, FakeEmbedder()).search("settlement UPI KYC", tenant="tenant_b", as_of=None, k=4)
    top2 = HybridRetriever(client, FakeEmbedder(), ReverseReranker(), rerank_top=2).search(
        "settlement UPI KYC", tenant="tenant_b", as_of=None, k=4)
    assert ids(top2) == ids(plain)[:2][::-1] + ids(plain)[2:]


def test_settings_build_the_m3_rescorer_on_the_embedders_model():
    from opspilot.common.config import Settings
    from opspilot.knowledge.rerank import M3Rescorer, reranker_from_settings

    class Emb:
        _model = FakeM3()

    s = Settings()
    s.retrieval.multivector_candidates = 10
    r = reranker_from_settings(s, embedder=Emb())
    assert isinstance(r, M3Rescorer) and r.model is Emb._model and r.top == 10
    assert HybridRetriever(None, None, r).rerank_top == 10  # the rescorer brings its own candidate count
