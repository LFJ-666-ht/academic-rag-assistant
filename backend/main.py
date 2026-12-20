"""Authenticated document, chat and image APIs; start with python run_backend.py."""

import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field, field_validator, model_validator

from backend.convert import SUPPORTED_SUFFIXES, convert_to_pdf, display_name
from backend.core import KnowledgeBase, Settings
from backend.generation import DeepSeek, GenerationError, answer_question, stream_question
from backend.images import ImageBusy, ImageConflict, ImageService
from backend.research_api import register_research
from backend.research_store import ResearchConflict, ResearchStore
from backend.research_tasks import ResearchTasks
from backend.retrieval_query import retrieval_query
from backend.translations import TranslationBusy, TranslationConflict, TranslationService

load_dotenv()
logger = logging.getLogger(__name__)


class HistoryTurn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    answer: str = Field(default="", max_length=2000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=10, ge=1, le=30)
    document_ids: list[UUID] | None = Field(default=None, max_length=100)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=4)
    depth: Literal["auto", "fast", "balanced", "deep"] = "auto"

    @field_validator("question")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("问题不能为空")
        return value.strip()


class ImageRequest(BaseModel):
    request_id: UUID
    prompt: str = Field(min_length=1, max_length=6000)
    draft_id: UUID | None = None

    @field_validator("prompt")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("绘图描述不能为空")
        return value.strip()


class TranslationRequest(BaseModel):
    request_id: UUID
    document_id: UUID
    start_page: int = Field(ge=1, le=500)
    end_page: int = Field(ge=1, le=500)
    target_language: Literal["zh", "en"] = "zh"
    glossary_version: str | None = Field(default=None, max_length=64)


class ReadingUpdate(BaseModel):
    page: int | None = Field(default=None, ge=1, le=500, strict=True)
    status: Literal["unread", "reading", "completed"] | None = None

    @model_validator(mode="after")
    def one_change(self):
        if (self.page is None) == (self.status is None):
            raise ValueError("每次只提交 page 或 status 其中一项")
        return self


