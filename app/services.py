from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .agents.document_agent import AnalysisStore
from .config import Settings
from .llm.openai_client import ChatModel
from .search.index_store import IndexManager


@dataclass
class Services:
    settings: Settings
    index_manager: IndexManager
    analysis_store: AnalysisStore
    chat_model_factory: Callable[[str], ChatModel]
