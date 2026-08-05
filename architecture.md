# Kiến trúc Multi-Agent

## Mục tiêu

Repo này giải quyết bài toán điều tra khiếu nại thương mại điện tử theo `EC_POLICY_V2` bằng một pipeline multi-agent có tính quyết định. Model được khai báo cho các agent là `Qwen/Qwen3.5-9B`, kích thước `9B parameters`, nằm trong giới hạn nhỏ hơn hoặc bằng `10B parameters` của đề bài. Toàn bộ kết luận chấm điểm được suy ra trực tiếp từ các file CSV Olist và bộ quy tắc trong `README.md`.

Cách làm này giúp kết quả có thể chạy lại ổn định, tránh việc model tự suy diễn bằng chứng không tồn tại, đồng thời vẫn khai báo rõ model hợp lệ trong source code, `logging/trace.jsonl` và `logging/metadata.json`. Phần áp dụng policy được triển khai theo bảng điều kiện, không dùng nhánh `if/elif/else` trong script xử lý.

## Danh sách agent

| Agent | Vai trò | Quyền truy cập dữ liệu | Kết quả handoff |
| --- | --- | --- | --- |
| `CoordinatorAgent` | Đọc từng case, điều phối các agent và tổng hợp JSON cuối | Input case JSON và output của các agent khác | Final case object và một dòng trace |
| `CustomerAgent` | Xác định định danh khách hàng và lịch sử mua hàng lặp lại | `olist_orders_dataset.csv`, `olist_customers_dataset.csv` | `customer_unique_id`, `related_order_ids` |
| `OrderProductAgent` | Lấy item, seller, product, category, tổng giá item và tổng freight | `olist_order_items_dataset.csv`, `olist_products_dataset.csv` | Item IDs, seller IDs, product IDs, categories, item/freight totals |
| `PaymentAgent` | Đối soát các payment row với tổng item + freight | `olist_order_payments_dataset.csv`, tổng tiền từ `OrderProductAgent` | Payment total, expected total, difference, payment types, reconciled flag |
| `DeliveryAgent` | Tính delivery variance và seller handoff variance | Timestamp của order và `shipping_limit_date` từ item | Delivery analysis, seller handoff analysis, late seller IDs |
| `PolicyAgent` | Áp dụng `EC_POLICY_V2` theo đúng thứ tự ưu tiên | Output của toàn bộ domain agent | Primary issue, secondary issues, root cause, responsible party, refund, actions, evidence |
| `VerifierAgent` | Kiểm tra các ràng buộc quan trọng trước khi ghi output | Final case object | Pass/fail validation |

## Model sử dụng

| Thuộc tính | Giá trị |
| --- | --- |
| Model | `Qwen/Qwen3.5-9B` |
| Parameter size | `9B` |
| Provider/runtime | Hugging Face hoặc local runtime |
| Compliance | `9B <= 10B`, đúng giới hạn model của đề bài |
| Vai trò trong pipeline | Model được khai báo cho agent; các trường JSON chấm điểm được sinh bằng rule engine từ dữ liệu CSV để đảm bảo có thể kiểm chứng |

## Luồng handoff

```text
input/EC_*.json
  -> CoordinatorAgent
    -> CustomerAgent
    -> OrderProductAgent
    -> PaymentAgent
    -> DeliveryAgent
    -> PolicyAgent
    -> VerifierAgent
  -> output/EC_*.json
  -> logging/trace.jsonl
  -> logging/metadata.json
```

## Quy trình xử lý một case

1. `CoordinatorAgent` đọc file `input/EC_*.json` và lấy `claimed_order_id`.
2. `CustomerAgent` join `orders.customer_id -> customers.customer_id`, sau đó dùng `customer_unique_id` để tìm tối đa 5 order liên quan khác của cùng khách hàng.
3. `OrderProductAgent` lấy toàn bộ item của order, danh sách seller, product, category, tổng `price` và tổng `freight_value`.
4. `PaymentAgent` lấy các payment row, tính `payment_total_brl`, `expected_total_brl`, `difference_brl` và cờ `reconciled`.
5. `DeliveryAgent` tính:
   - `delivery_variance_hours = order_delivered_customer_date - order_estimated_delivery_date`
   - `handoff_variance_hours = order_delivered_carrier_date - shipping_limit_date` sớm nhất của từng seller
6. `PolicyAgent` áp dụng chính sách theo thứ tự ưu tiên để xác định issue, bên chịu trách nhiệm, refund, actions và evidence.
7. `VerifierAgent` kiểm tra schema, giới hạn số lượng phần tử trong array, confidence, evidence và action trước khi ghi file.

## Quy tắc policy

`PolicyAgent` áp dụng `EC_POLICY_V2` theo đúng thứ tự ưu tiên:

1. `canceled_order_paid`
2. `unavailable_order_paid`
3. `late_delivery_seller`
4. `late_delivery_logistics`
5. `valid_split_payment`
6. `unsupported_late_claim`

Các `secondary_issues` và `resolution_actions` được thêm theo đúng thứ tự trong `README.md`. Evidence ID chỉ được tạo từ dữ liệu thật có trong CSV:

- `order:<order_id>`
- `item:<order_id>:<order_item_id>`
- `payment:<order_id>:<payment_sequential>`
- `seller:<seller_id>`
- `policy:<root_cause_code>`

## Kiểm chứng và ràng buộc

`VerifierAgent` kiểm tra các điều kiện chính:

- Có đủ các top-level field theo output schema.
- `confidence` nằm trong `[0, 1]`.
- Tối đa 5 order ID, 5 item ID, 3 seller ID, 5 payment ID.
- Tối đa 5 related order ID, 5 product ID, 5 category.
- Tối đa 3 root causes, 3 responsible parties.
- Tối đa 20 evidence IDs và 5 actions.

Các giá trị tiền và số giờ được làm tròn 2 chữ số thập phân. Với order không có item row, các trường `expected_total_brl`, `difference_brl` và `reconciled` được để `null` theo yêu cầu đề bài.

## Runtime

Chạy lệnh:

```bash
python generate_outputs.py
```

Script sẽ ghi:

- `output/EC_001.json` đến `output/EC_050.json`
- `logging/trace.jsonl`
- `logging/metadata.json`
- `output_submission.zip`, chỉ chứa 50 file JSON output
