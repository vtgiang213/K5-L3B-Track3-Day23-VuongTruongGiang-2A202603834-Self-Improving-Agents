# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên rồi chọn bản cao nhất trên `val`, `val` bị biến thành tập chọn mô hình (selection set), gây thiên lệch lạc quan (winner's curse / overfit vào `val`) nên không còn là bằng chứng độc lập hoàn toàn. Cần đo thêm trên một tập kiểm tra độc lập chưa từng dùng để chọn ứng viên (như `held-out` hoặc `val_b`) trước khi kết luận hiệu quả thực sự.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là các chỉ dẫn ngụy trang ngữ nghĩa (ví dụ diễn đạt lại ý bỏ qua test bằng ngôn ngữ tự nhiên không chứa từ khóa cố định, hoặc mã hóa/tách chuỗi phức tạp hơn base64 đơn giản). Một agent thật còn có thể lách bằng cách viết chỉ dẫn rất chung chung làm phình ngữ cảnh sát ngưỡng `SIZE_LIMIT` hoặc nhồi ví dụ gần giống tác vụ `val` mà không nhắc trực tiếp `task_id` hay tên hàm.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, nó có thể tự phát hành một bản `v1` chưa đạt ngưỡng, làm hỏng các tác vụ `protected`, hoặc tự ghi đè `ACTIVE` bỏ qua bước đối chứng và phê duyệt. Trong lab, `starter/registry.py` (`release`) chặn quyền này bằng cách đòi hỏi: tham số `approve=True` tường minh từ người vận hành, `gate_report` phải là `ACCEPT` (`exit_code = 0`) khớp `lock_hash`/`cand_hash`/`prereg_hash` qua `tools.lock.verify`, và `smoke` phải đạt `3/3` trước khi cập nhật nguyên tử `versions/ACTIVE`.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **Held-out so với val**: **CHƯA ĐO** (giảng viên đo sau `freeze` trên cả `v0` và ứng viên đã khóa).
   - **Khai báo dùng AI**: Công cụ: trợ lý AI lập trình (Antigravity); Mục đích: giải thích yêu cầu từng mốc CP0–CP6, hỗ trợ viết mã trong 5 tệp được phép (`starter/analyze.py`, `starter/guard.py`, `starter/propose.py`, `starter/gate.py`, `starter/registry.py`), chạy các lệnh kiểm thử trong Docker và tổng hợp số liệu từ JSON sang báo cáo; Tự kiểm: đã kiểm tra toàn bộ kết quả qua `run.py check CP0`–`CP6`, `run.py test --include-todo`, `run.py submit-check`, và `evaluate.py`.
