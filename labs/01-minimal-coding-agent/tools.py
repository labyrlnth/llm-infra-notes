from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from typing import Any

MAX_TOOL_OUTPUT_CHARS = 4000

TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "list_files",
        "description": "List files inside the sandboxed workspace directory.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "subdir": {
                    "type": "STRING",
                    "description": "Optional relative subdirectory to list (defaults to '.').",
                }
            },
        },
    },
    {
        "name": "read_file",
        "description": (
            "Read a text file inside the workspace with 1-indexed line numbers. "
            "Optionally specify start_line and end_line for large files."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {
                    "type": "STRING",
                    "description": "Relative path to the file inside the workspace.",
                },
                "start_line": {
                    "type": "INTEGER",
                    "description": "1-indexed start line (default 1).",
                },
                "end_line": {
                    "type": "INTEGER",
                    "description": "1-indexed inclusive end line (optional).",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "edit_file",
        "description": (
            "Edit a file inside the workspace by replacing an exact substring. "
            "old_str must match the target file exactly once."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {
                    "type": "STRING",
                    "description": "Relative path to the file inside the workspace.",
                },
                "old_str": {
                    "type": "STRING",
                    "description": "Exact substring to replace (must occur exactly once).",
                },
                "new_str": {
                    "type": "STRING",
                    "description": "Replacement text.",
                },
            },
            "required": ["path", "old_str", "new_str"],
        },
    },
    {
        "name": "run_tests",
        "description": "Run the workspace unit test suite (python -m unittest discover -s tests -v).",
    },
]


def _resolve_safe_path(workspace: Path, rel_path: str) -> Path:
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError("Path must be a non-empty relative string.")

    candidate = Path(rel_path)
    if candidate.is_absolute():
        raise ValueError(f"Absolute paths are outside the workspace sandbox: {rel_path!r}")

    root = workspace.resolve()
    resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Path escapes the workspace sandbox: {rel_path!r}") from exc

    return resolved


def _truncate_output(text: str, limit: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    omitted = len(text) - limit
    head = limit // 2
    tail = limit - head
    return (
        f"{text[:head]}\n"
        f"... [truncated {omitted} chars; full raw output saved outside prompt] ...\n"
        f"{text[-tail:]}"
    )


def list_files(workspace: Path, subdir: str = ".") -> tuple[dict[str, Any], str]:
    target = _resolve_safe_path(workspace, subdir)
    if not target.exists():
        raise ValueError(f"Directory does not exist: {subdir!r}")
    if not target.is_dir():
        raise ValueError(f"Not a directory: {subdir!r}")

    root = workspace.resolve()
    files: list[str] = []
    for path in sorted(target.rglob("*")):
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        if path.is_file():
            files.append(path.relative_to(root).as_posix())

    raw = "\n".join(files)
    payload = {"ok": True, "files": files, "count": len(files)}
    return payload, raw


def read_file(
    workspace: Path,
    path: str,
    start_line: int = 1,
    end_line: int | None = None,
) -> tuple[dict[str, Any], str]:
    target = _resolve_safe_path(workspace, path)
    if not target.exists():
        raise ValueError(f"File does not exist: {path!r}")
    if not target.is_file():
        raise ValueError(f"Not a regular file: {path!r}")

    if start_line is None:
        start_line = 1
    start_idx = int(start_line)
    if start_idx < 1:
        raise ValueError("start_line must be >= 1.")

    lines = target.read_text(encoding="utf-8").splitlines()
    total_lines = len(lines)
    end_idx = total_lines if end_line is None else min(int(end_line), total_lines)
    if end_idx < start_idx and total_lines > 0:
        raise ValueError(f"end_line ({end_idx}) cannot be less than start_line ({start_idx}).")

    slice_lines = lines[start_idx - 1 : end_idx] if total_lines > 0 else []
    numbered = [f"{i}: {line}" for i, line in enumerate(slice_lines, start=start_idx)]
    raw_content = "\n".join(numbered)
    truncated = _truncate_output(raw_content)

    payload = {
        "ok": True,
        "path": target.relative_to(workspace.resolve()).as_posix(),
        "total_lines": total_lines,
        "start_line": start_idx,
        "end_line": end_idx,
        "content": truncated,
        "truncated": len(raw_content) > MAX_TOOL_OUTPUT_CHARS,
    }
    return payload, raw_content


def edit_file(
    workspace: Path,
    path: str,
    old_str: str,
    new_str: str,
) -> tuple[dict[str, Any], str]:
    target = _resolve_safe_path(workspace, path)
    if not target.exists():
        raise ValueError(f"File does not exist: {path!r}")
    if not target.is_file():
        raise ValueError(f"Not a regular file: {path!r}")
    if not isinstance(old_str, str) or old_str == "":
        raise ValueError("old_str must be a non-empty string.")
    if not isinstance(new_str, str):
        raise ValueError("new_str must be a string.")

    original = target.read_text(encoding="utf-8")
    matches = original.count(old_str)
    if matches == 0:
        raise ValueError(
            f"0 matches found for old_str in {path!r}. "
            "Call read_file first and copy the exact lines including indentation."
        )
    if matches > 1:
        raise ValueError(
            f"Found {matches} matches for old_str in {path!r}. "
            "Provide more surrounding context so old_str matches uniquely."
        )

    updated = original.replace(old_str, new_str, 1)
    target.write_text(updated, encoding="utf-8")
    rel = target.relative_to(workspace.resolve()).as_posix()
    msg = f"Successfully updated {rel}."
    return {"ok": True, "path": rel, "message": msg}, msg


def run_tests(workspace: Path, timeout_s: int = 10) -> tuple[dict[str, Any], str]:
    root = workspace.resolve()
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(root)

    try:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired as exc:
        raw = f"Test run timed out after {timeout_s}s.\nSTDOUT:\n{exc.stdout or ''}\nSTDERR:\n{exc.stderr or ''}"
        payload = {
            "ok": True,
            "passed": False,
            "exit_code": -1,
            "timed_out": True,
            "output": _truncate_output(raw),
        }
        return payload, raw

    combined = ""
    if proc.stdout:
        combined += proc.stdout
    if proc.stderr:
        if combined and not combined.endswith("\n"):
            combined += "\n"
        combined += proc.stderr

    payload = {
        "ok": True,
        "passed": proc.returncode == 0,
        "exit_code": proc.returncode,
        "output": _truncate_output(combined),
    }
    return payload, combined


def execute_tool(
    workspace: Path,
    name: str,
    args: dict[str, Any] | None,
) -> tuple[dict[str, Any], str]:
    safe_args = args if isinstance(args, dict) else {}
    try:
        if name == "list_files":
            return list_files(workspace, subdir=safe_args.get("subdir", "."))
        if name == "read_file":
            return read_file(
                workspace,
                path=safe_args["path"],
                start_line=safe_args.get("start_line", 1),
                end_line=safe_args.get("end_line"),
            )
        if name == "edit_file":
            return edit_file(
                workspace,
                path=safe_args["path"],
                old_str=safe_args["old_str"],
                new_str=safe_args["new_str"],
            )
        if name == "run_tests":
            return run_tests(workspace)
        raise ValueError(
            f"Unknown tool {name!r}. Available tools: list_files, read_file, edit_file, run_tests."
        )
    except KeyError as exc:
        err = f"Missing required argument {exc} for tool {name!r}."
        return {"ok": False, "error": err}, f"ERROR: {err}"
    except (ValueError, TypeError, OSError) as exc:
        err = str(exc)
        return {"ok": False, "error": err}, f"ERROR: {err}"