def create_app(kb=None, generator=None, api_tokens=None, image_generator=None, translator=None):
    @asynccontextmanager
    async def lifespan(app):
        token_map = (
            api_tokens if api_tokens is not None else json.loads(os.getenv("API_TOKENS_JSON", "{}"))
        )
        if (
            not isinstance(token_map, dict)
            or not token_map
            or any(
                not isinstance(k, str) or len(k) < 16 or not isinstance(v, str) or not v.strip()
                for k, v in token_map.items()
            )
        ):
            raise RuntimeError("API_TOKENS_JSON 必须是 {至少16位随机令牌: 用户标识} 的非空映射")
        app.state.tokens = token_map
        app.state.kb = kb or KnowledgeBase(Settings.from_env())
        app.state.generator = generator or DeepSeek()
        app.state.images = ImageService(app.state.kb.settings.data_dir, image_generator)
        app.state.research = ResearchStore(app.state.kb)
        app.state.tasks = ResearchTasks(app.state.kb, app.state.research, app.state.generator)
        app.state.translations = TranslationService(app.state.kb, translator, app.state.research)
        try:
            yield
        finally:
            app.state.tasks.close()
            app.state.translations.close()
            app.state.research.close()
            app.state.images.close()
            if kb is None:
                app.state.kb.close()

    app = FastAPI(title="研迹 PaperTrail", version="0.8.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(","),
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-API-Key"],
    )
    key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

    def current_owner(key: str | None = Depends(key_header)):
        owner = app.state.tokens.get(key)
        if owner is None:
            raise HTTPException(401, "请提供有效的 X-API-Key")
        return owner

    Owner = Annotated[str, Depends(current_owner)]

    def run(action):
        try:
            return action()
        except KeyError:
            raise HTTPException(404, "资源不存在或无访问权限") from None
        except (ImageConflict, TranslationConflict, ResearchConflict) as exc:
            raise HTTPException(409, str(exc)) from None
        except (ImageBusy, TranslationBusy) as exc:
            raise HTTPException(429, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except GenerationError as exc:
            raise HTTPException(502, str(exc)) from None
        except Exception:
            logger.exception("RAG operation failed")
            raise HTTPException(500, "处理失败，请查看后端日志") from None

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": "0.8.0"}

    @app.get("/api/retrieval/config")
    def retrieval_config(owner: Owner):
        from backend.local_models import query_instruction
        from backend.pdf_text import PARSER_VERSION

        settings = app.state.kb.settings
        return {
            "version": "0.8.0",
            "embedding_model": settings.embedding_model,
            "reranker_model": settings.reranker_model,
            "query_instruction": query_instruction(
                settings.embedding_model, settings.query_instruction
            ),
            "parser_for_new_uploads": PARSER_VERSION,
            "chunk_max_tokens": settings.chunk_tokens,
            "chunk_max_chars": settings.chunk_size,
            "context_neighbors": settings.context_neighbors,
            "rerank_min_score": settings.rerank_min_score,
            "lexical_index": "SQLite FTS5 + jieba + unicode61",
            "query_rewrite": os.getenv("RAG_QUERY_REWRITE", "off"),
        }

    @app.post("/api/documents")
    def upload(owner: Owner, file: UploadFile = File(...)):
        try:
            name = display_name(file.filename)
            if Path(name).suffix.lower() not in SUPPORTED_SUFFIXES:
                raise HTTPException(415, "支持 PDF、Word（.docx）和纯文本（.txt/.md）")
            limit = app.state.kb.settings.max_upload_mb * 1024 * 1024
            data = file.file.read(limit + 1)
            if len(data) > limit:
                raise HTTPException(413, "文件超过上传大小限制")
            if not data:
                raise HTTPException(400, "文件是空的")
            # Word/text uploads are laid out into a PDF first, so the parsing,
            # page numbering, citation and viewer paths stay identical.
            return run(lambda: app.state.kb.ingest(owner, name, convert_to_pdf(name, data)))
        finally:
            file.file.close()

    @app.get("/api/documents")
    def documents(owner: Owner):
        return {"documents": run(lambda: app.state.kb.documents(owner))}

    @app.get("/api/documents/{document_id}/reading")
    def reading_progress(document_id: UUID, owner: Owner):
        return run(lambda: app.state.kb.document(owner, str(document_id))["reading"])

    @app.patch("/api/documents/{document_id}/reading")
    def save_reading(document_id: UUID, body: ReadingUpdate, owner: Owner):
        return run(
            lambda: app.state.kb.update_reading(
                owner,
                str(document_id),
                page=body.page,
                status=body.status,
            )
        )

    @app.delete("/api/documents/{document_id}")
    def delete(document_id: UUID, owner: Owner):
        def remove():
            with app.state.kb.lock:
                app.state.kb.delete(owner, str(document_id))
                app.state.translations.purge(owner, str(document_id))
                app.state.research.purge_document(owner, str(document_id))
                app.state.tasks.purge(owner, str(document_id))

        run(remove)
        return {"deleted": True}

    @app.get("/api/documents/{document_id}/pages/{page}")
    def source_page(document_id: UUID, page: int, owner: Owner):
        _, pages = run(
            lambda: app.state.translations.source_pages(owner, str(document_id), page, page)
        )
        return pages[0]

    @app.get("/api/translations/config")
    def translation_config(owner: Owner):
        return app.state.translations.config()

    @app.post("/api/translations", status_code=202)
    def translate(body: TranslationRequest, owner: Owner):
        return run(
            lambda: app.state.translations.submit(
                owner,
                str(body.request_id),
                str(body.document_id),
                body.start_page,
                body.end_page,
                body.target_language,
                body.glossary_version,
            )
        )

    @app.get("/api/translations")
    def translation_history(owner: Owner):
        return {"translations": run(lambda: app.state.translations.list(owner))}

    @app.get("/api/translations/{job_id}")
    def translation_job(job_id: UUID, owner: Owner):
        return run(lambda: app.state.translations.get(owner, str(job_id)))

    @app.post("/api/translations/{job_id}/cancel")
    def cancel_translation(job_id: UUID, owner: Owner):
        return run(lambda: app.state.translations.cancel(owner, str(job_id)))

    @app.get("/api/translations/{job_id}/file")
    def translation_file(job_id: UUID, owner: Owner):
        data = run(lambda: app.state.translations.export(owner, str(job_id)))
        return Response(
            data,
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="translation-{job_id}.txt"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/api/documents/{document_id}/file")
    def original(document_id: UUID, owner: Owner, request: Request):
        doc = run(lambda: app.state.kb.document(owner, str(document_id)))
        path = app.state.kb.pdf_dir / f"{document_id}.pdf"
        # 原文较大且不常变：允许浏览器缓存并做条件校验。
        # Starlette 的 FileResponse 只写 ETag、不处理 If-None-Match，
        # 因此这里自己比对，命中就回 304，省掉整份传输。
        stat = path.stat()
        etag = f'W/"{int(stat.st_mtime)}-{stat.st_size}"'
        cache_headers = {
            "Cache-Control": "private, max-age=600, must-revalidate",
            "ETag": etag,
        }
        if (request.headers.get("if-none-match") or "").strip() == etag:
            return Response(status_code=304, headers=cache_headers)
        return FileResponse(
            path,
            media_type="application/pdf",
            filename=doc["filename"],
            content_disposition_type="inline",
            headers=cache_headers,
            stat_result=stat,
        )

    @app.post("/api/search")
    def search(body: Question, owner: Owner, mode: str = "hybrid"):
        return {
            "chunks": run(
                lambda: app.state.kb.retrieve(
                    owner,
                    retrieval_query(body.question, [h.model_dump() for h in body.history]),
                    body.top_k,
                    None if body.document_ids is None else [str(i) for i in body.document_ids],
                    mode,
                )
            )
        }

    @app.post("/api/chat")
    def chat(body: Question, owner: Owner):
        return run(
            lambda: answer_question(
                app.state.kb,
                app.state.generator,
                owner,
                body.question,
                body.top_k,
                None if body.document_ids is None else [str(i) for i in body.document_ids],
                history=[h.model_dump() for h in body.history],
                depth=body.depth,
            )
        )

    @app.post("/api/chat/stream")
    def chat_stream(body: Question, owner: Owner):
        def events():
            try:
                yield from stream_question(
                    app.state.kb,
                    app.state.generator,
                    owner,
                    body.question,
                    body.top_k,
                    None if body.document_ids is None else [str(i) for i in body.document_ids],
                    history=[h.model_dump() for h in body.history],
                    depth=body.depth,
                )
            except KeyError:
                yield {"type": "error", "message": "资源不存在或无访问权限", "status": 404}
            except GenerationError as exc:
                yield {"type": "error", "message": str(exc), "status": 502}
            except Exception:
                logger.exception("RAG stream failed")
                yield {"type": "error", "message": "处理失败，请查看后端日志", "status": 500}

        def lines():
            for event in events():
                yield json.dumps(event, ensure_ascii=False) + "\n"

        return StreamingResponse(
            lines(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/images/config")
    def image_config(owner: Owner):
        return app.state.images.config()

    @app.post("/api/images/prompt")
    def image_prompt(body: Question, owner: Owner):
        return run(
            lambda: app.state.images.draft(
                app.state.kb,
                app.state.generator,
                owner,
                body.question,
                body.top_k,
                None if body.document_ids is None else [str(i) for i in body.document_ids],
            )
        )

    @app.post("/api/images", status_code=202)
    def generate_image(body: ImageRequest, owner: Owner):
        return run(
            lambda: app.state.images.submit(
                owner,
                str(body.request_id),
                body.prompt,
                None if body.draft_id is None else str(body.draft_id),
            )
        )

    @app.get("/api/images")
    def image_history(owner: Owner):
        return {"images": run(lambda: app.state.images.list(owner))}

    @app.get("/api/images/{job_id}")
    def image_job(job_id: UUID, owner: Owner):
        return run(lambda: app.state.images.get(owner, str(job_id)))

    @app.get("/api/images/{job_id}/file")
    def image_file(job_id: UUID, owner: Owner):
        path, media = run(lambda: app.state.images.file(owner, str(job_id)))
        return FileResponse(
            path,
            media_type=media,
            filename=path.name,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    register_research(app, current_owner, run)
    return app


app = create_app()
