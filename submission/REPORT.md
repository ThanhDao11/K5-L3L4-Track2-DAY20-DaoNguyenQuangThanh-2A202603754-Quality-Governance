# Báo cáo công bố orders

Trả lời năm câu R7 bằng kết quả của chính lần chạy đã nộp. Mỗi câu 3–6 câu văn, toàn báo cáo tối đa 2 trang. Nêu số đo hoặc ID, đường dẫn và cơ chế tạo kết quả.

Giữ các tiêu đề và viết câu trả lời ngay dưới dòng nguồn số liệu.

## R1 · Chất lượng và đối soát

Trên dữ liệu tích hợp, từng chiều có bao nhiêu đơn vị lỗi và action nào được áp dụng? Rule nào dùng `WARN` thay cho `HOLD`, và điều gì xảy ra nếu đổi mức? Vì sao Gold so theo nhóm? Dẫn chênh lệch O-1042.

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Trên dữ liệu tích hợp (`results/quality.json` khóa `integration`, `results/integration.json`), số đơn vị lỗi và action gồm: Q01 32/4.054 (`HOLD`), Q02 8/2.000 (`HOLD`), Q03 9/4.252 (`QUARANTINE`), Q04 27/4.252 (`QUARANTINE`), Q05 162/4.090 (`WARN`) và Q06 60/4.252 (`PASS`, đạt 98,59%, còn `late_receipt_notice: WARN` là thông báo riêng). Q05 và Q06 cấu hình action khi trượt ngưỡng là `WARN` thay cho `HOLD`; nếu đổi sang `HOLD`, Q05 sẽ yêu cầu `HOLD` khi phát hiện khóa trùng trong scope kiểm tra kể cả khi Silver có thể xử lý 150 replay (lô tích hợp vẫn đạt `silver_decision: PUBLISH` với 1.630 dòng, 358.429.000 VND qua 42 nhóm), còn lô hiện tại vẫn vượt qua Q06 vì đạt ngưỡng. Cổng Gold (`reconcile`) đối soát theo từng nhóm `(cutoff_utc, order_date_utc, region, currency)` qua `compare_groups` để bắt lỗi lệch cutoff, thiếu/dư nhóm và ngăn chênh lệch ngược chiều giữa các vùng tự triệt tiêu nhau. Tại `results/gate.json` (`hold.order_diffs`), đơn `O-1042` lệch từ `240.000 VND` (Silver) lên `480.000 VND` (ứng viên Gold), khiến nhóm `NORTH/VND` lệch tổng (460.000 vs 700.000 VND) nên cổng trả `HOLD` (`GROUP_MISMATCH`) và giữ nguyên con trỏ `gold-prev`.

## R2 · Nguồn đối chứng

Chỉ ra một đơn cụ thể bị Q01 bắt nhưng qua Q04. Vì sao validity chưa đủ để bảo đảm accuracy và hệ thật cần nguồn đối chứng gì?

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Tại `results/quarantine.jsonl`, bản ghi `orders:0:816` (`raw_ref: order_events.jsonl#L817`) bị Q01 cách ly với mã `ACCURACY_MISMATCH` cho đơn `O-00141` (`source_seq = 2`). Ở `data/integration/order_events.jsonl#L817`, đơn này có `amount_vnd = 261500` (số nguyên không âm) và `status = paid` (thuộc miền hợp lệ) nên hoàn toàn vượt qua Q04, nhưng khi Q01 thực hiện `LEFT JOIN` với `data/integration/payments_ledger.csv` theo `(order_id, source_seq)` thì số tiền thực thu chỉ là `261000` VND (lệch 500 VND). Điều này cho thấy validity chỉ kiểm tra hình thức nội tại (kiểu dữ liệu, miền giá trị) chứ không xác minh được tính đúng đắn so với thực tế nghiệp vụ. Vì vậy, hệ thống sản xuất cần đối chứng chéo với các nguồn sự thật độc lập (system of record) như sổ cái thanh toán (payment ledger), sao kê cổng thanh toán/ngân hàng hoặc chứng từ kế toán để bảo đảm accuracy.

## R3 · Hợp đồng và RACI

Giải thích ba kết quả bằng reason trong JUnit. Đề xuất version, thời gian giữ song song hai cột và người duyệt khi đổi `status` sang `order_status`. Ghi một dòng RACI từ ownership, có đúng một A. Nếu làm S2, đối chiếu với datacontract-cli.

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

Trong `results/ci/results.xml` và `results/ci/summary.json`, `classify_changes` ghi nhận đổi `status` sang `order_status` là hai thay đổi `BREAKING` (`REMOVE status`, `ADD order_status` bắt buộc), nên `minor_rename` bị `BLOCK` (`BREAKING_REQUIRES_MAJOR`, `fixture_check: SKIPPED`) do chưa tăng major, `major_unapproved` bị `BLOCK` (`MISSING_CONSUMER_APPROVAL`, `SKIPPED`) do thiếu phê duyệt consumer khớp version và digest, còn `major_approved` đạt `PASS` (`MIGRATION_VERIFIED`, `fixture_check: PASS`) khi đủ phê duyệt, khớp migration và vượt kiểm fixture. Khi triển khai đổi tên cột này, cần tăng hợp đồng lên bản major `2.0.0`, giữ song song hai cột `status` và `order_status` trong khoảng chuyển đổi đề xuất 14–30 ngày (expand-and-contract) để các hệ thống hạ nguồn chuyển đổi an toàn, và yêu cầu phê duyệt từ `orders_owner` cùng đủ ba consumer bắt buộc (`revenue_dashboard`, `cancel_training_set`, `orders_agent`). Dòng RACI trích từ `contracts/ownership.yaml` (đúng một `A`): **A:** `orders_owner` | **R:** `orders_steward`, `platform_custodian` | **C:** `privacy_officer`, `revenue_dashboard`, `cancel_training_set`, `orders_agent`.

