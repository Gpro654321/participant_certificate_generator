import streamlit as st
import pandas as pd
from PIL import Image, ImageDraw, ImageFont
import io
import zipfile
import os
import smtplib
from email.message import EmailMessage
import uuid

# ==========================================
# 1. CORE LOGIC & PROCESSING FUNCTIONS
# ==========================================

def normalize_name(name_str):
    """
    Cleans whitespace, formats salutations to Title Case, 
    and converts the rest of the name to UPPERCASE.
    """
    if pd.isna(name_str):
        return ""
        
    words = str(name_str).strip().split()
    if not words:
        return ""

    salutations = {"dr", "dr.", "mr", "mr.", "mrs", "mrs.", "ms", "ms.", "prof", "prof."}
    first_word = words[0]

    if first_word.lower() in salutations:
        clean_salut = first_word.rstrip('.').capitalize() + "."
        remaining_name = " ".join(words[1:]).upper()
        return f"{clean_salut} {remaining_name}".strip()
    else:
        return " ".join(words).upper()

def find_optimal_font_size(text, font_path, box_width, box_height, max_allowed_size):
    """Uses binary search to find the maximum integer font size."""
    low, high = 1, max_allowed_size
    optimal_size = 1
    
    dummy_img = Image.new('RGB', (1, 1))
    draw = ImageDraw.Draw(dummy_img)

    while low <= high:
        mid = (low + high) // 2
        try:
            font = ImageFont.truetype(font_path, mid)
            bbox = draw.textbbox((0, 0), text, font=font)
            w = bbox[2] - bbox[0]
            h = bbox[3] - bbox[1]

            if w <= box_width and h <= box_height:
                optimal_size = mid
                low = mid + 1  
            else:
                high = mid - 1 
        except Exception:
            high = mid - 1
            
    return optimal_size

def process_certificate(template_bytes, name, font_path, coords, color_hex, max_font_size):
    """Generates a single certificate image entirely in memory."""
    img = Image.open(template_bytes).convert("RGB")
    draw = ImageDraw.Draw(img)
    x1, y1, x2, y2 = coords
    box_w, box_h = x2 - x1, y2 - y1

    size = find_optimal_font_size(name, font_path, box_w, box_h, max_font_size)
    font = ImageFont.truetype(font_path, size)

    bbox = draw.textbbox((0, 0), name, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    
    draw_x = x1 + (box_w - text_w) / 2.0
    draw_y = y1 + (box_h - text_h) / 2.0

    draw.text((draw_x, draw_y), name, fill=color_hex, font=font)
    
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95) 
    
    img.close() 
    return buf.getvalue()

def send_certificate_email(sender_email, app_password, recipient_email, participant_name, cert_bytes):
    """Sends an email with the certificate attached using Gmail SMTP."""
    msg = EmailMessage()
    msg['Subject'] = 'Your Workshop Certificate'
    msg['From'] = f"AIMER CONSORTIUM <{sender_email}>"
    msg['To'] = recipient_email
    
    msg.set_content(f"""Hello {participant_name},

Thank you for attending the workshop! Please find your certificate of participation attached to this email.

Best regards,
Organizing Team,
AIMER CONSORTIUM
""")

    msg.add_attachment(cert_bytes, maintype='image', subtype='jpeg', filename=f"{participant_name}_Certificate.jpg")

    try:
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as smtp:
            smtp.login(sender_email, app_password)
            smtp.send_message(msg)
        return True
    except Exception as e:
        return str(e)

# ==========================================
# 2. STREAMLIT USER INTERFACE
# ==========================================

st.set_page_config(page_title="Batch Certificate Generator", layout="wide")

# Ensure every user session gets a unique ID to prevent file collisions
if "session_id" not in st.session_state:
    st.session_state["session_id"] = str(uuid.uuid4())[:8]

st.title("🎓 Batch Certificate Generator")
st.markdown("Upload your assets, define your parameters, and generate print-ready certificates in bulk.")

# --- Sidebar Controls ---
with st.sidebar:
    st.header("1. Upload Assets")
    
    st.markdown(
        "<p style='font-size: 0.9em; color: #555;'>"
        "To ensure seamless processing, please verify that your participant data matches our required format. "
        "You may download and populate the sample template below before uploading."
        "</p>", 
        unsafe_allow_html=True
    )
    
    sample_csv_data = "Name,Email\nDr. John Doe,johndoe@example.com\nJane Smith,janesmith@example.com"
    st.download_button(
        label="📄 Download Sample CSV",
        data=sample_csv_data,
        file_name="participant_list_template.csv",
        mime="text/csv",
    )
    st.markdown("---")
    
    template_file = st.file_uploader("Upload Template (JPG/PNG)", type=['jpg', 'jpeg', 'png'])
    csv_file = st.file_uploader("Upload Participant CSV", type=['csv'], help="Must contain 'Name' and 'Email' columns.")
    font_file = st.file_uploader("Upload Custom Font (.ttf)", type=['ttf'])
    
    st.header("2. Design Parameters")
    coord_input = st.text_input("Bounding Box (x1, y1, x2, y2)", "1180, 570, 2000, 700")
    font_color = st.color_picker("Pick Font Color", "#203672")
    max_size_input = st.slider("Max Font Size", min_value=40, max_value=300, value=120)

    st.header("3. Email Delivery (Optional)")
    send_emails = st.checkbox("Email certificates to participants automatically?")
    
    sender_email = ""
    app_password = ""
    if send_emails:
        st.warning("⚠️ You must use a **16-digit Gmail App Password**. Standard passwords will not work.")
        sender_email = st.text_input("Your Gmail Address")
        app_password = st.text_input("16-Digit App Password", type="password") 

