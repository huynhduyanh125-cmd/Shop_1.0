import base64
import hmac
import html
import os
import sqlite3
import urllib.parse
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

DEFAULT_CATEGORIES = "Áo thun, Áo sơ mi, Áo khoác, Quần, Váy / Đầm"
FEEDBACK_TAB = "Feedback"
SHOP_STATUS_TEXT = "Chủ shop vừa truy cập gần đây"
VN_TZ = timezone(timedelta(hours=7))


def get_conn():
    return sqlite3.connect(DB_NAME, timeout=10)


def sanitize_http_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return url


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
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('chatbot_enabled', '0')"
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('categories', ?)",
                (DEFAULT_CATEGORIES,),
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('logo_url', '')"
            )

            # Tự động bỏ mục "Phụ kiện" khỏi database cũ đúng một lần (thay bằng tab Feedback)
            migrated = conn.execute(
                "SELECT value FROM settings WHERE key = 'migrated_feedback_v1'"
            ).fetchone()
            if not migrated:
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


def get_settings() -> dict:
    with closing(get_conn()) as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return dict(rows)


try:
    init_db()
    _initial_settings = get_settings()
    _initial_logo = sanitize_http_url(_initial_settings.get("logo_url", ""))
except Exception:
    _initial_logo = ""

st.set_page_config(
    page_title="Tiệm Đồ Secondhand",
    page_icon=_initial_logo if _initial_logo else "🛍️",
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


def save_uploaded_image(uploaded_file, prefix: str = "") -> str:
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
    img.thumbnail((960, 960))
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


def build_logo_html(logo_url: str, css_class: str = "shop-logo-img") -> str:
    clean_url = sanitize_http_url(logo_url)
    if clean_url:
        safe_url = html.escape(clean_url, quote=True)
        return (
            f'<img class="{css_class}" src="{safe_url}" '
            f'alt="Logo shop" referrerpolicy="no-referrer" />'
        )
    fallback_cls = "detail-logo-fallback" if "detail" in css_class else "shop-logo-fallback"
    return f'<div class="{fallback_cls}">🛍️</div>'


def inject_gallery_css():
    st.markdown(
        """<style>
.stApp {
  background: linear-gradient(160deg, #1d224f 0%, #2b3370 52%, #1a2048 100%) !important;
  color: #f4f6ff;
}
[data-testid="stHeader"] {
  background: transparent !important;
}
[data-testid="stHeader"] button, [data-testid="stToolbar"] {
  color: #eef2ff !important;
}
[data-testid="stSidebar"] {
  background: #161b3e !important;
  border-right: 1px solid rgba(180, 195, 255, 0.16);
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] p {
  color: #edf0ff !important;
}
.block-container {
  padding-top: 1.4rem !important;
  max-width: 1240px !important;
}
.shop-header {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-bottom: 14px;
}
.shop-logo-img {
  width: 56px;
  height: 56px;
  border-radius: 50%;
  object-fit: cover;
  border: 2px solid rgba(240, 201, 84, 0.8);
  background: #141935;
  flex-shrink: 0;
  display: block;
}
.shop-logo-fallback {
  width: 56px;
  height: 56px;
  border-radius: 50%;
  border: 2px solid rgba(240, 201, 84, 0.7);
  background: rgba(255, 255, 255, 0.08);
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
  color: #f8e396;
  font-size: 1.3rem;
  font-weight: 800;
  letter-spacing: 0.03em;
  line-height: 1.2;
}
.shop-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #4ade80;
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
  border-bottom: 1px solid rgba(190, 200, 240, 0.28);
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
  color: #b8c3e6 !important;
  text-decoration: none !important;
  white-space: nowrap;
  border-bottom: 3px solid transparent;
  transition: color 0.15s ease, border-color 0.15s ease;
}
.hero-tab:hover {
  color: #fff6cf !important;
}
.hero-tab.active, .hero-tab.active:visited {
  color: #f8e396 !important;
  font-weight: 700;
  border-bottom: 3px solid #f0c954;
}
.hero-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
}
@media (max-width: 1024px) {
  .hero-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
  }
}
@media (max-width: 640px) {
  .hero-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }
  .hero-tabs {
    gap: 18px;
  }
  .shop-logo-img, .shop-logo-fallback {
    width: 46px;
    height: 46px;
  }
  .shop-title {
    font-size: 1.12rem;
  }
  .shop-status {
    font-size: 0.84rem;
  }
}
.hero-card, .hero-card:visited {
  display: flex;
  flex-direction: column;
  text-decoration: none !important;
  border: 1px solid rgba(185, 200, 255, 0.24);
  background: #5a69a1;
  overflow: hidden;
  transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}
.hero-card:hover {
  transform: translateY(-3px);
  border-color: #f0c954;
  box-shadow: 0 10px 24px rgba(0, 0, 0, 0.42);
}
.hero-img-wrap {
  position: relative;
  width: 100%;
  aspect-ratio: 3 / 4;
  background: #141935;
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
  filter: brightness(0.45) grayscale(38%);
}
.no-img {
  color: #b8c3e6;
  font-size: 0.9rem;
}
.sale-badge {
  position: absolute;
  top: 8px;
  right: 8px;
  background: #ee4d2d;
  color: #ffffff;
  font-size: 0.72rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  padding: 3px 8px;
  border-radius: 4px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.35);
  z-index: 2;
}
.sold-out-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(0, 0, 0, 0.26);
  z-index: 2;
}
.sold-out-badge {
  background: rgba(220, 53, 69, 0.95);
  color: #ffffff;
  font-weight: 700;
  font-size: 0.95rem;
  letter-spacing: 0.08em;
  padding: 7px 16px;
  border-radius: 5px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.35);
}
.hero-name-overlay {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  padding: 36px 8px 9px;
  background: linear-gradient(to top, rgba(16, 22, 54, 0.94) 0%, rgba(16, 22, 54, 0.56) 55%, transparent 100%);
  text-align: center;
  z-index: 1;
}
.hero-name {
  color: #ffffff;
  font-size: 0.96rem;
  font-weight: 600;
  line-height: 1.25;
  text-shadow: 0 1px 4px rgba(0, 0, 0, 0.75);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.hero-footer {
  background: #5b6aa3;
  color: #edf1ff;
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
  background: #464f78;
  color: #ccd3f0;
}
.hero-price-new {
  color: #ffe27a;
  font-size: 1rem;
  font-weight: 700;
  line-height: 1.18;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
}
.hero-price-old {
  color: #dce3ff;
  font-size: 0.75rem;
  font-weight: 400;
  text-decoration: line-through;
  opacity: 0.85;
  line-height: 1.2;
  margin-top: 2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
}
.empty-gallery {
  text-align: center;
  padding: 56px 20px;
  border: 1px dashed rgba(190, 200, 240, 0.35);
  border-radius: 10px;
  color: #d6ddf8;
  font-size: 1rem;
  background: rgba(255, 255, 255, 0.04);
}
.gallery-chat-title {
  color: #f8e396;
  font-size: 1.2rem;
  font-weight: 700;
  margin-top: 8px;
}
[data-testid="stChatMessage"] {
  background: rgba(255, 255, 255, 0.08);
  border-radius: 12px;
}
[data-testid="stChatMessage"] p {
  color: #f4f6ff !important;
}
/* --- GIAO DIỆN FEEDBACK --- */
.fb-heading {
  color: #f8e396;
  font-size: 1.22rem;
  font-weight: 700;
  margin: 4px 0 12px;
}
.fb-sub-heading {
  color: #eef2ff;
  font-size: 1.08rem;
  font-weight: 700;
  margin: 26px 0 12px;
}
[data-testid="stForm"] {
  background: rgba(19, 25, 60, 0.88) !important;
  border: 1px solid rgba(240, 201, 84, 0.38) !important;
  border-radius: 14px !important;
  padding: 20px !important;
}
[data-testid="stForm"] label,
[data-testid="stForm"] label p,
[data-testid="stForm"] [data-testid="stWidgetLabel"] p {
  color: #eef2ff !important;
  font-weight: 600 !important;
}
[data-testid="stForm"] input,
[data-testid="stForm"] textarea {
  background: #ffffff !important;
  color: #1f2440 !important;
}
[data-testid="stForm"] [data-baseweb="select"] > div {
  background: #ffffff !important;
  color: #1f2440 !important;
}
[data-testid="stForm"] [data-baseweb="select"] span,
[data-testid="stForm"] [data-baseweb="select"] div {
  color: #1f244
