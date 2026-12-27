"""FastAPI inference server for Shop_2.0 (EfficientNet-B7 clothing classifier).

Matches the exact JSON contract expected by `run_cv_model_inference()` in app.py:
  POST /predict
    Request:  {"image_base64": "...", "categories": [...], "products": [{"id", "name", "category", "quantity"}]}
    Response: {"predicted_category": "...", "recommended_ids": [...], "labels": [...], "message": "..."}
"""

import base64
import io
import os
import re
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Tuple

import torch
import torch.nn as nn
from fastapi import FastAPI, Header, HTTPException
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from torchvision import models, transforms

# --- CẤU HÌNH ---
MODEL_PATH = os.environ.get("MODEL_PATH", "best_efficientnet_b7.pt")
HF_REPO_ID = os.environ.get("HF_REPO_ID", "").strip()  # VD: "username/shop2-efficientnet-b7"
HF_FILENAME = os.environ.get("HF_FILENAME", "best_efficientnet_b7.pt").strip()
HF_TOKEN = os.environ.get("HF_TOKEN", "").strip() or None  # Chỉ cần nếu repo Hugging Face để private
API_KEY = os.environ.get("AI_API_KEY", "").strip()  # Để trống nếu gọi trực tiếp từ app.py hiện tại
MAX_RECOMMENDATIONS = int(os.environ.get("MAX_RECOMMENDATIONS", "4"))
ENABLE_TTA = os.environ.get("ENABLE_TTA", "auto").strip().lower()  # auto | true | false
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# Ánh xạ nhãn tiếng Anh của dataset agrigorev/clothing-dataset-full sang nhóm Shop_2.0 & từ khóa tiếng Việt
CLASS_METADATA: Dict[str, Dict[str, Any]] = {
    "t-shirt": {
        "vi_name": "Áo thun",
        "shop_category": "Áo thun",
        "keywords": ["áo thun", "thun", "t-shirt", "tshirt", "tee", "phông", "áo phông"],
        "tags": ["áo thun", "t-shirt"],
    },
    "longsleeve": {
        "vi_name": "Áo tay dài",
        "shop_category": "Áo thun",
        "keywords": ["tay dài", "longsleeve", "sweater", "nỉ", "len", "áo thun"],
        "tags": ["áo tay dài", "longsleeve"],
    },
    "polo": {
        "vi_name": "Áo polo",
        "shop_category": "Áo thun",
        "keywords": ["polo", "có cổ", "áo thun"],
        "tags": ["áo polo", "cổ bẻ"],
    },
    "undershirt": {
        "vi_name": "Áo ba lỗ / áo lót",
        "shop_category": "Áo thun",
        "keywords": ["ba lỗ", "hai dây", "tank", "crop", "áo thun", "top"],
        "tags": ["áo ba lỗ", "tank top"],
    },
    "top": {
        "vi_name": "Áo kiểu",
        "shop_category": "Áo thun",
        "keywords": ["áo kiểu", "top", "crop", "cách điệu", "áo thun"],
        "tags": ["áo kiểu", "top"],
    },
    "body": {
        "vi_name": "Bodysuit",
        "shop_category": "Áo thun",
        "keywords": ["bodysuit", "body", "áo ôm"],
        "tags": ["bodysuit"],
    },
    "shirt": {
        "vi_name": "Áo sơ mi",
        "shop_category": "Áo sơ mi",
        "keywords": ["sơ mi", "shirt", "kẻ sọc", "oxford"],
        "tags": ["áo sơ mi", "shirt"],
    },
    "blouse": {
        "vi_name": "Áo blouse / kiểu sơ mi",
        "shop_category": "Áo sơ mi",
        "keywords": ["blouse", "sơ mi", "bánh bèo", "voan", "áo kiểu"],
        "tags": ["blouse", "áo sơ mi"],
    },
    "outwear": {
        "vi_name": "Áo khoác",
        "shop_category": "Áo khoác",
        "keywords": ["áo khoác", "khoác", "jacket", "coat", "jean", "cardigan", "gió", "bomber"],
        "tags": ["áo khoác", "outerwear"],
    },
    "blazer": {
        "vi_name": "Áo blazer / vest",
        "shop_category": "Áo khoác",
        "keywords": ["blazer", "vest", "áo khoác", "công sở"],
        "tags": ["blazer", "áo khoác"],
    },
    "hoodie": {
        "vi_name": "Áo hoodie",
        "shop_category": "Áo khoác",
        "keywords": ["hoodie", "mũ", "nỉ", "áo khoác", "zip"],
        "tags": ["hoodie", "áo nỉ"],
    },
    "pants": {
        "vi_name": "Quần dài",
        "shop_category": "Quần",
        "keywords": ["quần", "quần dài", "jean", "jeans", "kaki", "ống rộng", "tây", "baggy", "jogger"],
        "tags": ["quần dài", "pants"],
    },
    "shorts": {
        "vi_name": "Quần short",
        "shop_category": "Quần",
        "keywords": ["short", "shorts", "quần ngắn", "đùi", "quần"],
        "tags": ["quần short", "shorts"],
    },
    "dress": {
        "vi_name": "Đầm / váy liền",
        "shop_category": "Váy / Đầm",
        "keywords": ["đầm", "dress", "váy", "maxi", "babydoll", "váy liền"],
        "tags": ["đầm", "dress"],
    },
    "skirt": {
        "vi_name": "Chân váy",
        "shop_category": "Váy / Đầm",
        "keywords": ["chân váy", "váy", "skirt", "xếp ly", "chữ a", "midi"],
        "tags": ["chân váy", "skirt"],
    },
    "shoes": {
        "vi_name": "Giày / dép",
        "shop_category": "Giày / Dép",
        "keywords": ["giày", "dép", "sneaker", "boot", "sandal", "shoes"],
        "tags": ["giày", "phụ kiện"],
    },
    "hat": {
        "vi_name": "Mũ / nón",
        "shop_category": "Mũ / Nón",
        "keywords": ["mũ", "nón", "cap", "bucket", "beanie", "hat"],
        "tags": ["mũ", "nón", "phụ kiện"],
    },
}

