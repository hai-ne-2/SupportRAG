"""Retrieval KB bằng corpus nhỏ và fake models; không dùng CSConDa hoặc mạng."""

import json

import numpy as np
import pytest

from test_knowledge_base_reader import make_kb
from test_knowledge_base_embeddings import MODEL, FakeEncoder
from scripts.search_knowledge_base import main, parse_args
from support_rag.core.models import Document, RetrievalHit
from support_rag.ingestion.knowledge_base import KnowledgeBase, load_knowledge_base
from support_rag.retrieval.bm25 import BM25Retriever
from support_rag.retrieval.dense import DenseRetriever
from support_rag.retrieval.preprocessing import unicode_punctuation_tokenize
from support_rag.retrieval.fusion import RankedHit, reciprocal_rank_fusion
from support_rag.retrieval.reranker import candidate_union
from support_rag.services import resources
from support_rag.services.retrieval import KnowledgeBaseRetrievalService, OnlineRetrievalService


class FakePairScorer:
    def __init__(self):
        self.pairs = []
        self.tokenizer = self

    def __call__(self, queries, documents, **kwargs):
        return {"length": [len(q.split()) + len(d.split()) for q, d in zip(queries, documents)]}

    def predict(self, pairs, **kwargs):
        self.pairs = pairs
        return np.arange(len(pairs), dtype=np.float32)


@pytest.fixture
def service(tmp_path):
    make_kb(tmp_path)
    kb = load_knowledge_base("fixture", tmp_path)
    return KnowledgeBaseRetrievalService(
        kb, BM25Retriever(kb.corpus, tokenizer=unicode_punctuation_tokenize),
        DenseRetriever([d.doc_id for d in kb.corpus], np.eye(3, dtype=np.float32)),
        FakeEncoder(), FakePairScorer(),
    )


def test_bm25_reuses_e1_and_retains_pdf_metadata(service):
    result = service.search("phê duyệt giải pháp", "bm25", 5)
    expected = service.bm25.search("phê duyệt giải pháp", 3)
    assert [h.chunk_id for h in result.results] == [h.doc_id for h in expected]
    assert [h.score for h in result.results] == [h.score for h in expected]
    pdf = next(h for h in result.results if h.chunk_id == "chunk-1")
    assert pdf.document_id == "doc-pdf" and pdf.source_path == "hop/01.pdf"
    assert pdf.page_numbers == (2,) and pdf.page_start == pdf.page_end == 2
    assert service.encoder.calls == [] and result.score_type == "bm25"


def test_dense_query_prefix_and_order(service):
    result = service.search("Hỏi", "dense", 5)
    assert [h.chunk_id for h in result.results] == ["chunk-2", "chunk-1", "chunk-0"]
    assert service.encoder.calls[0][0] == ["query: Hỏi"]
    assert result.score_type == "cosine"
    np.testing.assert_allclose([h.score for h in result.results], np.asarray([3, 2, 1]) / np.sqrt(14))


def test_hybrid_matches_existing_rrf(service):
    query = "phê duyệt"
    bm25 = service.bm25.search(query, 3)
    dense = service.search(query, "dense", 3).results
    expected = reciprocal_rank_fusion({
        "bm25": [RankedHit(h.doc_id, h.rank) for h in bm25],
        "dense": [RankedHit(h.chunk_id, h.rank) for h in dense],
    }, rrf_k=60)
    result = service.search(query, "hybrid", 3)
    assert [(h.chunk_id, h.score) for h in result.results] == [(h.doc_id, h.fusion_score) for h in expected]


@pytest.mark.parametrize("method", ["bm25", "dense", "hybrid", "reranker"])
def test_small_kb_clamps_top_k_and_ranks(service, method):
    result = service.search("Hỏi", method, 10)
    assert len(result.results) == 3
    assert [h.rank for h in result.results] == [1, 2, 3]
    assert len({h.chunk_id for h in result.results}) == 3
    if method == "reranker":
        assert len(service.reranker.pairs) == 3


def test_single_chunk_supports_all_methods(service):
    doc = Document("chunk-0", service.corpus["chunk-0"])
    kb = KnowledgeBase("one", {}, (), (service.chunks[doc.doc_id],), (doc,))
    single = KnowledgeBaseRetrievalService(
        kb, BM25Retriever(kb.corpus), DenseRetriever([doc.doc_id], np.asarray([[1., 0., 0.]], dtype=np.float32)),
        FakeEncoder(), FakePairScorer(),
    )
    for method in ("bm25", "dense", "hybrid", "reranker"):
        assert len(single.search("Hỏi", method, 5).results) == 1


def test_reranker_scores_entire_union_before_top_k():
    docs = tuple(Document(f"c{i:02}", f"text {i}") for i in range(20))
    chunks = tuple(dict(chunk_id=d.doc_id, document_id="source", source_path="test.md",
                        page_numbers=[], page_start=None, page_end=None, chunk_index=i) for i,d in enumerate(docs))
    class ReverseBM25:
        def search(self, query, top_k):
            return [RetrievalHit(d.doc_id, 1., i) for i,d in enumerate(reversed(docs[10:]),1)]
    kb = KnowledgeBase("many", {}, (), chunks, docs)
    scorer = FakePairScorer()
    service = KnowledgeBaseRetrievalService(
        kb, ReverseBM25(), DenseRetriever([d.doc_id for d in docs], np.tile(np.asarray([[1.,2.,3.]],dtype=np.float32)/np.float32(np.sqrt(14)), (20,1))),
        FakeEncoder(), scorer,
    )
    result = service.search("Hỏi", "reranker", 1)
    assert result.candidate_count == len(scorer.pairs) == 20
    assert len(result.results) == 1 and result.results[0].score == 19
    assert {text for _,text in scorer.pairs} == {d.text for d in docs}


