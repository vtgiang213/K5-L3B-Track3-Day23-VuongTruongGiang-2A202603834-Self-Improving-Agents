import json
from pathlib import Path
import shutil

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if max_cards < 0:
        raise ValueError("max_cards phải >= 0")

    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Chỉ chấp nhận cụm thuộc dev")
        for ev in cluster.get("evidence", []):
            if isinstance(ev, dict) and ev.get("split", "dev") != "dev":
                raise ValueError("Chỉ chấp nhận evidence thuộc dev")

    limit = min(3, max_cards)
    cards = []
    for cluster in clusters[:limit]:
        events = []
        for ev in cluster.get("evidence", []):
            event = ev.get("event") if isinstance(ev, dict) else None
            if isinstance(event, dict):
                events.append({
                    k: event[k]
                    for k in ("suite", "passed", "attempt", "failed_tags")
                    if k in event
                })
        cards.append({
            "key": cluster["key"],
            "count": len(cluster.get("task_ids", [])),
            "events": events,
        })

    config_dir = Path(config_dir)
    config: dict[str, str] = {}
    for fixed in ("system_prompt.md", "memory.jsonl"):
        path = config_dir / fixed
        if path.is_file():
            config[fixed] = path.read_text(encoding="utf-8")
    skills_dir = config_dir / "skills"
    if skills_dir.is_dir():
        for skill in sorted(skills_dir.glob("*.md")):
            if skill.is_file():
                config[f"skills/{skill.name}"] = skill.read_text(encoding="utf-8")

    payload = {"split": "dev", "cards": cards, "config": config}
    return [
        {
            "role": "system",
            "content": "Propose exactly one JSON improvement to the agent configuration based on dev failure clusters.",
        },
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False),
        },
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise ValueError("Thư mục ứng viên đã tồn tại")

    kind = proposal.change_type
    target_rel = proposal.target_file
    if kind not in {"edit_prompt", "add_skill", "add_memory"}:
        raise ValueError(f"change_type không hợp lệ: {kind}")

    if kind == "add_skill" and (base_dir / target_rel).exists():
        raise ValueError("Skill đã tồn tại")

    if not proposal.content.strip():
        raise ValueError("Thay đổi rỗng")

    shutil.copytree(base_dir, out_dir)
    target_path = out_dir / target_rel

    if kind == "edit_prompt":
        before = target_path.read_text(encoding="utf-8") if target_path.is_file() else ""
        after = proposal.content
        if after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
            raise ValueError("Thay đổi rỗng")
    elif kind == "add_skill":
        before = ""
        after = proposal.content
        target_path.parent.mkdir(parents=True, exist_ok=True)
    else:  # add_memory
        before = target_path.read_text(encoding="utf-8") if target_path.is_file() else ""
        addition = proposal.content.strip()
        prefix = before if (not before or before.endswith("\n")) else before + "\n"
        after = prefix + addition + "\n"

    with target_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(after)

    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