COLOR_KEYWORDS: Dict[str, List[str]] = {
    "trắng": ["trắng", "kem", "white", "cream", "ivory"],
    "đen": ["đen", "black"],
    "xám": ["xám", "ghi", "grey", "gray"],
    "hồng": ["hồng", "pink", "pastel"],
    "đỏ": ["đỏ", "đô", "red", "burgundy"],
    "vàng / be": ["vàng", "be", "beige", "cam", "nâu", "yellow", "brown"],
    "xanh lá": ["xanh lá", "rêu", "mint", "green"],
    "xanh dương": ["xanh dương", "xanh", "navy", "denim", "jean", "blue"],
    "tím": ["tím", "purple", "lilac"],
}


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def build_efficientnet_b7(num_classes: int, head_hidden_dim: int = 512) -> nn.Module:
    """Khởi tạo kiến trúc EfficientNet-B7 khớp với notebook huấn luyện."""
    model = models.efficientnet_b7(weights=None)
    in_features = model.classifier[1].in_features
    model.classifier = nn.Sequential(
        nn.Dropout(p=0.4, inplace=True),
        nn.Linear(in_features, head_hidden_dim),
        nn.SiLU(inplace=True),
        nn.LayerNorm(head_hidden_dim),
        nn.Dropout(p=0.3),
        nn.Linear(head_hidden_dim, num_classes),
    )
    return model


