import streamlit as st
import sqlite3
import os
from PIL import Image, ImageDraw, ImageFont
import urllib.parse

st.set_page_config(page_title="Tiệm Đồ Secondhand", page_icon="🛍️", layout="wide")

# --- KHỞI TẠO THƯ MỤC & DATABASE ---
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)
DB_NAME = "shop_streamlit.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    price TEXT,
                    quantity INTEGER,
                    image_path TEXT
                )''')
    c.execute('''CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )''')
    c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('messenger_link', 'https://m.me')")
    c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('chatbot_enabled', '0')")
    conn.commit()
    conn.close()

init_db()

def get_settings():
    conn = sqlite3.connect(DB_NAME)
    data = dict(conn.execute("SELECT * FROM settings").fetchall())
    conn.close()
    return data

# Hàm tự động đóng dấu chữ "HẾT HÀNG" lên ảnh khi số lượng = 0
def get_display_image(image_path, quantity):
    img = Image.open(image_path).convert("RGBA")
    if quantity <= 0:
        # Tạo lớp phủ tối màu
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 160))
        img = Image.alpha_composite(img, overlay)
        draw = ImageDraw.Draw(img)
        
        # Vẽ chữ HẾT HÀNG ở giữa ảnh
        w, h = img.size
        text = "HẾT HÀNG"
        # Dùng font mặc định phóng to tương đối theo khung
        draw.rectangle([w*0.1, h*0.42, w*0.9, h*0.58], fill=(220, 53, 69, 230))
        draw.text((w*0.32, h*0.47), text, fill=(255, 255, 255, 255))
    return img.convert("RGB")

# --- MENU ĐIỀU HƯỚNG BÊN TRÁI ---
st.sidebar.title("🛍️ MENU")
page = st.sidebar.radio("Chọn trang:", ["Gian hàng (Khách)", "Quản lý Shop (Admin)"])
settings = get_settings()

# ==========================================
# 1. GIAO DIỆN KHÁCH HÀNG
# ==========================================
if page == "Gian hàng (Khách)":
    st.title("🛍️ TIỆM ĐỒ SECONDHAND")
    
    conn = sqlite3.connect(DB_NAME)
    products = conn.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    conn.close()

    if not products:
        st.info("Shop hiện chưa đăng sản phẩm nào. Hãy vào mục Quản lý Shop để đăng đồ nhé!")
    else:
        # Chia lưới 3 cột
        cols = st.columns(3)
        for idx, item in enumerate(products):
            p_id, name, price, qty, img_path = item
            with cols[idx % 3]:
                with st.container(border=True):
                    if os.path.exists(img_path):
                        display_img = get_display_image(img_path, qty)
                        st.image(display_img, use_container_width=True)
                    
                    st.subheader(name)
                    st.markdown(f"**Giá:** :red[{price}]")
                    st.caption(f"Số lượng còn lại: {qty}")
                    
                    if qty > 0:
                        msg = urllib.parse.quote(f"Chào shop, mình muốn đặt mua món: {name} (Giá: {price})")
                        link = f"{settings['messenger_link']}?text={msg}"
                        st.link_button("💬 Đặt hàng qua Messenger", link, use_container_width=True, type="primary")
                    else:
                        st.button("🚫 Đã hết hàng", disabled=True, use_container_width=True)

    # --- KHUNG CHATBOT (CHỜ LOAD MODEL SAU NÀY) ---
    if settings.get('chatbot_enabled') == '1':
        st.divider()
        st.subheader("🤖 Trợ lý AI tư vấn")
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
    
    # Mật khẩu đơn giản để khách không tự ý vào sửa (Mặc định: 123456)
    pwd = st.text_input("Nhập mật khẩu Admin để mở khóa:", type="password")
    if pwd != "123456":  
        st.warning("Vui lòng nhập đúng mật khẩu (Mặc định: 123456)")
        st.stop()

    # Cài đặt Link Messenger & Chatbot
    with st.expander("🔗 Cài đặt Link Messenger & Chatbot", expanded=True):
        with st.form("settings_form"):
            new_link = st.text_input("Dán link Messenger của bạn vào đây:", value=settings['messenger_link'])
            enable_bot = st.checkbox("Bật khung Chatbot AI trên trang khách hàng", value=(settings['chatbot_enabled'] == '1'))
            if st.form_submit_button("Lưu cài đặt"):
                conn = sqlite3.connect(DB_NAME)
                conn.execute("UPDATE settings SET value = ? WHERE key = 'messenger_link'", (new_link,))
                conn.execute("UPDATE settings SET value = ? WHERE key = 'chatbot_enabled'", ('1' if enable_bot else '0',))
                conn.commit()
                conn.close()
                st.success("Đã lưu cài đặt!")
                st.rerun()

    # Upload sản phẩm mới
    with st.expander("➕ Đăng bán món đồ mới", expanded=True):
        with st.form("add_form", clear_on_submit=True):
            p_name = st.text_input("Tên món đồ (VD: Áo khoác Jean):")
            p_price = st.text_input("Giá bán (VD: 120.000đ):")
            p_qty = st.number_input("Số lượng:", min_value=0, value=1, step=1)
            uploaded_file = st.file_uploader("Chọn ảnh món đồ:", type=["jpg", "jpeg", "png", "webp"])
            
            if st.form_submit_button("Đăng sản phẩm"):
                if p_name and p_price and uploaded_file:
                    file_path = os.path.join(UPLOAD_DIR, uploaded_file.name)
                    with open(file_path, "wb") as f:
                        f.write(uploaded_file.getbuffer())
                    
                    conn = sqlite3.connect(DB_NAME)
                    conn.execute("INSERT INTO products (name, price, quantity, image_path) VALUES (?, ?, ?, ?)",
                                 (p_name, p_price, p_qty, file_path))
                    conn.commit()
                    conn.close()
                    st.success(f"Đã đăng: {p_name}")
                    st.rerun()
                else:
                    st.error("Vui lòng điền đủ tên, giá và chọn ảnh!")

    # Danh sách quản lý & cập nhật số lượng
    st.subheader("📦 Kho hàng hiện tại (Chỉnh số lượng về 0 để đóng dấu Hết hàng)")
    conn = sqlite3.connect(DB_NAME)
    products = conn.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    conn.close()

    for item in products:
        p_id, name, price, qty, img_path = item
        c1, c2, c3, c4 = st.columns([1, 2, 2, 1])
        with c1:
            if os.path.exists(img_path):
                st.image(img_path, width=70)
        with c2:
            st.write(f"**{name}**")
            st.write(price)
        with c3:
            new_qty = st.number_input("Số lượng", min_value=0, value=qty, key=f"qty_{p_id}")
            if st.button("Cập nhật SL", key=f"btn_{p_id}"):
                conn = sqlite3.connect(DB_NAME)
                conn.execute("UPDATE products SET quantity = ? WHERE id = ?", (new_qty, p_id))
                conn.commit()
                conn.close()
                st.rerun()
        with c4:
            if st.button("🗑️ Xóa", key=f"del_{p_id}"):
                conn = sqlite3.connect(DB_NAME)
                conn.execute("DELETE FROM products WHERE id = ?", (p_id,))
                conn.commit()
                conn.close()
                st.rerun()
