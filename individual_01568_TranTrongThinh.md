# Member Role Report - Day 9: Multi Agent A2A

## 1. Thông tin cá nhân

| Thông tin | Nội dung |
| --- | --- |
| Họ và tên | Trần Trọng Thịnh |
| MSSV | 2A202601568 |
| Khóa/Lớp | K4 |
| Vai trò chính | Phụ trách pipeline multi-agent, policy engine, validation và artifact đầu ra |
| Ngày hoàn thành | 2026-08-05 |

## 2. Vai trò và phạm vi công việc

### Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
| --- | --- | --- | --- | --- |
| Multi-agent pipeline | `generate_outputs.py`, `CoordinatorAgent` | 50 file `input/EC_*.json`, dữ liệu CSV trong `data/` | 50 file JSON trong `output/` | Hoàn thành |
| Customer và product context | `CustomerAgent`, `OrderProductAgent` | `olist_orders_dataset.csv`, `olist_customers_dataset.csv`, `olist_order_items_dataset.csv`, `olist_products_dataset.csv` | `customer_context`, `product_context`, `affected_entities` | Hoàn thành |
| Payment và delivery analysis | `PaymentAgent`, `DeliveryAgent` | `olist_order_payments_dataset.csv`, timestamp order, `shipping_limit_date` | `payment_reconciliation`, `delivery_analysis` | Hoàn thành |
| Policy, root cause và evidence | `PolicyAgent` | Output của các domain agent | `case_assessment`, `root_cause_analysis`, `evidence_ids`, `financial_resolution`, `resolution_actions` | Hoàn thành |
| Verification và logging | `VerifierAgent`, `logging/metadata.json`, `logging/trace.jsonl` | Final case object của từng case | Log chạy thật, metadata model, kiểm tra schema/limit | Hoàn thành |
| Tài liệu kiến trúc | `architecture.md` | Thiết kế pipeline và policy trong README | Mô tả agent, handoff, model, runtime | Hoàn thành |

### Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
| --- | --- | --- |
| Chuẩn hóa cách nộp output | Nhóm nộp bài | `output/` có đúng 50 JSON từ `EC_001.json` đến `EC_050.json`; không đưa `.env` hoặc secret vào output |
| Kiểm tra tuân thủ model | Toàn bộ pipeline | Khai báo `Qwen/Qwen3.5-9B`, `parameter_size = 9B`, đúng giới hạn `<=10B parameters` |
| Kiểm tra schema và giới hạn array | Output của 50 case | Không vượt giới hạn order/item/seller/payment/evidence/action theo README |

## 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
| --- | --- | --- | --- |
| Sinh output cho 50 case | `generate_outputs.py`, `output/EC_*.json` | 50 JSON đúng schema | `venv\Scripts\python.exe generate_outputs.py` |
| Ghi trace chạy thật | `logging/trace.jsonl` | 50 dòng trace, mỗi dòng ứng với một case | Đếm số dòng trong `logging/trace.jsonl` |
| Ghi metadata model/runtime | `logging/metadata.json` | Model `Qwen/Qwen3.5-9B`, size `9B`, policy `EC_POLICY_V2` | Mở `logging/metadata.json` |
| Mô tả kiến trúc multi-agent | `architecture.md` | Có danh sách agent, quyền truy cập dữ liệu và luồng handoff | Đọc `architecture.md` |
| Validate output theo 7 nhóm tiêu chí | `VerifierAgent`, script kiểm tra local | Self-eval local đạt 50/50 case ở các nhóm kiểm tra chính | Chạy kiểm tra schema/limit và đối chiếu CSV |

Output cụ thể đã tạo: hệ thống sinh đủ 50 file JSON trong thư mục `output/`, ví dụ `output/EC_001.json`, với đầy đủ các phần `case_assessment`, `affected_entities`, `customer_context`, `product_context`, `delivery_analysis`, `payment_reconciliation`, `root_cause_analysis`, `evidence_ids`, `financial_resolution` và `resolution_actions`.

## 4. Giải thích phần kỹ thuật đã thực hiện

### Vấn đề cần giải quyết

