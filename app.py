import base64
import hmac
import html
import os
import sqlite3
import urllib.parse
import uuid
from contextlib import closing
from typing import Optional

import streamlit as st
from PIL import Image, ImageOps

st.set_page_config(
    page_title="Tiệm Đồ Secondhand",
    page_icon="🛍️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- KHỞI TẠO ĐƯỜNG DẪN TUYỆT ĐỐI & DATABASE ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
DB_NAME = os.path.join(BASE_DIR, "shop_streamlit.db")

DEFAULT_CATEGORIES = "Áo thun, Áo sơ mi, Áo khoác, Quần, Váy / Đầm, Phụ kiện"


def get_conn():
    return sqlite3.connect(DB_NAME, timeout=10)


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
                    category TEXT DEFAULT 'Chưa phân loại'
                )"""
            )
            existing_cols = [
                row[1] for row in conn.execute("PRAGMA table_info(products)").fetchall()
            ]
            if "category" not in existing_cols:
                conn.execute(
                    "ALTER TABLE products ADD COLUMN category TEXT DEFAULT 'Chưa phân loại'"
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


init_db()


def get_settings() -> dict:
    with closing(get_conn()) as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return dict(rows)


def get_categories(settings: dict) -> list:
    raw = settings.get("categories") or DEFAULT_CATEGORIES
    cats = []
    for part in raw.split(","):
        cleaned = part.strip()
        if cleaned and cleaned.lower() != "tất cả" and cleaned not in cats:
            cats.append(cleaned)
    return cats or [c.strip() for c in DEFAULT_CATEGORIES.split(",")]


def get_admin_password() -> str:
    try:
        return str(st.secrets["ADMIN_PASSWORD"])
    except Exception:
        return os.environ.get("ADMIN_PASSWORD", "123456")


def build_messenger_link(base_url: str, message: str) -> str:
    url = (base_url or "").strip()
    if not url:
        return "https://m.me"
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "https://m.me"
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


def save_uploaded_image(uploaded_file) -> str:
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
    filename = f"{uuid.uuid4().hex}.jpg"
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
    mime = "jpeg" if ext in ("jpg", "jpeg") else (ext if ext in ("png", "webp", "gif") else "jpeg")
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


# --- CSS TRANG DANH SÁCH SẢN PHẨM (60% TRẮNG NGÀ - 30% ĐEN THAN - 10% CAM CHÁY) ---
def inject_gallery_css():
    st.markdown(
        """<style>
/* --- 60% TRẮNG NGÀ (NỀN CHỦ ĐẠO) --- */
.stApp {
    background: #FAF8F5 !important;
    color: #1F2421;
}
[data-testid="stHeader"] {
    background: transparent !important;
}
[data-testid="stHeader"] button, [data-testid="stToolbar"] {
    color: #1F2421 !important;
}
[data-testid="stSidebar"] {
    background: #F3EFEA !important;
    border-right: 1px solid rgba(31, 36, 33, 0.12);
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] p {
    color: #1F2421 !important;
}
.block-container {
    padding-top: 1.8rem !important;
    max-width: 1240px !important;
}

