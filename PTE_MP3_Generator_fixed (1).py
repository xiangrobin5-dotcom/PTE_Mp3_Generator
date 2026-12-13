import streamlit as st
import io
import base64
import os
import re
from gtts import gTTS
from pydub import AudioSegment


# --- 1. Core functions ---

def get_base64_of_bin_file(bin_file):
    """Read a local image and convert it to Base64 for the avatar."""
    if os.path.exists(bin_file):
        try:
            with open(bin_file, "rb") as f:
                return base64.b64encode(f.read()).decode()
        except Exception:
            return None
    return None


def split_sentences(text):
    """
    Split text at sentence-ending punctuation followed by whitespace,
    or at line breaks. Keep punctuation with the sentence.
    """
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [part.strip() for part in parts if part.strip()]


def generate_audio(text, language, rate=None, pause_seconds=2.0):
    """
    Synthesize each sentence separately and insert real silence between
    sentences. No silence is added after the final sentence.

    Note: gTTS does not support adjustable speaking rate. The rate argument
    is retained for compatibility with the existing UI but is not applied.
    """
    if not text or not text.strip():
        return None

    try:
        sentences = split_sentences(text)
        if not sentences:
            return None

        combined = AudioSegment.empty()
        silence = AudioSegment.silent(
            duration=max(0, int(float(pause_seconds) * 1000))
        )

        for index, sentence in enumerate(sentences):
            tts = gTTS(text=sentence, lang=language)
            sentence_fp = io.BytesIO()
            tts.write_to_fp(sentence_fp)
            sentence_fp.seek(0)

            sentence_audio = AudioSegment.from_file(
                sentence_fp, format="mp3"
            )

            # Apply the selected speed to the spoken sentence only.
            # This preserves the user-selected silence duration between sentences.
            speed_match = re.search(r"([+-]?\d+(?:\.\d+)?)%", str(rate or "+0%"))
            speed_percent = float(speed_match.group(1)) if speed_match else 0.0
            speed_factor = max(0.5, min(2.0, 1.0 + speed_percent / 100.0))
            if speed_factor != 1.0:
                sentence_audio = sentence_audio._spawn(
                    sentence_audio.raw_data,
                    overrides={"frame_rate": int(sentence_audio.frame_rate * speed_factor)},
                ).set_frame_rate(sentence_audio.frame_rate)

            combined += sentence_audio

            # Insert silence only between sentences, never after the last one.
            if index < len(sentences) - 1 and pause_seconds > 0:
                combined += silence

        output_fp = io.BytesIO()
        combined.export(output_fp, format="mp3")
        output_fp.seek(0)
        return output_fp

    except Exception as e:
        st.error(f"语音合成失败: {e}")
        return None


# --- 2. Page setup ---
st.set_page_config(page_title="PTE/TCF MP3 Generator", page_icon="🎙️")

# --- 3. Avatar Base64 ---
avatar_b64 = get_base64_of_bin_file("avatar.png")

# --- 4. Minimal black / white / gray CSS ---
st.markdown(
    f"""
    <style>
    :root {{
        --primary-color: #C0C0C0 !important;
    }}

    .stSidebar {{
        background-color: transparent !important;
    }}

    [data-testid="stSidebarContent"] {{
        display: none !important;
    }}

    .stApp > header {{
        display: none !important;
    }}

    .personal-card {{
        position: absolute;
        top: 20px;
        left: 20px;
        display: flex;
        align-items: center;
        gap: 15px;
        z-index: 10000;
        padding: 5px;
        background-color: transparent;
    }}

    .card-avatar {{
        width: 50px;
        height: 50px;
        border-radius: 50%;
        border: 2px solid #C0C0C0;
        object-fit: cover;
    }}

    .card-info {{
        display: flex;
        flex-direction: column;
        justify-content: center;
    }}

    .card-name {{
        margin: 0;
        font-size: 16px;
        font-weight: 700;
        color: inherit;
    }}

    .card-email {{
        margin: 0;
        font-size: 12px;
        color: #777;
    }}

    [data-testid="stSlider"] [data-baseweb="slider"] div {{
        background-image: none !important;
        background-color: transparent !important;
    }}

    [data-testid="stSlider"] [role="none"] {{
        background-color: #444444 !important;
        height: 6px !important;
        border-radius: 3px !important;
    }}

    [data-testid="stSlider"] div[role="none"] > div > div:first-child > div {{
        background-color: #C0C0C0 !important;
        background-image: none !important;
    }}

    [data-testid="stSlider"] div[role="slider"] {{
        background-color: #FFFFFF !important;
        border: 2px solid #C0C0C0 !important;
        width: 20px !important;
        height: 20px !important;
        box-shadow: none !important;
    }}

    [data-testid="stWidgetLabel"] p {{
        font-size: 20px !important;
        color: inherit;
        font-weight: bold !important;
    }}

    [data-testid="stSliderTickBar"] div {{
        font-size: 15px !important;
        color: #C0C0C0 !important;
    }}

    .stButton button {{
        font-size: 18px !important;
        background-color: #000000 !important;
        color: #FFFFFF !important;
        border: 1px solid #555 !important;
        border-radius: 10px !important;
    }}

    [data-testid="stTickBar"] {{
        display: none !important;
    }}

    .stTextArea textarea {{
        font-size: 22px !important;
        line-height: 1.6 !important;
        border-radius: 12px !important;
        transition: all 0.3s ease;
    }}

    @media (prefers-color-scheme: dark) {{
        .stTextArea textarea {{
            color: #444444 !important;
            background-color: transparent !important;
            border: 1px solid #444444 !important;
        }}
    }}

    @media (prefers-color-scheme: light) {{
        .stTextArea textarea {{
            color: #000000 !important;
            background-color: #FFFFFF !important;
            border: 1px solid #000000 !important;
        }}

        [data-testid="stSlider"] [role="none"] {{
            background-color: #DDDDDD !important;
        }}
    }}
    </style>
    """,
    unsafe_allow_html=True,
)

