#!/usr/bin/env python3
"""Archive clean Claude Code user/assistant transcripts from local session JSONL files.

Reads session data from ~/.claude/projects/ and outputs clean transcripts
in the same format as the Codex archive, with timestamps converted to
Beijing timezone (UTC+8).

Excludes the claude-mem observer sessions directory.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


CLAUDE_HOME = Path.home() / ".claude"
PROJECTS_ROOT = CLAUDE_HOME / "projects"
OUTPUT_ROOT = Path("claude")
MAX_FILENAME_BYTES = 240

CST = timezone(timedelta(hours=8))

# Directories under ~/.claude/projects/ to skip (auto-generated, not user sessions)
EXCLUDED_PROJECT_DIRS = {
    "-Users-lessen--claude-mem-observer-sessions",
}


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
    source_files: List[str] = field(default_factory=list)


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
    import argparse

    parser = argparse.ArgumentParser(
        description="Archive clean Claude Code transcripts from ~/.claude/projects/ session JSONL files."
    )
    parser.add_argument("--dry-run", action="store_true", help="Only report statistics.")
    parser.add_argument("--all-history", action="store_true", help="Process all local sessions.")
    parser.add_argument("--thread", help="Process one thread id.")
    parser.add_argument("--output-root", default=str(OUTPUT_ROOT), help="Archive output directory.")
    parser.add_argument("--since", help="Only process sessions with file mtime >= YYYY-MM (e.g. 2026-06).")
    parser.add_argument("--force-rescan", action="store_true", help="Ignore source cache and parse every selected session file.")
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Timestamp helpers
# ---------------------------------------------------------------------------

def utc_to_cst(utc_str: str) -> str:
    """Convert a UTC ISO timestamp to Beijing timezone ISO format."""
    if not utc_str:
        return ""
    try:
        dt = datetime.fromisoformat(utc_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(CST).isoformat()
    except (ValueError, TypeError):
        return utc_str


def cst_date_from_iso(value: str) -> str:
    """Extract YYYY-MM-DD from a timestamp, converting to Beijing time first."""
    cst = utc_to_cst(value)
    if len(cst) >= 10 and re.match(r"\d{4}-\d{2}-\d{2}", cst):
        return cst[:10]
    return "unknown-date"


def cst_month_from_iso(value: str) -> str:
    """Extract YYYY-MM from a timestamp, converting to Beijing time first."""
    cst = utc_to_cst(value)
    if len(cst) >= 7 and re.match(r"\d{4}-\d{2}", cst):
        return cst[:7]
    return "unknown-month"


# ---------------------------------------------------------------------------
# Session discovery
# ---------------------------------------------------------------------------

def session_files() -> List[Path]:
    """Find all Claude Code session JSONL files, excluding observer sessions dirs."""
    files: List[Path] = []
    if not PROJECTS_ROOT.exists():
        return files
    for project_dir in sorted(PROJECTS_ROOT.iterdir()):
        if not project_dir.is_dir():
            continue
        if project_dir.name in EXCLUDED_PROJECT_DIRS:
            continue
        for jsonl in sorted(project_dir.glob("*.jsonl")):
            files.append(jsonl)
    return files


def project_cwd_from_dirname(dirname: str) -> str:
    """Convert Claude project dirname like '-Users-lessen-coding-test' back to path."""
    return dirname.replace("-", "/", 1).replace("-", "/")


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def safe_json_loads(line: str) -> Optional[Dict[str, Any]]:
    try:
        parsed = json.loads(line)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def extract_claude_message(
    record: Dict[str, Any], source_file: Path, source_line: int, thread_id: str
) -> Optional[Tuple[str, str, List[str]]]:
    """Extract (role, text, image_data_urls) from a Claude Code session event."""
    event_type = record.get("type")

    if event_type == "user":
        message = record.get("message", {})
        if not isinstance(message, dict):
            return None
        role = message.get("role", "user")
        content = message.get("content", "")
        text, images = _extract_text_and_images(content)
        if text or images:
            return ("user", text, images)
        return None

    if event_type == "assistant":
        message = record.get("message", {})
        if not isinstance(message, dict):
            return None
        content = message.get("content", [])
        if not isinstance(content, list):
            return None
        text_parts: List[str] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                t = block.get("text", "")
                if isinstance(t, str) and t.strip():
                    text_parts.append(t)
        if text_parts:
            return ("assistant", "\n\n".join(text_parts), [])
        return None

    return None


def _extract_text_and_images(content: Any) -> Tuple[str, List[str]]:
    """Extract text and data-url images from message content."""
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
        if item_type == "text":
            text = item.get("text", "")
            if isinstance(text, str):
                text_parts.append(text)
        elif item_type == "image":
            source = item.get("source", {})
            if isinstance(source, dict) and source.get("type") == "base64":
                media_type = source.get("media_type", "image/png")
                data = source.get("data", "")
                if isinstance(data, str) and data:
                    ext = media_type.split("/")[-1].replace("jpeg", "jpg")
                    images.append(f"data:{media_type};base64,{data}")
    return "\n\n".join(text for text in text_parts if text), images


def is_synthetic_claude_message(text: str) -> bool:
    """Check if a user message is a synthetic/system injection that should be skipped."""
    stripped = (text or "").lstrip()
    synthetic_prefixes = (
        "<system-reminder>",
        "<system_instruction>",
        "<environment_context>",
        "<permissions instructions>",
        "<apps_instructions>",
        "<skills_instructions>",
        "<plugins_instructions>",
        "<collaboration_mode>",
        "<EXTREMELY_IMPORTANT>",
        "<EXTREMELY-IMPORTANT>",
        "# AGENTS.md instructions for ",
    )
    return any(stripped.startswith(prefix) for prefix in synthetic_prefixes)


def extract_thread(path: Path) -> Tuple[ThreadMeta, List[CleanEvent], Dict[str, int], List[Tuple[str, str]]]:
    """Parse a single Claude Code session JSONL file."""
    # Derive thread_id from filename (UUID)
    thread_id = path.stem
    # Derive project cwd from parent directory name
    parent_name = path.parent.name
    cwd = project_cwd_from_dirname(parent_name)

    thread_meta = ThreadMeta(
        thread_id=thread_id,
        cwd=cwd,
        source_files=[str(path)],
    )
    events: List[CleanEvent] = []
    skipped: Dict[str, int] = {}
    image_payloads: List[Tuple[str, str]] = []
    first_user_text = ""

    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            record = safe_json_loads(line)
            if record is None:
                skipped["invalid_json"] = skipped.get("invalid_json", 0) + 1
                continue

            event_type = record.get("type", "unknown")

            # Extract timestamp from the event
            timestamp = record.get("timestamp", "")
            cst_timestamp = utc_to_cst(timestamp) if timestamp else ""

            # Track first user message as preview
            if event_type == "user" and not first_user_text:
                msg = record.get("message", {})
                content = msg.get("content", "") if isinstance(msg, dict) else ""
                if isinstance(content, str):
                    first_user_text = content[:200]
                elif isinstance(content, list):
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "text":
                            first_user_text = block.get("text", "")[:200]
                            break

            # Extract title from ai-title events
            if event_type == "ai-title":
                ai_title = record.get("aiTitle", "")
                if isinstance(ai_title, str) and ai_title.strip():
                    # Last ai-title wins
                    thread_meta.title = ai_title.strip()
                    thread_meta.title_source = "ai-title"
                continue

            # Extract cwd from events
            event_cwd = record.get("cwd", "")
            if isinstance(event_cwd, str) and event_cwd and not thread_meta.cwd:
                thread_meta.cwd = event_cwd

            # Set created_at from first timestamp
            if cst_timestamp and not thread_meta.created_at:
                thread_meta.created_at = cst_timestamp

            # Update updated_at to latest timestamp
            if cst_timestamp:
                thread_meta.updated_at = cst_timestamp

            # Extract clean messages
            result = extract_claude_message(record, path, line_number, thread_id)
            if result is None:
                # Count skipped types (but don't count metadata events we handle)
                if event_type not in ("ai-title", "permission-mode", "last-prompt",
                                       "mode", "system", "attachment",
                                       "file-history-snapshot", "queue-operation",
                                       "agent-setting"):
                    skipped[event_type] = skipped.get(event_type, 0) + 1
                continue

            role, text, images = result

            # Skip synthetic/system messages
            if role == "user" and is_synthetic_claude_message(text):
                skipped["synthetic_user_message"] = skipped.get("synthetic_user_message", 0) + 1
                continue

            # Skip empty messages
            if not text and not images:
                skipped["empty_message"] = skipped.get("empty_message", 0) + 1
                continue

            # Handle image attachments
            attachments: List[str] = []
            for data_url in images:
                ext = image_ext_from_data_url(data_url)
                image_index = len(image_payloads) + 1
                relative = f"assets/{thread_id}/line-{line_number}-image-{image_index:03d}.{ext}"
                image_payloads.append((relative, data_url))
                attachments.append(relative)

            event_id = stable_event_id(thread_id, str(path), line_number, role)
            events.append(
                CleanEvent(
                    event_id=event_id,
                    thread_id=thread_id,
                    role=role,
                    text=text.strip() if text else "",
                    created_at=cst_timestamp,
                    source_file=str(path),
                    source_line=line_number,
                    attachments=attachments,
                )
            )

    # Set preview from first user text (cleaned of image prefixes)
    if first_user_text and not thread_meta.preview:
        thread_meta.preview = clean_title_text(first_user_text)

    # Fallback title from first user event
    if not thread_meta.title:
        thread_meta.title = title_from_events(events)
        thread_meta.title_source = "first-user-message"

    # Ensure created_at/updated_at
    if not thread_meta.created_at and events:
        thread_meta.created_at = events[0].created_at
    if not thread_meta.updated_at and events:
        thread_meta.updated_at = events[-1].created_at

    thread_meta.source = "claude"

    return thread_meta, dedupe_events(events), skipped, image_payloads


# ---------------------------------------------------------------------------
# Title generation
# ---------------------------------------------------------------------------

def title_from_events(events: List[CleanEvent]) -> str:
    for event in events:
        if event.role == "user" and event.text:
            return clean_title_text(event.text.splitlines()[0][:80])
    return ""


def clean_title_text(text: str) -> str:
    """Remove image reference prefixes from title text."""
    cleaned = re.sub(r"^\[Image\s*#\d+\]\s*", "", text)
    cleaned = re.sub(r"^\[Image:\s*source:[^\]]+\]\s*", "", cleaned)
    return cleaned.strip()


def apply_display_titles(
    thread_records: List[Tuple[ThreadMeta, List[CleanEvent]]],
    generated_titles: Dict[str, str],
) -> Dict[str, str]:
    next_generated = dict(generated_titles)
    for meta, events in thread_records:
        # Claude sessions already have ai-title as the primary title source
        # Check generated cache first
        cached_title = generated_titles.get(meta.thread_id, "").strip()
        if cached_title:
            meta.display_title = cached_title
            meta.title_source = "generated-cache"
            continue

        # If ai-title is already good enough, use it directly
        if meta.title and not sqlite_title_needs_shortening(meta.title):
            meta.display_title = meta.title
            # title_source stays as "ai-title" or "first-user-message"
            continue

        # Generate a short title
        generated = generated_short_title(meta, events)
        if generated:
            meta.display_title = generated
            meta.title_source = "generated"
            next_generated[meta.thread_id] = generated
            continue

        meta.display_title = meta.title or meta.thread_id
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
    return shorten_sentence_title(compact)


def first_user_text(events: List[CleanEvent]) -> str:
    for event in events:
        if event.role == "user" and event.text:
            return event.text
    return ""


def normalize_title_source(text: str) -> str:
    compact = re.sub(r"```[a-zA-Z0-9_-]*", " ", text)
    compact = compact.replace("```", " ")
    compact = re.sub(r"\s+", " ", compact).strip()
    compact = re.sub(r"先不执行|开始执行|直接实现|给我方案|执行方案二|执行这个方案", " ", compact)
    compact = re.sub(r"^\[Image\s*#\d+\]\s*", "", compact)
    compact = re.sub(r"^\[Image:\s*source:[^\]]+\]\s*", "", compact)
    return re.sub(r"\s+", " ", compact).strip()


def shorten_sentence_title(text: str) -> str:
    cleaned = re.sub(r"^(为什么|怎么|如何|请|你|我想|我要|能不能|可不可以|帮我|检查一下|查一下)", "", text)
    cleaned = re.sub(r"(先不执行|给我方案|是什么意思|是什么|为什么)$", "", cleaned)
    cleaned = cleaned.strip(" ，,。？?！!：:")
    if not cleaned:
        cleaned = text.strip()
    return cleaned[:24].strip(" ，,。？?！!：:")


# ---------------------------------------------------------------------------
# Dedup, merge, helpers
# ---------------------------------------------------------------------------

def dedupe_events(events: List[CleanEvent]) -> List[CleanEvent]:
    by_key: Dict[Tuple[str, str, str, str], CleanEvent] = {}
    order: List[Tuple[str, str, str, str]] = []
    for event in events:
        key = (event.thread_id, event.role, event.created_at, event.text)
        existing = by_key.get(key)
        if existing:
            existing.attachments = sorted(set(existing.attachments + event.attachments))
            continue
        by_key[key] = event
        order.append(key)
    return [by_key[key] for key in order]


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
        source_files=source_files,
    )
    return merged_meta, merged_events


def stable_event_id(thread_id: str, source_file: str, source_line: int, role: str) -> str:
    seed = f"{thread_id}|{source_file}|{source_line}|{role}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def slugify(value: str, fallback: str, max_length: Optional[int] = 80) -> str:
    text = value.strip().lower()
    text = re.sub(r"[\\/:*?\"<>|\n\r\t]+", " ", text)
    text = re.sub(r"[^0-9a-zA-Z一-鿿-]+", " ", text)
    text = re.sub(r"\s+", "-", text)
    text = text.strip("-")
    if max_length is not None:
        text = text[:max_length].strip("-")
    return text or fallback


def image_ext_from_data_url(data_url: str) -> str:
    header = data_url.split(",", 1)[0]
    match = re.match(r"data:image/([^;]+);base64", header)
    if not match:
        return "png"
    return match.group(1).replace("jpeg", "jpg")


def date_from_iso(value: str) -> str:
    if len(value) >= 10 and re.match(r"\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    return "unknown-date"


def month_from_iso(value: str) -> str:
    if len(value) >= 7 and re.match(r"\d{4}-\d{2}", value):
        return value[:7]
    return "unknown-month"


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


def short_thread_id(thread_id: str) -> str:
    return "-".join(thread_id.split("-")[:2]) if "-" in thread_id else thread_id[:13]


# ---------------------------------------------------------------------------
# Source cache (incremental indexing)
# ---------------------------------------------------------------------------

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
    }


def source_stat(path: Path) -> Dict[str, Any]:
    stat = path.stat()
    return {
        "path": str(path),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def load_cached_records(output_root: Path) -> Dict[str, SourceCacheRecord]:
    cache_path = output_root / "_system" / "source-cache.jsonl"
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
    cache_dir = output_root / "_system"
    cache_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(
        cache_dir / "source-cache.jsonl",
        (cache_record_to_dict(record) for _, record in sorted(records.items(), key=lambda item: item[0])),
    )
    source_index = {
        "version": 1,
        "updated_at": datetime.now(CST).isoformat(),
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
        if cached and all(cached.signature.get(key) == value for key, value in source_stat(path).items()):
            unchanged.append(cached)
        else:
            changed.append(path)
    return unchanged, changed


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------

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
        "source_files": meta.source_files,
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
        source_files=list(row.get("source_files") or []),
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


def write_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


# ---------------------------------------------------------------------------
# Assets (image extraction)
# ---------------------------------------------------------------------------

def decode_data_url(data_url: str) -> Tuple[bytes, str]:
    header, encoded = data_url.split(",", 1)
    ext = "png"
    match = re.match(r"data:image/([^;]+);base64", header)
    if match:
        ext = match.group(1).replace("jpeg", "jpg")
    return base64.b64decode(encoded), ext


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


# ---------------------------------------------------------------------------
# Markdown view rendering
# ---------------------------------------------------------------------------

def yaml_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def selected_title(meta: ThreadMeta, events: List[CleanEvent]) -> str:
    if meta.display_title:
        return meta.display_title
    if meta.title and not sqlite_title_needs_shortening(meta.title):
        return meta.title
    return generated_short_title(meta, events) or meta.title or meta.thread_id


def view_filename(meta: ThreadMeta, events: List[CleanEvent]) -> str:
    day = cst_date_from_iso(meta.created_at or meta.updated_at)
    slug = slugify(selected_title(meta, events), meta.thread_id[:8], max_length=None)
    thread_short = short_thread_id(meta.thread_id)
    fixed_parts = f"{day}----{thread_short}.md"
    slug_budget = MAX_FILENAME_BYTES - len(fixed_parts.encode("utf-8"))
    slug = trim_utf8_bytes(slug, slug_budget) or meta.thread_id[:8]
    return f"{day}--{slug}--{thread_short}.md"


def relative_asset_from_view(meta: ThreadMeta, attachment: str) -> str:
    # views/threads/YYYY-MM/file.md -> ../../../ -> archive root
    return "../../../" + attachment


def render_thread_markdown(meta: ThreadMeta, events: List[CleanEvent]) -> str:
    title = selected_title(meta, events)
    lines = [
        "---",
        f'title: "{yaml_escape(title)}"',
        f'original_title: "{yaml_escape(meta.title)}"',
        f"title_source: {meta.title_source or 'first-user-message'}",
        "platform: claude",
        f"thread_id: {meta.thread_id}",
        f'cwd: "{yaml_escape(meta.cwd)}"',
        f"created_at: {meta.created_at}",
        f"updated_at: {meta.updated_at}",
        "source_type: claude-clean-transcript",
        "---",
        "",
        f"# {title}",
        "",
        f"- Thread ID: `{meta.thread_id}`",
        f"- CWD: `{meta.cwd}`" if meta.cwd else "- CWD:",
        f"- Source: `{meta.source_files[0]}`" if meta.source_files else "",
        "",
    ]
    # Filter out empty lines from conditional fields
    lines = [line for line in lines if line is not None]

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


def write_views(output_root: Path, thread_records: List[Tuple[ThreadMeta, List[CleanEvent]]]) -> List[Path]:
    written: List[Path] = []
    for meta, events in thread_records:
        month = cst_month_from_iso(meta.created_at or meta.updated_at)
        filename = view_filename(meta, events)
        target = output_root / "views" / "threads" / month / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_thread_markdown(meta, events), encoding="utf-8")
        written.append(target)
    return written


def remove_stale_views(output_root: Path, written_views: List[Path]) -> int:
    """Remove stale view files that are no longer in the written set."""
    views_root = output_root / "views" / "threads"
    if not views_root.exists():
        return 0
    keep = {path.resolve() for path in written_views}
    removed = 0
    for path in views_root.glob("*/*.md"):
        if path.resolve() in keep:
            continue
        try:
            path.unlink()
            removed += 1
        except OSError:
            continue
    return removed


# ---------------------------------------------------------------------------
# Title cache
# ---------------------------------------------------------------------------

def generated_titles_path(output_root: Path) -> Path:
    return output_root / "_system" / "generated-thread-titles.json"


def load_title_map(path: Path) -> Dict[str, str]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if isinstance(data, dict):
        return {str(key): str(value) for key, value in data.items() if isinstance(value, str) and value}
    return {}


def save_generated_title_map(output_root: Path, title_map: Dict[str, str]) -> None:
    path = generated_titles_path(output_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(title_map, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def report_text(stats: Dict[str, Any]) -> str:
    lines = [
        "# Claude Code Clean Transcript Archive Run",
        "",
        f"- 运行时间: {stats['run_at']}",
        f"- 模式: {stats['mode']}",
        f"- 发现会话文件: {stats['session_files_found']}",
        f"- 排除目录: {stats['excluded_dirs']}",
        f"- 缓存复用: {stats['cached_sources_reused']}",
        f"- 新解析: {stats['sources_parsed']}",
        f"- 处理线程: {stats['threads_processed']}",
        f"- 干净事件数: {stats['events_total']}",
        f"- 用户消息: {stats['user_events']}",
        f"- 助手回复: {stats['assistant_events']}",
        f"- 无助手回复的线程: {stats['threads_without_assistant_final']}",
        f"- 图片附件: {stats['image_payloads']}",
        f"- Markdown 视图: {stats['views_written']}",
        f"- 清理过期视图: {stats.get('stale_views_removed', 0)}",
        "",
        "## 跳过的事件类型",
        "",
    ]
    for key, value in sorted(stats["skipped_types"].items(), key=lambda item: item[0]):
        lines.append(f"- `{key}`: {value}")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    args = parse_args()
    if not args.all_history and not args.thread:
        raise SystemExit("Use --all-history or --thread THREAD_ID.")

    output_root = Path(args.output_root)
    generated_titles = load_title_map(generated_titles_path(output_root))
    all_files = session_files()

    # Filter by thread ID and/or --since month
    since_cutoff = None
    if args.since:
        # Parse YYYY-MM into a datetime threshold (start of that month in UTC)
        year, month = args.since.split("-")
        since_cutoff = datetime(int(year), int(month), 1, tzinfo=timezone.utc)

    selected_files = [
        path for path in all_files
        if (not args.thread or path.stem == args.thread)
        and (not since_cutoff or datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc) >= since_cutoff)
    ]

    # Count excluded observer sessions
    all_project_files = list(PROJECTS_ROOT.glob("*/*.jsonl"))
    excluded_count = len(all_project_files) - len(all_files)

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
        if isinstance(path, str) and path:
            next_cache_records[path] = record
        # Merge metadata (no SQLite for Claude, so just use extracted meta)
        existing = thread_records_by_id.get(record.meta.thread_id)
        if existing:
            thread_records_by_id[record.meta.thread_id] = merge_thread_record(
                existing, (record.meta, record.events)
            )
        else:
            thread_records_by_id[record.meta.thread_id] = (record.meta, record.events)
        image_payload_total += len(record.image_payloads)
        for key, value in record.skipped.items():
            skipped_types[key] = skipped_types.get(key, 0) + value

    thread_records = sorted(
        thread_records_by_id.values(),
        key=lambda record: (record[0].created_at or record[0].updated_at, record[0].thread_id),
    )
    next_generated_titles = apply_display_titles(thread_records, generated_titles)
    all_events = [event for _, events in thread_records for event in events]

    stats = {
        "run_at": datetime.now(CST).isoformat(),
        "mode": "dry-run" if args.dry_run else "write",
        "session_files_found": len(selected_files),
        "excluded_dirs": excluded_count,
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

    # Write events.jsonl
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
                "source_file": meta.source_files[0] if meta.source_files else "",
                "source_files": meta.source_files,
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

    run_name = datetime.now(CST).strftime("%Y-%m-%d-%H%M%S-archive-history.md")
    run_path = output_root / "runs" / run_name
    run_path.parent.mkdir(parents=True, exist_ok=True)
    run_path.write_text(report_text(stats), encoding="utf-8")
    print(report_text(stats))
    print(f"运行报告: {run_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())