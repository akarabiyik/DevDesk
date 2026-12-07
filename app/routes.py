from __future__ import annotations

import json
from datetime import datetime

import markdown as markdown_lib
from flask import (
    Blueprint,
    Flask,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from markupsafe import Markup

from .agents.document_agent import DocumentAgent, chunks_fingerprint
from .agents.errors import AgentError
from .agents.retrieval_agent import RetrievalAgent
from .documents import Chunk, Document, DocumentError, load_documents
from .llm.openai_client import LLMError, MissingAPIKeyError
from .search.tfidf import TfidfIndex
from .search.tool import MAX_RESULTS, DocumentSearchTool, SearchToolError
from .services import Services

main_bp = Blueprint("main", __name__)


def _services() -> Services:
    return current_app.extensions["services"]


def _find_document(documents: list[Document], doc_path: str) -> Document | None:
    for document in documents:
        if document.path == doc_path:
            return document
    return None


def _analysis_entries(
    services: Services,
    documents: list[Document],
    chunks_by_doc: dict[str, list[Chunk]],
) -> list[dict]:
    entries = []
    for document in documents:
        chunks = chunks_by_doc.get(document.path, [])
        analysis = services.analysis_store.load(document.path)
        is_current = analysis is not None and analysis.is_current_for(
            document, chunks_fingerprint(chunks)
        )
        entries.append(
            {
                "document": document,
                "analysis": analysis if is_current else None,
                "stale": analysis is not None and not is_current,
                "chunk_count": len(chunks),
            }
        )
    return entries


def _chunks_by_document(index: TfidfIndex) -> dict[str, list[Chunk]]:
    grouped: dict[str, list[Chunk]] = {}
    for chunk in index.chunks:
        grouped.setdefault(chunk.doc_path, []).append(chunk)
    return grouped


@main_bp.app_template_filter("markdown")
def render_markdown(text: str) -> Markup:
    html = markdown_lib.markdown(
        text or "",
        extensions=["fenced_code", "tables", "sane_lists"],
    )
    return Markup(html)


@main_bp.app_template_filter("tr_datetime")
def tr_datetime(value: str | None) -> str:
    if not value:
        return "-"
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    return moment.astimezone().strftime("%d.%m.%Y %H:%M")


@main_bp.get("/")
def index():
    services = _services()
    document_index, info = services.index_manager.get_index()
    documents = load_documents(services.settings.docs_dir)
    chunks_by_doc = _chunks_by_document(document_index)
    entries = _analysis_entries(services, documents, chunks_by_doc)
    return render_template(
        "index.html",
        info=info,
        entries=entries,
        model=services.settings.openai_model,
    )


@main_bp.post("/ask")
def ask():
    question = request.form.get("question", "").strip()
    if not question:
        flash("Soru boş olamaz.", "error")
        return redirect(url_for("main.index"))

    services = _services()
    document_index, _ = services.index_manager.get_index()
    if document_index.chunk_count == 0:
        return (
            render_template(
                "error.html",
                title="Aranacak belge yok",
                message="Belge indeksi boş olduğu için soru yanıtlanamadı.",
                hint="docs/ klasörüne Markdown belgeleri ekleyip indeksi yeniden işleyin.",
            ),
            400,
        )

    try:
        chat = services.chat_model_factory(services.settings.openai_model)
        search_tool = DocumentSearchTool(document_index, services.settings.docs_dir)
        agent = RetrievalAgent(
            chat,
            search_tool,
            max_steps=services.settings.max_agent_steps,
        )
        result = agent.answer(question)
    except MissingAPIKeyError as exc:
        return (
            render_template(
                "error.html",
                title="API anahtarı tanımlı değil",
                message=str(exc),
                hint="Anahtar yalnızca ortam değişkeninden veya Git'e eklenmeyen .env dosyasından okunur.",
            ),
            400,
        )
    except (LLMError, AgentError) as exc:
        return (
            render_template(
                "error.html",
                title="Bilgiye Erişim Ajanı hata verdi",
                message=str(exc),
                hint="Model adını OPENAI_MODEL ile kontrol edin. Hata durumunda başka modele sessizce geçilmez.",
            ),
            502,
        )

    return render_template(
        "answer.html",
        question=question,
        result=result,
        model=chat.model,
    )


@main_bp.post("/index/rebuild")
def rebuild_index():
    info = _services().index_manager.rebuild()
    flash(
        f"İndeks yeniden işlendi: {info.document_count} belge, {info.chunk_count} parça.",
        "success",
    )
    return redirect(url_for("main.index"))


@main_bp.get("/search")
def search():
    query = request.args.get("q", "")
    k_raw = request.args.get("k", str(MAX_RESULTS))
    k = MAX_RESULTS
    error = None
    try:
        k = int(k_raw)
    except (TypeError, ValueError):
        error = "k tam sayı olmalı."

    hits = []
    payload_json = None
    if query.strip() and error is None:
        services = _services()
        document_index, _ = services.index_manager.get_index()
        tool = DocumentSearchTool(document_index, services.settings.docs_dir)
        try:
            hits = tool(query, k)
        except SearchToolError as exc:
            error = str(exc)
        else:
            payload_json = json.dumps(
                [hit.to_dict() for hit in hits],
                ensure_ascii=False,
                indent=2,
            )

    return render_template(
        "search.html",
        query=query.strip(),
        k=k,
        hits=hits,
        error=error,
        payload_json=payload_json,
        searched=bool(query.strip()),
    )


@main_bp.get("/documents")
def documents():
    services = _services()
    documents = load_documents(services.settings.docs_dir)
    document_index, info = services.index_manager.get_index()
    chunks_by_doc = _chunks_by_document(document_index)
    entries = _analysis_entries(services, documents, chunks_by_doc)
    return render_template(
        "documents.html",
        entries=entries,
        chunks_by_doc=chunks_by_doc,
        info=info,
        index_config=services.settings.index,
        model=services.settings.openai_model,
    )


@main_bp.get("/documents/<path:doc_path>")
def document_detail(doc_path: str):
    services = _services()
    document = _find_document(load_documents(services.settings.docs_dir), doc_path)
    if document is None:
        abort(404)

    document_index, _ = services.index_manager.get_index()
    chunks = [
        chunk for chunk in document_index.chunks if chunk.doc_path == document.path
    ]
    analysis = services.analysis_store.load(document.path)
    is_current = analysis is not None and analysis.is_current_for(
        document, chunks_fingerprint(chunks)
    )

    result_state = request.args.get("sonuc", "")
    analysis_state = "none"
    if is_current:
        analysis_state = "fresh" if result_state == "yeni" else "saved"
    elif analysis is not None:
        analysis_state = "stale"

    return render_template(
        "document.html",
        document=document,
        analysis=analysis if is_current else None,
        stale_analysis=analysis if analysis is not None and not is_current else None,
        analysis_state=analysis_state,
        analysis_error=result_state == "hata",
        chunks=chunks,
        model=services.settings.openai_model,
    )


@main_bp.post("/documents/<path:doc_path>/analyze")
def analyze_document(doc_path: str):
    services = _services()
    document = _find_document(load_documents(services.settings.docs_dir), doc_path)
    if document is None:
        abort(404)

    document_index, _ = services.index_manager.get_index()
    chunks = [
        chunk for chunk in document_index.chunks if chunk.doc_path == document.path
    ]
    if not chunks:
        flash("Belge için parça bulunamadı; analiz yapılamadı.", "error")
        return redirect(
            url_for("main.document_detail", doc_path=document.path, sonuc="hata")
        )

    fingerprint = chunks_fingerprint(chunks)
    saved = services.analysis_store.load(document.path)
    force = request.form.get("force") == "1"
    if saved is not None and saved.is_current_for(document, fingerprint) and not force:
        flash("Belge değişmedi; kayıtlı analiz yeniden kullanıldı.", "success")
        return redirect(
            url_for("main.document_detail", doc_path=document.path, sonuc="kayitli")
        )

    try:
        chat = services.chat_model_factory(services.settings.openai_model)
        analysis = DocumentAgent(chat).analyze(document, chunks)
        services.analysis_store.save(analysis)
    except MissingAPIKeyError as exc:
        flash(str(exc), "error")
        result = "hata"
    except (LLMError, AgentError) as exc:
        flash(f"Belge analizi başarısız oldu: {exc}", "error")
        result = "hata"
    else:
        flash("Gerçek API sonucu alındı ve kaydedildi.", "success")
        result = "yeni"
    return redirect(
        url_for("main.document_detail", doc_path=document.path, sonuc=result)
    )


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(DocumentError)
    def document_error(error: DocumentError):
        return (
            render_template(
                "error.html",
                title="Belgeler okunamadı",
                message=str(error),
                hint=(
                    "docs/ klasöründeki dosyaların UTF-8 kodlamasında ve "
                    "okunabilir olduğundan emin olun."
                ),
            ),
            500,
        )

    @app.errorhandler(404)
    def not_found(_error):
        return (
            render_template(
                "error.html",
                title="Bulunamadı",
                message="Aradığınız sayfa veya belge bulunamadı.",
                hint="Belge listesinden geçerli bir belge seçin.",
            ),
            404,
        )
