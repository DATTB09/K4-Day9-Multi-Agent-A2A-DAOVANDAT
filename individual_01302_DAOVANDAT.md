# Member Role Report — Day 9: Multi Agent A2A

> Báo cáo cá nhân cho Lab Day 9 – Multi-Agent A2A.

---

# 1. Thông tin cá nhân

| Thông tin | Nội dung |
|-----------|----------|
| Họ và tên | Đào Văn Đạt |
| MSSV | [2A202601302] |
| Khóa/Lớp | K4 |
| Vai trò chính | Multi-Agent Developer |
| Ngày hoàn thành | 2026-08-05 |

---

# 2. Vai trò và phạm vi công việc

## Phần việc sở hữu

| Module/deliverable | File/hàm phụ trách | Input nhận vào | Output bàn giao | Trạng thái |
|--------------------|-------------------|---------------|-----------------|-----------|
| Multi-Agent Pipeline | generate_outputs.py | EC_xxx.json + Olist Dataset | output/EC_xxx.json | Hoàn thành |
| Case Validation | generate_outputs.py | Agent State | Valid JSON Output | Hoàn thành |
| Output Generation | generate_outputs.py | Final State | output/, metadata.json, trace.jsonl | Hoàn thành |

Tôi chịu trách nhiệm xây dựng pipeline xử lý chính của hệ thống Multi-Agent. Phần việc bao gồm đọc dữ liệu đầu vào, truy xuất dữ liệu từ bộ dữ liệu Olist, điều phối các Agent, tổng hợp kết quả, kiểm tra tính hợp lệ của output và sinh các artifact cuối cùng theo đúng schema của đề bài.

---

## Việc hỗ trợ ngoài phạm vi chính

| Hoạt động | Thành viên/module được hỗ trợ | Kết quả |
|-----------|------------------------------|---------|
| Tích hợp | Architecture | Hoàn thiện sơ đồ Multi-Agent |
| Kiểm thử | Output Validation | Kiểm tra toàn bộ 50 test cases |
| Tài liệu | architecture.md | Mô tả kiến trúc hệ thống |

---

# 3. Kết quả theo vai trò

| Nhiệm vụ đã thực hiện | File/hàm/artifact liên quan | Kết quả bàn giao | Cách xác minh |
|----------------------|----------------------------|-----------------|--------------|
| Xây dựng pipeline Multi-Agent | generate_outputs.py | Sinh output đúng schema | python generate_outputs.py |
| Sinh output | output/ | 50 JSON | Kiểm tra thư mục output |
| Sinh trace | trace.jsonl | Thành công | Kiểm tra file |
| Sinh metadata | metadata.json | Thành công | Kiểm tra file |

Output của hệ thống gồm:

- output/EC_001.json
- ...
- output/EC_050.json
- trace.jsonl
- metadata.json

---

# 4. Giải thích phần kỹ thuật đã thực hiện

## Vấn đề cần giải quyết

Bài toán yêu cầu phân tích các khiếu nại của khách hàng dựa trên bộ dữ liệu Olist và sinh đầu ra theo schema quy định trong README. Hệ thống phải đảm bảo không suy diễn thông tin ngoài dữ liệu nguồn, chỉ sử dụng các evidence hợp lệ và tuân thủ giới hạn số lượng entity.

---

## Cách triển khai

Hệ thống được thiết kế theo mô hình Multi-Agent.

Coordinator Agent tiếp nhận một case đầu vào và điều phối toàn bộ quá trình xử lý.

Customer Agent truy xuất thông tin khách hàng.

Order & Product Agent truy xuất đơn hàng, sản phẩm và người bán.

Payment Agent phân tích lịch sử thanh toán.

Delivery Agent phân tích trạng thái giao hàng và thời gian giao nhận.

Policy Agent xác định nguyên nhân chính, nguyên nhân phụ, bên chịu trách nhiệm và đề xuất hướng xử lý.

Verifier Agent kiểm tra schema, confidence, evidence, giới hạn entity và tính hợp lệ của output trước khi ghi ra file.

