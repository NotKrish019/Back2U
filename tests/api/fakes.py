"""Offline stand-in for the ML retrieval service, for API tests that must not need port 8001.

Test-only: it invents similarity scores, so it must never be wired into the running app.
"""
from typing import Optional

from src.api.schemas import RetrievalQuery, RetrievalResult, RetrievalResultItem
from src.api.services.retrieval_service import RetrievalService

MOCK_MODEL_VERSION = "mock-v1.0"


class MockRetrievalService(RetrievalService):
    model_version = MOCK_MODEL_VERSION

    def search(self, query: RetrievalQuery, allowed_ids: Optional[list] = None) -> RetrievalResult:
        # ML is bypassed; fabricate matches from DB so prototype UI works
        from src.api.database import SessionLocal
        from src.api.models import Report

        db = SessionLocal()
        try:
            q = db.query(Report).filter(Report.item_instance_id.isnot(None))
            if allowed_ids is not None:
                q = q.filter(Report.item_instance_id.in_(list(allowed_ids)))
            reports = q.limit(2).all()
            results = [
                RetrievalResultItem(item_instance_id=r.item_instance_id,
                                    similarity_score=round(0.99 - (i * 0.1), 4), rank=i + 1)
                for i, r in enumerate(reports)
            ]
            return RetrievalResult(model_version=MOCK_MODEL_VERSION, results=results)
        finally:
            db.close()

    def index_report(self, report, image, replace: bool = False) -> dict:
        return {"status": "added", "duplicate_of": [], "model_version": MOCK_MODEL_VERSION}

    def remove_report(self, item_instance_id: str) -> dict:
        return {"status": "success", "item_id": item_instance_id, "model_version": MOCK_MODEL_VERSION}

    def list_indexed(self):
        return MOCK_MODEL_VERSION, set()

    def health(self) -> dict:
        return {"status": "ready", "model_version": MOCK_MODEL_VERSION, "service": "mock"}