# --- Main Workflow ---
if template_file and csv_file and font_file:
    
    df = pd.read_csv(csv_file)
    if 'Name' not in df.columns or 'Email' not in df.columns:
        st.error("Error: CSV must contain 'Name' and 'Email' columns. Please check your file or download the sample template.")
        st.stop()

    try:
        coords = [int(c.strip()) for c in coord_input.split(',')]
        if len(coords) != 4:
            raise ValueError
    except Exception:
        st.error("Invalid coordinates. Please provide exactly 4 comma-separated integers.")
        st.stop()

    # Assign a completely unique filename for the font file based on the user's session
    temp_font_path = f"temp_font_{st.session_state['session_id']}.ttf"
    
    with open(temp_font_path, "wb") as f:
        f.write(font_file.getvalue())

    st.divider()

    col1, col2 = st.columns([1, 1])
    
    # --- PREVIEW FEATURE ---
    with col1:
        st.subheader("Preview")
        if st.button("👁️ Preview First Entry"):
            with st.spinner("Generating preview..."):
                test_name = str(df.iloc[0]['Name'])
                formatted_name = normalize_name(test_name)
                
                preview_bytes = process_certificate(
                    template_bytes=template_file, 
                    name=formatted_name, 
                    font_path=temp_font_path, 
                    coords=coords, 
                    color_hex=font_color,
                    max_font_size=max_size_input 
                )
                
                st.image(preview_bytes, caption=f"Normalized Name Output: {formatted_name}", width='stretch')

    # --- BATCH GENERATION FEATURE ---
    with col2:
        st.subheader("Batch Process")
        if st.button("🚀 Generate Certificates"):
            
            if send_emails and (not sender_email or not app_password):
                st.error("To send emails, you must provide both your Gmail address and the App Password.")
                st.stop()

            zip_buffer = io.BytesIO()
            total_records = len(df)
            
            # --- LIVE UPDATE CONTAINERS ---
            progress_bar = st.progress(0)
            status_text = st.empty()  # For macro progress (Participant X of Y)
            action_text = st.empty()  # For micro actions (Creating, Mailing, etc.)
            
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for i, row in df.iterrows():
                    raw_name = str(row['Name'])
                    raw_email = str(row['Email']).strip()
                    formatted_name = normalize_name(raw_name)
                    
                    # Update Macro Status
                    current = i + 1
                    status_text.markdown(f"**Processing {current} of {total_records}:** {formatted_name}")
                    
                    # 1. Process Image
                    action_text.text("⚙️ Creating certificate image...")
                    cert_bytes = process_certificate(
                        template_bytes=template_file, 
                        name=formatted_name, 
                        font_path=temp_font_path, 
                        coords=coords, 
                        color_hex=font_color,
                        max_font_size=max_size_input 
                    )
                    
                    # 2. Write to ZIP
                    action_text.text("📦 Packing into ZIP archive...")
                    filename = f"{raw_name}|{raw_email}.jpg"
                    zf.writestr(filename, cert_bytes)
                    
                    # 3. Email Logic 
                    if send_emails:
                        action_text.text(f"📧 Mailing certificate to {raw_email}...")
                        result = send_certificate_email(sender_email, app_password, raw_email, formatted_name, cert_bytes)
                        if result is not True:
                            st.warning(f"Failed to email {raw_email}: {result}")
                    
                    # 4. Update Progress Bar
                    progress_bar.progress(current / total_records)

            # --- CLEANUP AND FINAL STATUS ---
            action_text.empty() # Clear the micro-action text
            
            if send_emails:
                status_text.success("✅ Batch processing and emailing complete!")
            else:
                status_text.success("✅ Batch processing complete! Your ZIP file is ready.")
            
            st.download_button(
                label="⬇️ Download All Certificates (.zip)",
                data=zip_buffer.getvalue(),
                file_name="workshop_certificates.zip",
                mime="application/zip",
                type="primary"
            )

    # Clean up the unique font file when processing/previewing is done
    if os.path.exists(temp_font_path):
        os.remove(temp_font_path)

else:
    st.info("👋 Welcome! Please upload your Template, CSV, and Font file in the sidebar to begin.")