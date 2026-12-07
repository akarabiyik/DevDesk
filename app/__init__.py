from __future__ import annotations

import os
import secrets
from typing import Callable

from flask import Flask

from .agents.document_agent import AnalysisStore
from .config import Settings, load_env_file
from .llm.openai_client import ChatModel, OpenAIChatModel
from .search.index_store import IndexManager
from .services import Services


def create_app(
    settings: Settings | None = None,
    chat_model_factory: Callable[[str], ChatModel] | None = None,
) -> Flask:
    if settings is None:
        load_env_file()
        settings = Settings.from_env()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)

    services = Services(
        settings=settings,
        index_manager=IndexManager(settings.docs_dir, settings.data_dir, settings.index),
        analysis_store=AnalysisStore(settings.data_dir),
        chat_model_factory=chat_model_factory or (lambda model: OpenAIChatModel(model)),
    )
    app.extensions["services"] = services

    from .routes import main_bp, register_error_handlers

    app.register_blueprint(main_bp)
    register_error_handlers(app)
    return app