Pipeline hoạt động tuần tự và mỗi Agent chỉ xử lý đúng nghiệp vụ của mình trước khi bàn giao trạng thái cho Agent tiếp theo.

---

## Input, output và contract

| Thành phần | Mô tả |
|------------|------|
| Input | EC_xxx.json và bộ dữ liệu Olist |
| Output | EC_xxx.json theo schema |
| Module phụ thuộc | Data Loader |
| Module sử dụng output | Output Writer |
| Điều kiện lỗi cần xử lý | Thiếu dữ liệu, evidence không hợp lệ, vượt giới hạn entity |

---

## Cách xác minh

```bash
python generate_outputs.py
```

Kết quả mong đợi

- Sinh đủ 50 output JSON.
- Sinh trace.jsonl.
- Sinh metadata.json.
- Không phát sinh lỗi schema.

Kết quả thực tế

Pipeline sinh đầy đủ các artifact theo yêu cầu.

Artifact

- output/
- trace.jsonl
- metadata.json

---

# 5. Một quyết định kỹ thuật quan trọng

**Bối cảnh**

Hệ thống cần lựa chọn giữa việc xử lý toàn bộ trong một module duy nhất hoặc chia thành nhiều Agent chuyên biệt.

**Các phương án đã cân nhắc**

- Một module xử lý toàn bộ pipeline.
- Multi-Agent theo từng miền nghiệp vụ.

**Phương án đã chọn**

Thiết kế Multi-Agent.

**Lý do**

Thiết kế này giúp tách biệt từng nghiệp vụ như khách hàng, đơn hàng, thanh toán, giao vận và chính sách xử lý. Điều này giúp mã nguồn dễ bảo trì, dễ mở rộng và phù hợp với kiến trúc A2A của bài Lab.

**Bằng chứng quyết định phù hợp**

Pipeline sinh thành công toàn bộ output theo schema và dễ dàng kiểm tra từng bước xử lý của từng Agent.

---

# 6. Một lỗi hoặc blocker đã xử lý

**Triệu chứng**

Một số case sinh nhiều evidence và entity vượt quá giới hạn của README.

**Nguyên nhân gốc**

Các bản ghi từ Olist có nhiều seller, payment hoặc item liên quan đến cùng một đơn hàng.

**Cách xử lý**

Giới hạn số lượng entity theo yêu cầu của README, loại bỏ dữ liệu trùng lặp và chỉ giữ các evidence hợp lệ.

**Cách xác minh**

Chạy lại pipeline và kiểm tra toàn bộ output.

**Điều học được**

Việc kiểm tra schema ở bước cuối giúp giảm đáng kể lỗi khi sinh output.

---

# 7. Hiểu biết về luồng end-to-end

**Lưu ý:** Mẫu báo cáo hiện tại chứa các câu hỏi về Crossref, Vector Index và Evaluation Set, đây là nội dung của một bài Lab khác (RAG) chứ không phải Lab Multi-Agent A2A. :contentReference[oaicite:1]{index=1}

Đối với Lab Multi-Agent A2A, luồng end-to-end của hệ thống được hiểu như sau:

1. Đọc từng file EC_xxx.json từ thư mục input.
2. Coordinator Agent khởi tạo trạng thái xử lý.
3. Các Agent chuyên biệt lần lượt truy xuất dữ liệu Olist và phân tích theo từng miền nghiệp vụ.
4. Policy Agent tổng hợp kết quả để xác định nguyên nhân và phương án xử lý.
5. Verifier Agent kiểm tra schema và tính hợp lệ của output.
6. Hệ thống ghi output JSON, trace.jsonl và metadata.json.

---

# 8. Cam kết của thành viên

- [x] Nội dung báo cáo phản ánh đúng phần việc và mức hiểu của tôi.
- [x] Tôi có thể giải thích luồng end-to-end của hệ thống.
- [x] Các kết quả được kiểm chứng bằng việc chạy chương trình.
- [x] Báo cáo không chứa API Key hoặc thông tin bí mật.
- [x] Báo cáo được viết dựa trên phần việc tôi trực tiếp thực hiện.

---

**Họ và tên:** Đào Văn Đạt

**Ngày xác nhận:** 2026-08-05