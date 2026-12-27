import base64
import hashlib
import hmac
import html
import io
import json
import os
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Optional

import streamlit as st
from PIL import Image, ImageOps

# --- KHỞI TẠO ĐƯỜNG DẪN TUYỆT ĐỐI & DATABASE ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
DB_NAME = os.path.join(BASE_DIR, "shop_streamlit.db")

SHOP_NAME = "MỘT XÍU 2HAND"
DEFAULT_CATEGORIES = "Áo thun, Áo sơ mi, Áo khoác, Quần, Váy / Đầm"
FEEDBACK_TAB = "Feedback"
SHOP_STATUS_TEXT = "Chủ shop vừa truy cập gần đây"
VN_TZ = timezone(timedelta(hours=7))

SOCIAL_PLATFORMS = [
    ("social_facebook", "Facebook", "https://facebook.com/tenpage"),
    ("social_instagram", "Instagram", "https://instagram.com/teninstagram"),
    ("social_tiktok", "TikTok", "https://tiktok.com/@tentiktok"),
    ("social_threads", "Threads", "https://threads.net/@tenthreads"),
    ("social_zalo", "Zalo", "SĐT Zalo hoặc https://zalo.me/..."),
    ("social_shopee", "Shopee", "https://shopee.vn/tenshop"),
]

SOCIAL_ICONS = {
    "social_facebook": '<svg viewBox="0 0 24 24" width="16" height="16" fill="#1877F2" aria-hidden="true"><path d="M22 12a10 10 0 1 0-11.56 9.88v-6.99H7.9V12h2.54V9.8c0-2.5 1.49-3.89 3.77-3.89 1.09 0 2.24.2 2.24.2v2.46h-1.26c-1.24 0-1.63.77-1.63 1.56V12h2.78l-.44 2.89h-2.34v6.99A10 10 0 0 0 22 12z"/></svg>',
    "social_instagram": '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="#C13584" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="#C13584" stroke="none"/></svg>',
    "social_tiktok": '<svg viewBox="0 0 24 24" width="16" height="16" fill="#2b2026" aria-hidden="true"><path d="M16.6 5.82A4.28 4.28 0 0 1 15.54 3h-3.09v12.4a2.59 2.59 0 0 1-2.59 2.5 2.59 2.59 0 0 1-2.59-2.59 2.59 2.59 0 0 1 3.37-2.47V9.68a5.69 5.69 0 0 0-.78-.05A5.68 5.68 0 0 0 4.18 15.3 5.68 5.68 0 0 0 9.86 21a5.68 5.68 0 0 0 5.68-5.68V9.04a7.33 7.33 0 0 0 4.28 1.37V7.33a4.28 4.28 0 0 1-3.22-1.51z"/></svg>',
    "social_threads": '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="#3a2630" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 12a7 7 0 1 0-2.5 5.36"/><path d="M15.8 11.2c-.3-2.6-1.8-4-4-4-2.1 0-3.7 1.3-3.9 3.3"/><path d="M15.9 12.1c-.1 3-1.4 4.8-3.8 4.8-1.9 0-3.1-1-3.1-2.4 0-1.6 1.5-2.6 4.1-2.6 1.5 0 2.9.3 4.1.9 1.1.5 1.8 1.3 1.8 2.4"/></svg>',
    "social_zalo": '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="10" fill="#0068FF"/><text x="12" y="15.5" text-anchor="middle" fill="#ffffff" font-size="9.5" font-weight="800" font-family="Arial, sans-serif">Z</text></svg>',
    "social_shopee": '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="#EE4D2D" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8h12l-1 12H7L6 8z"/><path d="M9 8a3 3 0 0 1 6 0"/></svg>',
    "other": '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="#8f3c5e" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>',
}


def get_conn():
    return sqlite3.connect(DB_NAME, timeout=10)


def sanitize_http_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    if (
        parsed.scheme not in ("http", "https")
        or not host
        or any(c.isspace() for c in parsed.netloc)
        or ("." not in host and host != "localhost")
    ):
        return ""
    return url


def sanitize_zalo_url(raw_value: str) -> str:
    val = (raw_value or "").strip()
    if not val:
        return ""
    compact = re.sub(r"[\s.\-()]", "", val)
    if re.fullmatch(r"\+?\d{8,15}", compact):
        if compact.startswith("+84"):
            compact = "0" + compact[3:]
        elif compact.startswith("+"):
            compact = compact[1:]
        return f"https://zalo.me/{compact}"
    return sanitize_http_url(val)


