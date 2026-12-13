"""End-to-end commenter analysis, embedding, LLM classification, and ranking pipeline."""

from __future__ import annotations

import logging
from typing import Any

from app.adapters.embeddings.gemini_embedding import GeminiEmbeddingProvider
from app.adapters.embeddings.sentence_transformer import SentenceTransformerEmbeddingProvider
from app.adapters.llm.base import AllProvidersFailedError
from app.adapters.llm.gemini_provider import GeminiProvider
from app.adapters.llm.groq_provider import GroqProvider
from app.adapters.llm.ollama_provider import OllamaProvider
from app.adapters.llm.router import LLMRouter
from app.adapters.storage.repository import SqliteLLMCache, SqliteRunRepository
from app.config import Settings, load_personas_config
from app.domain.interfaces import EmbeddingProvider, LLMProvider, LLMRouterProtocol
from app.domain.models import (
    AnalyzedCommenter,
    LLMClassificationOutput,
    RunStatus,
)
from app.domain.scoring import (
    CLASSIFICATION_SYSTEM_PROMPT,
    build_classification_user_prompt,
    build_profile_text,
    compute_embedding_similarity_score,
    compute_score_breakdown,
)

logger = logging.getLogger("app.pipeline")


def build_llm_router(settings: Settings, cache: SqliteLLMCache) -> LLMRouter:
    """Build ordered LLM fallback chain with primary + secondary models per provider."""
    primary: dict[str, LLMProvider] = {
        "groq": GroqProvider(api_key=settings.groq_api_key, model=settings.groq_model),
        "gemini": GeminiProvider(api_key=settings.gemini_api_key, model=settings.gemini_model),
        "ollama": OllamaProvider(
            base_url=settings.ollama_base_url, model=settings.ollama_model
        ),
    }
    secondary: dict[str, LLMProvider] = {}
    if settings.groq_fallback_model and settings.groq_fallback_model != settings.groq_model:
        secondary["groq"] = GroqProvider(
            api_key=settings.groq_api_key, model=settings.groq_fallback_model
        )
    if settings.gemini_fallback_model and settings.gemini_fallback_model != settings.gemini_model:
        secondary["gemini"] = GeminiProvider(
            api_key=settings.gemini_api_key, model=settings.gemini_fallback_model
        )

    providers: list[LLMProvider] = []
    chain = settings.provider_chain_list
    for name in chain:
        if name in primary:
            providers.append(primary[name])

    # Add secondary free-tier models and extra Gemini models before local Ollama fallback
    ollama_idx = next((i for i, p in enumerate(providers) if p.name == "ollama"), len(providers))
    extra: list[LLMProvider] = [secondary[name] for name in chain if name in secondary]
    if "gemini" in chain:
        seen_gemini = {p.model for p in providers + extra if p.name == "gemini"}
        for extra_model in settings.gemini_extra_models.split(","):
            model_id = extra_model.strip()
            if model_id and model_id not in seen_gemini:
                seen_gemini.add(model_id)
                extra.append(GeminiProvider(api_key=settings.gemini_api_key, model=model_id))
    providers = providers[:ollama_idx] + extra + providers[ollama_idx:]

    return LLMRouter(
        providers=providers,
        cache=cache,
        max_retries=settings.llm_max_retries,
        timeout_seconds=settings.llm_timeout_seconds,
        retry_backoff_seconds=1.5,
    )


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Build configured embedding provider (Gemini API by default, or local sentence-transformers)."""
    provider = settings.embedding_provider.strip().lower()
    if provider == "gemini":
        return GeminiEmbeddingProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_embedding_model,
            output_dimensionality=settings.gemini_embedding_dimensions,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if provider == "sentence_transformer":
        return SentenceTransformerEmbeddingProvider(
            model_name=settings.embedding_model,
            device=settings.embedding_device,
        )
    raise ValueError(f"Unsupported EMBEDDING_PROVIDER: {settings.embedding_provider}")


def analyze_run(
    *,
    run_id: str,
    repo: SqliteRunRepository,
    llm_router: LLMRouterProtocol,
    embedding_provider: EmbeddingProvider,
    personas_config: dict[str, Any] | None = None,
) -> list[AnalyzedCommenter]:
    """Run embeddings, LLM classification, and weighted ranking for a run's commenters."""
    run = repo.get_run(run_id)
    if run is None:
        raise KeyError(f"Run {run_id} not found")

    confirmed_posts = repo.get_posts(run_id, confirmed_only=True)
    if len(confirmed_posts) != 5:
        raise ValueError(
            f"Run {run_id} requires exactly 5 confirmed posts before analysis (found {len(confirmed_posts)})."
        )

    commenters = repo.get_commenters(run_id)
    if not commenters:
        raise ValueError(f"Run {run_id} has no imported commenters to analyze.")

    cfg = personas_config or load_personas_config()
    personas = cfg.get("personas", [])
    if not personas:
        raise ValueError("personas.yaml must define at least one target persona.")

    repo.update_run_status(
        run_id,
        RunStatus.ANALYZING,
        error_message=None,
        meta_update={
            "analysis_progress": {
                "total": len(commenters),
                "completed": 0,
                "embedding_model": embedding_provider.model_name,
            }
        },
    )

    try:
        persona_texts = [str(p["description"]).strip() for p in personas]
        persona_weights = [float(p.get("weight", 1.0)) for p in personas]
        profile_texts = [build_profile_text(c) for c in commenters]

        all_vectors = embedding_provider.embed_texts(persona_texts + profile_texts)
        persona_vecs = list(zip(persona_weights, all_vectors[: len(persona_texts)]))
        profile_vecs = all_vectors[len(persona_texts) :]

        analyzed: list[AnalyzedCommenter] = []
        for idx, (commenter, prof_vec) in enumerate(zip(commenters, profile_vecs), start=1):
            assert commenter.id is not None
            emb_score = compute_embedding_similarity_score(prof_vec, persona_vecs)
            user_prompt = build_classification_user_prompt(run.phrase, commenter)

            llm_output, call_meta = llm_router.complete_structured(
                system_prompt=CLASSIFICATION_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                schema=LLMClassificationOutput,
            )

            breakdown = compute_score_breakdown(
                commenter=commenter,
                llm_output=llm_output,
                embedding_score=emb_score,
                personas_config=cfg,
            )

            analyzed.append(
                AnalyzedCommenter(
                    rank=0,
                    commenter_id=commenter.id,
                    run_id=run_id,
                    name=commenter.name,
                    profile_url=commenter.profile_url,
                    current_role=commenter.current_role,
                    organisation=commenter.organisation,
                    location=commenter.location,
                    indicators=llm_output.indicators,
                    relevance_score=breakdown.final_score,
                    score_breakdown=breakdown,
                    explanation=llm_output.explanation,
                    confidence=round(float(llm_output.confidence), 3),
                    data_sufficiency=llm_output.data_sufficiency,
                    posts=commenter.posts,
                    access_method=commenter.access_method,
                    retrieved_at=commenter.retrieved_at,
                    data_label=commenter.data_label,
                    model_name=call_meta.model,
                    provider_name=call_meta.provider,
                    model_version=call_meta.model_version,
                )
            )

            repo.update_run_status(
                run_id,
                RunStatus.ANALYZING,
                meta_update={
                    "analysis_progress": {
                        "total": len(commenters),
                        "completed": idx,
                        "last_provider": call_meta.provider,
                        "last_model": call_meta.model,
                        "embedding_model": embedding_provider.model_name,
                    }
                },
            )

        # Rank descending by relevance_score, breaking ties by confidence then posts count
        analyzed.sort(
            key=lambda a: (
                -a.relevance_score,
                -a.confidence,
                -a.score_breakdown.posts_commented_count,
                a.commenter_id,
            )
        )
        ranked = [
            item.model_copy(update={"rank": rank_idx})
            for rank_idx, item in enumerate(analyzed, start=1)
        ]

        repo.save_analyses(run_id, ranked)
        logger.info("analysis_completed run_id=%s count=%d", run_id, len(ranked))
        return ranked
    except AllProvidersFailedError as exc:
        repo.update_run_status(run_id, RunStatus.FAILED, error_message=str(exc))
        raise
    except Exception as exc:
        repo.update_run_status(
            run_id,
            RunStatus.FAILED,
            error_message=f"{type(exc).__name__}: {exc}",
        )
        raise