def resolve_model_path(local_path: str) -> str:
    if os.path.isfile(local_path):
        return local_path
    if HF_REPO_ID:
        try:
            from huggingface_hub import hf_hub_download
        except ImportError as exc:
            raise RuntimeError(
                "Cần cài huggingface_hub để tải model từ Hugging Face (pip install huggingface_hub)."
            ) from exc
        downloaded = hf_hub_download(
            repo_id=HF_REPO_ID,
            filename=HF_FILENAME,
            repo_type="model",
            token=HF_TOKEN,
        )
        return downloaded
    raise FileNotFoundError(
        f"Không tìm thấy checkpoint model tại '{local_path}' và chưa đặt HF_REPO_ID. "
        "Hãy train model trên Google Colab rồi đặt biến môi trường MODEL_PATH hoặc HF_REPO_ID."
    )


def load_model_bundle(model_path: str) -> Dict[str, Any]:
    resolved_path = resolve_model_path(model_path)
    ckpt = torch.load(resolved_path, map_location=DEVICE, weights_only=False)
    classes: List[str] = ckpt["classes"]
    img_size: int = int(ckpt.get("img_size", 384))
    mean = ckpt.get("mean", [0.485, 0.456, 0.406])
    std = ckpt.get("std", [0.229, 0.224, 0.225])
    head_hidden_dim: int = int(ckpt.get("head_hidden_dim", 512))

    model = build_efficientnet_b7(num_classes=len(classes), head_hidden_dim=head_hidden_dim)
    model.load_state_dict(ckpt["model_state_dict"], strict=True)
    model.to(DEVICE)
    model.eval()

    eval_tf = transforms.Compose(
        [
            transforms.Resize((img_size, img_size)),
            transforms.ToTensor(),
            transforms.Normalize(mean=mean, std=std),
        ]
    )
    return {
        "model": model,
        "classes": classes,
        "img_size": img_size,
        "transform": eval_tf,
        "val_metrics": ckpt.get("best_metrics", {}),
    }


def detect_color_bucket(img: Image.Image) -> str:
    """Phát hiện tông màu trung tâm ảnh (bỏ viền nền) để hỗ trợ xếp hạng gợi ý."""
    w, h = img.size
    crop = img.crop((int(w * 0.18), int(h * 0.18), int(w * 0.82), int(h * 0.82)))
    small = crop.convert("RGB").resize((36, 36))
    pixels = list(small.getdata())
    n = len(pixels) or 1
    r = sum(p[0] for p in pixels) / n
    g = sum(p[1] for p in pixels) / n
    b = sum(p[2] for p in pixels) / n
    mx, mn = max(r, g, b), min(r, g, b)
    diff = mx - mn
    if mx >= 210 and diff < 28:
        return "trắng"
    if mx <= 68 and diff < 28:
        return "đen"
    if diff < 22:
        return "xám"
    if r >= g and r >= b:
        if b > g + 12:
            return "hồng" if mx > 160 else "tím"
        return "vàng / be" if g > 130 else "đỏ"
    if g >= r and g >= b:
        return "xanh lá"
    return "xanh dương" if b >= r + 10 else "tím"


def resolve_shop_category(raw_label: str, shop_categories: List[str]) -> str:
    """Khớp nhãn dự đoán tiếng Anh với danh sách categories hiện có trên Shop_2.0."""
    key = normalize_text(raw_label)
    meta = CLASS_METADATA.get(key, {})
    preferred = meta.get("shop_category", raw_label)
    keywords = meta.get("keywords", [key])

    if not shop_categories:
        return preferred

    # 1. Khớp chính xác tên ưu tiên
    norm_preferred = normalize_text(preferred)
    for cat in shop_categories:
        if normalize_text(cat) == norm_preferred:
            return cat

    # 2. Khớp theo từ khóa trong tên danh mục (hỗ trợ Admin tự thêm/đổi tên tab)
    for cat in shop_categories:
        cat_norm = normalize_text(cat)
        if any(kw in cat_norm for kw in keywords):
            return cat

    # 3. Nếu shop không có danh mục tương ứng (VD: Shoes/Hat), trả tên tiếng Việt dễ hiểu
    return meta.get("vi_name", preferred)