/* --- BANNER ĐẦU TRANG (LOGO + ẢNH NỀN KẾ BÊN/PHÍA SAU) --- */
.shop-header-banner {
    position: relative;
    display: flex;
    align-items: center;
    gap: 20px;
    padding: 24px 28px;
    margin-bottom: 22px;
    border-radius: 12px;
    border: 1.5px solid #2B302C;
    background-color: #1F2421;
    background-size: cover;
    background-position: center;
    overflow: hidden;
    box-shadow: 0 6px 18px rgba(31, 36, 33, 0.12);
}
.shop-header-overlay {
    position: absolute;
    inset: 0;
    background: linear-gradient(
        90deg,
        rgba(31, 36, 33, 0.94) 0%,
        rgba(31, 36, 33, 0.78) 45%,
        rgba(31, 36, 33, 0.25) 100%
    );
    z-index: 1;
}
.shop-logo-box {
    position: relative;
    z-index: 2;
    width: 76px;
    height: 76px;
    border-radius: 50%;
    border: 2.5px solid #E85D2A;
    background: #FAF8F5;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
    flex-shrink: 0;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
}
.shop-logo-box img {
    width: 100%;
    height: 100%;
    object-fit: cover;
}
.shop-logo-fallback {
    font-size: 2rem;
}
.shop-brand-info {
    position: relative;
    z-index: 2;
    display: flex;
    flex-direction: column;
    gap: 4px;
}
.shop-brand-title {
    color: #FAF8F5;
    font-size: 1.65rem;
    font-weight: 800;
    letter-spacing: 0.02em;
    line-height: 1.2;
    text-shadow: 0 2px 6px rgba(0, 0, 0, 0.45);
}
.shop-brand-sub {
    color: #E85D2A;
    font-size: 0.95rem;
    font-weight: 600;
    letter-spacing: 0.03em;
}
@media (max-width: 640px) {
    .shop-header-banner {
        padding: 18px 16px;
        gap: 14px;
    }
    .shop-logo-box {
        width: 60px;
        height: 60px;
    }
    .shop-brand-title {
        font-size: 1.25rem;
    }
}

/* --- THANH TAB DANH MỤC --- */
.hero-tabs {
    display: flex;
    align-items: center;
    gap: 28px;
    border-bottom: 1.5px solid rgba(31, 36, 33, 0.15);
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
    color: #5A605C !important;
    text-decoration: none !important;
    white-space: nowrap;
    border-bottom: 3px solid transparent;
    transition: color 0.15s ease, border-color 0.15s ease;
}
.hero-tab:hover {
    color: #1F2421 !important;
}
.hero-tab.active, .hero-tab.active:visited {
    color: #E85D2A !important;
    font-weight: 700;
    border-bottom: 3px solid #E85D2A;
}

/* --- LƯỚI SẢN PHẨM --- */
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
}

/* --- 30% ĐEN THAN (KHUNG VIỀN & CHỮ) --- */
.hero-card, .hero-card:visited {
    display: flex;
    flex-direction: column;
    text-decoration: none !important;
    border: 1.5px solid #2B302C;
    border-radius: 8px;
    background: #FFFFFF;
    overflow: hidden;
    transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}
