"""Local retrieval over the Professional Services snapshot."""

import argparse
import fcntl
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from llama_index.core import Document
from llama_index.core.node_parser import SentenceSplitter
from llama_index.retrievers.bm25 import BM25Retriever

SNAPSHOT = Path(__file__).resolve().parents[1] / "data/professional-services"
INDEX_FORMAT = "v1"


class KnowledgeBase:
    def __init__(self, snapshot: Path):
        with (snapshot.parent / ".professional-services.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            manifest, index = self.index_location(snapshot)
            self.index_status = "loaded"
            if not index.is_dir():
                fcntl.flock(lock, fcntl.LOCK_EX)
                # Another drafter or a refresh may have published while the lock changed.
                manifest, index = self.index_location(snapshot)
                if not index.is_dir():
                    self.build(snapshot, manifest, index)
                    self.index_status = "built"
            metadata = json.loads((index / "metadata.json").read_text(encoding="utf-8"))
            self.retriever = BM25Retriever.from_persist_dir(str(index))
        self.services = metadata["services"]
        self.document_count = metadata["document_count"]
        self.node_count = metadata["node_count"]

    @staticmethod
    def index_location(snapshot: Path) -> tuple[bytes, Path]:
        manifest = (snapshot / "manifest.json").read_bytes()
        digest = hashlib.sha256(manifest).hexdigest()
        return manifest, snapshot / ".knowledge-base" / f"{INDEX_FORMAT}-{digest}"

    @staticmethod
    def build(snapshot: Path, manifest: bytes, index: Path) -> None:
        urls = {
            entry["markdown"]: entry["url"]
            for entry in json.loads(manifest)["sources"]
            if entry.get("markdown")
        }
        paths = sorted(snapshot.rglob("*.md"))
        services = []
        documents = []
        for path in paths:
            relative = path.relative_to(snapshot)
            if relative.parts[:2] == ("terms", "archive") or relative == Path("README.md"):
                continue
            text = path.read_text(encoding="utf-8")
            title = text.splitlines()[0].removeprefix("# ")
            if relative.match("services/*/README.md"):
                services.append(title)
            source_line = re.search(r"^Source: <(https?://[^>]+)>", text, re.MULTILINE)
            url = source_line[1] if source_line else urls.get(relative.as_posix())
            if url:
                documents.append(Document(
                    text=text,
                    metadata={"title": title, "url": url, "path": relative.as_posix()},
                ))
        if not documents or not services:
            raise ValueError(f"No source-linked service documents found in {snapshot}")
        nodes = SentenceSplitter(chunk_size=480, chunk_overlap=60).get_nodes_from_documents(
            documents, show_progress=False
        )
        retriever = BM25Retriever.from_defaults(
            nodes=nodes, similarity_top_k=min(5, len(nodes)), skip_stemming=False
        )
        metadata = {
            "services": services,
            "document_count": len(documents),
            "node_count": len(nodes),
        }
        index.parent.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix=".build-", dir=index.parent) as temp:
            stage = Path(temp) / "index"
            stage.mkdir()
            retriever.persist(str(stage))
            (stage / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
            stage.rename(index)

    def search(self, queries: list[str]) -> dict:
        results = defaultdict(list)
        for query in dict.fromkeys(queries):
            for hit in self.retriever.retrieve(query):
                if hit.score and hit.score > 0:
                    item = {**hit.node.metadata, "excerpt": hit.node.text}
                    if item not in results[query]:
                        results[query].append(item)
        return {"queries": list(dict.fromkeys(queries)), "results": dict(results)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize the Professional Services index.")
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    kb = KnowledgeBase(parser.parse_args().snapshot)
    print(f"Knowledge base {kb.index_status}: {kb.document_count} documents, {kb.node_count} chunks")
