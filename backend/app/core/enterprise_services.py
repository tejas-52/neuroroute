"""Real data/tool layer: SpectoV SQLite DB, hybrid RAG index, calculator, code execution."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.config import Settings
from app.core.data_services import DataServices, RetrievedChunk, SqlResult, ToolResult
from app.database.enterprise import build_enterprise_db, connect_readonly, schema_text
from app.models.base import ChatMessage, GenRequest, ModelError
from app.models.registry import ModelRegistry
from app.monitoring.logging import get_logger
from app.rag.embedder import LocalLSAEmbedder, NebiusEmbedder
from app.rag.index import HybridIndex
from app.rag.loaders import load_kb_chunks, load_tickets
from app.tools import code_exec, registry as builtin_tools
from app.tools.sql_tool import SqlTool

log = get_logger("enterprise")

TEXT_TO_SQL_SYSTEM = (
    "Write one SQLite SELECT query that answers the question using only these tables. Always select record_id and "
    "data_status of the main table. Return only the SQL, no explanation.\n\nSCHEMA:\n{schema}"
)


class EnterpriseDataServices(DataServices):
    def __init__(self, settings: Settings, registry: ModelRegistry | None = None) -> None:
        self.settings = settings
        self.registry = registry
        root = settings.nr_config_dir.parent
        self.tables_dir = root / "data" / "spectov" / "tables"
        self.kb_chunks = root / "data" / "spectov" / "kb" / "chunks.jsonl"
        self.db_path = root / "var" / "spectov.db"
        self.index_dir = root / "var" / "index"
        self.sql_tool: SqlTool | None = None
        self.index: HybridIndex | None = None
        self.embedder_name: str | None = None

    async def startup(self, rebuild_db: bool = False) -> None:
        if rebuild_db or self._db_stale():
            counts = build_enterprise_db(self.tables_dir, self.db_path)
            log.info("enterprise_db.built", tables=len(counts), rows=sum(counts.values()))
        self.con = connect_readonly(self.db_path)
        self.sql_tool = SqlTool(self.con)
        docs = load_kb_chunks(self.kb_chunks)
        tickets = self.tables_dir / "14_support_tickets.csv"
        if tickets.exists():
            docs += load_tickets(tickets)
        embedder = self._embedder()
        self.index = HybridIndex(embedder, cache_dir=self.index_dir)
        try:
            await self.index.build(docs)
        except Exception as e:  # noqa: BLE001 - fall back to the offline embedder
            if isinstance(embedder, LocalLSAEmbedder):
                raise
            log.warning("embedding.fallback", error=str(e))
            self.index = HybridIndex(LocalLSAEmbedder(), cache_dir=self.index_dir)
            await self.index.build(docs)
        self.embedder_name = self.index.embedder.name
        log.info("rag.index.built", docs=len(docs), embedder=self.embedder_name)

    def _db_stale(self) -> bool:
        """Rebuild when the file is missing or any source CSV is newer (e.g. a data pack was regenerated)."""
        if not self.db_path.exists():
            return True
        built = self.db_path.stat().st_mtime
        return any(p.stat().st_mtime > built for p in self.tables_dir.glob("*.csv"))

    def _embedder(self):
        s = self.settings
        mode, _ = s.provider_status()
        if mode == "real" and s.nr_embed_model and s.nebius_api_key:
            return NebiusEmbedder(s.nr_embed_model, s.nebius_base_url, s.nebius_api_key.get_secret_value())
        return LocalLSAEmbedder()

    def entity_names(self) -> dict[str, str]:
        """Normalised names of products, projects and metrics, for the classifier's gazetteer."""
        return self.sql_tool.entities.names() if getattr(self, "sql_tool", None) else {}

    # ---- DataServices ---------------------------------------------------------------
    async def sql(self, question: str) -> SqlResult:
        if self.sql_tool is None:
            return SqlResult(ok=False, error="enterprise database not loaded")
        res = self.sql_tool.run_template(question)
        if res.ok or not self.registry or self.registry.provider_mode != "real" or not self.registry.has("t2"):
            return res
        return await self._text_to_sql(question, fallback_error=res.error)

    async def _text_to_sql(self, question: str, fallback_error: str | None) -> SqlResult:
        assert self.sql_tool is not None and self.registry is not None
        prompt = TEXT_TO_SQL_SYSTEM.format(schema=schema_text(self.con))
        req = GenRequest(messages=[ChatMessage(role="system", content=prompt), ChatMessage(role="user", content=question)],
                         max_tokens=400, temperature=0.0)
        try:
            out = await self.registry.get("t2").generate(req)
        except ModelError as e:
            return SqlResult(ok=False, error=f"template: {fallback_error}; text-to-SQL failed: {e}")
        sql = re.sub(r"^```(?:sql)?|```$", "", out.text.strip(), flags=re.M).strip()
        res = self.sql_tool.run_sql(sql)
        # the generation call is reported as a tool detail; its tokens are small and recorded in logs
        log.info("text_to_sql", ok=res.ok, tokens=out.input_tokens + out.output_tokens, cost=out.cost_usd)
        return res

    async def retrieve(self, question: str, top_k: int) -> list[RetrievedChunk]:
        if self.index is None:
            return []
        # support-ticket text is searched only when the question is about tickets or complaints,
        # so hundreds of tickets do not drown out policy and product documents
        about_tickets = bool(re.search(r"complain|ticket|issue|support request|customer feedback", question, re.I))
        collections = {"tickets", "kb"} if about_tickets else {"kb"}
        return await self.index.search(question, top_k=top_k, prefer="TCK-" if about_tickets else None,
                                       collections=collections)

    async def run_tool(self, tool: str, question: str, context: dict[str, Any]) -> ToolResult:
        if tool == "code_exec":
            code = code_exec.extract_code(context.get("code", ""))
            if not code:
                return ToolResult(ok=False, tool=tool, error="no ```python``` code block in the answer")
            return await code_exec.run_python(code)
        return await builtin_tools.run_builtin(tool, question, context)