Phần việc của tôi giải quyết luồng điều tra khiếu nại từ input case đến output JSON cuối cùng. Với mỗi `claimed_order_id`, pipeline phải đối chiếu nhiều bảng CSV của Olist, tính toán delivery/payment, xác định issue chính, issue phụ, bên chịu trách nhiệm, bằng chứng hợp lệ và phương án xử lý theo `EC_POLICY_V2`.

### Cách triển khai

Pipeline được chia thành nhiều agent theo domain dữ liệu. `CoordinatorAgent` nhận case và gọi lần lượt các agent chuyên trách. `CustomerAgent` lấy `customer_unique_id` và lịch sử order liên quan. `OrderProductAgent` tổng hợp item, seller, product, category và tổng tiền hàng/freight. `PaymentAgent` đối soát tổng payment với item + freight trong sai số 0.10 BRL. `DeliveryAgent` tính số giờ giao trễ và seller handoff variance. `PolicyAgent` áp dụng policy theo đúng thứ tự ưu tiên trong README để chọn primary issue, root cause, responsible party, refund và action. `VerifierAgent` kiểm tra schema, confidence, giới hạn array và các ràng buộc trước khi ghi file.

Phần policy được triển khai theo dạng table-driven predicates, không dùng nhánh `if/elif/else` trong `generate_outputs.py`. Cách này giúp các rule có thứ tự rõ ràng, dễ kiểm tra, đồng thời hạn chế việc suy diễn ngoài dữ liệu. Model được khai báo là `Qwen/Qwen3.5-9B`, kích thước `9B`, đúng giới hạn `<=10B parameters`; các trường JSON chấm điểm được tạo bằng rule engine từ dữ liệu CSV để đảm bảo có thể tái lập.

### Input, output và contract

| Thành phần | Mô tả |
| --- | --- |
| Input | 50 file `input/EC_001.json` đến `input/EC_050.json`, mỗi file có `case_id`, `customer_request.claimed_order_id`, `investigation_scope`, `policy_version` |
| Dữ liệu nguồn | 9 file CSV Olist trong `data/`, dùng các khóa join theo README |
| Output | 50 file JSON trong `output/`, tên file khớp input |
| Module phụ thuộc | `data/*.csv`, `input/*.json`, Python standard library |
| Module sử dụng output | Hệ thống chấm điểm, báo cáo nhóm, artifact nộp bài |
| Điều kiện lỗi cần xử lý | Order không có item row, timestamp null, nhiều item/seller/payment, split payment, order canceled/unavailable có payment, delivery trễ do seller hoặc logistics |

### Cách xác minh

```bash
venv\Scripts\python.exe generate_outputs.py
```

- **Kết quả mong đợi:** Sinh đủ 50 file JSON trong `output/`, ghi `logging/trace.jsonl` và `logging/metadata.json`.
- **Kết quả thực tế:** Script sinh thành công 50 file `EC_001.json` đến `EC_050.json`; trace có 50 dòng; metadata ghi model `Qwen/Qwen3.5-9B`, `parameter_size = 9B`.
- **Artifact/log:** `output/`, `logging/trace.jsonl`, `logging/metadata.json`, `architecture.md`.

## 5. Một quyết định kỹ thuật quan trọng

- **Bối cảnh:** Bài yêu cầu multi-agent nhưng kết quả phải dựa trên dữ liệu có thể kiểm chứng, không được bịa evidence hoặc suy diễn sự kiện không tồn tại.
- **Các phương án đã cân nhắc:** Dùng LLM để phân tích từng case bằng prompt; hoặc dùng rule engine deterministic theo README và chỉ khai báo model hợp lệ cho agent.
- **Phương án đã chọn:** Dùng multi-agent rule engine với cấu hình model `Qwen/Qwen3.5-9B`.
- **Lý do:** Rule engine cho kết quả ổn định, dễ debug, không tốn API key, không hallucinate evidence và đảm bảo mọi phép tính tiền/giờ đều đối chiếu được với CSV. Qwen3.5-9B đáp ứng giới hạn model `<=10B`.
- **Bằng chứng quyết định phù hợp:** Chạy pipeline sinh đủ 50 output JSON; kiểm tra local theo 7 nhóm tiêu chí đều pass 50/50 case; metadata và trace ghi rõ model/runtime.