def parse_other_socials(raw_text: str) -> tuple:
    """Trả về (danh_sách_hợp_lệ, danh_sách_dòng_lỗi) cho các link MXH tùy chỉnh."""
    valid_items = []
    invalid_lines = []
    for line in (raw_text or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if "|" in stripped:
            label_part, url_part = stripped.split("|", 1)
            label = label_part.strip()
            url = sanitize_http_url(url_part)
        else:
            url = sanitize_http_url(stripped)
            host = (urllib.parse.urlsplit(url).hostname or "") if url else ""
            label = host[4:] if host.startswith("www.") else host
        if url and label:
            valid_items.append(("other", label, url))
        else:
            invalid_lines.append(stripped)
    return valid_items, invalid_lines


def get_social_links(settings: dict) -> list:
    links = []
    for key, label, _placeholder in SOCIAL_PLATFORMS:
        raw_val = settings.get(key, "")
        url = sanitize_zalo_url(raw_val) if key == "social_zalo" else sanitize_http_url(raw_val)
        if url:
            links.append((key, label, url))
    other_items, _ = parse_other_socials(settings.get("other_socials", ""))
    links.extend(other_items)
    return links


def init_db():
    with closing(get_conn()) as conn:
        with conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    price TEXT,
                    quantity INTEGER,
                    image_path TEXT,
                    category TEXT DEFAULT 'Chưa phân loại',
                    sale_price TEXT DEFAULT ''
                )"""
            )
            # Tự động nâng cấp database cũ nếu thiếu cột
            existing_cols = [
                row[1] for row in conn.execute("PRAGMA table_info(products)").fetchall()
            ]
            if "category" not in existing_cols:
                conn.execute(
                    "ALTER TABLE products ADD COLUMN category TEXT DEFAULT 'Chưa phân loại'"
                )
            if "sale_price" not in existing_cols:
                conn.execute(
                    "ALTER TABLE products ADD COLUMN sale_price TEXT DEFAULT ''"
                )

            conn.execute(
                """CREATE TABLE IF NOT EXISTS feedbacks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_name TEXT,
                    rating INTEGER DEFAULT 5,
                    comment TEXT,
                    image_path TEXT,
                    created_at TEXT
                )"""
            )

            conn.execute(
                """CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )"""
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('messenger_link', 'https://m.me')"
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('categories', ?)",
                (DEFAULT_CATEGORIES,),
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('logo_path', '')"
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('ai_model_url', '')"
            )
            # Địa chỉ shop & các trang mạng xã hội (chỉnh trong Admin)
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('shop_address', '')"
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('shop_maps_link', '')"
            )
            for s_key, _s_label, _s_ph in SOCIAL_PLATFORMS:
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, '')",
                    (s_key,),
                )
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('other_socials', '')"
            )

            # Tự động bỏ mục "Phụ kiện" khỏi database cũ đúng một lần (thay bằng tab Feedback)
            migrated_fb = conn.execute(
                "SELECT value FROM settings WHERE key = 'migrated_feedback_v1'"
            ).fetchone()
            if not migrated_fb:
                cur_row = conn.execute(
                    "SELECT value FROM settings WHERE key = 'categories'"
                ).fetchone()
                if cur_row and cur_row[0]:
                    cleaned_parts = [
                        p.strip()
                        for p in cur_row[0].split(",")
                        if p.strip()
                        and p.strip().lower() not in ("phụ kiện", "phu kien", "feedback")
                    ]
                    updated_cats = (
                        ", ".join(cleaned_parts) if cleaned_parts else DEFAULT_CATEGORIES
                    )
                    conn.execute(
                        "INSERT OR REPLACE INTO settings (key, value) VALUES ('categories', ?)",
                        (updated_cats,),
                    )
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES ('migrated_feedback_v1', '1')"
                )

            # Chuyển cài đặt bật/tắt AI từ bản chatbot cũ sang AI gợi ý ảnh
            migrated_ai = conn.execute(
                "SELECT value FROM settings WHERE key = 'migrated_ai_v1'"
            ).fetchone()
            if not migrated_ai:
                old_bot = conn.execute(
                    "SELECT value FROM settings WHERE key = 'chatbot_enabled'"
                ).fetchone()
                initial_ai = old_bot[0] if (old_bot and old_bot[0] in ("0", "1")) else "0"
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES ('ai_enabled', ?)",
                    (initial_ai,),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES ('migrated_ai_v1', '1')"
                )
            else:
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES ('ai_enabled', '0')"
                )


def get_settings() -> dict:
    with closing(get_conn()) as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return dict(rows)


_page_icon = "🛍️"
try:
    init_db()
    _initial_settings = get_settings()
    _initial_logo_path = _initial_settings.get("logo_path", "")
    if _initial_logo_path and os.path.isfile(_initial_logo_path):
        with Image.open(_initial_logo_path) as _im:
            _page_icon = _im.copy()
except Exception:
    _page_icon = "🛍️"

st.set_page_config(
    page_title=SHOP_NAME,
    page_icon=_page_icon,
    layout="wide",
    initial_sidebar_state="collapsed",
)


def get_categories(settings: dict) -> list:
    raw = settings.get("categories") or DEFAULT_CATEGORIES
    cats = []
    for part in raw.split(","):
        cleaned = part.strip()
        if (
            cleaned
            and cleaned.lower() not in ("tất cả", "feedback")
            and cleaned not in cats
        ):
            cats.append(cleaned)
    return cats or [c.strip() for c in DEFAULT_CATEGORIES.split(",")]


def get_admin_password() -> str:
    try:
        return str(st.secrets["ADMIN_PASSWORD"])
    except Exception:
        return os.environ.get("ADMIN_PASSWORD", "123456")


def build_messenger_link(base_url: str, message: str) -> str:
    url = sanitize_http_url(base_url) or "https://m.me"
    parsed = urllib.parse.urlsplit(url)
    query_params = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        if k != "text"
    ]
    query_params.append(("text", message))
    new_query = urllib.parse.urlencode(query_params)
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, new_query, parsed.fragment)
    )


def make_query_url(**params) -> str:
    clean = {k: str(v) for k, v in params.items() if v is not None and str(v) != ""}
    if not clean:
        return "?"
    return "?" + urllib.parse.urlencode(clean)


def save_uploaded_image(uploaded_file, prefix: str = "", max_size: int = 960) -> str:
    """Tự xoay ảnh điện thoại, thu gọn dung lượng và lưu tên duy nhất."""
    uploaded_file.seek(0)
    img = Image.open(uploaded_file)
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        rgba = img.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[3])
        img = bg
    else:
        img = img.convert("RGB")
    img.thumbnail((max_size, max_size))
    filename = f"{prefix}{uuid.uuid4().hex}.jpg"
    file_path = os.path.join(UPLOAD_DIR, filename)
    img.save(file_path, format="JPEG", quality=82, optimize=True)
    return file_path


def safe_remove_file(path: Optional[str]):
    try:
        if path and os.path.isfile(path):
            abs_upload = os.path.abspath(UPLOAD_DIR)
            abs_target = os.path.abspath(path)
            if os.path.commonpath([abs_upload, abs_target]) == abs_upload:
                os.remove(abs_target)
    except OSError:
        pass


@st.cache_data(show_spinner=False)
def _encode_image_b64(image_path: str, mtime: float) -> Optional[str]:
    ext = os.path.splitext(image_path)[1].lower().lstrip(".")
    mime = (
        "jpeg"
        if ext in ("jpg", "jpeg")
        else (ext if ext in ("png", "webp", "gif") else "jpeg")
    )
    try:
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        return f"data:image/{mime};base64,{b64}"
    except OSError:
        return None


def image_to_data_uri(image_path: Optional[str]) -> Optional[str]:
    if not image_path or not os.path.isfile(image_path):
        return None
    try:
        mtime = os.path.getmtime(image_path)
    except OSError:
        return None
    return _encode_image_b64(image_path, mtime)


def build_logo_html(logo_path: str, css_class: str = "shop-logo-img") -> str:
    data_uri = image_to_data_uri(logo_path)
    safe_alt = html.escape(f"Logo {SHOP_NAME}")
    if data_uri:
        return f'<img class="{css_class}" src="{data_uri}" alt="{safe_alt}" />'
    fallback_cls = "detail-logo-fallback" if "detail" in css_class else "shop-logo-fallback"
    return f'<div class="{fallback_cls}">🛍️</div>'


def get_image_color_hint(img: Image.Image) -> tuple:
    """Ước lượng tông màu trung bình của ảnh tải lên bằng Pillow."""
    small = img.convert("RGB").resize((48, 48))
    pixels = list(small.getdata())
    n = len(pixels) or 1
    avg_r = sum(p[0] for p in pixels) / n
    avg_g = sum(p[1] for p in pixels) / n
    avg_b = sum(p[2] for p in pixels) / n
    hex_color = f"#{int(avg_r):02x}{int(avg_g):02x}{int(avg_b):02x}"

    mx = max(avg_r, avg_g, avg_b)
    mn = min(avg_r, avg_g, avg_b)
    diff = mx - mn
    if mx >= 215 and diff < 28:
        label = "Trắng / Kem sáng"
    elif mx <= 65 and diff < 28:
        label = "Đen / Xám đậm"
    elif diff < 24:
        label = "Xám trung tính"
    elif avg_r >= avg_g and avg_r >= avg_b:
        if avg_b > avg_g + 12:
            label = "Hồng / Tím pastel"
        elif avg_g > 130:
            label = "Vàng / Be / Cam nhạt"
        else:
            label = "Đỏ / Hồng ấm"
    elif avg_g >= avg_r and avg_g >= avg_b:
        label = "Xanh lá"
    else:
        label = "Xanh dương / Tím lạnh"
    return label, hex_color


def run_cv_model_inference(
    image_bytes: bytes,
    image_obj: Image.Image,
    model_url: str,
    products: list,
    categories: list,
) -> dict:
    """Hàm chờ kết nối model thị giác máy tính (Computer Vision).

    Khi gắn API model trong tương lai:
    - Hệ thống gửi HTTP POST JSON: {"image_base64": "...", "categories": [...], "products": [...]}
    - API nên trả JSON có thể gồm một hoặc nhiều trường sau:
        {
            "predicted_category": "Áo khoác",
            "recommended_ids": [3, 7, 12],
            "labels": ["áo khoác", "jean", "vintage"],
            "message": "Gợi ý các mẫu phù hợp..."
        }
    """
    color_label, color_hex = get_image_color_hint(image_obj)
    in_stock = [p for p in products if int(p[3] or 0) > 0]
    clean_url = sanitize_http_url(model_url)

    # --- CHẾ ĐỘ CHỜ MODEL (KHI CHƯA NHẬP LINK TRONG ADMIN) ---
    if not clean_url:
        return {
            "mode": "demo",
            "color_label": color_label,
            "color_hex": color_hex,
            "predicted_category": "",
            "labels": [],
            "recommended_ids": [p[0] for p in in_stock[:4]],
            "message": (
                "Hệ thống hiện chưa gắn link model thị giác máy tính trong trang Admin, "
                "nên đang hiển thị tông màu ảnh và một vài mẫu còn hàng để bạn xem trước giao diện gợi ý."
            ),
            "error": "",
        }

    # --- GỌI MODEL THỊ GIÁC MÁY TÍNH TỪ LINK ĐÃ CẤU HÌNH ---
    # [BẠN CÓ THỂ TÙY CHỈNH PAYLOAD / HEADER / AUTHORIZATION TẠI ĐÂY NẾU DÙNG HUGGING FACE, ROBOFLOW, FASTAPI...]
    payload = {
        "image_base64": base64.b64encode(image_bytes).decode("utf-8"),
        "categories": categories,
        "products": [
            {"id": p[0], "name": p[1], "category": p[5], "quantity": int(p[3] or 0)}
            for p in in_stock
        ],
    }
    req = urllib.request.Request(
        clean_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "SecondhandShop-CV-Client/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw_body = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw_body)
        if not isinstance(data, dict):
            raise ValueError("Phản hồi model không phải JSON object.")

        valid_ids = {p[0] for p in products}
        raw_ids = data.get("recommended_ids") or []
        rec_ids = []
        if isinstance(raw_ids, list):
            for rid in raw_ids:
                try:
                    rid_int = int(rid)
                except (ValueError, TypeError):
                    continue
                if rid_int in valid_ids and rid_int not in rec_ids:
                    rec_ids.append(rid_int)

        pred_cat = str(
            data.get("predicted_category") or data.get("category") or data.get("label") or ""
        ).strip()

        raw_labels = data.get("labels") or data.get("tags") or []
        labels = [str(x).strip() for x in raw_labels if str(x).strip()][:8] if isinstance(raw_labels, list) else []

        # Nếu API chỉ trả loại quần áo dự đoán mà chưa trả danh sách ID thì tự lọc sản phẩm cùng loại
        if not rec_ids and pred_cat:
            rec_ids = [
                p[0]
                for p in in_stock
                if (p[5] or "").strip().lower() == pred_cat.lower()
            ][:4]

        msg = str(data.get("message") or data.get("suggestion") or "").strip()
        if not msg:
            msg = (
                f"Model đã phân tích ảnh và gợi ý các mẫu thuộc nhóm '{pred_cat}'."
                if pred_cat
                else "Model đã phân tích ảnh và trả về danh sách gợi ý phù hợp."
            )

        return {
            "mode": "remote",
            "color_label": color_label,
            "color_hex": color_hex,
            "predicted_category": pred_cat,
            "labels": labels,
            "recommended_ids": rec_ids,
            "message": msg,
            "error": "",
        }
    except urllib.error.HTTPError as e:
        err_text = f"Endpoint model trả mã lỗi HTTP {e.code}. Vui lòng kiểm tra lại link model hoặc định dạng API trong Admin."
    except urllib.error.URLError:
        err_text = "Không kết nối được tới link model AI thị giác máy tính. Vui lòng kiểm tra lại đường dẫn trong Admin."
    except TimeoutError:
        err_text = "Model AI phản hồi quá lâu (timeout 15s). Vui lòng thử lại sau."
    except Exception:
        err_text = "Không đọc được kết quả JSON từ model AI. Vui lòng kiểm tra định dạng phản hồi của API."

    return {
        "mode": "remote",
        "color_label": color_label,
        "color_hex": color_hex,
        "predicted_category": "",
        "labels": [],
        "recommended_ids": [],
        "message": "",
        "error": err_text,
    }


def inject_gallery_css():
    st.markdown(
        """<style>
.stApp {
  background: linear-gradient(160deg, #fff5f8 0%, #fde6ef 52%, #f9d8e6 100%) !important;
  color: #5a3546;
}
[data-testid="stHeader"] {
  background: transparent !important;
}
[data-testid="stHeader"] button, [data-testid="stToolbar"] {
  color: #7c485e !important;
}
[data-testid="stSidebar"] {
  background: #fff1f6 !important;
  border-right: 1px solid #f0c7d8;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] span {
  color: #5a3546 !important;
}
.block-container {
  padding-top: 1.4rem !important;
  max-width: 1240px !important;
}
.block-container p,
.block-container label,
.block-container small {
  color: #5a3546;
}
.shop-header {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-bottom: 14px;
}
.shop-logo-img {
  width: 58px;
  height: 58px;
  border-radius: 50%;
  object-fit: cover;
  border: 2.5px solid #e79ab7;
  background: #ffffff;
  box-shadow: 0 3px 12px rgba(182, 102, 136, 0.22);
  flex-shrink: 0;
  display: block;
}
.shop-logo-fallback {
  width: 58px;
  height: 58px;
  border-radius: 50%;
  border: 2.5px solid #e79ab7;
  background: #ffffff;
  box-shadow: 0 3px 12px rgba(182, 102, 136, 0.16);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 1.6rem;
  flex-shrink: 0;
}
.shop-header-meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.shop-title {
  color: #8f3c5e;
  font-size: 1.4rem;
  font-weight: 800;
  letter-spacing: 0.04em;
  line-height: 1.2;
  text-shadow: 0 2px 10px rgba(214, 122, 158, 0.22);
}
.shop-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #16a34a;
  font-size: 0.9rem;
  font-weight: 600;
  line-height: 1.2;
}
.status-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: #22c55e;
  box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.25);
  display: inline-block;
  flex-shrink: 0;
  animation: statusPulse 2s ease-in-out infinite;
}
@keyframes statusPulse {
  0%, 100% { box-shadow: 0 0 0 2px rgba(34, 197, 94, 0.35); }
  50% { box-shadow: 0 0 0 6px rgba(34, 197, 94, 0.08); }
}
.hero-tabs {
  display: flex;
  align-items: center;
  gap: 28px;
  border-bottom: 1px solid #ecc0d2;
  margin-bottom: 20px;
  overflow-x: auto;
  scrollbar-width: none;
}
.hero-tabs::-webkit-scrollbar {
  display: none;
}
.hero-tab, .hero-tab:visited {
  position: relative;
  flex: 0 0 auto;
  padding: 10px 4px 12px;
  font-size: 1rem;
  font-weight: 500;
  color: #8c6073 !important;
  text-decoration: none !important;
  white-space: nowrap;
  border-bottom: 3px solid transparent;
  transition: color 0.15s ease, border-color 0.15s ease;
}
.hero-tab:hover {
  color: #7c3050 !important;
}
.hero-tab.active, .hero-tab.active:visited {
  color: #9c3e64 !important;
  font-weight: 700;
  border-bottom: 3px solid #e58eb0;
}
.hero-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
}
.ai-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-top: 12px;
}
@media (max-width: 1024px) {
  .hero-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
  }
  .ai-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
  }
}
@media (max-width: 640px) {
  .hero-grid, .ai-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }
  .hero-tabs {
    gap: 18px;
  }
  .shop-logo-img, .shop-logo-fallback {
    width: 48px;
    height: 48px;
  }
  .shop-title {
    font-size: 1.18rem;
  }
  .shop-status {
    font-size: 0.84rem;
  }
}
.hero-card, .hero-card:visited {
  display: flex;
  flex-direction: column;
  text-decoration: none !important;
  border: 1px solid #f2cad9;
  border-radius: 12px;
  background: #ffffff;
  overflow: hidden;
  box-shadow: 0 3px 12px rgba(182, 102, 136, 0.1);
  transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}
