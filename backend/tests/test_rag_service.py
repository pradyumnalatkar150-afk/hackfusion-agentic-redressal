"""Tests for RAG-Based Evidence Retrieval and Historical Case Memory."""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.models import Base, Department, Grievance, GrievanceCategory, GrievanceEmbedding  # noqa: E402
from app.services.embedding_providers import cosine_similarity  # noqa: E402
from app.services.rag_service import (  # noqa: E402
    index_historical_grievances,
    search_similar_historical_cases,
)


class _DeterministicEmbeddingProvider:
    """Offline multilingual stub mapping topic keywords to deterministic 4-dim unit vectors."""

    model = "fake-multilingual-v1"
    dimensions = 4

    def embed(self, text: str) -> list[float]:
        lower = text.lower()
        if any(k in lower for k in ("water", "pipe", "पाणी", "पानी", "लीक", "leak")):
            return [0.95, 0.1, 0.0, 0.0]
        if any(k in lower for k in ("road", "pothole", "रस्ता", "खड्डा", "सड़क", "गड्ढा")):
            return [0.0, 0.95, 0.1, 0.0]
        if any(k in lower for k in ("safety", "women", "सुरक्षा", "महिला")):
            return [0.0, 0.0, 0.95, 0.1]
        return [0.0, 0.0, 0.0, 1.0]


class TestRAGService(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionFactory = sessionmaker(bind=self.engine, class_=Session)
        self.provider = _DeterministicEmbeddingProvider()
        with self.SessionFactory() as db:
            db.add_all(
                [
                    Department(
                        department_id="D001",
                        department_name="Public Works Department",
                        service_scope="Roads",
                        jurisdiction_type="District-wide",
                        jurisdiction_mapping="Nanded",
                        contact_email_demo="demo-pwd@example.invalid",
                        contact_channel="Mock",
                        mock_webhook_id="MOCK-D001",
                        is_real_contact=False,
                    ),
                    Department(
                        department_id="D002",
                        department_name="Water Supply Department",
                        service_scope="Water",
                        jurisdiction_type="District-wide",
                        jurisdiction_mapping="Nanded",
                        contact_email_demo="demo-water@example.invalid",
                        contact_channel="Mock",
                        mock_webhook_id="MOCK-D002",
                        is_real_contact=False,
                    ),
                ]
            )
            db.add_all(
                [
                    GrievanceCategory(
                        category_id="C001",
                        category="Roads",
                        subcategory="Potholes",
                        department_id="D001",
                        default_priority="HIGH",
                        sla_days=5,
                        sensitive=False,
                        identity_hiding=False,
                        ai_auto_close_allowed=True,
                        human_review_required=False,
                    ),
                    GrievanceCategory(
                        category_id="C003",
                        category="Water Supply",
                        subcategory="Pipeline leakage",
                        department_id="D002",
                        default_priority="HIGH",
                        sla_days=3,
                        sensitive=False,
                        identity_hiding=False,
                        ai_auto_close_allowed=True,
                        human_review_required=False,
                    ),
                ]
            )
            db.add_all(
                [
                    Grievance(
                        grievance_id="GRV-00001",
                        complaint_text="Water pipe leaking near Mukhed Town",
                        category_id="C003",
                        category="Water Supply",
                        subcategory="Pipeline leakage",
                        department_id="D002",
                        broad_location_taluka="Mukhed",
                        broad_location_locality="Mukhed Town",
                        submission_date=date(2025, 5, 1),
                        status="Resolved",
                        resolution_text="Leakage repaired by crew.",
                        citizen_feedback="Satisfied",
                        priority="HIGH",
                        sla_days=3,
                        sensitive=False,
                        identity_hiding=False,
                        resolution_actor="HUMAN_OFFICER",
                        ai_auto_closed=False,
                    ),
                    Grievance(
                        grievance_id="GRV-00002",
                        complaint_text="Large pothole on main road in Nanded",
                        category_id="C001",
                        category="Roads",
                        subcategory="Potholes",
                        department_id="D001",
                        broad_location_taluka="Nanded",
                        broad_location_locality="Vazirabad",
                        submission_date=date(2025, 6, 1),
                        status="In Progress",
                        resolution_text=None,  # Missing resolution
                        citizen_feedback=None,
                        priority="HIGH",
                        sla_days=5,
                        sensitive=False,
                        identity_hiding=False,
                        resolution_actor="NOT_RESOLVED",
                        ai_auto_closed=False,
                    ),
                ]
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_route_registered(self) -> None:
        paths = set(app.openapi()["paths"].keys())
        self.assertIn("/api/v1/rag/search", paths)

    def test_indexing_is_idempotent(self) -> None:
        with self.SessionFactory() as db:
            first = index_historical_grievances(db, provider=self.provider)
            self.assertEqual(first["inserted"], 2)
            self.assertEqual(first["skipped"], 0)

            second = index_historical_grievances(db, provider=self.provider)
            self.assertEqual(second["inserted"], 0)
            self.assertEqual(second["updated"], 0)
            self.assertEqual(second["skipped"], 2)

            self.assertEqual(
                db.scalar(select(func.count()).select_from(GrievanceEmbedding)), 2
            )

    def test_multilingual_cross_language_retrieval_and_safety(self) -> None:
        with self.SessionFactory() as db:
            index_historical_grievances(db, provider=self.provider)

            # Marathi, Hindi, and English water queries should retrieve GRV-00001
            for q in ("मुखेडमध्ये पाणी पाईप लीक", "पानी की पाइप लीक हो रही है", "Water pipe leak"):
                res = search_similar_historical_cases(db, query=q, provider=self.provider)
                self.assertEqual(res.source_grievance_ids[0], "GRV-00001")
                self.assertEqual(res.retrieval_quality, "STRONG")
                self.assertFalse(res.authorizes_auto_closure)
                self.assertTrue(
                    any("[GRV-00001]" in fact for fact in res.evidence_summary.historical_facts)
                )

    def test_missing_resolution_is_never_fabricated_and_metadata_filter_works(self) -> None:
        with self.SessionFactory() as db:
            index_historical_grievances(db, provider=self.provider)
            res = search_similar_historical_cases(
                db,
                query="road pothole",
                category_id="C001",
                broad_location_taluka="Nanded",
                provider=self.provider,
            )
            self.assertEqual(res.source_grievance_ids, ["GRV-00002"])
            self.assertIsNone(res.retrieved_cases[0].resolution_text)
            self.assertIn(
                "Resolution not yet recorded.",
                res.evidence_summary.historical_facts[0],
            )

    def test_empty_query_and_dimension_mismatch_raise(self) -> None:
        with self.SessionFactory() as db:
            with self.assertRaises(ValueError):
                search_similar_historical_cases(db, query="   ", provider=self.provider)
        with self.assertRaises(ValueError):
            cosine_similarity([1.0, 0.0], [1.0, 0.0, 0.0])


if __name__ == "__main__":
    unittest.main()
