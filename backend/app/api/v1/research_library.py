import hashlib
import os
import uuid
import zipfile
from difflib import SequenceMatcher
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User

router = APIRouter(
    prefix="/api/v1/library",
    tags=["Research Library"],
)

STORE = Path(
    os.getenv("RESEARCH_LIBRARY_PATH", "/data/research-library")
)
MAX_BYTES = 20 * 1024 * 1024
EXTENSIONS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
}


class VisibilityUpdate(BaseModel):
    visibility: Literal["private", "shared"]


def public_record(row, own=False):
    data = dict(row)
    data.pop("stored_name", None)
    data.pop("sha256", None)
    data["isOwner"] = own
    return data


def decode_header(value, limit):
    result = unquote(value or "").strip()
    if not result or len(result) > limit:
        raise HTTPException(422, "Invalid reference metadata.")
    return result


def validate_content(path, ext):
    if ext == ".pdf":
        with path.open("rb") as file:
            if file.read(5) != b"%PDF-":
                raise HTTPException(422, "Invalid PDF file.")

    elif ext == ".docx":
        if not zipfile.is_zipfile(path):
            raise HTTPException(422, "Invalid DOCX file.")
        with zipfile.ZipFile(path) as archive:
            if "word/document.xml" not in archive.namelist():
                raise HTTPException(422, "Invalid DOCX structure.")

    elif ext == ".txt":
        try:
            path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise HTTPException(422, "TXT must use UTF-8 encoding.")


@router.post("/upload", status_code=201)
async def upload_reference(
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if user.role not in ("administrator", "analyst"):
        raise HTTPException(403, "Upload requires analyst access.")

    filename = decode_header(
        request.headers.get("x-file-name"), 255
    )
    filename = Path(filename.replace("\\", "/")).name
    title = decode_header(
        request.headers.get("x-title"), 200
    )
    author = decode_header(
        request.headers.get("x-author"), 120
    )
    category = decode_header(
        request.headers.get("x-category"), 80
    )
    tags = unquote(request.headers.get("x-tags", "")).strip()

    if len(tags) > 500:
        raise HTTPException(422, "Tags too long.")

    visibility = request.headers.get(
        "x-visibility", "private"
    )

    if visibility not in ("private", "shared"):
        raise HTTPException(422, "Invalid visibility.")

    ext = Path(filename).suffix.lower()
    if ext not in EXTENSIONS:
        raise HTTPException(415, "Only PDF, DOCX and TXT allowed.")

    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)

    stored_name = uuid.uuid4().hex + ext
    path = STORE / stored_name

    total = 0
    digest = hashlib.sha256()
    saved = False

    try:
        with path.open("xb") as output:
            os.chmod(path, 0o600)

            async for chunk in request.stream():
                total += len(chunk)

                if total > MAX_BYTES:
                    raise HTTPException(
                        413, "Maximum file size is 20 MB."
                    )

                output.write(chunk)
                digest.update(chunk)

        if total == 0:
            raise HTTPException(422, "Empty file.")

        validate_content(path, ext)

        reference_id = "ref-" + uuid.uuid4().hex[:20]

        result = await db.execute(
            text("""
                INSERT INTO research_references (
                    id, owner_id, title, author, category,
                    tags, original_name, stored_name,
                    mime_type, size_bytes, sha256, visibility
                ) VALUES (
                    :id, :owner_id, :title, :author, :category,
                    :tags, :original_name, :stored_name,
                    :mime_type, :size_bytes, :sha256, :visibility
                )
                RETURNING id
            """),
            {
                "id": reference_id,
                "owner_id": user.id,
                "title": title,
                "author": author,
                "category": category,
                "tags": tags,
                "original_name": filename,
                "stored_name": stored_name,
                "mime_type": EXTENSIONS[ext],
                "size_bytes": total,
                "sha256": digest.hexdigest(),
                "visibility": visibility,
            },
        )

        await db.commit()
        saved = True

        return {
            "id": result.scalar_one(),
            "title": title,
            "visibility": visibility,
            "sizeBytes": total,
        }

    finally:
        if not saved:
            path.unlink(missing_ok=True)


@router.get("")
async def list_references(
    scope: Literal["mine", "colleagues", "similar"] = "mine",
    q: str = "",
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = q.strip()[:150]

    result = await db.execute(
        text("""
            SELECT id, owner_id, title, author, category,
                   tags, original_name, mime_type, size_bytes,
                   visibility, created_at
            FROM research_references
            WHERE owner_id = :uid
               OR visibility = 'shared'
            ORDER BY created_at DESC
            LIMIT 500
        """),
        {"uid": user.id},
    )

    items = []

    for row in result.mappings():
        own = row["owner_id"] == user.id

        if scope == "mine" and not own:
            continue

        if scope == "colleagues" and own:
            continue

        item = public_record(row, own)

        searchable = " ".join([
            row["title"], row["author"],
            row["category"], row["tags"]
        ]).lower()

        if scope == "similar":
            if not q:
                continue

            score = SequenceMatcher(
                None, q.lower(), row["title"].lower()
            ).ratio()

            if q.lower() in searchable:
                score = max(score, 0.85)

            if score < 0.35:
                continue

            item["similarityScore"] = round(score, 3)
            item["similarityMethod"] = "metadata_only"

        elif q and q.lower() not in searchable:
            continue

        items.append(item)

    if scope == "similar":
        items.sort(
            key=lambda x: x["similarityScore"],
            reverse=True,
        )

    return {
        "items": items,
        "total": len(items),
        "scope": scope,
        "searchMode": "metadata_only",
    }


async def authorized_reference(reference_id, db, user):
    result = await db.execute(
        text("""
            SELECT *
            FROM research_references
            WHERE id = :id
              AND (
                owner_id = :uid OR visibility = 'shared'
              )
        """),
        {"id": reference_id, "uid": user.id},
    )

    row = result.mappings().first()

    if row is None:
        raise HTTPException(404, "Reference not found.")

    return row


@router.get("/{reference_id}/download")
async def download_reference(
    reference_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = await authorized_reference(reference_id, db, user)

    path = STORE / Path(row["stored_name"]).name

    if not path.is_file():
        raise HTTPException(404, "Stored file unavailable.")

    return FileResponse(
        path,
        filename=row["original_name"],
        media_type="application/octet-stream",
    )


@router.patch("/{reference_id}/visibility")
async def set_visibility(
    reference_id: str,
    body: VisibilityUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        text("""
            UPDATE research_references
            SET visibility = :visibility
            WHERE id = :id AND owner_id = :uid
            RETURNING id
        """),
        {
            "visibility": body.visibility,
            "id": reference_id,
            "uid": user.id,
        },
    )

    if result.scalar_one_or_none() is None:
        await db.rollback()
        raise HTTPException(404, "Owned reference not found.")

    await db.commit()

    return {
        "id": reference_id,
        "visibility": body.visibility,
    }
