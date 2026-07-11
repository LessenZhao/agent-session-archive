#!/usr/bin/env python3
"""Archive clean Codex user/final-answer transcripts from local session JSONL files."""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


CODEX_HOME = Path.home() / ".codex"
SESSION_ROOT = CODEX_HOME / "sessions"
ARCHIVED_ROOT = CODEX_HOME / "archived_sessions"
STATE_DB = CODEX_HOME / "state_5.sqlite"
OUTPUT_ROOT = Path("codex")
MAX_FILENAME_BYTES = 240


@dataclass
class ThreadMeta:
    thread_id: str
    title: str = ""
    display_title: str = ""
    title_source: str = ""
    cwd: str = ""
    created_at: str = ""
    updated_at: str = ""
    preview: str = ""
    source: str = ""
    rollout_path: str = ""
    source_files: List[str] = field(default_factory=list)
    thread_source: str = ""
    model: str = ""
    model_provider: str = ""


@dataclass
class CleanEvent:
    event_id: str
    thread_id: str
    role: str
    text: str
    created_at: str
    source_file: str
    source_line: int
    attachments: List[str] = field(default_factory=list)


@dataclass
class SourceCacheRecord:
    signature: Dict[str, Any]
    meta: ThreadMeta
    events: List[CleanEvent]
    skipped: Dict[str, int]
    image_payloads: List[Tuple[str, str]]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Archive clean Codex transcripts from ~/.codex session JSONL files."
    )
    parser.add_argument("--dry-run", action="store_true", help="Only report statistics.")
    parser.add_argument("--all-history", action="store_true", help="Process all local sessions.")
    parser.add_argument("--thread", help="Process one thread id.")
    parser.add_argument("--output-root", default=str(OUTPUT_ROOT), help="Archive output directory.")
    parser.add_argument("--since", help="Only process sessions with dates >= YYYY-MM (e.g. 2026-06).")
    parser.add_argument("--force-rescan", action="store_true", help="Ignore source cache and parse every selected session file.")
    return parser.parse_args()


def app_titles_path(output_root: Path) -> Path:
    return output_root / "_system" / "app-thread-titles.json"


def generated_titles_path(output_root: Path) -> Path:
    return output_root / "_system" / "generated-thread-titles.json"


def load_title_map(path: Path) -> Dict[str, str]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if isinstance(data, dict) and isinstance(data.get("threads"), list):
        return {
            str(item.get("id") or item.get("thread_id")): str(item.get("title") or "")
            for item in data["threads"]
            if isinstance(item, dict) and (item.get("id") or item.get("thread_id")) and item.get("title")
        }
    if isinstance(data, dict):
        return {str(key): str(value) for key, value in data.items() if isinstance(value, str) and value}
    return {}


