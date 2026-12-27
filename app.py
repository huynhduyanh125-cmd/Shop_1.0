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
  color: #1f2440 !important;
}
[data-testid="stForm"] [data-testid="stFileUploaderDropzone"] {
  background: rgba(255, 255, 255, 0.96) !important;
  border-radius: 10px !important;
}
[data-testid="stForm"] [data-testid="stFileUploaderDropzone"] * {
  color: #1f2440 !important;
}
[data-testid="stForm"] [data-testid="stFileUploaderDropzone"] button {
  background: #eef1ff !important;
  border: 1px solid #c5cde8 !important;
  color: #1f2440 !important;
}
[data-testid="stForm"] [data-testid="stFileUploader"] small,
[data-testid="stForm"] [data-testid="stFileUploaderFileName"],
[data-testid="stForm"] [data-testid="stFileUploader"] [data-testid="stFileUploaderFile"] * {
  color: #eef2ff !important;
}
[data-testid="stForm"] [data-testid="stFormSubmitButton"] button {
  background: #f0c954 !important;
  color: #1a2048 !important;
  font-weight: 700 !important;
  border: none !important;
  border-radius: 8px !important;
  padding: 0.45rem 1.2rem !important;
}
[data-testid="stForm"] [data-testid="stFormSubmitButton"] button:hover {
  background: #f9d86f !important;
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
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(190, 200, 240, 0.24);
  border-radius: 12px;
  padding: 15px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.fb-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.fb-author {
  color: #f8e396;
  font-weight: 700;
  font-size: 0.98rem;
}
.fb-time {
  color: #b8c3e6;
  font-size: 0.8rem;
  white-space: nowrap;
}
.fb-stars {
  color: #facc15;
  font-size: 0.98rem;
  letter-spacing: 0.08em;
  line-height: 1;
}
.fb-comment {
  color: #f4f6ff;
  font-size: 0.95rem;
  line-height: 1.5;
  word-break: break-word;
}
.fb-img-wrap {
  width: 100%;
  max-height: 360px;
  border-radius: 10px;
  overflow: hidden;
  background: #141935;
}
.fb-img-wrap img {
  width: 100%;
  max-height: 360px;
  object-fit: cover;
  display: block;
}
</style>""",
        unsafe_allow_html=True,
    )


def inject_detail_css():
    st.markdown(
        """<style>
.stApp {
  background: #f5f5f5 !important;
  color: #222222;
}
[data-testid="stHeader"] {
  background: transparent !important;
}
[data-testid="stHeader"] button, [data-testid="stToolbar"] {
  color: #222222 !important;
}
[data-testid="stSidebar"] {
  background: #ffffff !important;
  border-right: 1px solid #e6e6e6;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] p {
  color: #222222 !important;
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
  width: 34px;
  height: 34px;
  border-radius: 50%;
  object-fit: cover;
  border: 1.5px solid #ee4d2d;
  flex-shrink: 0;
  display: block;
}
.detail-logo-fallback {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: #fff0ec;
  border: 1.5px solid #ee4d2d;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 1rem;
  flex-shrink: 0;
}
.detail-brand-name {
  font-size: 0.96rem;
  font-weight: 700;
  color: #222222;
}
.detail-card {
  width: 100%;
  max-width: 480px;
  margin: 0 auto;
  background: #ffffff;
  border-radius: 14px;
  overflow: hidden;
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.08);
}
.detail-img-wrap {
  position: relative;
  width: 100%;
  aspect-ratio: 1 / 1;
  background: #efefef;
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
  filter: brightness(0.45) grayscale(38%);
}
.detail-back, .detail-back:visited {
  position: absolute;
  top: 14px;
  left: 14px;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.48);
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
  background: rgba(0, 0, 0, 0.68);
}
.sale-badge-detail {
  position: absolute;
  top: 14px;
  right: 14px;
  background: #ee4d2d;
  color: #ffffff;
  font-size: 0.78rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  padding: 5px 10px;
  border-radius: 5px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.3);
  z-index: 4;
}
.sold-out-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(0, 0, 0, 0.25);
  z-index: 3;
}
.sold-out-badge {
  background: rgba(220, 53, 69, 0.95);
  color: #ffffff;
  font-weight: 700;
  font-size: 1.1rem;
  letter-spacing: 0.08em;
  padding: 9px 24px;
  border-radius: 6px;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.3);
}
.detail-body {
  padding: 18px 18px 20px;
  color: #222222;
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
  color: #ee4d2d;
  font-size: 1.75rem;
  font-weight: 700;
  line-height: 1.15;
}
.detail-price-old {
  color: #888888;
  font-size: 0.96rem;
  font-weight: 400;
  text-decoration: line-through;
  margin-top: 4px;
  line-height: 1.2;
}
.detail-qty {
  color: #555555;
  font-size: 0.96rem;
  font-weight: 500;
  white-space: nowrap;
  padding-top: 6px;
}
.detail-qty.sold-out {
  color: #dc3545;
  font-weight: 600;
}
.detail-name {
  margin-top: 12px;
  font-size: 1.15rem;
  font-weight: 600;
  color: #1f1f1f;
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
  background: #ee4d2d;
  color: #ffffff !important;
  font-size: 1rem;
  font-weight: 700;
  text-decoration: none !important;
  box-sizing: border-box;
  transition: background 0.15s ease;
}
.messenger-btn:hover {
  background: #d94122;
}
.soldout-btn {
  width: 100%;
  text-align: center;
  margin-top: 18px;
  padding: 13px 16px;
  border-radius: 10px;
  background: #dcdcdc;
  color: #666666;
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
  color: #444444 !important;
  text-decoration: none !important;
  font-size: 0.95rem;
  font-weight: 500;
}
.back-text-link:hover {
  color: #ee4d2d !important;
}
.no-img-detail {
  color: #777777;
  font-size: 0.95rem;
}
</style>""",
        unsafe_allow_html=True,
    )


def render_shop_header_and_tabs(logo_url: str, all_tabs: list, selected_cat: str):
    logo_html = build_logo_html(logo_url, "shop-logo-img")
    safe_status = html.escape(SHOP_STATUS_TEXT)
    header_html = (
        f'<div class="shop-header">'
        f"{logo_html}"
        f'<div class="shop-header-meta">'
        f'<div class="shop-title">TIỆM ĐỒ SECONDHAND</div>'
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


# --- MENU ĐIỀU HƯỚNG BÊN TRÁI ---
st.sidebar.title("🛍️ MENU")
page = st.sidebar.radio("Chọn trang:", ["Gian hàng (Khách)", "Quản lý Shop (Admin)"])
settings = get_settings()
categories = get_categories(settings)
logo_url = sanitize_http_url(settings.get("logo_url", ""))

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
        render_shop_header_and_tabs(logo_url, all_tabs, selected_cat)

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

    # --- 1B. TRANG CHI TIẾT SẢN PHẨM ---
    elif selected_product is not None:
        inject_detail_css()
        p_id, name, price, qty, img_path, category, sale_price = selected_product
        qty_int = int(qty or 0)
        is_sold_out = qty_int <= 0
        clean_price = (price or "Liên hệ").strip()
        clean_sale = (sale_price or "").strip()
        has_sale = bool(clean_sale)

        safe_name = html.escape(name or "Sản phẩm")
        safe_price = html.escape(clean_price)
        safe_sale = html.escape(clean_sale)
        safe_status = html.escape(SHOP_STATUS_TEXT)
        back_url = make_query_url(cat=selected_cat) if selected_cat != "Tất cả" else "?"
        safe_back_url = html.escape(back_url, quote=True)

        detail_logo_html = build_logo_html(logo_url, "detail-logo-img")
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
            f'<div class="detail-brand-name">Tiệm Đồ Secondhand</div>'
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

    # --- 1C. TRANG DANH SÁCH SẢN PHẨM ---
    else:
        inject_gallery_css()
        render_shop_header_and_tabs(logo_url, all_tabs, selected_cat)

        with closing(get_conn()) as conn:
            if selected_cat == "Tất cả":
                products = conn.execute(
                    "SELECT id, name, price, quantity, image_path, category, sale_price FROM products ORDER BY id DESC"
                ).fetchall()
            else:
                products = conn.execute(
                    "SELECT id, name, price, quantity, image_path, category, sale_price FROM products WHERE category = ? ORDER BY id DESC",
                    (selected_cat,),
                ).fetchall()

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
                    '<div class="sale-badge">SALE</div>'
                    if (has_sale and not is_sold_out)
                    else ""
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

                grid_parts.append(
                    f'<a class="hero-card" href="{safe_detail_url}" target="_self">'
                    f'<div class="hero-img-wrap{sold_cls}">'
                    f"{sale_badge_html}{img_html}{overlay_html}"
                    f'<div class="hero-name-overlay"><div class="hero-name">{safe_name}</div></div>'
                    f"</div>"
                    f"{footer_html}"
                    f"</a>"
                )
            grid_parts.append("</div>")
            st.markdown("".join(grid_parts), unsafe_allow_html=True)

        # --- KHUNG CHATBOT (CHỜ LOAD MODEL SAU NÀY) ---
        if settings.get("chatbot_enabled") == "1":
            st.divider()
            st.markdown(
                '<div class="gallery-chat-title">🤖 Trợ lý AI tư vấn</div>',
                unsafe_allow_html=True,
            )
            if "messages" not in st.session_state:
                st.session_state.messages = []

            for m in st.session_state.messages:
                with st.chat_message(m["role"]):
                    st.markdown(m["content"])

            if prompt := st.chat_input("Hỏi shop về kích thước, chất vải..."):
                st.session_state.messages.append({"role": "user", "content": prompt})
                with st.chat_message("user"):
                    st.markdown(prompt)

                # [SAU NÀY BẠN LOAD MODEL CHATBOT CỦA BẠN VÀO ĐÂY]
                reply = f"Bot thử nghiệm đã nhận: '{prompt}'. (Gắn model của bạn vào biến reply)"

                st.session_state.messages.append({"role": "assistant", "content": reply})
                with st.chat_message("assistant"):
                    st.markdown(reply)

# ==========================================
# 2. GIAO DIỆN QUẢN TRỊ (ADMIN)
# ==========================================
elif page == "Quản lý Shop (Admin)":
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

    # Cài đặt Logo web, Link Messenger, Loại quần áo & Chatbot
    with st.expander("🖼️ Logo web, Link Messenger, Loại quần áo & Chatbot", expanded=True):
        with st.form("settings_form"):
            new_logo = st.text_input(
                "Dán link ảnh Logo web (link ảnh công khai trực tiếp trên Facebook):",
                value=settings.get("logo_url", ""),
                placeholder="https://scontent...fbcdn.net/...",
            )
            st.caption(
                "Mẹo lấy link Facebook: mở ảnh công khai -> chuột phải / nhấn giữ ảnh -> chọn 'Sao chép địa chỉ hình ảnh'."
            )
            if logo_url:
                safe_preview = html.escape(logo_url, quote=True)
                st.markdown(
                    f'<div style="display:flex;align-items:center;gap:10px;margin:4px 0 12px;">'
                    f'<img src="{safe_preview}" alt="Preview logo" referrerpolicy="no-referrer" '
                    f'style="width:58px;height:58px;border-radius:50%;object-fit:cover;border:2px solid #f0c954;" />'
                    f'<span style="font-size:0.9rem;opacity:0.8;">Xem trước logo hiện tại (nếu không hiện ảnh, hãy kiểm tra lại link trực tiếp).</span>'
                    f"</div>",
                    unsafe_allow_html=True,
                )

            new_link = st.text_input(
                "Dán link Messenger của bạn (VD: https://m.me/tenpage):",
                value=settings.get("messenger_link", "https://m.me"),
            )
            new_cats = st.text_input(
                "Các loại quần áo (ngăn cách bằng dấu phẩy; tab Feedback luôn tự hiển thị ở cuối):",
                value=settings.get("categories", DEFAULT_CATEGORIES),
            )
            enable_bot = st.checkbox(
                "Bật khung Chatbot AI trên trang khách hàng",
                value=(settings.get("chatbot_enabled") == "1"),
            )
            if st.form_submit_button("Lưu cài đặt", type="primary"):
                cleaned_logo = sanitize_http_url(new_logo)
                cleaned_link = sanitize_http_url(new_link) or "https://m.me"
                cleaned_cats = new_cats.strip() or DEFAULT_CATEGORIES
                with closing(get_conn()) as conn:
                    with conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES ('logo_url', ?)",
                            (cleaned_logo,),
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
                            "INSERT OR REPLACE INTO settings (key, value) VALUES ('chatbot_enabled', ?)",
                            ("1" if enable_bot else "0",),
                        )
                st.session_state["flash_msg"] = "Đã lưu cài đặt!"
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
                            f'<div style="color:#ee4d2d;font-weight:700;font-size:1rem;">{html.escape((sale_price or "").strip())}</div>'
                            f'<div style="color:#777;font-size:0.8rem;text-decoration:line-through;">{html.escape((price or "").strip())}</div>'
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
                        f'<span style="background:#ee4d2d;color:#fff;font-size:0.75rem;font-weight:700;padding:2px 8px;border-radius:4px;">SALE</span>'
                        f'<div style="color:#ee4d2d;font-weight:700;font-size:0.95rem;margin-top:4px;">{html.escape(clean_sale)}</div>'
                        f'<div style="color:#777;font-size:0.78rem;text-decoration:line-through;">{html.escape((price or "").strip())}</div>'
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
                            f"**{author or 'Khách hàng'}** — {'★' * stars_n}{'☆' * (5 - stars_n)}  \n"
                            f"<small style='opacity:0.7'>{html.escape(created_at or '')}</small>",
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
