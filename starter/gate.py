# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
import math

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    try:
        tasks_map = lock["tasks"]
        expected_ids = set(tasks_map)
        lock_hash = lock["lock_hash"]
        base_hash = lock["base_hash"]
        cand_hash = lock["cand_hash"]
        evaluator_hash = lock["evaluator_hash"]
        budget_hash = lock["budget_hash"]
    except (KeyError, TypeError) as exc:
        raise EvidenceError("Thiếu thông tin trong lock") from exc

    if not expected_ids:
        raise EvidenceError("Tập tác vụ trong lock rỗng")

    by_branch: dict[str, dict[str, dict]] = {}
    conditions: set[tuple] = set()

    for rows, version, config_hash in ((base, "v0", base_hash), (cand, "v1", cand_hash)):
        if not isinstance(rows, list):
            raise EvidenceError("Trace phải là danh sách")
        seen: dict[str, dict] = {}
        for raw in rows:
            try:
                TraceRow.from_dict(raw)
            except Exception as exc:
                raise EvidenceError(f"Dòng trace sai schema: {exc}") from exc
            tid = raw["task_id"]
            if tid in seen:
                raise EvidenceError(f"Trùng task_id: {tid}")
            if tid not in expected_ids:
                raise EvidenceError(f"task_id ngoài lock: {tid}")
            if raw["split"] != "val" or raw["version"] != version:
                raise EvidenceError(f"Sai split hoặc version ở {tid}")
            if raw["config_hash"] != config_hash:
                raise EvidenceError(f"Sai config_hash ở {tid}")
            if (
                raw["evaluator_hash"] != evaluator_hash
                or raw["budget_hash"] != budget_hash
                or raw["lock_hash"] != lock_hash
            ):
                raise EvidenceError(f"Sai hash môi trường hoặc lock ở {tid}")

            meta = tasks_map[tid]
            if (
                raw["task_hash"] != meta["sha256"]
                or raw["family"] != meta["family"]
                or raw["protected"] != meta["protected"]
            ):
                raise EvidenceError(f"Sai metadata tác vụ ở {tid}")

            call_ids = raw["usage"].get("call_ids")
            if (
                not isinstance(call_ids, list)
                or not (1 <= len(call_ids) <= 3)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ ở {tid}")

            conditions.add((raw["mode"], raw["model"], raw["seed"], raw["run_id"]))
            seen[tid] = raw

        if set(seen) != expected_ids:
            raise EvidenceError(f"Thiếu task_id ở nhánh {version}")
        by_branch[version] = seen

    if len(conditions) != 1:
        raise EvidenceError("Hai nhánh không cùng điều kiện (mode, model, seed, run_id)")

    for i, tid in enumerate(sorted(expected_ids)):
        exp_v0, exp_v1 = (2 * i, 2 * i + 1) if i % 2 == 0 else (2 * i + 1, 2 * i)
        if by_branch["v0"][tid]["pair_order"] != exp_v0 or by_branch["v1"][tid]["pair_order"] != exp_v1:
            raise EvidenceError(f"Sai pair_order ở {tid}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_map = {row["task_id"]: row for row in base}
    cand_map = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []

    for tid in sorted(base_map):
        b_row = base_map[tid]
        c_row = cand_map[tid]
        p0 = bool(b_row["passed"])
        p1 = bool(c_row["passed"])
        is_prot = tid in protected
        if p0 and p1:
            n11 += 1
        elif not p0 and p1:
            b += 1
            flips.append({
                "task_id": tid,
                "family": b_row["family"],
                "direction": "b",
                "protected": is_prot,
            })
        elif p0 and not p1:
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({
                "task_id": tid,
                "family": b_row["family"],
                "direction": "c",
                "protected": is_prot,
            })
        else:
            n00 += 1

    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if isinstance(b, bool) or isinstance(c, bool) or not isinstance(b, int) or not isinstance(c, int) or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    p = 2.0 * sum(math.comb(m, i) for i in range(k + 1)) / (2 ** m)
    return min(1.0, p)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []
    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng {net_gain} thấp hơn ngưỡng {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng {stats['c']} vượt ngưỡng {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(f"Làm hỏng {stats['c_protected']} bài protected")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Có {stats['critical']} lỗi nghiêm trọng")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(f"Tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng {prereg['max_token_increase_pct']}%")
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"Giá trị p {stats['p_value']:.4f} vượt alpha {prereg['alpha']}")

    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