.hero-card:hover {
  transform: translateY(-3px);
  border-color: #df82a6;
  box-shadow: 0 10px 22px rgba(182, 102, 136, 0.22);
}
.hero-img-wrap {
  position: relative;
  width: 100%;
  aspect-ratio: 3 / 4;
  background: #fdf0f5;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}
.hero-img-wrap img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.hero-img-wrap.is-sold-out img {
  filter: brightness(0.62) grayscale(35%);
}
.no-img {
  color: #9b7786;
  font-size: 0.9rem;
}
.sale-badge {
  position: absolute;
  top: 8px;
  right: 8px;
  background: #e57c9f;
  color: #ffffff;
  font-size: 0.72rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  padding: 3px 9px;
  border-radius: 6px;
  box-shadow: 0 2px 8px rgba(160, 74, 106, 0.28);
  z-index: 2;
}
.sold-out-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 240, 245, 0.28);
  z-index: 2;
}
.sold-out-badge {
  background: rgba(184, 92, 118, 0.94);
  color: #ffffff;
  font-weight: 700;
  font-size: 0.92rem;
  letter-spacing: 0.08em;
  padding: 7px 16px;
  border-radius: 8px;
  box-shadow: 0 4px 12px rgba(120, 50, 78, 0.28);
}
.hero-name-overlay {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  padding: 36px 8px 9px;
  background: linear-gradient(to top, rgba(92, 46, 68, 0.86) 0%, rgba(92, 46, 68, 0.38) 55%, transparent 100%);
  text-align: center;
  z-index: 1;
}
.hero-name {
  color: #ffffff;
  font-size: 0.96rem;
  font-weight: 600;
  line-height: 1.25;
  text-shadow: 0 1px 4px rgba(0, 0, 0, 0.35);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.hero-footer {
  background: #fae2ec;
  color: #6e3a51;
  text-align: center;
  padding: 8px 6px;
  min-height: 52px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  font-size: 0.94rem;
  font-weight: 600;
  box-sizing: border-box;
}
.hero-footer.sold-out {
  background: #efe5ea;
  color: #9a838e;
}
.hero-price-new {
  color: #b8426b;
  font-size: 1rem;
  font-weight: 700;
  line-height: 1.18;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
}
.hero-price-old {
  color: #94707f;
  font-size: 0.75rem;
  font-weight: 400;
  text-decoration: line-through;
  opacity: 0.9;
  line-height: 1.2;
  margin-top: 2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
}
.empty-gallery {
  text-align: center;
  padding: 52px 20px;
  border: 1.5px dashed #e5a9c0;
  border-radius: 14px;
  color: #7c4c60;
  font-size: 1rem;
  background: rgba(255, 255, 255, 0.65);
}
/* --- KHU VỰC AI GỢI Ý BẰNG ẢNH --- */
.ai-header-card {
  background: rgba(255, 255, 255, 0.76);
  border: 1px solid #f0c2d4;
  border-radius: 16px;
  padding: 16px 20px;
  margin: 6px 0 14px;
  box-shadow: 0 4px 16px rgba(182, 102, 136, 0.08);
}
.ai-title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.ai-heading {
  color: #8f3c5e;
  font-size: 1.2rem;
  font-weight: 800;
  line-height: 1.25;
}
.ai-desc {
  color: #7a5163;
  font-size: 0.93rem;
  margin-top: 6px;
  line-height: 1.45;
}
.ai-pill-demo {
  background: #fde5ef;
  color: #8f4a66;
  border: 1px solid #f0bdd1;
  font-size: 0.78rem;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: 999px;
}
.ai-pill-live {
  background: #e6f7ed;
  color: #15803d;
  border: 1px solid #a7f3c6;
  font-size: 0.78rem;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: 999px;
}
.ai-result-card {
  background: rgba(255, 255, 255, 0.85);
  border: 1px solid #f0c2d4;
  border-radius: 14px;
  padding: 14px 16px;
  margin: 6px 0 10px;
  color: #5a3546;
}
.ai-color-row {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  color: #6e3a51;
  margin-bottom: 6px;
}
.ai-color-swatch {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  border: 1px solid rgba(90, 53, 70, 0.25);
  display: inline-block;
}
.ai-tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
.ai-tag {
  background: #fce4ee;
  color: #8c3f5f;
  border: 1px solid #f0c0d4;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 0.8rem;
  font-weight: 600;
}
/* --- GIAO DIỆN FEEDBACK & FORM CHUNG --- */
.fb-heading {
  color: #8f3c5e;
  font-size: 1.24rem;
  font-weight: 700;
  margin: 4px 0 12px;
}
.fb-sub-heading {
  color: #7c3f59;
  font-size: 1.08rem;
  font-weight: 700;
  margin: 26px 0 12px;
}
[data-testid="stForm"] {
  background: rgba(255, 255, 255, 0.86) !important;
  border: 1px solid #f0c2d4 !important;
  border-radius: 14px !important;
  padding: 20px !important;
  box-shadow: 0 4px 16px rgba(182, 102, 136, 0.08);
}
[data-testid="stForm"] label,
[data-testid="stForm"] label p,
[data-testid="stForm"] [data-testid="stWidgetLabel"] p {
  color: #6b3b50 !important;
  font-weight: 600 !important;
}
[data-testid="stForm"] input,
[data-testid="stForm"] textarea {
  background: #ffffff !important;
  color: #522e3e !important;
  border-color: #ecc2d3 !important;
}
[data-testid="stForm"] [data-baseweb="select"] > div {
  background: #ffffff !important;
  color: #522e3e !important;
  border-color: #ecc2d3 !important;
}
[data-testid="stForm"] [data-baseweb="select"] span,
[data-testid="stForm"] [data-baseweb="select"] div {
  color: #522e3e !important;
}
[data-testid="stFileUploaderDropzone"] {
  background: #fffafc !important;
  border: 1.5px dashed #e5a9c0 !important;
  border-radius: 12px !important;
}
[data-testid="stFileUploaderDropzone"] * {
  color: #63374b !important;
}
[data-testid="stFileUploaderDropzone"] button {
  background: #fae2ec !important;
  border: 1px solid #e6b4c8 !important;
  color: #6b324c !important;
  font-weight: 600 !important;
}
[data-testid="stFileUploader"] small,
[data-testid="stFileUploaderFileName"],
[data-testid="stFileUploader"] [data-testid="stFileUploaderFile"] * {
  color: #63374b !important;
}
[data-testid="stForm"] [data-testid="stFormSubmitButton"] button,
.block-container [data-testid="stBaseButton-secondary"],
.block-container [data-testid="stBaseButton-primary"] {
  background: #f3c1d4 !important;
  color: #522338 !important;
  font-weight: 700 !important;
  border: 1px solid #e6a4be !important;
  border-radius: 9px !important;
  padding: 0.45rem 1.2rem !important;
}
[data-testid="stForm"] [data-testid="stFormSubmitButton"] button:hover,
.block-container [data-testid="stBaseButton-secondary"]:hover,
.block-container [data-testid="stBaseButton-primary"]:hover {
  background: #eaadc5 !important;
  border-color: #d98aa9 !important;
  color: #42192c !important;
}
.fb-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
@media (max-width: 768px) {
  .fb-list {
    grid-template-columns: 1fr;
  }
}
.fb-card {
  background: rgba(255, 255, 255, 0.88);
  border: 1px solid #f0c7d8;
  border-radius: 14px;
  padding: 15px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  box-shadow: 0 3px 12px rgba(182, 102, 136, 0.08);
}
.fb-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.fb-author {
  color: #8f3c5e;
  font-weight: 700;
  font-size: 0.98rem;
}
.fb-time {
  color: #9c7a89;
  font-size: 0.8rem;
  white-space: nowrap;
}
.fb-stars {
  color: #e3ac62;
  font-size: 0.98rem;
  letter-spacing: 0.08em;
  line-height: 1;
}
.fb-comment {
  color: #5a3546;
  font-size: 0.95rem;
  line-height: 1.5;
  word-break: break-word;
}
.fb-img-wrap {
  width: 100%;
  max-height: 360px;
  border-radius: 10px;
  overflow: hidden;
  background: #fdf0f5;
}
.fb-img-wrap img {
  width: 100%;
  max-height: 360px;
  object-fit: cover;
  display: block;
}
/* --- KHUNG ĐỊA CHỈ & MẠNG XÃ HỘI (FOOTER) --- */
.shop-footer-card {
  margin-top: 34px;
  background: rgba(255, 255, 255, 0.82);
  border: 1px solid #f0c2d4;
  border-radius: 16px;
  padding: 20px 22px;
  box-shadow: 0 4px 18px rgba(182, 102, 136, 0.1);
}
.shop-footer-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
  align-items: start;
}
.shop-footer-grid.single-col {
  grid-template-columns: 1fr;
}
@media (max-width: 640px) {
  .shop-footer-grid {
    grid-template-columns: 1fr;
    gap: 16px;
  }
  .shop-footer-card {
    padding: 16px;
  }
}
.footer-block-title {
  color: #8f3c5e;
  font-size: 1rem;
  font-weight: 800;
  letter-spacing: 0.02em;
  margin-bottom: 8px;
}
.footer-address-text {
  color: #5a3546;
  font-size: 0.94rem;
  line-height: 1.55;
  word-break: break-word;
}
.footer-map-link, .footer-map-link:visited {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  padding: 6px 13px;
  border-radius: 999px;
  background: #fae2ec;
  border: 1px solid #eab4ca;
  color: #7c3554 !important;
  font-size: 0.86rem;
  font-weight: 600;
  text-decoration: none !important;
  transition: background 0.15s ease, transform 0.15s ease;
}
.footer-map-link:hover {
  background: #f5cfe0;
  transform: translateY(-1px);
}
.social-links-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 9px;
}
.social-pill, .social-pill:visited {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 7px 14px;
  border-radius: 999px;
  background: #fff5f9;
  border: 1px solid #ecc0d2;
  color: #63344a !important;
  font-size: 0.9rem;
  font-weight: 600;
  text-decoration: none !important;
  box-shadow: 0 2px 6px rgba(182, 102, 136, 0.08);
  transition: background 0.15s ease, border-color 0.15s ease, transform 0.15s ease;
}
.social-pill:hover {
  background: #fae2ec;
  border-color: #df82a6;
  color: #4f2236 !important;
  transform: translateY(-1px);
}
.social-pill svg {
  flex-shrink: 0;
  display: block;
}
.footer-empty-hint {
  color: #8a6073;
  font-size: 0.9rem;
  font-style: italic;
}
hr {
  border-color: #ecc2d3 !important;
}
</style>""",
        unsafe_allow_html=True,
    )


def inject_detail_css():
    st.markdown(
        """<style>