def recommend_products(
    top_preds: List[Tuple[str, float]],
    color_bucket: str,
    shop_categories: List[str],
    products: List["ProductItem"],
) -> Tuple[str, List[int], List[str], str]:
    in_stock = [p for p in products if int(p.quantity or 0) > 0]
    top_label, top_conf = top_preds[0]
    top_key = normalize_text(top_label)
    top_meta = CLASS_METADATA.get(top_key, {})
    top_vi = top_meta.get("vi_name", top_label)
    predicted_category = resolve_shop_category(top_label, shop_categories)

    # Xếp hạng sản phẩm còn hàng
    scored: List[Tuple[float, int]] = []
    for p in in_stock:
        score = 0.0
        cat_norm = normalize_text(p.category)
        name_norm = normalize_text(p.name)

        for rank, (lbl, prob) in enumerate(top_preds):
            if rank > 0 and prob < 0.12:
                continue
            resolved = resolve_shop_category(lbl, shop_categories)
            meta = CLASS_METADATA.get(normalize_text(lbl), {})
            kws = meta.get("keywords", [normalize_text(lbl)])
            rank_weight = 1.0 if rank == 0 else (0.5 if rank == 1 else 0.3)

            if cat_norm == normalize_text(resolved):
                score += 10.0 * rank_weight * (0.5 + prob)
            elif any(kw in cat_norm for kw in kws):
                score += 6.0 * rank_weight

            # Cộng điểm nếu tên sản phẩm chứa từ khóa chi tiết (hoodie, polo, jean, chân váy...)
            kw_hits = sum(1 for kw in kws if kw in name_norm)
            if kw_hits:
                score += min(4.5, kw_hits * 2.5) * rank_weight

        # Cộng điểm nhẹ nếu tên sản phẩm trùng tông màu ước lượng
        color_kws = COLOR_KEYWORDS.get(color_bucket, [])
        if any(ck in name_norm for ck in color_kws):
            score += 2.0

        if score > 0:
            scored.append((score, p.id))

    scored.sort(key=lambda x: (-x[0], x[1]))
    recommended_ids = [pid for _score, pid in scored[:MAX_RECOMMENDATIONS]]

    # Tạo tags gọn đẹp (tối đa 8 tag theo giới hạn hiển thị của app.py)
    tags: List[str] = []
    for t in top_meta.get("tags", [top_label]):
        if t not in tags:
            tags.append(t)
    tags.append(f"tông {color_bucket}")
    tags.append(f"độ tin cậy {top_conf * 100:.0f}%")
    if len(top_preds) > 1 and top_preds[1][1] >= 0.15:
        alt_key = normalize_text(top_preds[1][0])
        alt_vi = CLASS_METADATA.get(alt_key, {}).get("vi_name", top_preds[1][0])
        tags.append(f"gần giống: {alt_vi.lower()}")
    tags = tags[:8]

    # Tạo message thân thiện tiếng Việt
    if recommended_ids:
        message = (
            f"AI nhận diện ảnh có khả năng là **{top_vi}** ({top_conf * 100:.1f}%) "
            f"thuộc nhóm '{predicted_category}' và gợi ý {len(recommended_ids)} mẫu phù hợp đang còn hàng tại shop."
        )
    elif not in_stock:
        message = (
            f"AI nhận diện ảnh là **{top_vi}** ({top_conf * 100:.1f}%), "
            "nhưng hiện tại shop chưa có sản phẩm còn hàng để gợi ý."
        )
    else:
        message = (
            f"AI nhận diện ảnh là **{top_vi}** ({top_conf * 100:.1f}%). "
            f"Hiện shop chưa có mẫu khớp trực tiếp với '{predicted_category}'."
        )

    # app.py dùng html.escape() cho message nên bỏ ký tự ** markdown
    message = message.replace("**", "")
    return predicted_category, recommended_ids, tags, message


# --- PYDANTIC SCHEMAS ---
class ProductItem(BaseModel):
    id: int
    name: str = ""
    category: str = ""
    quantity: int = 0