# --- 5. Personal card ---
footer_html = f"""
<div class="personal-card">
    {f'<img src="data:image/png;base64,{avatar_b64}" class="card-avatar">' if avatar_b64 else "👤"}
    <div class="card-info">
        <p class="card-name">Serena Shuo YANG</p>
        <p class="card-email">EMAIL: Rocco.yang@gmail.com</p>
    </div>
</div>
"""
st.markdown(footer_html, unsafe_allow_html=True)

# --- 6. Title ---
st.markdown('<div style="height: 50px;"></div>', unsafe_allow_html=True)
st.title("🎙️ PTE and TCF MP3 Generator")
st.write("输入文本，一键生成英文或法文音频。支持句间静音停顿。")

# --- 7. Input and settings ---
text_input = st.text_area(
    "请输入你想要转换的文本：",
    placeholder="在此粘贴阅读或口语文本...",
    height=380,
)

speed_options = {
    "极慢 (-30%)": "-30%",
    "略慢 (-15%)": "-20%",
    "标准速度": "+0%",
    "略快 (+15%)": "+15%",
    "极快 (+30%)": "+30%",
}
speed_label = st.select_slider(
    "调节语速 (PTE 练习建议选择标准或略慢)",
    options=list(speed_options.keys()),
    value="标准速度",
)
current_speed = speed_options[speed_label]

pause_seconds = st.slider(
    "句子之间的停顿时间（秒）",
    min_value=0.0,
    max_value=5.0,
    value=2.0,
    step=0.5,
    help="每句话读完后插入静音；最后一句后不添加停顿。",
)

st.caption("提示：语速滑块会实际改变音频速度（同时可能轻微改变音调）；句间静音时长保持你设置的秒数。")

# --- 8. Generate and play audio ---
col1, col2 = st.columns(2)

with col1:
    if st.button("生成英文 (EN)", use_container_width=True):
        if text_input.strip():
            with st.spinner("正在合成英文..."):
                audio_fp = generate_audio(
                    text_input, "en", current_speed, pause_seconds
                )
                if audio_fp:
                    audio_bytes = audio_fp.getvalue()
                    b64 = base64.b64encode(audio_bytes).decode()
                    st.markdown(
                        f'<audio controls style="width: 100%; margin-top:10px;">'
                        f'<source src="data:audio/mp3;base64,{b64}" type="audio/mp3">'
                        f'</audio>',
                        unsafe_allow_html=True,
                    )
                    st.download_button(
                        "📥 下载 MP3",
                        data=audio_bytes,
                        file_name="PTE_EN.mp3",
                        mime="audio/mp3",
                        key="dl_en",
                    )
        else:
            st.warning("请先输入文本")

with col2:
    if st.button("生成法语 (FR)", use_container_width=True):
        if text_input.strip():
            with st.spinner("正在合成法语..."):
                audio_fp = generate_audio(
                    text_input, "fr", current_speed, pause_seconds
                )
                if audio_fp:
                    audio_bytes = audio_fp.getvalue()
                    b64 = base64.b64encode(audio_bytes).decode()
                    st.markdown(
                        f'<audio controls style="width: 100%; margin-top:10px;">'
                        f'<source src="data:audio/mp3;base64,{b64}" type="audio/mp3">'
                        f'</audio>',
                        unsafe_allow_html=True,
                    )
                    st.download_button(
                        "📥 下载 MP3",
                        data=audio_bytes,
                        file_name="PTE_FR.mp3",
                        mime="audio/mp3",
                        key="dl_fr",
                    )
        else:
            st.warning("请先输入文本")