.stApp {
  background: linear-gradient(160deg, #fff5f8 0%, #fde6ef 100%) !important;
  color: #5a3546;
}
[data-testid="stHeader"] {
  background: transparent !important;
}
[data-testid="stHeader"] button, [data-testid="stToolbar"] {
  color: #7c485e !important;
}
[data-testid="stSidebar"] {
  background: #fff1f6 !important;
  border-right: 1px solid #f0c7d8;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] span {
  color: #5a3546 !important;
}
.block-container {
  padding-top: 1rem !important;
  max-width: 560px !important;
}
.detail-brand-bar {
  max-width: 480px;
  margin: 0 auto 10px;
  display: flex;
  align-items: center;
  gap: 10px;
}
.detail-logo-img {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  object-fit: cover;
  border: 2px solid #e79ab7;
  background: #ffffff;
  flex-shrink: 0;
  display: block;
}
.detail-logo-fallback {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  background: #ffffff;
  border: 2px solid #e79ab7;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 1rem;
  flex-shrink: 0;
}
.detail-brand-name {
  font-size: 1rem;
  font-weight: 800;
  color: #8f3c5e;
  letter-spacing: 0.02em;
}
.detail-card {
  width: 100%;
  max-width: 480px;
  margin: 0 auto;
  background: #ffffff;
  border: 1px solid #f2cad9;
  border-radius: 16px;
  overflow: hidden;
  box-shadow: 0 6px 24px rgba(182, 102, 136, 0.16);
}
.detail-img-wrap {
  position: relative;
  width: 100%;
  aspect-ratio: 1 / 1;
  background: #fdf0f5;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
.detail-img-wrap img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.detail-img-wrap.is-sold-out img {
  filter: brightness(0.62) grayscale(35%);
}
.detail-back, .detail-back:visited {
  position: absolute;
  top: 14px;
  left: 14px;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  background: rgba(94, 48, 70, 0.56);
  color: #ffffff !important;
  text-decoration: none !important;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 1.35rem;
  line-height: 1;
  z-index: 5;
  backdrop-filter: blur(4px);
}
.detail-back:hover {
  background: rgba(94, 48, 70, 0.78);
}
.sale-badge-detail {
  position: absolute;
  top: 14px;
  right: 14px;
  background: #e57c9f;
  color: #ffffff;
  font-size: 0.78rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  padding: 5px 11px;
  border-radius: 6px;
  box-shadow: 0 2px 10px rgba(160, 74, 106, 0.3);
  z-index: 4;
}
.sold-out-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 240, 245, 0.28);
  z-index: 3;
}
.sold-out-badge {
  background: rgba(184, 92, 118, 0.94);
  color: #ffffff;
  font-weight: 700;
  font-size: 1.08rem;
  letter-spacing: 0.08em;
  padding: 9px 24px;
  border-radius: 8px;
  box-shadow: 0 4px 14px rgba(120, 50, 78, 0.28);
}
.detail-body {
  padding: 18px 18px 20px;
  color: #542d3e;
}
.detail-price-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.detail-price-box {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}
.detail-price {
  color: #c24b75;
  font-size: 1.75rem;
  font-weight: 700;
  line-height: 1.15;
}
.detail-price-old {
  color: #9b7a88;
  font-size: 0.96rem;
  font-weight: 400;
  text-decoration: line-through;
  margin-top: 4px;
  line-height: 1.2;
}
.detail-qty {
  color: #704b5c;
  font-size: 0.96rem;
  font-weight: 500;
  white-space: nowrap;
  padding-top: 6px;
}
.detail-qty.sold-out {
  color: #b84a68;
  font-weight: 600;
}
.detail-name {
  margin-top: 12px;
  font-size: 1.15rem;
  font-weight: 600;
  color: #542d3e;
  line-height: 1.4;
}
.detail-status {
  margin-top: 10px;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #16a34a;
  font-size: 0.88rem;
  font-weight: 600;
}
.detail-status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #16a34a;
  box-shadow: 0 0 0 3px rgba(22, 163, 74, 0.2);
  display: inline-block;
  flex-shrink: 0;
}
.messenger-btn, .messenger-btn:visited {
  display: block;
  width: 100%;
  text-align: center;
  margin-top: 18px;
  padding: 13px 16px;
  border-radius: 10px;
  background: #f2b7ce;
  color: #4f2236 !important;
  font-size: 1rem;
  font-weight: 700;
  text-decoration: none !important;
  box-sizing: border-box;
  border: 1px solid #e49cb8;
  transition: background 0.15s ease;
}
.messenger-btn:hover {
  background: #e9a2be;
}
.soldout-btn {
  width: 100%;
  text-align: center;
  margin-top: 18px;
  padding: 13px 16px;
  border-radius: 10px;
  background: #efe5ea;
  color: #8c7680;
  font-size: 1rem;
  font-weight: 600;
  box-sizing: border-box;
}
.back-text-wrap {
  max-width: 480px;
  margin: 14px auto 0;
  text-align: center;
}
.back-text-link, .back-text-link:visited {
  color: #7c4c60 !important;
  text-decoration: none !important;
  font-size: 0.95rem;
  font-weight: 500;
}
.back-text-link:hover {
  color: #b8426b !important;
}
.no-img-detail {
  color: #9b7786;
  font-size: 0.95rem;
}
.detail-mini-footer {
  max-width: 480px;
  margin: 16px auto 0;
  padding: 12px 14px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.72);
  border: 1px solid #f0c7d8;
  text-align: center;
}
.detail-mini-addr {
  color: #6e4255;
  font-size: 0.85rem;
  line-height: 1.45;
  word-break: break-word;
}
.detail-mini-map, .detail-mini-map:visited {
  color: #b8426b !important;
  font-size: 0.83rem;
  font-weight: 600;
  text-decoration: underline !important;
  margin-left: 6px;
  white-space: nowrap;
}
.detail-mini-socials {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 7px;
  margin-top: 9px;
}
.detail-mini-socials.no-top {
  margin-top: 0;
}
.detail-social-pill, .detail-social-pill:visited {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 11px;
  border-radius: 999px;
  background: #fff5f9;
  border: 1px solid #ecc0d2;
  color: #63344a !important;
  font-size: 0.8rem;
  font-weight: 600;
  text-decoration: none !important;
}
.detail-social-pill:hover {
  background: #fae2ec;
  border-color: #df82a6;
}
.detail-social-pill svg {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
  display: block;
}
</style>""",
        unsafe_allow_html=True,
    )


def inject_admin_css():
    st.markdown(
        """<style>