def test_csconda_defaults_still_require_top_ten(service):
    ranking = [RankedHit("chunk-0", 1)]
    with pytest.raises(ValueError, match="exactly 10"):
        candidate_union(ranking, ranking, service.corpus, {})
    assert len(candidate_union(ranking, ranking, service.corpus, {}, expected_count=1)) == 1
    with pytest.raises(ValueError, match="at least 10"):
        OnlineRetrievalService((Document("d", "text"),), None, None, None, None)


@pytest.mark.parametrize("query,method,top_k", [(" ","hybrid",5),("q","unknown",5),("q","bm25",0),("q","bm25",11),("q","bm25",True)])
def test_bad_search_arguments(service, query, method, top_k):
    with pytest.raises(ValueError):
        service.search(query, method, top_k)


def test_resource_loader_reads_existing_cache_only(tmp_path, monkeypatch):
    root=tmp_path/'kbs';cache=tmp_path/'cache';make_kb(root)
    encoder=FakeEncoder()
    saved=resources.cache_knowledge_base_embeddings('fixture',lambda:encoder,MODEL,kb_root=root,cache_root=cache)
    encoder.calls.clear()
    monkeypatch.setattr(resources,'_local_e5_metadata',lambda *args:MODEL)
    monkeypatch.setattr(resources,'_load_local_e5',lambda *args:encoder)
    def forbidden(*args,**kwargs):
        pytest.fail('Search không được ghi cache hoặc encode corpus.')
    monkeypatch.setattr(resources.EmbeddingCache,'save',forbidden)
    service=resources.load_knowledge_base_service('fixture',kb_root=root,cache_root=cache)
    assert encoder.calls==[]
    np.testing.assert_array_equal(service.dense.document_embeddings,saved.entry.embeddings)
    service.search('Hỏi','dense',3)
    assert encoder.calls[0][0]==['query: Hỏi']
    (saved.entry.directory/'doc_ids.json').write_text(json.dumps(list(reversed(saved.entry.doc_ids))))
    with pytest.raises(ValueError,match='order'):
        resources.load_knowledge_base_service('fixture',kb_root=root,cache_root=cache)


def test_loader_missing_kb_cache_and_bm25_isolation(tmp_path, monkeypatch):
    root=tmp_path/'kbs';make_kb(root,'alpha');make_kb(root,'beta')
    with pytest.raises(FileNotFoundError):
        resources.load_knowledge_base_service('absent',kb_root=root,method='bm25')
    monkeypatch.setattr(resources,'_local_e5_metadata',lambda *args:MODEL)
    def forbidden(*args,**kwargs):
        pytest.fail('Không nạp encoder khi cache thiếu hoặc dùng BM25.')
    monkeypatch.setattr(resources,'_load_local_e5',forbidden)
    with pytest.raises(FileNotFoundError,match='encode_knowledge_base.py'):
        resources.load_knowledge_base_service('alpha',kb_root=root,cache_root=tmp_path/'cache')
    resources.cache_knowledge_base_embeddings(
        'alpha', FakeEncoder, MODEL, kb_root=root, cache_root=tmp_path/'cache',
    )
    # Corpus fixture giống hệt nhau cũng không cho phép beta lấy cache alpha.
    with pytest.raises(FileNotFoundError,match='encode_knowledge_base.py'):
        resources.load_knowledge_base_service('beta',kb_root=root,cache_root=tmp_path/'cache')
    alpha=resources.load_knowledge_base_service('alpha',kb_root=root,method='bm25')
    beta=resources.load_knowledge_base_service('beta',kb_root=root,method='bm25')
    assert alpha.search('Hỏi','bm25').kb_id=='alpha'
    assert beta.search('Hỏi','bm25').kb_id=='beta'
    with pytest.raises(ValueError,match='chưa nạp Dense'):
        alpha.search('Hỏi','dense')
    # Hai instance không giữ chung dictionary corpus dù fixture có cùng IDs.
    alpha.corpus['chunk-0']='text chỉ của alpha'
    assert beta.corpus['chunk-0']!='text chỉ của alpha'


def test_unknown_hit_cannot_leak_to_results(service):
    with pytest.raises(ValueError,match='ngoài KB'):
        service._attach_sources([RetrievalHit('other-kb',1.,1)])


def test_cli_calls_selected_method_and_serializes_metadata(service, monkeypatch, capsys):
    monkeypatch.setattr('scripts.search_knowledge_base.load_knowledge_base_service',lambda *args,**kwargs:service)
    assert main(['--kb-id','fixture','--query','Hỏi','--method','reranker','--top-k','2'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['method']=='reranker' and len(result['results'])==2
    assert {'chunk_id','document_id','source_path','page_numbers','score','rank','text'}<=result['results'][0].keys()
    with pytest.raises(SystemExit):
        parse_args(['--kb-id','fixture','--query','q','--top-k','0'])
