from email.message import Message
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, UploadFile

from ..schemas.knowledge import Document
from ..services.documents import MAX_BYTES, DocumentError
from ..services.knowledge import Library
from .business import Profiles, require_profile

router = APIRouter(tags=["Knowledge base"])
ROOT = "/api/copilot/profiles/{profile_id}/documents"


def get_library(request: Request) -> Library:
    return request.app.state.library


def owner_id(profile_id: UUID, profiles: Profiles) -> str:
    return str(require_profile(profiles.get(profile_id)).id)


Docs = Annotated[Library, Depends(get_library)]
Owner = Annotated[str, Depends(owner_id)]


@router.get(ROOT)
def list_documents(owner: Owner, library: Docs) -> list[Document]:
    return library.list(owner)


@router.post(ROOT, status_code=202)
def upload_document(request: Request, file: UploadFile, owner: Owner, library: Docs,
                    replace: bool = False) -> Document:
    # The multipart parser may strip a Windows directory before setting file.filename.
    disposition = Message()
    disposition["Content-Disposition"] = file.headers.get("content-disposition", "")
    original = disposition.get_filename() or ""
    if any(char in original for char in ("/", "\\", ":")):
        raise DocumentError("badFilename")
    doc_id, queued = library.stage(owner, file.filename or "", file.file.read(MAX_BYTES + 1),
                                   replace=replace)
    doc = library.get(owner, doc_id)
    if queued:
        request.app.state.indexer.submit(library.index, doc_id)
    return doc


@router.get(ROOT + "/{document_id}")
def document_status(document_id: UUID, owner: Owner, library: Docs) -> Document:
    return library.get(owner, str(document_id))


@router.delete(ROOT + "/{document_id}")
def remove_document(document_id: UUID, owner: Owner, library: Docs):
    library.delete(owner, str(document_id))
    return {"deleted": True}


@router.get("/api/copilot/marketing/{document_id}")
def open_reference(document_id: UUID, library: Docs):
    item = library.shared_pdf(str(document_id))
    return Response(item["payload"], media_type="application/pdf", headers={
        "Content-Disposition": "inline; filename*=UTF-8''" + quote(item["name"]),
        "X-Content-Type-Options": "nosniff",
    })
