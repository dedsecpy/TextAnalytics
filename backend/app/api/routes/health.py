from fastapi import APIRouter

from app.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "llm_configured": settings.has_llm(),
        "sarvam_configured": settings.has_sarvam(),
        "database_configured": settings.has_database(),
        "embedding_provider": settings.embedding_provider,
        "embedding_model": settings.embedding_model,
    }
