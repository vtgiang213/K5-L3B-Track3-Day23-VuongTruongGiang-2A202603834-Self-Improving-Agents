# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` (`qwen/qwen3-coder-30b-a3b-instruct`, 0 USD, 0 network calls ở preflight). |
| Lý do chọn ngưỡng trước val | Chọn theo ngưỡng chuẩn trước khi có ứng viên v1: `min_net_gain = 4` (tương đương +10 pp trên 40 cặp val để mức cải thiện đủ rõ), `max_broken = 2` (giới hạn số bài bị làm hỏng dù tăng ròng dương), `max_protected_broken = 0` và `max_critical = 0` (không làm hỏng bài quan trọng hay lỗi nghiêm trọng), `max_token_increase_pct = 20` (tránh nhồi context), `require_significance = false` với `alpha = 0.10` (vẫn báo cáo p-value và CI 90%), `smoke_required = 3`. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không (`used_example: false`, `edited_by_human: false`). |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 4991adce77a77faca463066cd02948dd69d964a593f09c7b4678d6602bdfe099 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 12.5 pp |
| Dự đoán Δtoken | 8.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 17 / 4 / 3 / 16 |
| Hồi quy protected | 1 |
| Δpass | 2,50 pp |
| McNemar exact p | 1,0000 |
| Khoảng tin cậy 90 % | -7,50 đến 12,50 pp |
| Δtoken | 7,54 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu thêm vào `system_prompt.md` (*"When splitting items into batches, validate inputs first: raise ValueError if items is empty or size <= 0, and keep the final partial batch."*) dựa trên 3 tác vụ cụm `chunk:edge_empty` trong `results/runs/v0-dev.jsonl`: `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`. Cả 3 đều qua test công khai (`suite: visible`, `passed: true`) nhưng trượt evaluator (`suite: evaluator`, `failed_tags: ["edge_empty"]`) do thiếu kiểm tra `items` rỗng và `size <= 0` theo `issue.md`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **`REJECT`** (`exit_code = 1`). Có 3 ngưỡng bị vi phạm: (1) *"Tăng ròng 1 thấp hơn ngưỡng 4"* ứng với `min_net_gain = 4` (`b - c = 4 - 3 = 1 < 4`); (2) *"Số bài bị làm hỏng 3 vượt ngưỡng 2"* ứng với `max_broken = 2` (`c = 3 > 2`); (3) *"Làm hỏng 1 bài protected"* ứng với `max_protected_broken = 0` (`c_protected = 1 > 0`). Các ngưỡng `max_critical = 0` (`critical = 0`) và `max_token_increase_pct = 20` (`7,54% <= 20%`) đều đạt. |
| Δpass và Δtoken: dự đoán so với đo thật | **Δpass**: dự đoán `+12.5 pp`, đo thật `+2,50 pp` (`b = 4`, `c = 3`, `n = 40`, lệch `-10,00 pp`; p = `1,0000`, CI 90% `[-7,50; 12,50] pp`). Nguyên nhân: câu chỉ dẫn mới giúp 4 bài nhưng làm hỏng 3 bài ở các nhóm khác. **Δtoken**: dự đoán `+8.0%`, đo thật `+7,54%` (từ `466.55` lên `501.75` token/tác vụ, khớp sát dự đoán). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | **4 bài cải thiện (`b`)**: `val-normalize-name-9e8f1ddaab` (`normalize_name`), `val-paginate-2f5a39369a` (`paginate`), `val-parse-ts-8ddd7cdd5c` (`parse_ts`), `val-round-money-a9c0827bec` (`round_money`). **3 bài bị làm hỏng (`c`)**: `val-paginate-0e8af1df35` (`paginate`, **protected = true**), `val-merge-config-42f448b180` (`merge_config`), `val-round-money-5f2bccfabe` (`round_money`). Đáng chú ý, **cả 5 bài `chunk` trên `val` đều trượt ở cả `v0` và `v1`**, nên mức tăng chung `+2,50 pp` chưa chứng minh giả thuyết cải thiện nhóm `chunk`. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ có `n = 40` cặp nên mỗi cặp đổi kết quả chiếm `2,5 pp`, khoảng tin cậy 90% rộng (`[-7,50; 12,50] pp`), khó tách tín hiệu nhỏ khỏi nhiễu. Ngoài ra, nếu lặp lại việc sửa ứng viên dựa trên kết quả `val` thì `val` sẽ bị rò rỉ/overfit và không còn là bằng chứng độc lập. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** |
| Bước tiếp theo và cách kiểm chứng | Giữ `ACTIVE` ở `v0` (đã kiểm chứng bằng `rollback-drill`: `v0`, smoke `3/3`, khôi phục state). Ở vòng cải tiến mới (trên bản sao sạch), rút gọn/tách rõ phạm vi của câu chỉ dẫn để chỉ áp dụng cho `chunk` mà không gây hồi quy cho `paginate` (đặc biệt bài `protected`), rồi khóa và đo lại theo cặp trên `val` và tập kiểm tra độc lập. |