class PredictRequest(BaseModel):
    image_base64: str = Field(..., min_length=16)
    categories: List[str] = Field(default_factory=list)
    products: List[ProductItem] = Field(default_factory=list)


class PredictResponse(BaseModel):
    predicted_category: str
    recommended_ids: List[int]
    labels: List[str]
    message: str


STATE: Dict[str, Any] = {}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    STATE["bundle"] = load_model_bundle(MODEL_PATH)
    yield
    STATE.clear()


app = FastAPI(
    title="Shop_2.0 EfficientNet-B7 Inference API",
    version="1.0.0",
    lifespan=lifespan,
)


def decode_base64_image(raw_b64: str) -> Image.Image:
    cleaned = raw_b64.strip()
    if cleaned.startswith("data:") and "," in cleaned:
        cleaned = cleaned.split(",", 1)[1]
    try:
        img_bytes = base64.b64decode(cleaned, validate=True)
        img = Image.open(io.BytesIO(img_bytes))
        return ImageOps.exif_transpose(img).convert("RGB")
    except Exception as exc:
        raise HTTPException(status_code=400, detail="image_base64 không hợp lệ.") from exc


@app.get("/")
def root():
    return {
        "service": "Shop_2.0 EfficientNet-B7 Inference API",
        "endpoints": {"health": "/health", "predict": "POST /predict"},
        "status": "ok" if STATE.get("bundle") else "loading",
    }


@app.get("/health")
def health():
    bundle = STATE.get("bundle")
    return {
        "status": "ok" if bundle else "loading",
        "device": str(DEVICE),
        "model": "EfficientNet-B7",
        "hf_repo_id": HF_REPO_ID or None,
        "hf_filename": HF_FILENAME if HF_REPO_ID else None,
        "num_classes": len(bundle["classes"]) if bundle else 0,
        "img_size": bundle["img_size"] if bundle else None,
        "val_metrics": bundle.get("val_metrics", {}) if bundle else {},
    }


@app.post("/predict", response_model=PredictResponse)
def predict(
    req: PredictRequest,
    x_api_key: Optional[str] = Header(default=None),
):
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Sai API key.")

    bundle = STATE.get("bundle")
    if not bundle:
        raise HTTPException(status_code=503, detail="Model chưa sẵn sàng.")

    img = decode_base64_image(req.image_base64)
    color_bucket = detect_color_bucket(img)

    tensor = bundle["transform"](img).unsqueeze(0).to(DEVICE)
    use_tta = (
        torch.cuda.is_available() if ENABLE_TTA == "auto" else ENABLE_TTA == "true"
    )

    model: nn.Module = bundle["model"]
    with torch.inference_mode():
        if DEVICE.type == "cuda":
            with torch.amp.autocast("cuda", dtype=torch.float16):
                logits = model(tensor)
                if use_tta:
                    logits_flip = model(torch.flip(tensor, dims=[3]))
                    logits = (logits + logits_flip) / 2.0
        else:
            logits = model(tensor)
            if use_tta:
                logits_flip = model(torch.flip(tensor, dims=[3]))
                logits = (logits + logits_flip) / 2.0
        probs = torch.softmax(logits, dim=1)[0].float().cpu()

    top_k = min(3, len(bundle["classes"]))
    top_probs, top_indices = torch.topk(probs, k=top_k)
    top_preds = [
        (bundle["classes"][idx.item()], float(prob.item()))
        for prob, idx in zip(top_probs, top_indices)
    ]

    pred_cat, rec_ids, labels, message = recommend_products(
        top_preds=top_preds,
        color_bucket=color_bucket,
        shop_categories=req.categories,
        products=req.products,
    )
    return PredictResponse(
        predicted_category=pred_cat,
        recommended_ids=rec_ids,
        labels=labels,
        message=message,
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("inference_api:app", host="0.0.0.0", port=port, reload=False)