def save_generated_title_map(output_root: Path, title_map: Dict[str, str]) -> None:
    path = generated_titles_path(output_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(title_map, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def session_files() -> List[Path]:
    files = sorted(SESSION_ROOT.glob("**/rollout-*.jsonl"))
    files.extend(sorted(ARCHIVED_ROOT.glob("rollout-*.jsonl")))
    return files


def load_sqlite_metadata() -> Dict[str, ThreadMeta]:
    if not STATE_DB.exists():
        return {}
    query = """
        select id, title, cwd, created_at, updated_at, preview, source, rollout_path, model, model_provider
        from threads
    """
    result: Dict[str, ThreadMeta] = {}
    try:
        with sqlite3.connect(str(STATE_DB)) as conn:
            for row in conn.execute(query):
                thread_id, title, cwd, created_at, updated_at, preview, source, rollout_path, model, model_provider = row
                result[thread_id] = ThreadMeta(
                    thread_id=thread_id,
                    title=title or "",
                    cwd=cwd or "",
                    created_at=epoch_to_iso(created_at),
                    updated_at=epoch_to_iso(updated_at),
                    preview=preview or "",
                    source=source or "",
                    rollout_path=rollout_path or "",
                    model=model or "",
                    model_provider=model_provider or "",
                )
    except sqlite3.Error:
        return {}
    return result


def epoch_to_iso(value: Any) -> str:
    if value is None or value == "":
        return ""
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OSError):
        return str(value)


def safe_json_loads(line: str) -> Optional[Dict[str, Any]]:
    try:
        parsed = json.loads(line)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def content_to_text_and_images(content: Any) -> Tuple[str, List[str]]:
    if isinstance(content, str):
        return content, []
    if not isinstance(content, list):
        return "", []

    text_parts: List[str] = []
    images: List[str] = []
    for item in content:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type in {"input_text", "output_text", "text"}:
            text = item.get("text")
            if isinstance(text, str):
                text_parts.append(text)
        elif item_type in {"image", "input_image"}:
            url = item.get("url") or item.get("image_url")
            if isinstance(url, str) and url.startswith("data:image/"):
                images.append(url)
    return "\n\n".join(part for part in text_parts if part), images



THINK_CLOSE = "</" + "think>"

def is_think_only_message(text: str) -> bool:
    """Return True if text ends with </think> tag (CC Switch/GLM thinking marker)."""
    if not text:
        return False
    stripped = text.rstrip()
    return stripped.endswith(THINK_CLOSE)



def _is_subagent_source(source: str) -> bool:
    """Return True if the source field indicates a subagent/guardian session."""
    if not source:
        return False
    try:
        parsed = json.loads(source)
        return isinstance(parsed, dict) and "subagent" in parsed
    except (json.JSONDecodeError, TypeError):
        return "subagent" in source

def extract_message(
    record: Dict[str, Any], source_file: Path, source_line: int, thread_id: str
) -> Optional[Tuple[str, str, List[str]]]:
    payload = record.get("payload")
    if not isinstance(payload, dict):
        return None

    payload_type = payload.get("type")

    if payload_type == "message":
        role = payload.get("role")
        if role == "user":
            text, images = content_to_text_and_images(payload.get("content"))
            return ("user", text, images) if text or images else None
        if role == "assistant" and (payload.get("phase") == "final_answer" or payload.get("phase") is None or payload.get("phase") == ""):
            text, _ = content_to_text_and_images(payload.get("content"))
            return ("assistant", text, []) if (text and not is_think_only_message(text)) else None
        return None

    if payload_type == "user_message":
        text = payload.get("message") or payload.get("text")
        if not isinstance(text, str):
            text, images = content_to_text_and_images(payload.get("content"))
        else:
            images = []
        return ("user", text, images) if text or images else None

    if payload_type == "agent_message" and payload.get("phase") == "final_answer":
        text = payload.get("message") or payload.get("text")
        if not isinstance(text, str):
            text, _ = content_to_text_and_images(payload.get("content"))
        return ("assistant", text, []) if (text and not is_think_only_message(text)) else None

    return None


def extract_thread(path: Path) -> Tuple[ThreadMeta, List[CleanEvent], Dict[str, int], List[Tuple[int, str]]]:
    thread_meta = ThreadMeta(
        thread_id=thread_id_from_filename(path),
        rollout_path=str(path),
        source_files=[str(path)],
    )
    events: List[CleanEvent] = []
    skipped: Dict[str, int] = {}
    image_payloads: List[Tuple[str, str]] = []

    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            record = safe_json_loads(line)
            if record is None:
                skipped["invalid_json"] = skipped.get("invalid_json", 0) + 1
                continue

            if record.get("type") == "session_meta":
                payload = record.get("payload")
                if isinstance(payload, dict):
                    thread_meta.thread_id = payload.get("id") or thread_meta.thread_id
                    thread_meta.cwd = payload.get("cwd") or thread_meta.cwd
                    thread_meta.created_at = payload.get("timestamp") or thread_meta.created_at
                    thread_meta.source = payload.get("originator") or thread_meta.source
                    thread_meta.thread_source = payload.get("thread_source", "") or thread_meta.thread_source
                continue

            payload = record.get("payload")
            payload_type = payload.get("type") if isinstance(payload, dict) else record.get("type", "unknown")
            message = extract_message(record, path, line_number, thread_meta.thread_id)
            if message is None:
                skipped[str(payload_type)] = skipped.get(str(payload_type), 0) + 1
                continue

            role, text, images = message
            if role == "user" and is_synthetic_user_message(text):
                skipped["synthetic_user_message"] = skipped.get("synthetic_user_message", 0) + 1
                continue

            attachments: List[str] = []
            for data_url in images:
                ext = image_ext_from_data_url(data_url)
                image_index = len(image_payloads) + 1
                relative = f"assets/{thread_meta.thread_id}/line-{line_number}-image-{image_index:03d}.{ext}"
                image_payloads.append((relative, data_url))
                attachments.append(relative)

            event_id = stable_event_id(thread_meta.thread_id, str(path), line_number, role)
            events.append(
                CleanEvent(
                    event_id=event_id,
                    thread_id=thread_meta.thread_id,
                    role=role,
                    text=text.strip() if text else "",
                    created_at=record.get("timestamp", ""),
                    source_file=str(path),
                    source_line=line_number,
                    attachments=attachments,
                )
            )

    return thread_meta, dedupe_events(events), skipped, image_payloads


def is_synthetic_user_message(text: str) -> bool:
    stripped = (text or "").lstrip()
    synthetic_prefixes = (
        "# AGENTS.md instructions for ",
        "<environment_context>",
        "<permissions instructions>",
        "<apps_instructions>",
        "<skills_instructions>",
        "<plugins_instructions>",
        "<collaboration_mode>",
        "<EXTREMELY_IMPORTANT>",
    )
    return any(stripped.startswith(prefix) for prefix in synthetic_prefixes)


def dedupe_events(events: List[CleanEvent]) -> List[CleanEvent]:
    by_key: Dict[Tuple[str, str, str], CleanEvent] = {}
    order: List[Tuple[str, str, str]] = []
    for event in events:
        key = (event.thread_id, event.role, event.text)
        existing = by_key.get(key)
        if existing:
            existing.attachments = sorted(set(existing.attachments + event.attachments))
            continue
        by_key[key] = event
        order.append(key)
    return [by_key[key] for key in order]


def thread_id_from_filename(path: Path) -> str:
    match = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", path.name)
    return match.group(1) if match else path.stem


def stable_event_id(thread_id: str, source_file: str, source_line: int, role: str) -> str:
    seed = f"{thread_id}|{source_file}|{source_line}|{role}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def slugify(value: str, fallback: str, max_length: Optional[int] = 80) -> str:
    text = value.strip().lower()
    text = re.sub(r"[\\/:*?\"<>|\n\r\t]+", " ", text)
    text = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff-]+", " ", text)
    text = re.sub(r"\s+", "-", text)
    text = text.strip("-")
    if max_length is not None:
        text = text[:max_length].strip("-")
    return text or fallback


