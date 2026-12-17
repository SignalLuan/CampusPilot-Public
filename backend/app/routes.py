from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse

from app.schemas import Category, Health, OpportunityDetail, OpportunityList
from app.services import OpportunityService


def public_preview_router(service_provider: Callable[[], OpportunityService], imports=None, *, private_imports=False) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get("/health", response_model=Health)
    def health() -> Health:
        return Health()

    @router.get("/opportunities", response_model=OpportunityList)
    def opportunities(
        service: Annotated[OpportunityService, Depends(service_provider)],
        q: Annotated[str | None, Query(max_length=100)] = None,
        category: Category | None = None,
    ) -> OpportunityList:
        return service.list(q=q, category=category)

    @router.get("/opportunities/{sample_id}", response_model=OpportunityDetail)
    def opportunity_detail(
        sample_id: str,
        service: Annotated[OpportunityService, Depends(service_provider)],
    ) -> OpportunityDetail:
        detail = service.detail(sample_id)
        if detail is None:
            raise HTTPException(status_code=404)
        inspection = imports.latest(detail.source.url, public_only=private_imports) if imports else None
        if inspection:
            detail = detail.model_copy(update={"source": detail.source.model_copy(update={"inspection": inspection})})
        payload = detail.model_dump()
        if not inspection:
            payload["source"].pop("inspection", None)
        return JSONResponse(payload)

    return router
