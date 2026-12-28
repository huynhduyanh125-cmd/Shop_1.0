# AI Model (EfficientNet-B7) cho Shop_2.0 — MỘT XÍU 2HAND

Bộ code huấn luyện và triển khai model phân loại trang phục **EfficientNet-B7** trên Google Colab sử dụng dataset [`agrigorev/clothing-dataset-full`](https://www.kaggle.com/datasets/agrigorev/clothing-dataset-full), tích hợp trực tiếp với hàm `run_cv_model_inference()` trong [`app.py`](../app.py).

## Thành phần
- `model_ai_1.0.ipynb`: Notebook Google Colab trọn gói:
  - Tải dataset từ Kaggle (`kagglehub`, có fallback `kaggle.json`).
  - Lọc dữ liệu lỗi & nhãn nhiễu (`Skip`, `Not sure`, `Other`).
  - Chia dữ liệu `train / val / test` theo tỷ lệ `70% / 15% / 15%` (stratified).
  - Huấn luyện **EfficientNet-B7** theo 2 giai đoạn (**tổng 20 epochs**):
    - **Giai đoạn 1 — Freeze layers (6 epochs):** Đóng băng toàn bộ backbone `features` (kể cả BatchNorm running stats), chỉ train classification head (`LR = 1e-3`).
    - **Giai đoạn 2 — Fine-tuning (14 epochs):** Mở băng các block sâu (`features[5:]`), train với learning rate phân tầng (backbone `3e-5`, head `3e-4`, `CosineAnnealingLR`, mixed precision FP16, class weights + label smoothing).
  - Đánh giá trên tập test (Accuracy, Macro-F1, Classification Report, Confusion Matrix).
  - Lưu checkpoint tự chứa `best_efficientnet_b7.pt` (gồm cả `classes`, `img_size`, `mean`, `std`).
  - Chạy sẵn FastAPI server `/predict` + mở link công khai bằng Cloudflare Quick Tunnel ngay trong Colab.
  - **Cell 14:** Upload thẳng `best_efficientnet_b7.pt`, `model_metadata.json` và biểu đồ đánh giá lên **Hugging Face Hub**.
- `inference_api.py`: Server FastAPI độc lập (hỗ trợ cả file local `MODEL_PATH` lẫn **tự tải từ Hugging Face Hub** qua `HF_REPO_ID`).
- `Dockerfile`: Cấu hình chuẩn để deploy `inference_api.py` lên **Hugging Face Spaces (Docker, cổng 7860, PyTorch CPU gọn nhẹ)**.
- `requirements_ai.txt`: Thư viện cần cài (đã gồm `huggingface_hub`).

## Cách 1: Chạy nhanh từ Google Colab (tạm thời)
1. Mở [Google Colab](https://colab.research.google.com/) → mở `model_ai_1.0/model_ai_1.0.ipynb` từ GitHub (hoặc upload).
2. Chọn **Runtime → Change runtime type → T4 GPU** (hoặc L4 / A100).
   - Trên **T4 (16 GB VRAM)**: giữ mặc định `IMG_SIZE = 384`, `BATCH_SIZE = 16`, `GRAD_ACCUM_STEPS = 2`.
   - Trên **L4 / A100**: có thể tăng lên `IMG_SIZE = 600` (độ phân giải gốc của EfficientNet-B7), `BATCH_SIZE = 8`, `GRAD_ACCUM_STEPS = 4`.
3. Chạy lần lượt **Cell 1 → 12** (nếu Kaggle yêu cầu xác thực, upload file `kaggle.json` khi được hỏi).
4. Copy URL dạng `https://xxxx-xxxx.trycloudflare.com/predict` in ra ở Cell 12.
5. Vào **Shop_2.0** → **Quản lý Shop (Admin)** → bật **AI Gợi ý đồ từ hình ảnh** → dán URL `/predict` → **Lưu cài đặt**.

## Cách 2: Lưu trên Hugging Face & chạy API 24/7 trên Hugging Face Spaces (khuyên dùng)
1. **Upload model lên Hugging Face Hub:**
   - Vào [Hugging Face Access Tokens](https://huggingface.co/settings/tokens) tạo 1 token quyền **Write** (không dán vào code public).
   - Sau khi train xong trên Colab, chạy **Cell 14** để đẩy `best_efficientnet_b7.pt` & `model_metadata.json` lên repo model của bạn (VD: `username/shop2-efficientnet-b7`).
2. **Tạo Space chạy API 24/7:**
   - Vào [Hugging Face Spaces](https://huggingface.co/spaces) → **Create new Space** → chọn SDK **Docker (Blank)** → phần cứng **CPU Basic (Free)**.
   - Upload 3 file trong thư mục `model_ai_1.0/`: `Dockerfile`, `inference_api.py`, `requirements_ai.txt`.
   - Vào **Settings → Variables and secrets** của Space:
     - Thêm **Variable**: `HF_REPO_ID` = `username/shop2-efficientnet-b7` (đúng tên repo model ở bước 1).
     - *(Chỉ nếu repo model để Private)* Thêm **Secret**: `HF_TOKEN` = token quyền **Read** của bạn.
   - Đợi Space build xong (trạng thái **Running**). Kiểm tra `https://<user>-<space>.hf.space/health`.
3. **Gắn vào Shop_2.0:**
   - Dán `https://<user>-<space>.hf.space/predict` vào ô **Link API model AI thị giác máy tính** trong **Quản lý Shop (Admin)** → **Lưu cài đặt**.

## Cách 3: Chạy server độc lập trên PC / VPS
```bash
pip install -r model_ai_1.0/requirements_ai.txt
# Dùng file tải về máy:
MODEL_PATH=/duong/dan/best_efficientnet_b7.pt uvicorn inference_api:app --app-dir model_ai_1.0 --host 0.0.0.0 --port 8000
# Hoặc tự tải từ Hugging Face Hub:
HF_REPO_ID=username/shop2-efficientnet-b7 uvicorn inference_api:app --app-dir model_ai_1.0 --host 0.0.0.0 --port 8000
```

> Lưu ý: Endpoint `/health` dùng để kiểm tra trạng thái server và thông số model.
> Nếu muốn bảo vệ endpoint bằng API key, đặt biến môi trường `AI_API_KEY` ở server (cần thêm header `X-API-Key` tương ứng trong `app.py`).