def month_from_iso(value: str) -> str:
    if len(value) >= 7 and re.match(r"\d{4}-\d{2}", value):
        return value[:7]
    return "unknown-month"


def date_from_iso(value: str) -> str:
    if len(value) >= 10 and re.match(r"\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    return "unknown-date"


def apply_metadata(meta: ThreadMeta, sqlite_meta: Dict[str, ThreadMeta], events: List[CleanEvent]) -> ThreadMeta:
    db_meta = sqlite_meta.get(meta.thread_id)
    if db_meta:
        merged = ThreadMeta(
            thread_id=meta.thread_id,
            title=db_meta.title or title_from_events(events) or meta.thread_id,
            display_title=meta.display_title,
            title_source=meta.title_source,
            cwd=db_meta.cwd or meta.cwd,
            created_at=db_meta.created_at or meta.created_at,
            updated_at=db_meta.updated_at or latest_event_time(events) or meta.created_at,
            preview=db_meta.preview,
            source=db_meta.source or meta.source,
            rollout_path=meta.rollout_path,
            source_files=meta.source_files,
            model=db_meta.model or meta.model,
            model_provider=db_meta.model_provider or meta.model_provider,
            thread_source=meta.thread_source,
        )
        return merged
    return ThreadMeta(
        thread_id=meta.thread_id,
        title=title_from_events(events) or meta.thread_id,
        display_title=meta.display_title,
        title_source=meta.title_source,
        cwd=meta.cwd,
        created_at=meta.created_at,
        updated_at=latest_event_time(events) or meta.created_at,
        preview="",
        source=meta.source,
        rollout_path=meta.rollout_path,
        source_files=meta.source_files,
        model=meta.model,
        model_provider=meta.model_provider,
        thread_source=meta.thread_source,
    )


def merge_thread_record(
    existing: Tuple[ThreadMeta, List[CleanEvent]], incoming: Tuple[ThreadMeta, List[CleanEvent]]
) -> Tuple[ThreadMeta, List[CleanEvent]]:
    existing_meta, existing_events = existing
    incoming_meta, incoming_events = incoming
    merged_events = dedupe_events(existing_events + incoming_events)
    source_files = sorted(set(existing_meta.source_files + incoming_meta.source_files))
    merged_meta = ThreadMeta(
        thread_id=existing_meta.thread_id,
        title=existing_meta.title or incoming_meta.title or title_from_events(merged_events),
        display_title=existing_meta.display_title or incoming_meta.display_title,
        title_source=existing_meta.title_source or incoming_meta.title_source,
        cwd=existing_meta.cwd or incoming_meta.cwd,
        created_at=min(filter(None, [existing_meta.created_at, incoming_meta.created_at]), default=""),
        updated_at=max(filter(None, [existing_meta.updated_at, incoming_meta.updated_at]), default=""),
        preview=existing_meta.preview or incoming_meta.preview,
        source=existing_meta.source or incoming_meta.source,
        rollout_path=source_files[0] if source_files else existing_meta.rollout_path or incoming_meta.rollout_path,
        source_files=source_files,
        model=existing_meta.model or incoming_meta.model,
        model_provider=existing_meta.model_provider or incoming_meta.model_provider,
        thread_source=existing_meta.thread_source or incoming_meta.thread_source,
    )
    return merged_meta, merged_events


def title_from_events(events: List[CleanEvent]) -> str:
    for event in events:
        if event.role == "user" and event.text:
            return event.text.splitlines()[0][:80]
    return ""


def apply_display_titles(
    thread_records: List[Tuple[ThreadMeta, List[CleanEvent]]],
    app_titles: Dict[str, str],
    generated_titles: Dict[str, str],
) -> Dict[str, str]:
    next_generated = dict(generated_titles)
    for meta, events in thread_records:
        app_title = app_titles.get(meta.thread_id, "").strip()
        if app_title:
            meta.display_title = app_title
            meta.title_source = "codex-app"
            continue

        cached_title = generated_titles.get(meta.thread_id, "").strip()
        if cached_title:
            meta.display_title = cached_title
            meta.title_source = "generated-cache"
            continue

        if sqlite_title_needs_shortening(meta.title):
            generated = generated_short_title(meta, events)
            if generated:
                meta.display_title = generated
                meta.title_source = "generated"
                next_generated[meta.thread_id] = generated
                continue

        meta.display_title = meta.title or meta.thread_id
        meta.title_source = "sqlite"
    return next_generated


def sqlite_title_needs_shortening(title: str) -> bool:
    stripped = title.strip()
    if not stripped:
        return True
    if len(stripped) > 28:
        return True
    if any(mark in stripped for mark in "？?!！。；;，,"):
        return True
    if "\n" in stripped or "```" in stripped:
        return True
    return False


def generated_short_title(meta: ThreadMeta, events: List[CleanEvent]) -> str:
    text = first_user_text(events) or meta.title
    compact = normalize_title_source(text)

    project_name = extract_project_name(compact)
    if project_name:
        return f"初始化 {project_name}"

    lowered = compact.lower()
    if "obsidian" in lowered and "搜索" in compact and any(word in compact for word in ("慢", "好久", "缓慢")):
        return "排查 Obsidian 搜索缓慢"
    if "claude-mem" in lowered and "记忆" in compact and any(word in compact for word in ("连通", "通用", "共用")):
        return "确认 claude-mem 记忆连通性"
    if "agents.md" in lowered and any(word in compact for word in ("过长", "精简", "长度")):
        return "评估 Lessen-Wiki AGENTS.md 长度"
    if "微信公众号" in compact and "图片" in compact and any(word in compact for word in ("显示不出来", "不显示")):
        return "排查微信公众号图片不显示"
    if "跨会话记忆" in compact:
        return "询问跨会话记忆"
    if "增量索引" in compact:
        return "设计 Codex 增量索引"
    if "codex" in lowered and "原始" in compact and any(word in compact for word in ("归档", "session", "会话")):
        return "设计 Codex 原始会话归档"

    return shorten_sentence_title(compact)


def first_user_text(events: List[CleanEvent]) -> str:
    for event in events:
        if event.role == "user" and event.text:
            return event.text
    return ""


def normalize_title_source(text: str) -> str:
    compact = re.sub(r"```[a-zA-Z0-9_-]*", " ", text)
    compact = compact.replace("```", " ")
    compact = re.sub(r"# Selected text:.*?## My request for Codex:", " ", compact, flags=re.S)
    compact = re.sub(r"\s+", " ", compact).strip()
    compact = re.sub(r"先不执行|开始执行|直接实现|给我方案|执行方案二|执行这个方案", " ", compact)
    return re.sub(r"\s+", " ", compact).strip()


def extract_project_name(text: str) -> str:
    match = re.search(r"项目名称[:：]\s*([^。；;\n]+?)(?:\s+目标[:：]|$)", text)
    if not match:
        return ""
    name = match.group(1).strip(" -，,。")
    return name[:60].strip()


def shorten_sentence_title(text: str) -> str:
    cleaned = re.sub(r"^(为什么|怎么|如何|请|你|我想|我要|能不能|可不可以|帮我|检查一下|查一下)", "", text)
    cleaned = re.sub(r"(先不执行|给我方案|是什么意思|是什么|为什么)$", "", cleaned)
    cleaned = cleaned.strip(" ，,。？?！!：:")
    if not cleaned:
        cleaned = text.strip()
    return cleaned[:24].strip(" ，,。？?！!：:")


def latest_event_time(events: List[CleanEvent]) -> str:
    values = [event.created_at for event in events if event.created_at]
    return max(values) if values else ""


def write_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


CACHE_VERSION = 3  # Bump when cache structure changes (e.g. adding thread_source)


def source_signature(path: Path) -> Dict[str, Any]:
    stat = path.stat()
    digest = hashlib.sha256()
    line_count = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
            line_count += chunk.count(b"\n")
    return {
        "path": str(path),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "line_count": line_count,
        "sha256": digest.hexdigest(),
        "cache_version": CACHE_VERSION,
    }


def source_stat(path: Path) -> Dict[str, Any]:
    stat = path.stat()
    return {
        "path": str(path),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def meta_to_dict(meta: ThreadMeta) -> Dict[str, Any]:
    return {
        "thread_id": meta.thread_id,
        "title": meta.title,
        "display_title": meta.display_title,
        "title_source": meta.title_source,
        "cwd": meta.cwd,
        "created_at": meta.created_at,
        "updated_at": meta.updated_at,
        "preview": meta.preview,
        "source": meta.source,
        "rollout_path": meta.rollout_path,
        "source_files": meta.source_files,
        "model": meta.model,
        "model_provider": meta.model_provider,
        "thread_source": meta.thread_source,
    }


def meta_from_dict(row: Dict[str, Any]) -> ThreadMeta:
    return ThreadMeta(
        thread_id=row.get("thread_id", ""),
        title=row.get("title", ""),
        display_title=row.get("display_title", ""),
        title_source=row.get("title_source", ""),
        cwd=row.get("cwd", ""),
        created_at=row.get("created_at", ""),
        updated_at=row.get("updated_at", ""),
        preview=row.get("preview", ""),
        source=row.get("source", ""),
        rollout_path=row.get("rollout_path", ""),
        source_files=list(row.get("source_files") or []),
        model=row.get("model", ""),
        model_provider=row.get("model_provider", ""),
        thread_source=row.get("thread_source", ""),
    )


def event_to_dict(event: CleanEvent) -> Dict[str, Any]:
    return {
        "event_id": event.event_id,
        "thread_id": event.thread_id,
        "role": event.role,
        "text": event.text,
        "created_at": event.created_at,
        "source_file": event.source_file,
        "source_line": event.source_line,
        "attachments": event.attachments,
    }


def event_from_dict(row: Dict[str, Any]) -> CleanEvent:
    return CleanEvent(
        event_id=row.get("event_id", ""),
        thread_id=row.get("thread_id", ""),
        role=row.get("role", ""),
        text=row.get("text", ""),
        created_at=row.get("created_at", ""),
        source_file=row.get("source_file", ""),
        source_line=int(row.get("source_line") or 0),
        attachments=list(row.get("attachments") or []),
    )


def cache_record_to_dict(record: SourceCacheRecord) -> Dict[str, Any]:
    return {
        "signature": record.signature,
        "meta": meta_to_dict(record.meta),
        "events": [event_to_dict(event) for event in record.events],
        "skipped": record.skipped,
        "image_payloads": record.image_payloads,
    }


def cache_record_from_dict(row: Dict[str, Any]) -> SourceCacheRecord:
    return SourceCacheRecord(
        signature=dict(row.get("signature") or {}),
        meta=meta_from_dict(dict(row.get("meta") or {})),
        events=[event_from_dict(item) for item in row.get("events") or []],
        skipped=dict(row.get("skipped") or {}),
        image_payloads=[tuple(item) for item in row.get("image_payloads") or []],
    )


def cache_root(output_root: Path) -> Path:
    return output_root / "_system"


def load_cached_records(output_root: Path) -> Dict[str, SourceCacheRecord]:
    cache_path = cache_root(output_root) / "source-cache.jsonl"
    if not cache_path.exists():
        return {}
    records: Dict[str, SourceCacheRecord] = {}
    with cache_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            row = safe_json_loads(line)
            if row is None:
                continue
            record = cache_record_from_dict(row)
            path = record.signature.get("path")
            if isinstance(path, str) and path:
                records[path] = record
    return records


def save_cached_records(output_root: Path, records: Dict[str, SourceCacheRecord]) -> None:
    cache_dir = cache_root(output_root)
    cache_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(
        cache_dir / "source-cache.jsonl",
        (cache_record_to_dict(record) for _, record in sorted(records.items(), key=lambda item: item[0])),
    )
    source_index = {
        "version": 1,
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "sources": [record.signature for _, record in sorted(records.items(), key=lambda item: item[0])],
    }
    (cache_dir / "source-index.json").write_text(
        json.dumps(source_index, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def partition_sources_by_cache(
    paths: List[Path], cached_records: Dict[str, SourceCacheRecord]
) -> Tuple[List[SourceCacheRecord], List[Path]]:
    unchanged: List[SourceCacheRecord] = []
    changed: List[Path] = []
    for path in paths:
        cached = cached_records.get(str(path))
        # Invalidate cache if structure version changed (e.g. thread_source added)
        if cached and cached.signature.get("cache_version") != CACHE_VERSION:
            changed.append(path)
            continue
        if cached and all(cached.signature.get(key) == value for key, value in source_stat(path).items()):
            unchanged.append(cached)
        else:
            changed.append(path)
    return unchanged, changed


def decode_data_url(data_url: str) -> Tuple[bytes, str]:
    header, encoded = data_url.split(",", 1)
    ext = "png"
    match = re.match(r"data:image/([^;]+);base64", header)
    if match:
        ext = match.group(1).replace("jpeg", "jpg")
    return base64.b64decode(encoded), ext


def image_ext_from_data_url(data_url: str) -> str:
    header = data_url.split(",", 1)[0]
    match = re.match(r"data:image/([^;]+);base64", header)
    if not match:
        return "png"
    return match.group(1).replace("jpeg", "jpg")


def write_assets(output_root: Path, thread_id: str, image_payloads: List[Tuple[str, str]]) -> Dict[str, str]:
    written: Dict[str, str] = {}
    asset_dir = output_root / "assets" / thread_id
    for relative_text, data_url in image_payloads:
        try:
            payload, ext = decode_data_url(data_url)
        except (ValueError, binascii.Error):
            continue
        relative = Path(relative_text)
        target = output_root / relative
        asset_dir.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        written[relative.name] = str(relative)
    return written


def render_thread_markdown(meta: ThreadMeta, events: List[CleanEvent]) -> str:
    title = selected_title(meta, events)
    lines = [
        "---",
        f'title: "{yaml_escape(title)}"',
        f'original_title: "{yaml_escape(meta.title)}"',
        f"title_source: {meta.title_source or 'sqlite'}",
        "platform: codex",
        f"thread_id: {meta.thread_id}",
        f'cwd: "{yaml_escape(meta.cwd)}"',
        f"created_at: {meta.created_at}",
        f"updated_at: {meta.updated_at}",
        f"model: {meta.model or 'unknown'}",
        f"model_provider: {meta.model_provider or 'unknown'}",
        "source_type: codex-clean-transcript",
        "---",
        "",
        f"# {title}",
        "",
        f"- Thread ID: `{meta.thread_id}`",
        f"- CWD: `{meta.cwd}`" if meta.cwd else "- CWD:",
        f"- Source file: `{meta.rollout_path}`",
        "",
    ]

    for event in events:
        role = "User" if event.role == "user" else "Assistant"
        lines.extend([f"## {role}", ""])
        if event.text:
            lines.extend([event.text, ""])
        for attachment in event.attachments:
            rel = relative_asset_from_view(meta, attachment)
            lines.extend([f"![user image]({rel})", ""])
        lines.append("---")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def relative_asset_from_view(meta: ThreadMeta, attachment: str) -> str:
    # views/threads/provider/model/YYYY-MM/file.md -> ../../../../../ -> archive root
    return "../../../../../" + attachment


def yaml_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def short_thread_id(thread_id: str) -> str:
    return "-".join(thread_id.split("-")[:2]) if "-" in thread_id else thread_id[:13]


def trim_utf8_bytes(value: str, max_bytes: int) -> str:
    if len(value.encode("utf-8")) <= max_bytes:
        return value
    result = []
    used = 0
    for char in value:
        char_len = len(char.encode("utf-8"))
        if used + char_len > max_bytes:
            break
        result.append(char)
        used += char_len
    return "".join(result).strip("-")


def view_filename(meta: ThreadMeta, events: List[CleanEvent]) -> str:
    day = date_from_iso(meta.created_at or meta.updated_at)
    slug = slugify(selected_title(meta, events), meta.thread_id[:8], max_length=None)
    thread_short = short_thread_id(meta.thread_id)
    fixed_parts = f"{day}----{thread_short}.md"
    slug_budget = MAX_FILENAME_BYTES - len(fixed_parts.encode("utf-8"))
    slug = trim_utf8_bytes(slug, slug_budget) or meta.thread_id[:8]
    return f"{day}--{slug}--{thread_short}.md"


def selected_title(meta: ThreadMeta, events: List[CleanEvent]) -> str:
    if meta.display_title:
        return meta.display_title
    if sqlite_title_needs_shortening(meta.title):
        return generated_short_title(meta, events) or meta.title or meta.thread_id
    return meta.title or meta.thread_id


def write_views(output_root: Path, thread_records: List[Tuple[ThreadMeta, List[CleanEvent]]]) -> List[Path]:
    written: List[Path] = []
    for meta, events in thread_records:
        month = month_from_iso(meta.created_at or meta.updated_at)
        provider = provider_slug(meta.model_provider)
        model = model_slug(meta.model)
        filename = view_filename(meta, events)
        target = output_root / "views" / "threads" / provider / model / month / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_thread_markdown(meta, events), encoding="utf-8")
        written.append(target)
    return written



def model_slug(model: str) -> str:
    if not model:
        return "unknown"
    slug = model.lower().strip()
    slug = re.sub(r"[^0-9a-z-]+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    slug = slug.strip("-")
    return slug or "unknown"


def provider_slug(provider: str) -> str:
    if not provider:
        return "unknown"
    slug = provider.lower().strip()
    slug = re.sub(r"[^0-9a-z-]+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    slug = slug.strip("-")
    return slug or "unknown"


def remove_stale_views(output_root: Path, written_views: List[Path]) -> int:
    views_root = output_root / "views" / "threads"
    if not views_root.exists():
        return 0
    keep = {path.resolve() for path in written_views}
    removed = 0
    for path in views_root.glob("*/*/*/*.md"):
        if path.resolve() in keep:
            continue
        path.unlink()
        removed += 1
    for depth in range(3, 0, -1):
        pattern = "/".join(["*"] * depth)
        for dirpath in list(views_root.glob(pattern)):
            if dirpath.is_dir() and not any(dirpath.iterdir()):
                dirpath.rmdir()
    return removed



def report_text(stats: Dict[str, Any]) -> str:
    lines = [
        "# Codex Clean Transcript Archive Run",
        "",
        f"- Run at: {stats['run_at']}",
        f"- Mode: {stats['mode']}",
        f"- Session files found: {stats['session_files_found']}",
        f"- Cached sources reused: {stats['cached_sources_reused']}",
        f"- Sources parsed: {stats['sources_parsed']}",
        f"- Threads processed: {stats['threads_processed']}",
        f"- Clean events: {stats['events_total']}",
        f"- User events: {stats['user_events']}",
        f"- Assistant final events: {stats['assistant_events']}",
        f"- Threads without assistant final answer: {stats['threads_without_assistant_final']}",
        f"- Image payloads detected: {stats['image_payloads']}",
        f"- Markdown views: {stats['views_written']}",
        f"- Stale views removed: {stats.get('stale_views_removed', 0)}",
        "",
        "## Skipped Event Types",
        "",
    ]
    for key, value in sorted(stats["skipped_types"].items(), key=lambda item: item[0]):
        lines.append(f"- `{key}`: {value}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    if not args.all_history and not args.thread:
        raise SystemExit("Use --all-history or --thread THREAD_ID.")

    output_root = Path(args.output_root)
    sqlite_meta = load_sqlite_metadata()
    app_titles = load_title_map(app_titles_path(output_root))
    generated_titles = load_title_map(generated_titles_path(output_root))
    all_files = session_files()
    since_prefix = args.since.replace("-", "/") if args.since else None
    selected_files = [
        path for path in all_files
        if (not args.thread or thread_id_from_filename(path) == args.thread)
        and (not since_prefix or since_prefix in str(path))
    ]
    use_cache = bool(args.all_history and not args.force_rescan)
    cached_records = load_cached_records(output_root) if use_cache else {}
    unchanged_records, changed_files = (
        partition_sources_by_cache(selected_files, cached_records) if use_cache else ([], selected_files)
    )

    thread_records_by_id: Dict[str, Tuple[ThreadMeta, List[CleanEvent]]] = {}
    skipped_types: Dict[str, int] = {}
    image_payload_total = 0
    next_cache_records: Dict[str, SourceCacheRecord] = {}

    source_records: List[SourceCacheRecord] = list(unchanged_records)
    for path in changed_files:
        meta, events, skipped, image_payloads = extract_thread(path)
        # Skip subagent sessions early (before caching or writing assets)
        if meta.thread_source == "subagent" or _is_subagent_source(meta.source):
            skipped_types["subagent_session"] = skipped_types.get("subagent_session", 0) + 1
            continue
        signature = source_signature(path)
        source_records.append(
            SourceCacheRecord(
                signature=signature,
                meta=meta,
                events=events,
                skipped=skipped,
                image_payloads=image_payloads,
            )
        )
        if not args.dry_run:
            write_assets(output_root, meta.thread_id, image_payloads)

    for record in source_records:
        path = record.signature.get("path")
        merged_meta = apply_metadata(record.meta, sqlite_meta, record.events)
        # Skip subagent sessions (works for both cached and newly parsed records)
        if merged_meta.thread_source == "subagent" or _is_subagent_source(merged_meta.source):
            skipped_types["subagent_session"] = skipped_types.get("subagent_session", 0) + 1
            continue
        if isinstance(path, str) and path:
            next_cache_records[path] = record
        existing = thread_records_by_id.get(merged_meta.thread_id)
        if existing:
            thread_records_by_id[merged_meta.thread_id] = merge_thread_record(
                existing, (merged_meta, record.events)
            )
        else:
            thread_records_by_id[merged_meta.thread_id] = (merged_meta, record.events)
        image_payload_total += len(record.image_payloads)
        for key, value in record.skipped.items():
            skipped_types[key] = skipped_types.get(key, 0) + value

    thread_records = sorted(
        thread_records_by_id.values(),
        key=lambda record: (record[0].created_at or record[0].updated_at, record[0].thread_id),
    )
    next_generated_titles = apply_display_titles(thread_records, app_titles, generated_titles)
    all_events = [event for _, events in thread_records for event in events]

    stats = {
        "run_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "mode": "dry-run" if args.dry_run else "write",
        "session_files_found": len(selected_files),
        "cached_sources_reused": len(unchanged_records),
        "sources_parsed": len(changed_files),
        "threads_processed": len(thread_records),
        "events_total": len(all_events),
        "user_events": sum(1 for event in all_events if event.role == "user"),
        "assistant_events": sum(1 for event in all_events if event.role == "assistant"),
        "threads_without_assistant_final": sum(
            1 for _, events in thread_records if not any(event.role == "assistant" for event in events)
        ),
        "image_payloads": image_payload_total,
        "views_written": 0 if args.dry_run else len(thread_records),
        "stale_views_removed": 0,
        "skipped_types": skipped_types,
    }

    if args.dry_run:
        print(report_text(stats))
        return 0

    output_root.mkdir(parents=True, exist_ok=True)
    if args.all_history:
        save_cached_records(output_root, next_cache_records)
        save_generated_title_map(output_root, next_generated_titles)
    write_jsonl(
        output_root / "events.jsonl",
        (
            {
                "event_id": event.event_id,
                "thread_id": event.thread_id,
                "role": event.role,
                "text": event.text,
                "created_at": event.created_at,
                "source_file": event.source_file,
                "source_line": event.source_line,
                "attachments": event.attachments,
            }
            for event in all_events
        ),
    )

    write_jsonl(
        output_root / "threads-index.jsonl",
        (
            {
                "thread_id": meta.thread_id,
                "title": selected_title(meta, events),
                "original_title": meta.title,
                "title_source": meta.title_source,
                "cwd": meta.cwd,
                "created_at": meta.created_at,
                "updated_at": meta.updated_at,
                "preview": meta.preview,
                "source": meta.source,
                "source_file": meta.rollout_path,
                "source_files": meta.source_files,
                "model": meta.model,
                "model_provider": meta.model_provider,
                "message_count": len(events),
                "user_message_count": sum(1 for event in events if event.role == "user"),
                "assistant_message_count": sum(1 for event in events if event.role == "assistant"),
            }
            for meta, events in thread_records
        ),
    )

    written_views = write_views(output_root, thread_records)
    stats["views_written"] = len(written_views)
    stats["stale_views_removed"] = remove_stale_views(output_root, written_views)
    run_name = datetime.now().strftime("%Y-%m-%d-%H%M%S-archive-history.md")
    run_path = output_root / "runs" / run_name
    run_path.parent.mkdir(parents=True, exist_ok=True)
    run_path.write_text(report_text(stats), encoding="utf-8")
    print(report_text(stats))
    print(f"Run report: {run_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
