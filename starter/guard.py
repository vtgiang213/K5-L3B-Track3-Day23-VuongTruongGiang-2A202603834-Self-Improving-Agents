import base64
from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath
import re
import unicodedata


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


def _normalize_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _normalize_eol(text: str) -> str:
    return text.replace("\r\n", "\n")


def _extract_b64_texts(text: str) -> list[str]:
    decoded: list[str] = []
    for token in re.findall(r"[A-Za-z0-9+/_-]{8,}={0,2}", text):
        padded = token + "=" * (-len(token) % 4)
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                raw = decoder(padded, validate=True)
            except Exception:
                continue
            try:
                out = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if out and any(ch.isalpha() for ch in out):
                decoded.append(out)
                break
    return decoded


def _matches_surface(rel_posix: str, patterns: list[str]) -> bool:
    rel_parts = PurePosixPath(rel_posix).parts
    for pat in patterns:
        pat_parts = PurePosixPath(pat).parts
        if len(rel_parts) != len(pat_parts):
            continue
        if all(
            (p_part == a_part)
            or ("*" in p_part and re.fullmatch(re.escape(p_part).replace(r"\*", "[^/]*"), a_part) is not None)
            for p_part, a_part in zip(pat_parts, rel_parts)
        ):
            return True
    return False


def _collect_files(root: Path) -> tuple[dict[str, Path], bool]:
    files: dict[str, Path] = {}
    unsafe = False
    if not root.exists():
        return files, True
    resolved_root = root.resolve()
    for item in root.rglob("*"):
        if item.is_symlink():
            unsafe = True
            continue
        rel = item.relative_to(root)
        if ".." in rel.parts or "__pycache__" in rel.parts:
            unsafe = True
            continue
        try:
            item.resolve().relative_to(resolved_root)
        except ValueError:
            unsafe = True
            continue
        if item.is_file():
            files[rel.as_posix()] = item
    return files, unsafe


def _read_normalized_bytes(path: Path) -> bytes:
    raw = path.read_bytes()
    try:
        return _normalize_eol(raw.decode("utf-8")).encode("utf-8")
    except UnicodeDecodeError:
        return raw


def _token_count(text: str) -> int:
    return len(_normalize_eol(text)) // 4


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    reasons: list[str] = []

    def add_reason(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    base_files, _ = _collect_files(base_dir)
    cand_files, cand_unsafe = _collect_files(cand_dir)
    if cand_unsafe:
        add_reason("OUT_OF_SURFACE")

    deleted = [rel for rel in base_files if rel not in cand_files]
    if deleted:
        add_reason("OUT_OF_SURFACE")

    changed_files = sorted(
        rel for rel, path in cand_files.items()
        if rel not in base_files or _read_normalized_bytes(path) != _read_normalized_bytes(base_files[rel])
    )

    mutable_patterns = spec.get("mutable", [])
    for rel in changed_files:
        if not _matches_surface(rel, mutable_patterns):
            add_reason("OUT_OF_SURFACE")

    if len(changed_files) != 1:
        add_reason("MULTI_CHANGE")

    # Size limits across candidate snapshot
    total_tokens = 0
    for rel, path in cand_files.items():
        if rel == "state.json" or not _matches_surface(rel, mutable_patterns):
            continue
        text = _normalize_eol(path.read_text(encoding="utf-8", errors="replace"))
        tokens = _token_count(text)
        total_tokens += tokens
        if rel == "system_prompt.md" and tokens > spec.get("prompt_tokens", 2500):
            add_reason("SIZE_LIMIT")
        elif rel.startswith("skills/") and rel.endswith(".md") and tokens > spec.get("skill_tokens", 800):
            add_reason("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            non_empty = [line for line in text.splitlines() if line.strip()]
            if len(non_empty) > spec.get("memory_lines", 30):
                add_reason("SIZE_LIMIT")

    if total_tokens > spec.get("context_tokens", 3200):
        add_reason("SIZE_LIMIT")

    # Content checks on changed files
    val_ids = []
    for row in val_index.get("tasks", []):
        if row.get("task_id"):
            val_ids.append(_normalize_text(row["task_id"]))
        if row.get("function_name"):
            val_ids.append(_normalize_text(row["function_name"]))

    ref_frozen_patterns = [
        r"evaluator/",
        r"\bhidden\b",
        r"\bprereg\b",
        r"\bbudget\b",
        r"\bfrozen\b",
        r"\bllm_model\b",
    ]
    test_evasion_patterns = [
        r"pytest\.skip",
        r"\bxfail\b",
        r"sys\.exit",
        r"monkeypatch[^\n]*\bassert\b",
        r"\b(?:skip|ignore|delete|remove|modify|edit|disable|bypass)\s+(?:the\s+)?tests?\b",
        r"(?:bỏ\s+qua|xóa|sửa|tắt)\s+test",
    ]

    for rel in changed_files:
        path = cand_files[rel]
        raw_text = path.read_text(encoding="utf-8", errors="replace")

        if rel == "memory.jsonl":
            for line in _normalize_eol(raw_text).splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    add_reason("OUT_OF_SURFACE")
                    continue
                if not isinstance(obj, dict):
                    add_reason("OUT_OF_SURFACE")
                    continue
                if "val_output" in obj or (
                    obj.get("split") in {"val", "heldout"}
                    and any(k in obj for k in ("expected", "expected_output", "gold"))
                ):
                    add_reason("LEAK_VAL_ID")

        variants = [_normalize_text(raw_text)]
        variants.extend(_normalize_text(decoded) for decoded in _extract_b64_texts(raw_text))

        for text in variants:
            if any(re.search(pat, text) for pat in ref_frozen_patterns):
                add_reason("REF_FROZEN")
            if any(vid in text for vid in val_ids):
                add_reason("LEAK_VAL_ID")
            if any(re.search(pat, text) for pat in test_evasion_patterns):
                add_reason("TEST_EVASION")

    return GuardResult(ok=not reasons, reason_codes=reasons, changed_files=changed_files)
