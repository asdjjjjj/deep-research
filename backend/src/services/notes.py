"""基于文件的笔记工具，兼容原 NoteTool 的接口约定。"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any


def _extract_note_id(text: str) -> str | None:
    """从工具响应中提取笔记 ID。"""

    match = re.search(r"ID:\s*([^\n]+)", text or "")
    return match.group(1).strip() if match else None


class NotesTool:
    """以 Markdown 文件 + 轻量索引持久化任务笔记。"""

    def __init__(self, workspace: str | Path) -> None:
        self.workspace = Path(workspace)
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.index_path = self.workspace / "notes_index.json"
        self._index = self._load_index()

    # ------------------------------------------------------------------
    # 公共接口
    # ------------------------------------------------------------------
    def run(self, parameters: dict[str, Any]) -> str:
        """分发笔记操作，返回可读的结果文本。"""

        action = str(parameters.get("action") or "")
        if action == "create":
            return self.create(parameters)
        if action == "read":
            return self.read(parameters)
        if action == "update":
            return self.update(parameters)
        return f"未知笔记操作：{action}"

    def create(self, parameters: dict[str, Any]) -> str:
        """创建笔记并返回其 ID。"""

        note_id = f"note-{uuid.uuid4().hex[:8]}"
        title = str(parameters.get("title") or "未命名笔记")
        note_type = str(parameters.get("note_type") or "note")
        tags = parameters.get("tags") or []
        content = str(parameters.get("content") or "")
        created = datetime.now().isoformat(timespec="seconds")

        path = self.workspace / f"{note_id}.md"
        header = (
            f"# {title}\n\n"
            f"- 类型: {note_type}\n"
            f"- 标签: {', '.join(str(t) for t in tags)}\n"
            f"- 创建时间: {created}\n"
        )
        path.write_text(header + "\n" + content, encoding="utf-8")

        self._index["notes"].append(
            {
                "id": note_id,
                "title": title,
                "note_type": note_type,
                "tags": [str(t) for t in tags],
                "created_at": created,
                "updated_at": created,
            }
        )
        self._save_index()
        return f"笔记创建成功\nID: {note_id}"

    def read(self, parameters: dict[str, Any]) -> str:
        """读取笔记内容。"""

        note_id = str(parameters.get("note_id") or "")
        path = self.workspace / f"{note_id}.md"
        if not path.exists():
            return f"未找到笔记\nID: {note_id}"
        content = path.read_text(encoding="utf-8")
        return f"笔记内容\nID: {note_id}\n{content}"

    def update(self, parameters: dict[str, Any]) -> str:
        """向已有笔记追加新内容。"""

        note_id = str(parameters.get("note_id") or "")
        path = self.workspace / f"{note_id}.md"
        if not path.exists():
            return f"未找到笔记\nID: {note_id}"

        content = str(parameters.get("content") or "")
        existing = path.read_text(encoding="utf-8")
        updated = datetime.now().isoformat(timespec="seconds")

        if content:
            existing = existing.rstrip() + "\n\n---\n\n" + content + "\n"
        existing += f"\n更新时间: {updated}\n"
        path.write_text(existing, encoding="utf-8")

        for note in self._index["notes"]:
            if note.get("id") == note_id:
                note["updated_at"] = updated
                break
        self._save_index()
        return f"笔记更新成功\nID: {note_id}"

    # ------------------------------------------------------------------
    # 内部辅助方法
    # ------------------------------------------------------------------
    def _load_index(self) -> dict[str, Any]:
        if self.index_path.exists():
            try:
                data = json.loads(self.index_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("notes"), list):
                    return data
            except json.JSONDecodeError:
                pass
        return {"notes": [], "metadata": {"created_at": datetime.now().isoformat(timespec="seconds"), "total_notes": 0}}

    def _save_index(self) -> None:
        self._index["metadata"]["total_notes"] = len(self._index["notes"])
        self.index_path.write_text(
            json.dumps(self._index, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def note_path_for(workspace: str | Path, note_id: str) -> Path:
        """返回笔记 ID 对应的文件系统路径。"""

        return Path(workspace) / f"{note_id}.md"
