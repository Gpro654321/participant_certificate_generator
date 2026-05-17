import streamlit as st
import pandas as pd
from PIL import Image, ImageDraw, ImageFont
import io
import zipfile
import os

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
        
    # Strip leading/trailing and collapse multiple internal spaces
    words = str(name_str).strip().split()
    if not words:
        return ""

    salutations = {"dr", "dr.", "mr", "mr.", "mrs", "mrs.", "ms", "ms.", "prof", "prof."}
    first_word = words[0]

    # Check if the first word is a known salutation
    if first_word.lower() in salutations:
        # Format salutation: Capitalized with a trailing period
        clean_salut = first_word.rstrip('.').capitalize() + "."
        # The rest of the name is uppercase
        remaining_name = " ".join(words[1:]).upper()
        return f"{clean_salut} {remaining_name}".strip()
    else:
        # No salutation, entire name is uppercase
        return " ".join(words).upper()

def find_optimal_font_size(text, font_path, box_width, box_height, max_allowed_size):
    """
    Uses binary search to find the maximum integer font size 
    that fits within the specified bounding box, capped at max_allowed_size.
    """
    low, high = 1, max_allowed_size  # The ceiling is dynamically set by the user
    optimal_size = 1
    
    # Create a dummy image just for measuring text size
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
                low = mid + 1  # Try a larger size
            else:
                high = mid - 1 # Try a smaller size
        except Exception:
            high = mid - 1
            
    return optimal_size

def process_certificate(template_bytes, name, font_path, coords, color_hex, max_font_size):
    """
    Generates a single certificate image entirely in memory.
    """
    img = Image.open(template_bytes).convert("RGB")
    draw = ImageDraw.Draw(img)
    x1, y1, x2, y2 = coords
    box_w, box_h = x2 - x1, y2 - y1

    # 1. Find optimal font size with the user-defined maximum
    size = find_optimal_font_size(name, font_path, box_w, box_h, max_font_size)
    font = ImageFont.truetype(font_path, size)

    # 2. Calculate text dimensions for perfect centering
    bbox = draw.textbbox((0, 0), name, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    
    draw_x = x1 + (box_w - text_w) / 2.0
    draw_y = y1 + (box_h - text_h) / 2.0

    # 3. Draw text and save to buffer
    draw.text((draw_x, draw_y), name, fill=color_hex, font=font)
    
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95) # High quality export
    
    # Critical Memory Management: Close the image immediately
    img.close() 
    return buf.getvalue()

# ==========================================
# 2. STREAMLIT USER INTERFACE
# ==========================================

st.set_page_config(page_title="Batch Certificate Generator", layout="wide")
st.title("🎓 Batch Certificate Generator")
st.markdown("Upload your assets, define your parameters, and generate print-ready certificates in bulk.")

# --- Sidebar Controls ---
with st.sidebar:
    st.header("1. Upload Assets")
    
    # User guidance and sample template download
    st.markdown(
        "<p style='font-size: 0.9em; color: #555;'>"
        "To ensure seamless processing, please verify that your participant data matches our required format. "
        "You may download and populate the sample template below before uploading."
        "</p>", 
        unsafe_allow_html=True
    )
    
    # Dummy CSV data generated in memory
    sample_csv_data = "Name,Email\nDr. John Doe,johndoe@example.com\nJane Smith,janesmith@example.com"
    st.download_button(
        label="📄 Download Sample CSV",
        data=sample_csv_data,
        file_name="participant_list_template.csv",
        mime="text/csv",
        help="Download a formatted template to use for your participant data."
    )
    st.markdown("---")
    
    template_file = st.file_uploader("Upload Template (JPG/PNG)", type=['jpg', 'jpeg', 'png'])
    csv_file = st.file_uploader("Upload Participant CSV", type=['csv'], help="Must contain 'Name' and 'Email' columns.")
    font_file = st.file_uploader("Upload Custom Font (.ttf)", type=['ttf'])
    
    st.header("2. Design Parameters")
    coord_input = st.text_input("Bounding Box (x1, y1, x2, y2)", "1180, 570, 2000, 700", 
                                help="Top-Left X, Top-Left Y, Bottom-Right X, Bottom-Right Y")
    font_color = st.color_picker("Pick Font Color", "#203672")
    
    # NEW: Slider to prevent short names from blowing up
    max_size_input = st.slider("Max Font Size", min_value=40, max_value=300, value=120, 
                               help="Prevents short names from becoming comically large while long names still shrink to fit.")

# --- Main Workflow ---
if template_file and csv_file and font_file:
    
    # Read Data
    df = pd.read_csv(csv_file)
    if 'Name' not in df.columns or 'Email' not in df.columns:
        st.error("Error: CSV must contain 'Name' and 'Email' columns. Please check your file or download the sample template.")
        st.stop()

    # Parse Coordinates
    try:
        coords = [int(c.strip()) for c in coord_input.split(',')]
        if len(coords) != 4:
            raise ValueError
    except Exception:
        st.error("Invalid coordinates. Please provide exactly 4 comma-separated integers.")
        st.stop()

    # Handle Font File (PIL requires a file path, so we temporarily write it to disk)
    temp_font_path = "temp_uploaded_font.ttf"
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
                    max_font_size=max_size_input  # Pass slider value
                )
                
                # Updated to use_container_width to remove the deprecation warning
                st.image(preview_bytes, caption=f"Normalized Name Output: {formatted_name}", width='stretch')

    # --- BATCH GENERATION FEATURE ---
    with col2:
        st.subheader("Batch Process")
        if st.button("🚀 Generate & Zip All"):
            zip_buffer = io.BytesIO()
            total_records = len(df)
            
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            # Open ZIP file in memory
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for i, row in df.iterrows():
                    raw_name = str(row['Name'])
                    raw_email = str(row['Email'])
                    
                    # 1. Normalize
                    formatted_name = normalize_name(raw_name)
                    
                    # 2. Process Image
                    cert_bytes = process_certificate(
                        template_bytes=template_file, 
                        name=formatted_name, 
                        font_path=temp_font_path, 
                        coords=coords, 
                        color_hex=font_color,
                        max_font_size=max_size_input  # Pass slider value
                    )
                    
                    # 3. Write to ZIP
                    safe_email = raw_email.strip() # Minor cleanup
                    filename = f"{raw_name}|{safe_email}.jpg"
                    zf.writestr(filename, cert_bytes)
                    
                    # 4. Update UI
                    current = i + 1
                    progress_bar.progress(current / total_records)
                    status_text.text(f"Processing {current} of {total_records}...")

            status_text.success("✅ All certificates generated successfully!")
            
            # --- DOWNLOAD BUTTON ---
            st.download_button(
                label="⬇️ Download Certificates (.zip)",
                data=zip_buffer.getvalue(),
                file_name="workshop_certificates.zip",
                mime="application/zip",
                type="primary"
            )

    # Cleanup temporary font file
    if os.path.exists(temp_font_path):
        os.remove(temp_font_path)

else:
    st.info("👋 Welcome! Please upload your Template, CSV, and Font file in the sidebar to begin.")