.stApp {
  background: linear-gradient(160deg, #fff5f8 0%, #fde6ef 100%) !important;
  color: #5a3546;
}
[data-testid="stHeader"] {
  background: transparent !important;
}
[data-testid="stHeader"] button, [data-testid="stToolbar"] {
  color: #7c485e !important;
}
[data-testid="stSidebar"] {
  background: #fff1f6 !important;
  border-right: 1px solid #f0c7d8;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] span {
  color: #5a3546 !important;
}
.block-container h1,
.block-container h2,
.block-container h3 {
  color: #8f3c5e !important;
}
.block-container p,
.block-container label,
.block-container small {
  color: #5a3546;
}
[data-testid="stExpander"] {
  background: rgba(255, 255, 255, 0.78) !important;
  border: 1px solid #f0c2d4 !important;
  border-radius: 14px !important;
}
[data-testid="stVerticalBlockBorderWrapper"] {
  background: rgba(255, 255, 255, 0.78);
  border-color: #f0c2d4 !important;
  border-radius: 12px !important;
}
[data-testid="stForm"] {
  background: rgba(255, 255, 255, 0.88) !important;
  border: 1px solid #f2cad9 !important;
  border-radius: 12px !important;
  padding: 16px !important;
}
[data-testid="stForm"] input,
[data-testid="stForm"] textarea,
.block-container input,
.block-container textarea {
  background: #ffffff !important;
  color: #522e3e !important;
  border-color: #ecc2d3 !important;
}
[data-testid="stForm"] [data-baseweb="select"] > div {
  background: #ffffff !important;
  color: #522e3e !important;
  border-color: #ecc2d3 !important;
}
[data-testid="stForm"] [data-baseweb="select"] span,
[data-testid="stForm"] [data-baseweb="select"] div {
  color: #522e3e !important;
}
[data-testid="stFileUploaderDropzone"] {
  background: #fffafc !important;
  border: 1.5px dashed #e5a9c0 !important;
  border-radius: 10px !important;
}
[data-testid="stFileUploaderDropzone"] * {
  color: #63374b !important;
}
[data-testid="stFileUploaderDropzone"] button {
  background: #fae2ec !important;
  border: 1px solid #e6b4c8 !important;
  color: #6b324c !important;
}
[data-testid="stFileUploader"] small,
[data-testid="stFileUploaderFileName"],
[data-testid="stFileUploader"] [data-testid="stFileUploaderFile"] * {
  color: #63374b !important;
}
[data-testid="stFormSubmitButton"] button,
.block-container [data-testid="stBaseButton-primary"],
.block-container [data-testid="stBaseButton-secondary"] {
  background: #f3c1d4 !important;
  color: #522338 !important;
  border: 1px solid #e6a4be !important;
  font-weight: 700 !important;
  border-radius: 9px !important;
}
[data-testid="stFormSubmitButton"] button:hover,
.block-container [data-testid="stBaseButton-primary"]:hover,
.block-container [data-testid="stBaseButton-secondary"]:hover {
  background: #eaadc5 !important;
  border-color: #d98aa9 !important;
  color: #42192c !important;
}
</style>""",
        unsafe_allow_html=True,
    )


def build_product_card_html(item: tuple, selected_cat: str = "Tất cả") -> str:
    p_id, name, price, qty, img_path, category, sale_price = item
    qty_int = int(qty or 0)
    is_sold_out = qty_int <= 0
    clean_price = (price or "Liên hệ").strip()
    clean_sale = (sale_price or "").strip()
    has_sale = bool(clean_sale)

    safe_name = html.escape(name or "Sản phẩm")
    safe_price = html.escape(clean_price)
    safe_sale = html.escape(clean_sale)
    detail_url = (
        make_query_url(cat=selected_cat, item=p_id)
        if selected_cat != "Tất cả"
        else make_query_url(item=p_id)
    )
    safe_detail_url = html.escape(detail_url, quote=True)

    data_uri = image_to_data_uri(img_path)
    img_html = (
        f'<img src="{data_uri}" alt="{safe_name}" />'
        if data_uri
        else '<span class="no-img">Không có ảnh</span>'
    )
    sold_cls = " is-sold-out" if is_sold_out else ""
    sale_badge_html = (
        '<div class="sale-badge">SALE</div>' if (has_sale and not is_sold_out) else ""
    )
    overlay_html = (
        '<div class="sold-out-overlay"><span class="sold-out-badge">HẾT HÀNG</span></div>'
        if is_sold_out
        else ""
    )
    if is_sold_out:
        footer_html = '<div class="hero-footer sold-out">Hết hàng</div>'
    elif has_sale:
        footer_html = (
            f'<div class="hero-footer">'
            f'<div class="hero-price-new">{safe_sale}</div>'
            f'<div class="hero-price-old">{safe_price}</div>'
            f"</div>"
        )
    else:
        footer_html = f'<div class="hero-footer">{safe_price}</div>'

    return (
        f'<a class="hero-card" href="{safe_detail_url}" target="_self">'
        f'<div class="hero-img-wrap{sold_cls}">'
        f"{sale_badge_html}{img_html}{overlay_html}"
        f'<div class="hero-name-overlay"><div class="hero-name">{safe_name}</div></div>'
        f"</div>"
        f"{footer_html}"
        f"</a>"
    )


def render_shop_header_and_tabs(logo_path: str, all_tabs: list, selected_cat: str):
    logo_html = build_logo_html(logo_path, "shop-logo-img")
    safe_shop_name = html.escape(SHOP_NAME)
    safe_status = html.escape(SHOP_STATUS_TEXT)
    header_html = (
        f'<div class="shop-header">'
        f"{logo_html}"
        f'<div class="shop-header-meta">'
        f'<div class="shop-title">{safe_shop_name}</div>'
        f'<div class="shop-status"><span class="status-dot"></span><span>{safe_status}</span></div>'
        f"</div>"
        f"</div>"
    )
    tabs_parts = ['<nav class="hero-tabs">']
    for tab in all_tabs:
        active_cls = " active" if tab == selected_cat else ""
        tab_url = make_query_url(cat=tab) if tab != "Tất cả" else "?"
        safe_tab_url = html.escape(tab_url, quote=True)
        safe_tab_label = html.escape(tab)
        tabs_parts.append(
            f'<a class="hero-tab{active_cls}" href="{safe_tab_url}" target="_self">{safe_tab_label}</a>'
        )
    tabs_parts.append("</nav>")
    st.markdown(header_html + "".join(tabs_parts), unsafe_allow_html=True)


def render_shop_footer(settings: dict):
    clean_addr = (settings.get("shop_address") or "").strip()
    clean_maps = sanitize_http_url(settings.get("shop_maps_link", ""))
    socials = get_social_links(settings)
    has_addr = bool(clean_addr or clean_maps)
    has_socials = bool(socials)

    if not has_addr and not has_socials:
        safe_shop = html.escape(SHOP_NAME)
        st.markdown(
            f'<footer class="shop-footer-card">'
            f'<div class="footer-block-title">📍 Địa chỉ & Mạng xã hội của {safe_shop}</div>'
            f'<div class="footer-empty-hint">Chưa cập nhật địa chỉ và link mạng xã hội. Bạn có thể thêm trong mục Quản lý Shop (Admin).</div>'
            f"</footer>",
            unsafe_allow_html=True,
        )
        return

    sections = []
    if has_addr:
        addr_html = (
            f'<div class="footer-address-text">{html.escape(clean_addr).replace(chr(10), "<br>")}</div>'
            if clean_addr
            else ""
        )
        maps_html = (
            f'<a class="footer-map-link" href="{html.escape(clean_maps, quote=True)}" '
            f'target="_blank" rel="noopener noreferrer">🗺️ Xem trên Google Maps</a>'
            if clean_maps
            else ""
        )
        sections.append(
            f'<div><div class="footer-block-title">📍 Địa chỉ shop</div>{addr_html}{maps_html}</div>'
        )

    if has_socials:
        pills = []
        for s_key, s_label, s_url in socials:
            icon_svg = SOCIAL_ICONS.get(s_key, SOCIAL_ICONS["other"])
            safe_label = html.escape(s_label)
            safe_url = html.escape(s_url, quote=True)
            pills.append(
                f'<a class="social-pill" href="{safe_url}" target="_blank" '
                f'rel="noopener noreferrer">{icon_svg}<span>{safe_label}</span></a>'
            )
        sections.append(
            f'<div><div class="footer-block-title">💌 Kết nối với {html.escape(SHOP_NAME)}</div>'
            f'<div class="social-links-wrap">{"".join(pills)}</div></div>'
        )

    grid_cls = "shop-footer-grid" if len(sections) == 2 else "shop-footer-grid single-col"
    st.markdown(
        f'<footer class="shop-footer-card"><div class="{grid_cls}">{"".join(sections)}</div></footer>',
        unsafe_allow_html=True,
    )


def render_detail_mini_footer(settings: dict):
    clean_addr = (settings.get("shop_address") or "").strip()
    clean_maps = sanitize_http_url(settings.get("shop_maps_link", ""))
    socials = get_social_links(settings)
    if not clean_addr and not clean_maps and not socials:
        return

    parts = []
    if clean_addr or clean_maps:
        addr_text = f"📍 {html.escape(clean_addr.replace(chr(10), ', '))}" if clean_addr else "📍 Địa chỉ shop"
        map_link = (
            f'<a class="detail-mini-map" href="{html.escape(clean_maps, quote=True)}" '
            f'target="_blank" rel="noopener noreferrer">Xem bản đồ</a>'
            if clean_maps
            else ""
        )
        parts.append(f'<div class="detail-mini-addr">{addr_text}{map_link}</div>')

    if socials:
        pills = []
        for s_key, s_label, s_url in socials:
            icon_svg = SOCIAL_ICONS.get(s_key, SOCIAL_ICONS["other"])
            safe_label = html.escape(s_label)
            safe_url = html.escape(s_url, quote=True)
            pills.append(
                f'<a class="detail-social-pill" href="{safe_url}" target="_blank" '
                f'rel="noopener noreferrer">{icon_svg}<span>{safe_label}</span></a>'
            )
        cls = "detail-mini-socials" if parts else "detail-mini-socials no-top"
        parts.append(f'<div class="{cls}">{"".join(pills)}</div>')

    st.markdown(f'<div class="detail-mini-footer">{"".join(parts)}</div>', unsafe_allow_html=True)


# --- MENU ĐIỀU HƯỚNG BÊN TRÁI ---
st.sidebar.title("🛍️ MENU")
page = st.sidebar.radio("Chọn trang:", ["Gian hàng (Khách)", "Quản lý Shop (Admin)"])
settings = get_settings()
categories = get_categories(settings)
logo_path = settings.get("logo_path", "")
ai_enabled = settings.get("ai_enabled", "0") == "1"
ai_model_url = sanitize_http_url(settings.get("ai_model_url", ""))

# ==========================================
# 1. GIAO DIỆN KHÁCH HÀNG
# ==========================================
if page == "Gian hàng (Khách)":
    all_tabs = ["Tất cả"] + categories + [FEEDBACK_TAB]
    cat_param = st.query_params.get("cat")
    selected_cat = cat_param if cat_param in all_tabs else "Tất cả"

    item_param = st.query_params.get("item")
    selected_item_id = None
    if selected_cat != FEEDBACK_TAB and item_param is not None:
        try:
            selected_item_id = int(str(item_param))
        except ValueError:
            selected_item_id = None

    selected_product = None
    if selected_item_id is not None:
        with closing(get_conn()) as conn:
            selected_product = conn.execute(
                "SELECT id, name, price, quantity, image_path, category, sale_price FROM products WHERE id = ?",
                (selected_item_id,),
            ).fetchone()

    # --- 1A. TRANG FEEDBACK KHÁCH HÀNG ---
    if selected_cat == FEEDBACK_TAB:
        inject_gallery_css()
        render_shop_header_and_tabs(logo_path, all_tabs, selected_cat)

        st.markdown(
            '<div class="fb-heading">💬 Đánh giá & Feedback từ khách hàng</div>',
            unsafe_allow_html=True,
        )

        if fb_flash := st.session_state.pop("fb_flash_msg", None):
            st.success(fb_flash)

        with st.form("feedback_form", clear_on_submit=True):
            fb_name = st.text_input("Tên của bạn (để trống nếu muốn ẩn danh):")
            fb_rating = st.selectbox(
                "Số sao đánh giá:",
                options=[5, 4, 3, 2, 1],
                format_func=lambda x: "★" * x + "☆" * (5 - x) + f"  ({x}/5)",
            )
            fb_comment = st.text_area(
                "Bình luận / cảm nhận của bạn:",
                placeholder="Chất vải đẹp, giao hàng nhanh...",
                height=100,
            )
            fb_image = st.file_uploader(
                "Tải ảnh feedback lên (tùy chọn):",
                type=["jpg", "jpeg", "png", "webp"],
            )
            if st.form_submit_button("Gửi feedback"):
                clean_comment = fb_comment.strip()
                if not clean_comment and fb_image is None:
                    st.warning("Vui lòng nhập bình luận hoặc tải ảnh lên trước khi gửi!")
                else:
                    saved_fb_img = ""
                    if fb_image is not None:
                        try:
                            saved_fb_img = save_uploaded_image(fb_image, prefix="fb_")
                        except Exception:
                            st.error("File ảnh không hợp lệ. Vui lòng chọn JPG, PNG hoặc WEBP.")
                            st.stop()
                    author = fb_name.strip() or "Khách hàng"
                    now_str = datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M")
                    with closing(get_conn()) as conn:
                        with conn:
                            conn.execute(
                                "INSERT INTO feedbacks (customer_name, rating, comment, image_path, created_at) VALUES (?, ?, ?, ?, ?)",
                                (author, int(fb_rating), clean_comment, saved_fb_img, now_str),
                            )
                    st.session_state["fb_flash_msg"] = "Cảm ơn bạn đã gửi feedback cho shop!"
                    st.rerun()

        with closing(get_conn()) as conn:
            feedbacks = conn.execute(
                "SELECT id, customer_name, rating, comment, image_path, created_at FROM feedbacks ORDER BY id DESC"
            ).fetchall()

        st.markdown(
            f'<div class="fb-sub-heading">📝 Tất cả đánh giá ({len(feedbacks)})</div>',
            unsafe_allow_html=True,
        )

        if not feedbacks:
            st.markdown(
                '<div class="empty-gallery">Chưa có feedback nào. Bạn hãy là người đầu tiên gửi đánh giá nhé!</div>',
                unsafe_allow_html=True,
            )
        else:
            fb_parts = ['<div class="fb-list">']
            for fb in feedbacks:
                fb_id, author, rating, comment, fb_img_path, created_at = fb
                stars_n = max(1, min(5, int(rating or 5)))
                stars_str = "★" * stars_n + "☆" * (5 - stars_n)
                safe_author = html.escape(author or "Khách hàng")
                safe_time = html.escape(created_at or "")
                comment_html = (
                    f'<div class="fb-comment">{html.escape(comment).replace(chr(10), "<br>")}</div>'
                    if (comment or "").strip()
                    else ""
                )
                data_uri = image_to_data_uri(fb_img_path)
                img_block = (
                    f'<div class="fb-img-wrap"><img src="{data_uri}" alt="Feedback từ {safe_author}" /></div>'
                    if data_uri
                    else ""
                )
                fb_parts.append(
                    f'<div class="fb-card">'
                    f'<div class="fb-card-top">'
                    f'<div class="fb-author">{safe_author}</div>'
                    f'<div class="fb-time">{safe_time}</div>'
                    f"</div>"
                    f'<div class="fb-stars">{stars_str}</div>'
                    f"{comment_html}"
                    f"{img_block}"
                    f"</div>"
                )
            fb_parts.append("</div>")
            st.markdown("".join(fb_parts), unsafe_allow_html=True)

        render_shop_footer(settings)

    # --- 1B. TRANG CHI TIẾT SẢN PHẨM ---
    elif selected_product is not None:
        inject_detail_css()
        p_id, name, price, qty, img_path, category, sale_price = selected_product
        qty_int = int(qty or 0)
        is_sold_out = qty_int <= 0
        clean_price = (price or "Liên hệ").strip()
        clean_sale = (sale_price or "").strip()
        has_sale = bool(clean_sale)

        safe_shop_name = html.escape(SHOP_NAME)
        safe_name = html.escape(name or "Sản phẩm")
        safe_price = html.escape(clean_price)
        safe_sale = html.escape(clean_sale)
        safe_status = html.escape(SHOP_STATUS_TEXT)
        back_url = make_query_url(cat=selected_cat) if selected_cat != "Tất cả" else "?"
        safe_back_url = html.escape(back_url, quote=True)

        detail_logo_html = build_logo_html(logo_path, "detail-logo-img")
        data_uri = image_to_data_uri(img_path)
        img_html = (
            f'<img src="{data_uri}" alt="{safe_name}" />'
            if data_uri
            else '<span class="no-img-detail">Không có ảnh</span>'
        )
        sale_badge_html = (
            '<div class="sale-badge-detail">SALE</div>'
            if (has_sale and not is_sold_out)
            else ""
        )
        overlay_html = (
            '<div class="sold-out-overlay"><span class="sold-out-badge">HẾT HÀNG</span></div>'
            if is_sold_out
            else ""
        )
        sold_cls = " is-sold-out" if is_sold_out else ""

        if has_sale:
            price_block_html = (
                f'<div class="detail-price-box">'
                f'<div class="detail-price">{safe_sale}</div>'
                f'<div class="detail-price-old">{safe_price}</div>'
                f"</div>"
            )
        else:
            price_block_html = f'<div class="detail-price">{safe_price}</div>'

        qty_html = (
            '<div class="detail-qty sold-out">Hết hàng (SL: 0)</div>'
            if is_sold_out
            else f'<div class="detail-qty">Số lượng: {qty_int}</div>'
        )

        if not is_sold_out:
            if has_sale:
                msg = f"Chào shop, mình muốn đặt mua món: {name} (Giá sale: {clean_sale}, giá gốc: {clean_price})"
            else:
                msg = f"Chào shop, mình muốn đặt mua món: {name} (Giá: {clean_price})"
            msg_link = build_messenger_link(settings.get("messenger_link", ""), msg)
            safe_msg_link = html.escape(msg_link, quote=True)
            action_html = (
                f'<a class="messenger-btn" href="{safe_msg_link}" target="_blank" '
                f'rel="noopener noreferrer">💬 Đặt hàng qua Messenger</a>'
            )
        else:
            action_html = '<div class="soldout-btn">🚫 Đã hết hàng</div>'

        detail_html = (
            f'<div class="detail-brand-bar">'
            f"{detail_logo_html}"
            f'<div class="detail-brand-name">{safe_shop_name}</div>'
            f"</div>"
            f'<div class="detail-card">'
            f'<div class="detail-img-wrap{sold_cls}">'
            f'<a class="detail-back" href="{safe_back_url}" target="_self" title="Quay lại">&#8592;</a>'
            f"{sale_badge_html}{img_html}{overlay_html}"
            f"</div>"
            f'<div class="detail-body">'
            f'<div class="detail-price-row">{price_block_html}{qty_html}</div>'
            f'<div class="detail-name">{safe_name}</div>'
            f'<div class="detail-status"><span class="detail-status-dot"></span><span>{safe_status}</span></div>'
            f"{action_html}"
            f"</div>"
            f"</div>"
            f'<div class="back-text-wrap">'
            f'<a class="back-text-link" href="{safe_back_url}" target="_self">&#8592; Quay lại gian hàng</a>'
            f"</div>"
        )
        st.markdown(detail_html, unsafe_allow_html=True)
        render_detail_mini_footer(settings)

    # --- 1C. TRANG DANH SÁCH SẢN PHẨM ---
    else:
        inject_gallery_css()
        render_shop_header_and_tabs(logo_path, all_tabs, selected_cat)

        with closing(get_conn()) as conn:
            all_products = conn.execute(
                "SELECT id, name, price, quantity, image_path, category, sale_price FROM products ORDER BY id DESC"
            ).fetchall()

        if selected_cat == "Tất cả":
            products = all_products
        else:
            products = [p for p in all_products if p[5] == selected_cat]

        if not products:
            empty_msg = (
                "Shop hiện chưa đăng sản phẩm nào. Mở menu bên trái vào Quản lý Shop (Admin) để đăng đồ nhé!"
                if selected_cat == "Tất cả"
                else f"Hiện chưa có sản phẩm nào trong mục {html.escape(selected_cat)}."
            )
            st.markdown(
                f'<div class="empty-gallery">{empty_msg}</div>', unsafe_allow_html=True
            )
        else:
            grid_parts = ['<div class="hero-grid">']
            for item in products:
                grid_parts.append(build_product_card_html(item, selected_cat))
            grid_parts.append("</div>")
            st.markdown("".join(grid_parts), unsafe_allow_html=True)

        # --- KHU VỰC AI GỢI Ý DỰA TRÊN ẢNH ĐỒ (THỊ GIÁC MÁY TÍNH) ---
        if ai_enabled:
            st.divider()
            status_pill = (
                '<span class="ai-pill-live">● Đã kết nối model AI</span>'
                if ai_model_url
                else '<span class="ai-pill-demo">Chế độ chờ gắn model</span>'
            )
            st.markdown(
                f'<div class="ai-header-card">'
                f'<div class="ai-title-row">'
                f'<div class="ai-heading">✨ AI Gợi ý đồ từ hình ảnh</div>'
                f"{status_pill}"
                f"</div>"
                f'<div class="ai-desc">Tải ảnh món đồ bạn thích hoặc đang có sẵn, AI thị giác máy tính sẽ phân tích và gợi ý những mẫu phù hợp tại shop.</div>'
                f"</div>",
                unsafe_allow_html=True,
            )

            ai_file = st.file_uploader(
                "Tải ảnh món đồ lên để AI gợi ý:",
                type=["jpg", "jpeg", "png", "webp"],
                key="ai_query_uploader",
            )

            if ai_file is None:
                st.session_state.pop("ai_last_state", None)
            else:
                img_bytes = ai_file.getvalue()
                img_digest = hashlib.sha256(img_bytes).hexdigest()
                try:
                    preview_img = ImageOps.exif_transpose(Image.open(io.BytesIO(img_bytes))).convert("RGB")
                except Exception:
                    st.error("File ảnh không hợp lệ. Vui lòng chọn ảnh JPG, PNG hoặc WEBP.")
                else:
                    ac1, ac2 = st.columns([1, 2])
                    with ac1:
                        st.image(preview_img, caption="Ảnh bạn đã tải lên", use_container_width=True)
                    with ac2:
                        st.caption(
                            f"Kích thước ảnh: {preview_img.width} × {preview_img.height} px"
                        )
                        if st.button("🔍 Phân tích ảnh & gợi ý đồ", key="run_ai_cv_btn"):
                            with st.spinner("Đang phân tích hình ảnh..."):
                                res = run_cv_model_inference(
                                    image_bytes=img_bytes,
                                    image_obj=preview_img,
                                    model_url=ai_model_url,
                                    products=all_products,
                                    categories=categories,
                                )
                            st.session_state["ai_last_state"] = {
                                "digest": img_digest,
                                "result": res,
                            }

                        saved_state = st.session_state.get("ai_last_state")
                        if saved_state and saved_state.get("digest") == img_digest:
                            res = saved_state["result"]
                            if res.get("error"):
                                st.error(res["error"])
                            else:
                                color_label = html.escape(res.get("color_label", ""))
                                color_hex = html.escape(res.get("color_hex", "#f3c1d4"))
                                safe_msg = html.escape(res.get("message", ""))
                                pred_cat = html.escape(res.get("predicted_category", ""))
                                tags = res.get("labels") or []
                                cat_line = (
                                    f'<div style="font-size:0.9rem;font-weight:700;color:#8f3c5e;margin-bottom:4px;">Nhóm đồ dự đoán: {pred_cat}</div>'
                                    if pred_cat
                                    else ""
                                )
                                tags_html = (
                                    '<div class="ai-tag-list">'
                                    + "".join(
                                        f'<span class="ai-tag">#{html.escape(t)}</span>'
                                        for t in tags
                                    )
                                    + "</div>"
                                    if tags
                                    else ""
                                )
                                st.markdown(
                                    f'<div class="ai-result-card">'
                                    f'<div class="ai-color-row">'
                                    f'<span class="ai-color-swatch" style="background:{color_hex};"></span>'
                                    f'<span>Tông màu ước lượng: {color_label}</span>'
                                    f"</div>"
                                    f"{cat_line}"
                                    f'<div style="font-size:0.92rem;line-height:1.45;">{safe_msg}</div>'
                                    f"{tags_html}"
                                    f"</div>",
                                    unsafe_allow_html=True,
                                )

                    saved_state = st.session_state.get("ai_last_state")
                    if saved_state and saved_state.get("digest") == img_digest:
                        res = saved_state["result"]
                        if not res.get("error"):
                            product_by_id = {p[0]: p for p in all_products}
                            rec_items = [
                                product_by_id[rid]
                                for rid in (res.get("recommended_ids") or [])
                                if rid in product_by_id
                            ]
                            if rec_items:
                                heading_text = (
                                    "Mẫu còn hàng gợi ý (xem trước giao diện)"
                                    if res.get("mode") == "demo"
                                    else "Sản phẩm AI gợi ý cho bạn"
                                )
                                st.markdown(
                                    f'<div class="fb-sub-heading" style="margin-top:16px;">{heading_text}</div>',
                                    unsafe_allow_html=True,
                                )
                                ai_grid = ['<div class="ai-grid">']
                                for item in rec_items:
                                    ai_grid.append(build_product_card_html(item, selected_cat))
                                ai_grid.append("</div>")
                                st.markdown("".join(ai_grid), unsafe_allow_html=True)
                            elif not all_products:
                                st.info("Shop chưa có sản phẩm nào để gợi ý.")
                            else:
                                st.info("Chưa tìm thấy sản phẩm phù hợp với ảnh vừa tải.")

        render_shop_footer(settings)

# ==========================================
# 2. GIAO DIỆN QUẢN TRỊ (ADMIN)
# ==========================================
elif page == "Quản lý Shop (Admin)":
    inject_admin_css()
    st.title("⚙️ QUẢN LÝ CỬA HÀNG")

    pwd = st.text_input("Nhập mật khẩu Admin để mở khóa:", type="password")
    if not pwd:
        st.info("Vui lòng nhập mật khẩu quản trị để tiếp tục.")
        st.stop()
    if not hmac.compare_digest(pwd, get_admin_password()):
        st.error("Mật khẩu chưa đúng.")
        st.stop()

    if flash := st.session_state.pop("flash_msg", None):
        st.success(flash)

    # Cài đặt Logo web (upload ảnh), Link Messenger, Loại quần áo & AI Thị giác máy tính
    with st.expander("🖼️ Logo web, Link Messenger, Loại quần áo & AI Gợi ý ảnh", expanded=True):
        if "logo_uploader_ver" not in st.session_state:
            st.session_state["logo_uploader_ver"] = 0

        with st.form("settings_form"):
            st.markdown("**Logo cửa hàng**")
            preview_uri = image_to_data_uri(logo_path)
            if preview_uri:
                st.markdown(
                    f'<div style="display:flex;align-items:center;gap:12px;margin:2px 0 10px;">'
                    f'<img src="{preview_uri}" alt="Logo hiện tại" '
                    f'style="width:62px;height:62px;border-radius:50%;object-fit:cover;border:2.5px solid #e79ab7;background:#fff;" />'
                    f'<span style="font-size:0.9rem;color:#6e4456;">Logo hiện tại đang hiển thị trên web.</span>'
                    f"</div>",
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    '<div style="display:flex;align-items:center;gap:12px;margin:2px 0 10px;">'
                    '<div style="width:62px;height:62px;border-radius:50%;border:2.5px solid #e79ab7;background:#fff;display:flex;align-items:center;justify-content:center;font-size:1.7rem;">🛍️</div>'
                    '<span style="font-size:0.9rem;color:#6e4456;">Chưa tải ảnh logo (đang dùng icon mặc định).</span>'
                    "</div>",
                    unsafe_allow_html=True,
                )

            logo_upload = st.file_uploader(
                "Tải ảnh Logo web (bỏ trống nếu giữ logo hiện tại):",
                type=["jpg", "jpeg", "png", "webp"],
                key=f"logo_uploader_{st.session_state['logo_uploader_ver']}",
            )
            remove_logo = (
                st.checkbox("Gỡ logo hiện tại (quay về icon mặc định)")
                if (logo_path and os.path.isfile(logo_path))
                else False
            )

            st.divider()
            new_link = st.text_input(
                "Dán link Messenger đặt hàng (VD: https://m.me/tenpage):",
                value=settings.get("messenger_link", "https://m.me"),
            )
            new_cats = st.text_input(
                "Các loại quần áo (ngăn cách bằng dấu phẩy; tab Feedback luôn tự hiển thị ở cuối):",
                value=settings.get("categories", DEFAULT_CATEGORIES),
            )

            st.divider()
            st.markdown("**AI Gợi ý đồ từ hình ảnh (Thị giác máy tính)**")
            enable_ai = st.checkbox(
                "Bật khu vực tải ảnh & AI gợi ý trên trang khách hàng",
                value=ai_enabled,
            )
            new_ai_url = st.text_input(
                "Link API model AI thị giác máy tính (để trống nếu chưa gắn model):",
                value=settings.get("ai_model_url", ""),
                placeholder="VD: https://api-model-cua-ban.com/predict",
            )
            st.caption(
                "Khi gắn link, web sẽ gửi POST JSON (image_base64, categories, products) tới API model thị giác máy tính "
                "và nhận về recommended_ids hoặc predicted_category / labels."
            )

            if st.form_submit_button("Lưu cài đặt", type="primary"):
                cleaned_ai_url = ""
                if new_ai_url.strip():
                    cleaned_ai_url = sanitize_http_url(new_ai_url)
                    if not cleaned_ai_url:
                        st.error("Link model AI chưa hợp lệ. Vui lòng nhập URL bắt đầu bằng http:// hoặc https://.")
                        st.stop()

                old_logo_path = logo_path
                new_logo_path = old_logo_path
                logo_changed = False

                if logo_upload is not None:
                    try:
                        new_logo_path = save_uploaded_image(
                            logo_upload, prefix="logo_", max_size=512
                        )
                        logo_changed = True
                    except Exception:
                        st.error("File ảnh logo không hợp lệ. Vui lòng chọn JPG, PNG hoặc WEBP.")
                        st.stop()
                elif remove_logo:
                    new_logo_path = ""
                    logo_changed = True

                cleaned_link = sanitize_http_url(new_link) or "https://m.me"
                cleaned_cats = new_cats.strip() or DEFAULT_CATEGORIES
                with closing(get_conn()) as conn:
                    with conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES ('logo_path', ?)",
                            (new_logo_path,),
                        )
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES ('messenger_link', ?)",
                            (cleaned_link,),
                        )
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES ('categories', ?)",
                            (cleaned_cats,),
                        )
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES ('ai_enabled', ?)",
                            ("1" if enable_ai else "0",),
                        )
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES ('ai_model_url', ?)",
                            (cleaned_ai_url,),
                        )

                if logo_changed and old_logo_path and old_logo_path != new_logo_path:
                    safe_remove_file(old_logo_path)
                if logo_upload is not None:
                    st.session_state["logo_uploader_ver"] += 1

                st.session_state["flash_msg"] = "Đã lưu cài đặt!"
                st.rerun()

    # Cài đặt địa chỉ shop & các trang mạng xã hội
    with st.expander("📍 Địa chỉ shop & Trang mạng xã hội", expanded=True):
        with st.form("contact_social_form"):
            new_address = st.text_area(
                "Địa chỉ shop (để trống nếu không hiển thị):",
                value=settings.get("shop_address", ""),
                placeholder="VD: Số 123 đường ..., Phường ..., Quận/Huyện ..., Tỉnh/TP ...",
                height=85,
            )
            new_maps = st.text_input(
                "Link Google Maps (tùy chọn — để khách bấm xem chỉ đường):",
                value=settings.get("shop_maps_link", ""),
                placeholder="https://maps.app.goo.gl/...",
            )

            st.divider()
            st.markdown("**Các trang mạng xã hội** *(bỏ trống mục nào thì web sẽ tự ẩn nút đó)*")
            sc_left, sc_right = st.columns(2)
            social_inputs = {}
            for idx, (s_key, s_label, s_placeholder) in enumerate(SOCIAL_PLATFORMS):
                target_col = sc_left if idx % 2 == 0 else sc_right
                with target_col:
                    social_inputs[s_key] = st.text_input(
                        f"{s_label}:",
                        value=settings.get(s_key, ""),
                        placeholder=s_placeholder,
                    )

            new_other_socials = st.text_area(
                "Các trang mạng xã hội khác (tùy chọn — mỗi dòng nhập: Tên | Link):",
                value=settings.get("other_socials", ""),
                placeholder="VD:\nYouTube | https://youtube.com/@motxiu2hand\nLemon8 | https://lemon8-app.com/@motxiu2hand",
                height=85,
            )

            if st.form_submit_button("💾 Lưu địa chỉ & mạng xã hội", type="primary"):
                errors = []
                cleaned_maps = ""
                if new_maps.strip():
                    cleaned_maps = sanitize_http_url(new_maps)
                    if not cleaned_maps:
                        errors.append("Link Google Maps chưa hợp lệ.")

                cleaned_socials = {}
                for s_key, s_label, _s_ph in SOCIAL_PLATFORMS:
                    raw_s = social_inputs[s_key]
                    if raw_s.strip():
                        cleaned_s = (
                            sanitize_zalo_url(raw_s)
                            if s_key == "social_zalo"
                            else sanitize_http_url(raw_s)
                        )
                        if not cleaned_s:
                            errors.append(f"Đường dẫn {s_label} chưa hợp lệ.")
                        cleaned_socials[s_key] = cleaned_s
                    else:
                        cleaned_socials[s_key] = ""

                valid_others, invalid_others = parse_other_socials(new_other_socials)
                if invalid_others:
                    errors.append(
                        "Có dòng chưa đúng định dạng trong mục 'Các trang mạng xã hội khác': "
                        + "; ".join(invalid_others)
                    )

                if errors:
                    for err in errors:
                        st.error(err)
                    st.stop()

                cleaned_other_text = "\n".join(
                    f"{lbl} | {url}" for _k, lbl, url in valid_others
                )
                with closing(get_conn()) as conn:
                    with conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES ('shop_address', ?)",
                            (new_address.strip(),),
                        )
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES ('shop_maps_link', ?)",
                            (cleaned_maps,),
                        )
                        for s_key, s_val in cleaned_socials.items():
                            conn.execute(
                                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                                (s_key, s_val),
                            )
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES ('other_socials', ?)",
                            (cleaned_other_text,),
                        )

                st.session_state["flash_msg"] = "Đã lưu địa chỉ & các trang mạng xã hội!"
                st.rerun()

    # Upload sản phẩm mới
    with st.expander("➕ Đăng bán món đồ mới", expanded=True):
        with st.form("add_form", clear_on_submit=True):
            p_name = st.text_input("Tên món đồ (VD: Áo khoác Jean):")
            p_category = st.selectbox("Loại quần áo:", options=categories)
            col_p1, col_p2 = st.columns(2)
            with col_p1:
                p_price = st.text_input("Giá gốc / Giá bán (VD: 120.000đ):")
            with col_p2:
                p_sale = st.text_input("Giá sale (để trống nếu không sale, VD: 89.000đ):")
            p_qty = st.number_input("Số lượng:", min_value=0, value=1, step=1)
            uploaded_file = st.file_uploader(
                "Chọn ảnh món đồ:", type=["jpg", "jpeg", "png", "webp"]
            )

            if st.form_submit_button("Đăng sản phẩm", type="primary"):
                if p_name.strip() and p_price.strip() and uploaded_file is not None:
                    try:
                        file_path = save_uploaded_image(uploaded_file)
                    except Exception:
                        st.error("File ảnh không hợp lệ. Vui lòng chọn ảnh JPG, PNG hoặc WEBP.")
                    else:
                        with closing(get_conn()) as conn:
                            with conn:
                                conn.execute(
                                    "INSERT INTO products (name, price, quantity, image_path, category, sale_price) VALUES (?, ?, ?, ?, ?, ?)",
                                    (
                                        p_name.strip(),
                                        p_price.strip(),
                                        int(p_qty),
                                        file_path,
                                        p_category,
                                        p_sale.strip(),
                                    ),
                                )
                        st.session_state["flash_msg"] = f"Đã đăng: {p_name.strip()}"
                        st.rerun()
                else:
                    st.error("Vui lòng điền đủ tên, giá và chọn ảnh!")

    # Lấy danh sách sản phẩm một lần cho mục Sale và Kho hàng
    with closing(get_conn()) as conn:
        products = conn.execute(
            "SELECT id, name, price, quantity, image_path, category, sale_price FROM products ORDER BY id DESC"
        ).fetchall()

    # Quản lý Sale nhanh
    with st.expander("🏷️ Quản lý Sale sản phẩm", expanded=False):
        if not products:
            st.caption("Chưa có sản phẩm nào để cài đặt sale.")
        else:
            product_map = {
                item[0]: f"#{item[0]} - {item[1]} (Giá gốc: {item[2]})"
                for item in products
            }
            with st.form("quick_sale_form", clear_on_submit=True):
                target_id = st.selectbox(
                    "Chọn sản phẩm cần giảm giá:",
                    options=list(product_map.keys()),
                    format_func=lambda pid: product_map[pid],
                )
                target_sale = st.text_input("Giá sale mới (VD: 79.000đ):")
                if st.form_submit_button("🏷️ Áp dụng sale", type="primary"):
                    if not target_sale.strip():
                        st.error("Vui lòng nhập giá sale mới!")
                    else:
                        with closing(get_conn()) as conn:
                            with conn:
                                conn.execute(
                                    "UPDATE products SET sale_price = ? WHERE id = ?",
                                    (target_sale.strip(), target_id),
                                )
                        st.session_state.pop(f"edit_sale_{target_id}", None)
                        st.session_state["flash_msg"] = "Đã cập nhật giá sale!"
                        st.rerun()

            on_sale_items = [item for item in products if (item[6] or "").strip()]
            if on_sale_items:
                st.markdown("**Danh sách đang sale:**")
                for item in on_sale_items:
                    p_id, name, price, qty, img_path, category, sale_price = item
                    sc1, sc2, sc3 = st.columns([3, 2, 1])
                    with sc1:
                        st.markdown(f"**{html.escape(name or '')}**")
                    with sc2:
                        st.markdown(
                            f'<div style="line-height:1.25;">'
                            f'<div style="color:#c24b75;font-weight:700;font-size:1rem;">{html.escape((sale_price or "").strip())}</div>'
                            f'<div style="color:#8f6d7b;font-size:0.8rem;text-decoration:line-through;">{html.escape((price or "").strip())}</div>'
                            f"</div>",
                            unsafe_allow_html=True,
                        )
                    with sc3:
                        if st.button("Gỡ sale", key=f"unsale_{p_id}"):
                            with closing(get_conn()) as conn:
                                with conn:
                                    conn.execute(
                                        "UPDATE products SET sale_price = '' WHERE id = ?",
                                        (p_id,),
                                    )
                            st.session_state.pop(f"edit_sale_{p_id}", None)
                            st.session_state["flash_msg"] = f"Đã gỡ sale: {name}"
                            st.rerun()
            else:
                st.caption("Hiện chưa có sản phẩm nào đang chạy sale.")

    # Danh sách quản lý & chỉnh sửa toàn diện
    st.subheader("📦 Kho hàng hiện tại (Đặt SL = 0 để báo Hết hàng)")
    if not products:
        st.caption("Chưa có món đồ nào trong kho.")

    for item in products:
        p_id, name, price, qty, img_path, category, sale_price = item
        qty_int = int(qty or 0)
        clean_sale = (sale_price or "").strip()
        current_cat = category or "Chưa phân loại"
        cat_options = list(categories)
        if current_cat not in cat_options:
            cat_options.append(current_cat)

        with st.container(border=True):
            c1, c2 = st.columns([1, 3])
            with c1:
                if img_path and os.path.isfile(img_path):
                    st.image(img_path, use_container_width=True)
                else:
                    st.info("Thiếu file ảnh")
                if clean_sale:
                    st.markdown(
                        f'<div style="text-align:center;margin-top:4px;">'
                        f'<span style="background:#e57c9f;color:#fff;font-size:0.75rem;font-weight:700;padding:2px 8px;border-radius:4px;">SALE</span>'
                        f'<div style="color:#c24b75;font-weight:700;font-size:0.95rem;margin-top:4px;">{html.escape(clean_sale)}</div>'
                        f'<div style="color:#8f6d7b;font-size:0.78rem;text-decoration:line-through;">{html.escape((price or "").strip())}</div>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                if st.button("🗑️ Xóa món", key=f"del_{p_id}", use_container_width=True):
                    with closing(get_conn()) as conn:
                        with conn:
                            conn.execute("DELETE FROM products WHERE id = ?", (p_id,))
                    safe_remove_file(img_path)
                    st.session_state["flash_msg"] = f"Đã xóa: {name}"
                    st.rerun()
            with c2:
                with st.form(f"edit_form_{p_id}"):
                    edit_name = st.text_input("Tên món đồ:", value=name or "")
                    edit_cat = st.selectbox(
                        "Loại quần áo:",
                        options=cat_options,
                        index=cat_options.index(current_cat),
                    )
                    ec1, ec2 = st.columns(2)
                    with ec1:
                        edit_price = st.text_input("Giá gốc / Giá bán:", value=price or "")
                    with ec2:
                        edit_sale = st.text_input(
                            "Giá sale (để trống nếu bỏ sale):",
                            value=clean_sale,
                            key=f"edit_sale_{p_id}",
                        )
                    edit_qty = st.number_input(
                        "Số lượng (0 = Hết hàng):",
                        min_value=0,
                        value=max(0, qty_int),
                        step=1,
                    )
                    edit_img = st.file_uploader(
                        "Thay ảnh mới (bỏ trống nếu giữ ảnh cũ):",
                        type=["jpg", "jpeg", "png", "webp"],
                    )
                    if st.form_submit_button("💾 Lưu thay đổi", type="primary"):
                        if not edit_name.strip() or not edit_price.strip():
                            st.error("Tên món đồ và giá bán không được để trống!")
                        else:
                            new_img_path = img_path
                            if edit_img is not None:
                                try:
                                    new_img_path = save_uploaded_image(edit_img)
                                except Exception:
                                    st.error("File ảnh mới không hợp lệ.")
                                    st.stop()

                            with closing(get_conn()) as conn:
                                with conn:
                                    conn.execute(
                                        "UPDATE products SET name = ?, price = ?, quantity = ?, image_path = ?, category = ?, sale_price = ? WHERE id = ?",
                                        (
                                            edit_name.strip(),
                                            edit_price.strip(),
                                            int(edit_qty),
                                            new_img_path,
                                            edit_cat,
                                            edit_sale.strip(),
                                            p_id,
                                        ),
                                    )
                            if edit_img is not None and new_img_path != img_path:
                                safe_remove_file(img_path)
                            st.session_state["flash_msg"] = f"Đã cập nhật: {edit_name.strip()}"
                            st.rerun()

    # Quản lý Feedback khách hàng
    with st.expander("💬 Quản lý Feedback khách hàng", expanded=False):
        with closing(get_conn()) as conn:
            feedbacks = conn.execute(
                "SELECT id, customer_name, rating, comment, image_path, created_at FROM feedbacks ORDER BY id DESC"
            ).fetchall()

        if not feedbacks:
            st.caption("Chưa có feedback nào từ khách hàng.")
        else:
            for fb in feedbacks:
                fb_id, author, rating, comment, fb_img_path, created_at = fb
                stars_n = max(1, min(5, int(rating or 5)))
                with st.container(border=True):
                    fc1, fc2 = st.columns([4, 1])
                    with fc1:
                        st.markdown(
                            f"**{html.escape(author or 'Khách hàng')}** — {'★' * stars_n}{'☆' * (5 - stars_n)}  \n"
                            f"<small style='opacity:0.75'>{html.escape(created_at or '')}</small>",
                            unsafe_allow_html=True,
                        )
                        if (comment or "").strip():
                            st.write(comment)
                        if fb_img_path and os.path.isfile(fb_img_path):
                            st.image(fb_img_path, width=180)
                    with fc2:
                        if st.button("🗑️ Xóa", key=f"del_fb_{fb_id}", use_container_width=True):
                            with closing(get_conn()) as conn:
                                with conn:
                                    conn.execute("DELETE FROM feedbacks WHERE id = ?", (fb_id,))
                            safe_remove_file(fb_img_path)
                            st.session_state["flash_msg"] = "Đã xóa feedback!"
                            st.rerun()
