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
- `inference_api.py`: Server FastAPI độc lập (để chạy trên VPS/PC/server riêng sau khi tải file `best_efficientnet_b7.pt` từ Colab).
- `requirements_ai.txt`: Thư viện cần cài khi chạy `inference_api.py`.

## Cách dùng nhanh trên Google Colab
1. Mở [Google Colab](https://colab.research.google.com/) → **Upload notebook** → chọn `model_ai_1.0.ipynb`.
2. Chọn **Runtime → Change runtime type → T4 GPU** (hoặc L4 / A100).
   - Trên **T4 (16 GB VRAM)**: giữ mặc định `IMG_SIZE = 384`, `BATCH_SIZE = 16`, `GRAD_ACCUM_STEPS = 2`.
   - Trên **L4 / A100**: có thể tăng lên `IMG_SIZE = 600` (độ phân giải gốc của EfficientNet-B7), `BATCH_SIZE = 8`, `GRAD_ACCUM_STEPS = 4`.
3. Chạy lần lượt các cell từ trên xuống (nếu Kaggle yêu cầu xác thực, upload file `kaggle.json` khi được hỏi).
4. Khi chạy tới cell cuối cùng, Colab sẽ in ra URL dạng:
   ```text
   https://xxxx-xxxx.trycloudflare.com/predict
   ```
5. Mở website **Shop_2.0** → menu bên trái → **Quản lý Shop (Admin)** → bật **AI Gợi ý đồ từ hình ảnh** → dán URL `/predict` vào ô **Link API model AI thị giác máy tính** → **Lưu cài đặt**.

## Chạy server độc lập (ngoài Colab)
```bash
pip install -r model_ai_1.0/requirements_ai.txt
MODEL_PATH=/duong/dan/best_efficientnet_b7.pt uvicorn inference_api:app --app-dir model_ai_1.0 --host 0.0.0.0 --port 8000
```

> Lưu ý: Endpoint `/health` dùng để kiểm tra trạng thái server và thông số model.
> Nếu muốn bảo vệ endpoint bằng API key, đặt biến môi trường `AI_API_KEY` ở server (cần thêm header `X-API-Key` tương ứng trong `app.py`).