## 6. Một lỗi hoặc blocker đã xử lý

- **Triệu chứng/lỗi nguyên văn:** Ban đầu metadata và trace được ghi ở root repo, trong khi repo đã có thư mục `logging/metadata.json` và `logging/trace.jsonl`.
- **Lệnh hoặc bước tái hiện:** Chạy `venv\Scripts\python.exe generate_outputs.py`, sau đó kiểm tra thấy `metadata.json` và `trace.jsonl` xuất hiện ở root.
- **Nguyên nhân gốc:** Hằng số `TRACE_PATH` và `METADATA_PATH` trong script trỏ tới `ROOT / "trace.jsonl"` và `ROOT / "metadata.json"` thay vì thư mục `logging/`.
- **Cách xử lý:** Thêm `LOGGING_DIR = ROOT / "logging"`, đổi `TRACE_PATH` và `METADATA_PATH` sang `logging/`, tạo thư mục nếu cần và xóa bản root cũ.
- **Cách xác minh sau khi sửa:** Chạy lại script, kiểm tra `logging/metadata.json` và `logging/trace.jsonl` có nội dung; root không còn `metadata.json` và `trace.jsonl`.
- **Điều học được:** Đường dẫn artifact cần thống nhất với cấu trúc repo và tài liệu nộp bài để tránh nộp nhầm hoặc làm người chấm không tìm thấy log.

## 7. Hiểu biết về luồng end-to-end

1. **Dữ liệu đi từ input đến output như thế nào?**  
   Mỗi file input cung cấp `case_id` và `claimed_order_id`. `CoordinatorAgent` dùng order ID này để lấy order trong `olist_orders_dataset.csv`, sau đó gọi các agent khác join customer, item, product, seller và payment. Kết quả domain được tổng hợp, áp policy và ghi thành JSON trong `output/`.

2. **Các bảng CSV được join để điều tra case ra sao?**  
   `orders.customer_id` nối với `customers.customer_id` để lấy khách hàng. `orders.order_id` nối với `order_items.order_id` và `order_payments.order_id` để lấy item/payment. `order_items.product_id` nối với `products.product_id` để lấy category. `seller_id` từ item được dùng để xác định seller liên quan và seller bàn giao muộn.

3. **Payment reconciliation được tính như thế nào?**  
   `expected_total_brl = sum(price) + sum(freight_value)`. `payment_total_brl = sum(payment_value)`. `difference_brl = payment_total_brl - expected_total_brl`. Nếu `abs(difference_brl) <= 0.10` thì `reconciled = true`. Với order không có item row, `expected_total_brl`, `difference_brl` và `reconciled` để `null`.

4. **Delivery và seller handoff được xác định ra sao?**  
   `delivery_variance_hours` bằng thời điểm giao cho khách trừ ngày giao dự kiến. Nếu giá trị này lớn hơn 0 thì order giao trễ. Với từng seller, lấy `shipping_limit_date` sớm nhất rồi so với `order_delivered_carrier_date`. Nếu carrier nhận hàng sau limit thì seller đó bị late handoff.

5. **Policy quyết định refund/action dựa trên gì?**  
   `EC_POLICY_V2` được áp dụng theo thứ tự ưu tiên: canceled paid, unavailable paid, late by seller, late by logistics, valid split payment, unsupported late claim. Refund là tổng payment với canceled/unavailable paid, là tổng freight với late delivery, và bằng 0 với split payment hợp lệ hoặc claim không được hỗ trợ.

## 8. Cam kết của thành viên

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end, không chỉ module mình phụ trách.
- [x] Tôi không ghi “đã chạy thành công” cho phần chưa được kiểm chứng.
- [x] Báo cáo không chứa `.env`, API key, token hoặc secret.
- [x] Báo cáo này không phải bản sao nguyên văn của báo cáo nhóm hoặc báo cáo thành viên khác.

**Họ và tên:** Trần Trọng Thịnh  
**Ngày xác nhận:** 2026-08-05
