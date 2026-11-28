from functools import lru_cache

from app.services.pipeline import DocumentPipeline


@lru_cache
def get_pipeline() -> DocumentPipeline:
    return DocumentPipeline()
