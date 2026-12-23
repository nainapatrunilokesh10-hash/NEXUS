"""Root API v1 router aggregating all NEXUS domain routers."""

from fastapi import APIRouter

from app.api.routes import auth, comparison, dna, evidence, extras, graph, health, papers, pdf_generator

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(papers.router)
api_router.include_router(dna.router)
api_router.include_router(comparison.router)
api_router.include_router(evidence.router)
api_router.include_router(graph.router)
api_router.include_router(extras.router)
api_router.include_router(pdf_generator.router)
