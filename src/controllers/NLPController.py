import json
from .BaseController import BaseController
from . import gate
from .lexical import LEXICAL_CACHE, BM25Index
from models.db_schemes import Project
from models.db_schemes import DataChunk
from stores.LLM.LLM_Enums import Document_Type
from utils.arabic import normalize_arabic
from typing import List
from logging import Logger
import logging
import asyncio

# Minimum similarity score to accept a retrieved chunk as relevant.
# Chunks scoring below this threshold are discarded before being passed
# to the generation step. Tune this value for your embedding model:
#   - Too high → many queries return no results (over-filtering)
#   - Too low  → unrelated chunks pollute the context (under-filtering)
# 0.20 is a reasonable starting point for cosine similarity.
# Overridable with the RETRIEVAL_SCORE_THRESHOLD env var (see helpers/config.py).
RETRIEVAL_SCORE_THRESHOLD = 0.20
EMBED_BATCH_SIZE = 64
NO_CONTEXT_ANSWER = "I could not find relevant information in the uploaded documents."  # fallback only; see rag.py no_context_answer
FETCH_K_FLOOR = 20   # fetch a wider candidate set, then filter and cut to top_k


class NLPController(BaseController):
    def __init__(self, vectordb_client, generation_client, embedding_client, template_parser,
                 chunk_model=None):
        super().__init__()
        self.vectordb_client = vectordb_client
        # Optional: enables hybrid retrieval (dense + BM25 over the project's chunks). Without it the
        # search stays dense-only, which is the old behaviour.
        self.chunk_model = chunk_model
        self.generation_client = generation_client
        self.embedding_client = embedding_client
        self.template_parser = template_parser
        self.logger = logging.getLogger(__name__)

    def _prepare_for_embedding(self, text: str) -> str:
        """Normalize Arabic for embedding (originals are stored/displayed unchanged)."""
        if getattr(self.app_settings, "ARABIC_NORMALIZE", True):
            return normalize_arabic(text)
        return text

    def create_collection_name(self, project_id):
        return f"collection_{project_id}".strip()

    # -------------------------------------------------------------------------
    # VectorDB operations
    # -------------------------------------------------------------------------

    async def reset_vectordb_collection(self, project: Project):
        collection_name = self.create_collection_name(project_id=project.project_id)
        return await self.vectordb_client.delete_collection(collection_name=collection_name)

    async def get_vectordb_collection_info(self, project: Project):
        collection_name = self.create_collection_name(project_id=project.project_id)
        return await self.vectordb_client.get_collection_info(collection_name=collection_name)

    async def index_into_vectodb(self, project: Project, chunks: List[DataChunk],
                                  chunk_model=None,
                                  do_reset: bool = False):
        collection_name = self.create_collection_name(project_id=project.project_id)

        texts = [chunk.chunk_text for chunk in chunks]
        metadata = [chunk.chunk_metadata for chunk in chunks]

        # FIX: pass real DB primary keys (chunk_id) as record_ids instead of
        # letting each provider generate its own IDs (e.g. MD5 hashes).
        # MD5 hashes are derived from chunk text, so two chunks with identical
        # text (duplicate uploads, shared boilerplate paragraphs, etc.) produce
        # the same hash → Qdrant collapses them into one point → duplicate
        # results are returned on search.
        # Using chunk_id (unique integer PK) guarantees each chunk gets a
        # distinct vector record even when the text content is identical.
        record_ids = [chunk.chunk_id for chunk in chunks]

        vectors = []
        for i in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = [self._prepare_for_embedding(t) for t in texts[i:i + EMBED_BATCH_SIZE]]
            batch_vectors = self.embedding_client.embed_batch(
                batch, document_type=Document_Type.DOCUMENT.value
            )
            if not batch_vectors or len(batch_vectors) != len(batch):
                self.logger.error("Embedding batch failed at offset %d", i)
                return False
            vectors.extend(batch_vectors)

        await self.vectordb_client.insert_many_data(
            collection_name=collection_name,
            texts=texts,
            metadata=metadata,
            vectors=vectors,
            record_ids=record_ids,   # FIX: was not passed before
        )

        if chunk_model:
            await chunk_model.update_chunks_vectors(
                chunks=chunks,
                vectors=vectors
            )

        return True

    async def search_vector_db_collection(self, project: Project, text: str, top_k: int = 5,
                                          score_threshold: float = None):
        if score_threshold is None:
            score_threshold = getattr(self.app_settings, "RETRIEVAL_SCORE_THRESHOLD", RETRIEVAL_SCORE_THRESHOLD)
        collection_name = self.create_collection_name(project_id=project.project_id)

        text_vector = self.embedding_client.embed_text(
            text=self._prepare_for_embedding(text), document_type=Document_Type.QUERY.value
        )

        if not text_vector or len(text_vector) == 0:
            self.logger.error("Failed to generate embedding for the query text.")
            return None

        search_results = await self.vectordb_client.search_by_vector(
            collection_name=collection_name,
            vector=text_vector,
            top_k=max(top_k, FETCH_K_FLOOR),
        )

        if not search_results:
            return None
        top_scores = [f"{r['score']:.4f}" for r in search_results]
        self.logger.info(
            f"Raw search returned {len(search_results)} results. "
            f"Top scores: {top_scores}"
        )

        # FIX: filter out low-confidence results.
        # Without a threshold, the top-K results are always returned regardless
        # of how poorly they match the query — leading to unrelated chunks being
        # sent to the LLM and degrading answer quality.
        # We discard any chunk whose similarity score is below RETRIEVAL_SCORE_THRESHOLD.
        # Note: PG_Vector_Provider now also returns scores in the same 0-1 range
        # (cosine similarity, higher = more similar) so this filter works for both
        # Qdrant and PG Vector providers.
        filtered_results = [
            r for r in search_results
            if r["score"] >= score_threshold
        ]

        if not filtered_results:
            # Not a dead end any more: the lexical side may still rescue this query (see gate.py).
            # "No results" is decided after both sides have had their say.
            self.logger.warning(
                f"No dense results above score threshold {score_threshold} "
                f"for query in collection '{collection_name}'. "
                f"Best score was {max(r['score'] for r in search_results):.4f}."
            )

        # FIX: Deduplicate results by text content.
        # If the same chunk text appears multiple times in the results
        # (due to duplicate indexing or other issues), keep only the one
        # with the highest score and discard the others.
        seen_texts = {}
        deduplicated_results = []
        duplicates_found = 0
        for result in filtered_results:
            # NB: not "text" - that name holds the query, and the hybrid step below needs it intact
            result_text = result["payload"]["text"]
            if result_text not in seen_texts:
                seen_texts[result_text] = len(deduplicated_results)
                deduplicated_results.append(result)
            else:
                # Replace with higher score if this one is better
                existing_idx = seen_texts[result_text]
                if result["score"] > deduplicated_results[existing_idx]["score"]:
                    deduplicated_results[existing_idx] = result
                duplicates_found += 1

        if duplicates_found > 0:
            self.logger.warning(
                f"Found and removed {duplicates_found} duplicate chunk(s) from search results. "
                f"This may indicate duplicate chunks in the collection."
            )

        deduplicated_results.sort(key=lambda r: r["score"], reverse=True)

        # Hybrid: the dense threshold decides what is confident and keeps its order. The lexical side may
        # only add a chunk after it, and only when that chunk carries a rare-term anchor (see gate.py).
        # Nothing admitted on either side is what "no results" means now.
        if getattr(self.app_settings, "HYBRID_SEARCH", True) and self.chunk_model is not None:
            hybrid_results = await self._hybrid_search(
                project=project,
                text=text,
                dense_results=deduplicated_results,
                top_k=top_k,
            )
            if hybrid_results:
                return hybrid_results

        return deduplicated_results[:top_k] or None

    # -------------------------------------------------------------------------
    # Hybrid retrieval (dense order + lexical rescue)
    # -------------------------------------------------------------------------

    # The HYBRID_* knobs default in code (see getattr calls below). To change them from src/.env, add the
    # matching fields to Settings in src/helpers/config.py; until then these defaults are what run.

    async def _get_lexical_index(self, project: Project):
        """BM25 index over this project's chunks, cached until the chunk count changes."""
        if self.chunk_model is None:
            return None

        chunk_count = await self.chunk_model.get_total_chunks_count(project_id=project.project_id)
        cached = LEXICAL_CACHE.get(project.project_id, chunk_count)
        if cached is not None:
            return cached

        docs, page_no = [], 1
        page_size = getattr(self.app_settings, "HYBRID_LEXICAL_PAGE_SIZE", 200)
        while True:
            chunks = await self.chunk_model.get_project_chunks(
                project_id=project.project_id,
                page_no=page_no,
                page_size=page_size,
            )
            if not chunks:
                break
            docs.extend((chunk.chunk_id, chunk.chunk_text, chunk.chunk_metadata) for chunk in chunks)
            page_no += 1

        index = BM25Index(docs)
        LEXICAL_CACHE.put(project.project_id, chunk_count, index)
        self.logger.info("Built lexical index for project %s: %d chunks", project.project_id, len(index))
        return index

    async def _hybrid_search(self, project: Project, text: str, dense_results: List[dict], top_k: int):
        """Dense results in dense order, plus lexical rescues appended after them (see gate.py).

        Returns None when neither side admits anything, which the caller turns into "no results".
        """
        try:
            index = await self._get_lexical_index(project)
        except Exception as exc:   # a broken DB page must not break search
            self.logger.warning("Lexical index unavailable, using dense only: %s", exc)
            return None

        if index is None or len(index) == 0:
            return None

        results, seen_ids, seen_texts = [], set(), set()
        for result in dense_results:
            chunk_id = result.get("chunk_id")
            chunk_text = (result.get("payload") or {}).get("text") or ""
            if chunk_id is None or chunk_text in seen_texts:
                continue   # the dense path deduped by text; keep it that way
            seen_ids.add(chunk_id)
            seen_texts.add(chunk_text)
            results.append({
                "chunk_id": chunk_id,
                "payload": result["payload"],
                "score": result["score"],
                "dense_score": result["score"],
                "lexical_score": None,
                "admitted_by": "dense",
            })

        lexical = index.search(text, top_n=getattr(self.app_settings, "HYBRID_LEXICAL_TOP_N", 10))
        anchors = gate.anchor_terms(text, index)
        rescues = gate.select_rescues(
            index=index,
            lexical=lexical,
            already=list(seen_ids),
            anchors=anchors,
            limit=getattr(self.app_settings, "HYBRID_MAX_RESCUES", gate.MAX_RESCUES),
        )
        for rescue in rescues:
            chunk = index.as_result(rescue["chunk_id"])
            chunk_text = chunk["text"] or ""
            if chunk_text in seen_texts:
                continue
            seen_texts.add(chunk_text)
            results.append({
                "chunk_id": rescue["chunk_id"],
                "payload": {"text": chunk_text, "metadata": chunk["metadata"]},
                "score": rescue["lexical_score"],
                "dense_score": None,
                "lexical_score": rescue["lexical_score"],
                "admitted_by": "lexical",
            })

        self.logger.info(
            "Hybrid search: %d dense kept, %d lexical candidates, %d anchors, %d rescues",
            len(seen_ids), len(lexical), len(anchors), len(rescues),
        )
        return results[:top_k] or None

    # -------------------------------------------------------------------------
    # RAG pipeline
    # -------------------------------------------------------------------------

    async def answer_query_with_generation(
        self,
        project: Project,
        query: str,
        top_k: int = 5,
        chat_history: list = None,
        max_out_tokens: int = None,
        temperature: float = None,
    ):
        if chat_history is None:
            chat_history = []

        # step 1: retrieve relevant docs (already filtered by score threshold)
        retrieved_docs = await self.search_vector_db_collection(
            project=project,
            text=query,
            top_k=top_k,
        )
        if not retrieved_docs:
            # Nothing relevant found: answer honestly instead of failing with an error.
            no_ctx = None
            if self.template_parser is not None:
                no_ctx = self.template_parser.get("rag", "no_context_answer")
            return (no_ctx or NO_CONTEXT_ANSWER), None, chat_history

        # step 2: load and validate required templates
        system_prompt = self.template_parser.get("rag", "system_prompt")
        footer_prompt = self.template_parser.get("rag", "footer_template", {"query": query})

        if not system_prompt or not footer_prompt:
            raise ValueError("Missing required RAG templates: check 'system_prompt' and 'footer_template' keys")

        # step 3: build document prompts
        documents_prompts = []
        for idx, doc in enumerate(retrieved_docs):
            chunk_text = doc["payload"]["text"]
            if hasattr(self.generation_client, "process_text"):
                chunk_text = self.generation_client.process_text(chunk_text)

            prompt = self.template_parser.get("rag", "retrieved_doc_prompt", {
                "doc_num": idx + 1,
                "chunk_text": chunk_text,
            })
            if prompt is None:
                return None, None, chat_history

            documents_prompts.append(prompt)

        if not documents_prompts:
            return None, None, chat_history

        # step 4: build chat history with system prompt
        chat_history = [
            self.generation_client.construct_prompt(
                prompt=system_prompt,
                role=self.generation_client.enums.SYSTEM.value,
            )
        ] + chat_history

        # step 5: assemble full prompt
        full_prompt = "\n".join(documents_prompts) + "\n" + footer_prompt

        # step 6: generate answer
        answer = await self.generation_client.generate_text(
            prompt=full_prompt,
            chat_history=chat_history,
        )
        return answer, full_prompt, chat_history