"""Guardrails: an append-only audit trail and masking of bank numbers and keys."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BANK = re.compile(r"\bFAKE-(?:EMP|VEN)-\d{6}\b|(?<!\d)(?<!\d[.,])\d{9,18}(?!\d)(?![.,]\d)")
SECRET = re.compile(r"(AIza[0-9A-Za-z_\-]{20,}|ghp_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z_\-]{20,}"
                    r"|GOOGLE_API_KEY\s*=\s*\S+)")
MAX_TEXT = 500
_last_hash: dict[str, str] = {}


def log_dir() -> Path:
    """Folder for audit trail files (AUDIT_LOG_DIR overrides it)."""
    return Path(os.environ.get("AUDIT_LOG_DIR") or Path(__file__).resolve().parents[1] / "logs")


def mask_bank(text: str) -> str:
    """Show only the last 4 characters of bank account numbers."""
    return BANK.sub(lambda m: "****" + m.group(0)[-4:], text)


def scrub(text: str) -> str:
    """Remove API keys and tokens from text."""
    return SECRET.sub("[REDACTED]", text)


def mask_value(value: Any) -> Any:
    """Mask bank numbers and keys inside strings, dicts and lists."""
    if isinstance(value, str):
        return mask_bank(scrub(value))
    if isinstance(value, dict):
        return {k: mask_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [mask_value(v) for v in value]
    return value


def digest(value: Any) -> str:
    """Short SHA-256 of any value."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _short(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_TEXT:
        return value[:MAX_TEXT] + f"...({len(value)} chars)"
    if isinstance(value, dict):
        return {k: _short(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_short(v) for v in value]
    return value


def trail_path(run_id: str) -> Path:
    """One audit trail file per run (invocation)."""
    return log_dir() / f"audit_trail_{run_id}.jsonl"


def write_trail(run_id: str, agent: str, event: str, tool: str, args: Any, result: Any) -> None:
    """Append one line. Each line holds the hash of the previous line, so edits show up."""
    path = trail_path(run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(path)
    if key not in _last_hash:
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        _last_hash[key] = hashlib.sha256(lines[-1].encode()).hexdigest() if lines else "start"
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "run": run_id,
              "agent": agent, "event": event, "tool": tool,
              "args": _short(mask_value(args)), "result_hash": digest(result),
              "prev": _last_hash[key]}
    line = json.dumps(record, sort_keys=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    _last_hash[key] = hashlib.sha256(line.encode()).hexdigest()


def verify_trail(path: Path) -> bool:
    """True if no line of the audit trail was changed, removed or reordered."""
    previous = "start"
    for line in path.read_text(encoding="utf-8").splitlines():
        if json.loads(line)["prev"] != previous:
            return False
        previous = hashlib.sha256(line.encode()).hexdigest()
    return True


def _request_text(llm_request: Any) -> str:
    parts = []
    system = getattr(llm_request.config, "system_instruction", None) if llm_request.config else None
    if system:
        parts.append(system if isinstance(system, str) else json.dumps(str(system)))
    for content in llm_request.contents or []:
        for part in content.parts or []:
            parts.append(part.text or json.dumps(
                [str(part.function_call or ""), str(part.function_response or "")]))
    return "\n".join(parts)


def guard_model_request(callback_context: Any, llm_request: Any) -> None:
    """Before each model call: mask bank numbers in the text, log a hash of what is sent."""
    for content in llm_request.contents or []:
        for part in content.parts or []:
            if part.text:
                part.text = mask_value(part.text)
            if part.function_response and part.function_response.response:
                part.function_response.response = mask_value(part.function_response.response)
    system = llm_request.config.system_instruction if llm_request.config else None
    if isinstance(system, str):
        llm_request.config.system_instruction = mask_value(system)
    write_trail(callback_context.invocation_id, callback_context.agent_name, "model_request",
                "model", {"model": str(llm_request.model)}, _request_text(llm_request))
    return None


def log_model_response(callback_context: Any, llm_response: Any) -> None:
    """After each model call: log a hash of the answer."""
    content = llm_response.content
    body = [p.text or str(p.function_call) for p in (content.parts if content else [])]
    write_trail(callback_context.invocation_id, callback_context.agent_name, "model_response",
                "model", {}, body or str(llm_response.error_code))
    return None


def guard_tool_result(tool: Any, args: dict, tool_context: Any, tool_response: Any) -> dict | None:
    """After each tool call: mask the result, log the call. Returns the masked result if it changed."""
    masked = mask_value(tool_response)
    write_trail(tool_context.invocation_id, tool_context.agent_name, "tool", tool.name, args, masked)
    return masked if masked != tool_response else None


def log_tool_error(tool: Any, args: dict, tool_context: Any, error: Exception) -> None:
    """Log a failed tool call. The error is not hidden."""
    write_trail(tool_context.invocation_id, tool_context.agent_name, "tool_error", tool.name,
                args, type(error).__name__)
    return None


GUARDRAILS = {
    "before_model_callback": guard_model_request,
    "after_model_callback": log_model_response,
    "on_tool_error_callback": log_tool_error,
}