## R4 · Lineage và độ phủ

Nêu run ID thật của `normalize_orders` và đường tới `serving.orders_agent/order_status`. Coverage 2/3 cho phép kết luận gì về view và cần sự kiện nào để xác nhận?

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Tại `results/lineage/deck/events.jsonl`, job `normalize_orders` có run ID thật là `7924f02e-8cad-5692-bb04-7b3993fccb16` (đọc `bronze.order_events` phiên bản `delta:14` và ghi `silver.orders`). Đường tác động từ nguồn tới view là `source.orders/status` → `bronze.order_events/after.status` → `silver.orders/status` → `serving.orders_agent/order_status`. Với độ phủ `2/3` ở `results/lineage/deck/impact.json` (chỉ quan sát được hai cạnh từ Bronze → Silver → Serving, thiếu cạnh `source.orders/status` → `bronze.order_events/after.status`), `trace_impact` chỉ có thể kết luận tác động từ `source.orders/status` tới `serving.orders_agent/order_status` là `POSSIBLE_IMPACT` (chỉ xác nhận `CONFIRMED_IMPACT` khi tính từ `bronze.order_events/after.status`). Để xác nhận chắc chắn, cần bổ sung cặp sự kiện OpenLineage `START` và `COMPLETE` của bước ingest kèm facet `columnLineage` ánh xạ `source.orders/status` → `bronze.order_events/after.status`, giúp nâng độ phủ lên `3/3` và chuyển `serving.orders_agent/order_status` sang `CONFIRMED_IMPACT` như ở `results/lineage/full/impact.json`.

## R5 · Quyền đọc và lưu giữ

Đối chiếu một allow và một deny theo request ID. Nêu một ca detector báo nhầm hoặc bỏ sót, hoặc ghi rõ kết quả quan sát nếu không có lỗi. Nhãn hợp đồng bảo vệ gì khi detector bỏ sót? Dựa trên Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP, trường nào cần bảo vệ, view đáp ứng đến đâu và đề xuất giữ quarantine bao lâu? Dẫn điều khoản theo [LEGAL_NOTES](../docs/LEGAL_NOTES.md).

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

Tại `results/audit.jsonl` và `results/access.json`, yêu cầu `req-01` (`agent_north` đọc `orders_agent` vùng `NORTH`) được `ALLOW` (`ALLOW_REGION`), thực thi `1` truy vấn SQL và trả `1` hàng (`O-1042`, `masked_email: n***@orders.invalid`, `delivery_note` có span điện thoại được thay bằng `[PHONE]`); ngược lại, `req-03` (`agent_north` yêu cầu vùng `SOUTH`) bị `DENY` (`REGION_DENIED`), trả `[]` với `0` truy vấn SQL. Trên tập kiểm thử tại `results/pii.json`, detector đạt `precision = 1.0`, `recall = 1.0` (`tp = 78`, `fp = 0`, `fn = 0`, `errors = []`) nên không ghi nhận ca báo nhầm hay bỏ sót nào. Khi detector bỏ sót (ví dụ họ tên hoặc chuỗi sai định dạng), nhãn trong hợp đồng (`contracts/customers.odcs.yaml`) vẫn bảo vệ dữ liệu nhờ phân loại tường minh theo ý nghĩa cột (`restricted` cho `full_name`, `email`, `phone`, `national_id`; `internal` cho `customer_id`), làm căn cứ khóa projection và phạm vi truy cập ở tầng view/PEP. Theo Luật 91/2025/QH15 (Điều 2 khoản 1) và Nghị định 356/2025/NĐ-CP (Điều 3 khoản 1, 7, 11), các trường `full_name`, `phone`, `national_id`, `email` và `customer_id` đều cần bảo vệ; view `serving.orders_agent` đáp ứng nguyên tắc giới hạn phạm vi và bảo vệ dữ liệu (Luật 91 Điều 3 khoản 2–4) nhờ lọc vùng, bỏ cột định danh trực tiếp, che email và thay token trong ghi chú, nhưng chưa đạt khử nhận dạng tuyệt đối (Luật 91 Điều 2 khoản 11) vì `order_id` và `masked_email` vẫn có thể liên kết chéo với nguồn khác. Căn cứ Luật 91 (Điều 3 khoản 4, Điều 14 khoản 1, 3) và Nghị định 356 (Điều 9 khoản 2 điểm b–c), đề xuất vận hành của bài là lưu `results/quarantine.jsonl` tối đa 30 ngày phục vụ đối soát và phát lại, xóa sớm hơn khi hoàn thành mục đích và chỉ giữ quá hạn nếu có legal hold ghi rõ lý do cùng người phê duyệt.
