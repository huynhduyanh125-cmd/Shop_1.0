FROM python:3.11-slim

# Hugging Face Spaces yêu cầu chạy bằng non-root user (UID 1000) và lắng nghe cổng 7860
RUN useradd -m -u 1000 user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/home/user/.cache/huggingface \
    PORT=7860

WORKDIR /app

# Cài PyTorch bản CPU gọn nhẹ trước để build nhanh & ít tốn dung lượng trên HF Spaces free CPU
COPY --chown=user requirements_ai.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu && \
    pip install --no-cache-dir -r requirements_ai.txt

COPY --chown=user inference_api.py .

USER user

EXPOSE 7860

CMD ["sh", "-c", "uvicorn inference_api:app --host 0.0.0.0 --port ${PORT:-7860}"]