.hero-card:hover {
    transform: translateY(-3px);
    border-color: #E85D2A;
    box-shadow: 0 8px 20px rgba(31, 36, 33, 0.12);

###################################################################################################################
def inject_gallery_css():
    st.markdown(
        """<style>
/* --- 60% TRẮNG NGÀ (NỀN CHỦ ĐẠO) --- */
.stApp {
    background: #FAF8F5 !important;
    color: #1F2421;
}
[data-testid="stHeader"] {
    background: transparent !important;
}
[data-testid="stHeader"] button, [data-testid="stToolbar"] {
    color: #1F2421 !important;
}
[data-testid="stSidebar"] {
    background: #F3EFEA !important;
    border-right: 1px solid rgba(31, 36, 33, 0.12);
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] p {
    color: #1F2421 !important;
}
.block-container {
    padding-top: 1.8rem !important;
    max-width: 1240px !important;
}

/* --- THANH TAB DANH MỤC --- */
.hero-tabs {
    display: flex;
    align-items: center;
    gap: 28px;
    border-bottom: 1.5px solid rgba(31, 36, 33, 0.15);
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
    color: #5A605C !important;
    text-decoration: none !important;
    white-space: nowrap;
    border-bottom: 3px solid transparent;
    transition: color 0.15s ease, border-color 0.15s ease;
}
.hero-tab:hover {
    color: #1F2421 !important;
}
/* 10% Cam cháy cho Tab đang chọn */
.hero-tab.active, .hero-tab.active:visited {
    color: #E85D2A !important;
    font-weight: 700;
    border-bottom: 3px solid #E85D2A;
}

/* --- LƯỚI SẢN PHẨM --- */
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
}

/* --- 30% ĐEN THAN (KHUNG VIỀN & CHỮ) --- */
.hero-card, .hero-card:visited {
    display: flex;
    flex-direction: column;
    text-decoration: none !important;
    border: 1.5px solid #2B302C;
    border-radius: 8px;
    background: #FFFFFF;
    overflow: hidden;
    transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}
.hero-card:hover {
    transform: translateY(-3px);
    border-color: #E85D2A;
    box-shadow: 0 8px 20px rgba(31, 36, 33, 0.12);
}
.hero-img-wrap {
    position: relative;
    width: 100%;
    aspect-ratio: 3 / 4;
    background: #EFECE6;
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
    filter: brightness(0.55) grayscale(45%);
}
.no-img {
    color: #5A605C;
    font-size: 0.9rem;
}
.sold-out-overlay {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    background: rgba(31, 36, 33, 0.25);
    z-index: 2;
}
.sold-out-badge {
    background: #1F2421;
    color: #FAF8F5;
    font-weight: 700;
    font-size: 0.9rem;
    letter-spacing: 0.08em;
    padding: 7px 16px;
    border-radius: 5px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.25);
}

/* Lớp phủ tên sản phẩm dưới đáy ảnh */
.hero-name-overlay {
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    padding: 36px 8px 9px;
    background: linear-gradient(to top, rgba(31, 36, 33, 0.9) 0%, rgba(31, 36, 33, 0.5) 55%, transparent 100%);
    text-align: center;
    z-index: 1;
}
.hero-name {
    color: #FAF8F5;
    font-size: 0.96rem;
    font-weight: 600;
    line-height: 1.25;
    text-shadow: 0 1px 3px rgba(0, 0, 0, 0.6);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
}

/* --- PHẦN CHÂN THẺ (GIÁ TIỀN / NÚT MUA - 10% CAM CHÁY) --- */
.hero-footer {
    background: #E85D2A;
    color: #FFFFFF;
    text-align: center;
    padding: 9px 6px;
    font-size: 0.94rem;
    font-weight: 700;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    transition: background 0.15s ease;
}
.hero-card:hover .hero-footer {
    background: #D14B1A;
}
.hero-footer.sold-out {
    background: #2B302C;
    color: #B0B5B1;
    font-weight: 500;
}
.hero-card:hover .hero-footer.sold-out {
    background: #1F2421;
}

/* --- TRẠNG THÁI TRỐNG & CHATBOT --- */
.empty-gallery {
    text-align: center;
    padding: 56px 20px;
    border: 1.5px dashed rgba(31, 36, 33, 0.3);
    border-radius: 10px;
    color: #1F2421;
    font-size: 1rem;
    background: #FFFFFF;
}
.gallery-chat-title {
    color: #E85D2A;
    font-size: 1.2rem;
    font-weight: 700;
    margin-top: 8px;
}
[data-testid="stChatMessage"] {
    background: #FFFFFF;
    border: 1px solid rgba(31, 36, 33, 0.15);
    border-radius: 12px;
}
[data-testid="stChatMessage"] p {
    color: #1F2421 !important;
}
</style>""",
        unsafe_allow_html=True,
    )

############################################################################################################################################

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
    padding-top: 1.2rem !important;
    max-width: 560px !important;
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
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
}
.detail-price {
    color: #ee4d2d;
    font-size: 1.7rem;
    font-weight: 700;
    line-height: 1.2;
}
.detail-qty {
    color: #555555;
    font-size: 0.96rem;
    font-weight: 500;
    white-space: nowrap;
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
.messenger-btn, .messenger-btn:visited {
    display: block;
    width: 100%;
    text-align: center;
    margin-top: 20px;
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
    margin-top: 20px;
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


# --- MENU ĐIỀU HƯỚNG BÊN TRÁI ---
st.sidebar.title("🛍️ MENU")
page = st.sidebar.radio("Chọn trang:", ["Gian hàng (Khách)", "Quản lý Shop (Admin)"])
settings = get_settings()
categories = get_categories(settings)

# ==========================================
# 1. GIAO DIỆN KHÁCH HÀNG
# ==========================================
if page == "Gian hàng (Khách)":
    all_tabs = ["Tất cả"] + categories
    cat_param = st.query_params.get("cat")
    selected_cat = cat_param if cat_param in all_tabs else "Tất cả"

    item_param = st.query_params.get("item")
    selected_item_id = None
    if item_param is not None:
        try:
            selected_item_id = int(str(item_param))
        except ValueError:
            selected_item_id = None

    selected_product = None
    if selected_item_id is not None:
        with closing(get_conn()) as conn:
            selected_product = conn.execute(
                "SELECT id, name, price, quantity, image_path, category FROM products WHERE id = ?",
                (selected_item_id,),
            ).fetchone()

    # --- 1A. TRANG CHI TIẾT SẢN PHẨM ---
    if selected_product is not None:
        inject_detail_css()
        p_id, name, price, qty, img_path, category = selected_product
        qty_int = int(qty or 0)
        is_sold_out = qty_int <= 0
        safe_name = html.escape(name or "Sản phẩm")
        safe_price = html.escape(price or "Liên hệ")
        back_url = make_query_url(cat=selected_cat) if selected_cat != "Tất cả" else "?"
        safe_back_url = html.escape(back_url, quote=True)

        data_uri = image_to_data_uri(img_path)
        img_html = (
            f'<img src="{data_uri}" alt="{safe_name}" />'
            if data_uri
            else '<span class="no-img-detail">Không có ảnh</span>'
        )
        overlay_html = (
            '<div class="sold-out-overlay"><span class="sold-out-badge">HẾT HÀNG</span></div>'
            if is_sold_out
            else ""
        )
        sold_cls = " is-sold-out" if is_sold_out else ""
        qty_html = (
            '<div class="detail-qty sold-out">Hết hàng (SL: 0)</div>'
            if is_sold_out
            else f'<div class="detail-qty">Số lượng: {qty_int}</div>'
        )

        if not is_sold_out:
            msg = f"Chào shop, mình muốn đặt mua món: {name} (Giá: {price})"
            msg_link = build_messenger_link(settings.get("messenger_link", ""), msg)
            safe_msg_link = html.escape(msg_link, quote=True)
            action_html = (
                f'<a class="messenger-btn" href="{safe_msg_link}" target="_blank" '
                f'rel="noopener noreferrer">💬 Đặt hàng qua Messenger</a>'
            )
        else:
            action_html = '<div class="soldout-btn">🚫 Đã hết hàng</div>'

        detail_html = (
            f'<div class="detail-card">'
            f'<div class="detail-img-wrap{sold_cls}">'
            f'<a class="detail-back" href="{safe_back_url}" target="_self" title="Quay lại">&#8592;</a>'
            f'{img_html}{overlay_html}'
            f'</div>'
            f'<div class="detail-body">'
            f'<div class="detail-price-row">'
            f'<div class="detail-price">{safe_price}</div>'
            f'{qty_html}'
            f'</div>'
            f'<div class="detail-name">{safe_name}</div>'
            f'{action_html}'
            f'</div>'
            f'</div>'
            f'<div class="back-text-wrap">'
            f'<a class="back-text-link" href="{safe_back_url}" target="_self">&#8592; Quay lại gian hàng</a>'
            f'</div>'
        )
        st.markdown(detail_html, unsafe_allow_html=True)

    # --- 1B. TRANG DANH SÁCH SẢN PHẨM ---
    else:
        inject_gallery_css()

        # Thanh tab loại quần áo ở trên cùng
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
        st.markdown("".join(tabs_parts), unsafe_allow_html=True)

        # Lấy sản phẩm theo loại đã chọn
        with closing(get_conn()) as conn:
            if selected_cat == "Tất cả":
                products = conn.execute(
                    "SELECT id, name, price, quantity, image_path, category FROM products ORDER BY id DESC"
                ).fetchall()
            else:
                products = conn.execute(
                    "SELECT id, name, price, quantity, image_path, category FROM products WHERE category = ? ORDER BY id DESC",
                    (selected_cat,),
                ).fetchall()

        if not products:
            empty_msg = (
                "Shop hiện chưa đăng sản phẩm nào. Mở menu bên trái vào Quản lý Shop (Admin) để đăng đồ nhé!"
                if selected_cat == "Tất cả"
                else f"Hiện chưa có sản phẩm nào trong mục {html.escape(selected_cat)}."
            )
            st.markdown(f'<div class="empty-gallery">{empty_msg}</div>', unsafe_allow_html=True)
        else:
            grid_parts = ['<div class="hero-grid">']
            for item in products:
                p_id, name, price, qty, img_path, category = item
                qty_int = int(qty or 0)
                is_sold_out = qty_int <= 0
                safe_name = html.escape(name or "Sản phẩm")
                safe_price = html.escape(price or "Liên hệ")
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
                overlay_html = (
                    '<div class="sold-out-overlay"><span class="sold-out-badge">HẾT HÀNG</span></div>'
                    if is_sold_out
                    else ""
                )
                footer_cls = " sold-out" if is_sold_out else ""
                footer_text = "Hết hàng" if is_sold_out else safe_price

                grid_parts.append(
                    f'<a class="hero-card" href="{safe_detail_url}" target="_self">'
                    f'<div class="hero-img-wrap{sold_cls}">'
                    f'{img_html}{overlay_html}'
                    f'<div class="hero-name-overlay"><div class="hero-name">{safe_name}</div></div>'
                    f'</div>'
                    f'<div class="hero-footer{footer_cls}">{footer_text}</div>'
                    f'</a>'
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

    # Cài đặt Link Messenger, Loại quần áo & Chatbot
    with st.expander("🔗 Cài đặt Link Messenger, Loại quần áo & Chatbot", expanded=True):
        with st.form("settings_form"):
            new_link = st.text_input(
                "Dán link Messenger của bạn (VD: https://m.me/tenpage):",
                value=settings.get("messenger_link", "https://m.me"),
            )
            new_cats = st.text_input(
                "Các loại quần áo (ngăn cách bằng dấu phẩy):",
                value=settings.get("categories", DEFAULT_CATEGORIES),
            )
            enable_bot = st.checkbox(
                "Bật khung Chatbot AI trên trang khách hàng",
                value=(settings.get("chatbot_enabled") == "1"),
            )
            if st.form_submit_button("Lưu cài đặt"):
                cleaned_link = new_link.strip() or "https://m.me"
                if not cleaned_link.startswith(("http://", "https://")):
                    cleaned_link = "https://" + cleaned_link
                cleaned_cats = new_cats.strip() or DEFAULT_CATEGORIES
                with closing(get_conn()) as conn:
                    with conn:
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
            p_price = st.text_input("Giá bán (VD: 120.000đ):")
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
                                    "INSERT INTO products (name, price, quantity, image_path, category) VALUES (?, ?, ?, ?, ?)",
                                    (
                                        p_name.strip(),
                                        p_price.strip(),
                                        int(p_qty),
                                        file_path,
                                        p_category,
                                    ),
                                )
                        st.session_state["flash_msg"] = f"Đã đăng: {p_name.strip()}"
                        st.rerun()
                else:
                    st.error("Vui lòng điền đủ tên, giá và chọn ảnh!")

    # Danh sách quản lý & chỉnh sửa toàn diện
    st.subheader("📦 Kho hàng hiện tại (Đặt SL = 0 để báo Hết hàng)")
    with closing(get_conn()) as conn:
        products = conn.execute(
            "SELECT id, name, price, quantity, image_path, category FROM products ORDER BY id DESC"
        ).fetchall()

    if not products:
        st.caption("Chưa có món đồ nào trong kho.")

    for item in products:
        p_id, name, price, qty, img_path, category = item
        qty_int = int(qty or 0)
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
                    edit_price = st.text_input("Giá bán:", value=price or "")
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
                                        "UPDATE products SET name = ?, price = ?, quantity = ?, image_path = ?, category = ? WHERE id = ?",
                                        (
                                            edit_name.strip(),
                                            edit_price.strip(),
                                            int(edit_qty),
                                            new_img_path,
                                            edit_cat,
                                            p_id,
                                        ),
                                    )
                            if edit_img is not None and new_img_path != img_path:
                                safe_remove_file(img_path)
                            st.session_state["flash_msg"] = f"Đã cập nhật: {edit_name.strip()}"
                            st.rerun()
