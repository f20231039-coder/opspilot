from fastapi import APIRouter, HTTPException, Request

from opspilot.api.deps import Caller

router = APIRouter()


@router.get("/documents/{doc_id}")
async def document(doc_id: str, request: Request, ctx: Caller) -> dict:
    """A document of the caller's tenant only; another tenant's id is indistinguishable from a missing one."""
    doc = request.app.state.documents_for(ctx.tenant_id).get(doc_id)
    if doc is None:
        raise HTTPException(404, "no such document")
    return doc.model_dump(mode="json")
