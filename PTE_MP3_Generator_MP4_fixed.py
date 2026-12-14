import streamlit as st
import io
import base64
import os
import re
import json
import string
import tempfile
import zipfile
from PIL import Image, ImageDraw, ImageFont
import numpy as np
import streamlit.components.v1 as components
from collections import Counter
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
    """Split text at sentence-ending punctuation or line breaks."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [part.strip() for part in parts if part.strip()]


def normalize_sentence(sentence):
    """Normalize case, whitespace and punctuation for repeat detection."""
    cleaned = sentence.lower().strip()
    cleaned = re.sub(r"[^\w\s']", " ", cleaned, flags=re.UNICODE)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def analyze_sentences(text):
    sentences = split_sentences(text)
    normalized = [normalize_sentence(s) for s in sentences]
    counts = Counter(x for x in normalized if x)

    repeated_groups = []
    for key, count in counts.items():
        if count > 1:
            examples = [sentences[i] for i, value in enumerate(normalized) if value == key]
            repeated_groups.append({"sentence": examples[0], "count": count, "examples": examples})

    repeated_occurrences = sum(count for count in counts.values() if count > 1)
    singleton_count = sum(1 for value in normalized if value and counts[value] == 1)

    # Find consecutive runs of identical normalized sentences, including 5+ runs.
    runs = []
    i = 0
    while i < len(sentences):
        j = i + 1
        while j < len(sentences) and normalized[j] == normalized[i]:
            j += 1
        run_length = j - i
        if run_length >= 2:
            runs.append({"sentence": sentences[i], "count": run_length, "start": i + 1, "end": j})
        i = j

    five_plus_runs = [r for r in runs if r["count"] >= 5]
    return {
        "sentences": sentences,
        "counts": counts,
        "repeated_groups": repeated_groups,
        "repeated_occurrences": repeated_occurrences,
        "singleton_count": singleton_count,
        "runs": runs,
        "five_plus_runs": five_plus_runs,
    }


def group_similar_sentences(text):
    """
    Group identical sentences after case/punctuation normalization.
    Group order follows each sentence's first appearance.
    """
    sentences = split_sentences(text)
    groups = {}
    order = []
    for sentence in sentences:
        key = normalize_sentence(sentence)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(sentence)
    arranged = []
    for key in order:
        arranged.extend(groups[key])
    return "\n\n".join(arranged)




def timeline_to_lrc(timeline):
    """Create an LRC subtitle file with sentence-level timestamps."""
    def stamp(seconds):
        minutes = int(seconds // 60)
        secs = seconds - minutes * 60
        return f"[{minutes:02d}:{secs:05.2f}]"

    lines = [f"{stamp(item['start'])}{item['text']}" for item in timeline]
    return "\\n".join(lines) + "\\n"


def create_audio_subtitle_zip(audio_bytes, timeline, audio_filename):
    """Bundle the MP3 and same-basename LRC for easy phone transfer."""
    lrc_filename = os.path.splitext(audio_filename)[0] + ".lrc"
    lrc_bytes = timeline_to_lrc(timeline).encode("utf-8-sig")
    package = io.BytesIO()
    with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(audio_filename, audio_bytes)
        archive.writestr(lrc_filename, lrc_bytes)
        archive.writestr(
            "使用说明.txt",
            "将 MP3 和同名 LRC 字幕文件保存在同一文件夹。\\n"
            "使用支持 LRC 同步歌词/字幕的手机播放器播放 MP3。\\n"
            "锁屏后台播放由手机播放器控制；请在播放器设置中允许后台播放。\\n"
            "LRC 字幕不会在所有手机系统锁屏界面自动显示。"
        )
    package.seek(0)
    return package



def create_subtitle_mp4(audio_bytes, timeline, language="en"):
    """Create a portrait MP4 with sentence-by-sentence subtitle cards synced to audio."""
    try:
        from moviepy.editor import AudioFileClip, ImageClip, concatenate_videoclips
    except ImportError:
        try:
            from moviepy import AudioFileClip, ImageClip, concatenate_videoclips
        except ImportError as e:
            raise RuntimeError("缺少 moviepy。请在 requirements.txt 添加 moviepy、Pillow，并确保部署环境有 FFmpeg。") from e

    width, height = 1080, 1920
    clips = []
    temp_audio = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
    temp_audio.write(audio_bytes)
    temp_audio.close()

    def make_frame(sentence, index):
        image = Image.new("RGB", (width, height), (18, 20, 25))
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 48)
            small_font = ImageFont.truetype("DejaVuSans.ttf", 28)
        except OSError:
            font = ImageFont.load_default()
            small_font = ImageFont.load_default()

        draw.text((70, 100), f"PTE / TCF LISTENING  •  {index + 1}", fill=(170, 175, 185), font=small_font)
        draw.line((70, 160, width - 70, 160), fill=(100, 105, 115), width=2)

        words = sentence.split()
        lines, current = [], ""
        max_chars = 27
        for word in words:
            test = (current + " " + word).strip()
            if len(test) > max_chars and current:
                lines.append(current)
                current = word
            else:
                current = test
        if current:
            lines.append(current)

        line_height = 76
        total_height = len(lines) * line_height
        y = (height - total_height) // 2
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=font)
            x = (width - (bbox[2] - bbox[0])) // 2
            draw.text((x, y), line, fill=(255, 255, 255), font=font)
            y += line_height

        draw.text((70, height - 170), "字幕按句切换 • 音频与字幕同步", fill=(170, 175, 185), font=small_font)
        return image

    try:
        for i, item in enumerate(timeline):
            duration = max(0.15, item["end"] - item["start"])
            frame = make_frame(item["text"], i)
            clip = ImageClip(np.array(frame))
            if hasattr(clip, "with_duration"):
                clip = clip.with_duration(duration)
            else:
                clip = clip.set_duration(duration)
            clips.append(clip)

            # Include the silence gap after each spoken sentence as a hold on its subtitle.
            if i < len(timeline) - 1:
                gap = max(0, timeline[i + 1]["start"] - item["end"])
                if gap > 0:
                    hold = ImageClip(np.array(frame))
                    hold = hold.with_duration(gap) if hasattr(hold, "with_duration") else hold.set_duration(gap)
                    clips.append(hold)

        video = concatenate_videoclips(clips, method="compose")
        audio_clip = AudioFileClip(temp_audio.name)
        video = video.with_audio(audio_clip) if hasattr(video, "with_audio") else video.set_audio(audio_clip)

        output = io.BytesIO()
        # MoviePy writes to a path, so use a temporary MP4 then read it into memory.
        temp_mp4 = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        temp_mp4.close()
        video.write_videofile(temp_mp4.name, fps=1, codec="libx264", audio_codec="aac",
                              preset="ultrafast", logger=None)
        with open(temp_mp4.name, "rb") as f:
            output.write(f.read())
        output.seek(0)
        audio_clip.close()
        video.close()
        for clip in clips:
            clip.close()
        os.unlink(temp_audio.name)
        os.unlink(temp_mp4.name)
        return output
    except Exception:
        try:
            os.unlink(temp_audio.name)
        except OSError:
            pass
        raise


def render_audio_with_scrolling_subtitles(audio_bytes, timeline):
    """HTML audio player with synchronized active sentence and auto-scroll."""
    audio_b64 = base64.b64encode(audio_bytes).decode("utf-8")
    timeline_json = json.dumps(timeline, ensure_ascii=False)
    html = f"""
    <div style="font-family:Arial,sans-serif;color:var(--text-color,#222);">
      <audio id="pte-audio" controls style="width:100%;"></audio>
      <div id="pte-subtitle-box" style="height:220px;overflow-y:auto;border:1px solid #aaa;border-radius:10px;padding:12px;margin-top:12px;scroll-behavior:smooth;">
        <div id="pte-subtitles"></div>
      </div>
      <div style="font-size:12px;color:#888;margin-top:6px;">播放时当前句会自动高亮并滚动；停顿期间显示上一句。</div>
    </div>
    <script>
      const audio = document.getElementById("pte-audio");
      const timeline = {timeline_json};
      audio.src = "data:audio/mp3;base64,{audio_b64}";
      const list = document.getElementById("pte-subtitles");
      timeline.forEach((item, index) => {{
        const row = document.createElement("div");
        row.id = "pte-line-" + index;
        row.textContent = (index + 1) + ". " + item.text;
        row.style.padding = "9px 7px";
        row.style.marginBottom = "5px";
        row.style.borderRadius = "6px";
        row.style.lineHeight = "1.5";
        row.style.color = "inherit";
        list.appendChild(row);
      }});
      let lastActive = -1;
      audio.addEventListener("timeupdate", () => {{
        const t = audio.currentTime;
        let active = -1;
        for (let i = 0; i < timeline.length; i++) {{
          if (t >= timeline[i].start && t < timeline[i].end) active = i;
        }}
        if (active === -1 && timeline.length && t >= timeline[timeline.length - 1].end) active = timeline.length - 1;
        if (active !== lastActive && active >= 0) {{
          if (lastActive >= 0) {{
            const oldRow = document.getElementById("pte-line-" + lastActive);
            oldRow.style.background = "transparent";
            oldRow.style.fontWeight = "normal";
          }}
          const row = document.getElementById("pte-line-" + active);
          row.style.background = "#e8e8e8";
          row.style.color = "#111";
          row.style.fontWeight = "bold";
          row.scrollIntoView({{behavior:"smooth", block:"center"}});
          lastActive = active;
        }}
      }});
    </script>
    """
    components.html(html, height=330, scrolling=False)


def generate_audio(text, language, rate=None, pause_seconds=2.0):
    """
    Synthesize each sentence, change playback speed and insert silence.
    Returns (MP3 BytesIO, sentence timeline) for synchronized subtitles.
    """
    if not text or not text.strip():
        return None

    try:
        sentences = split_sentences(text)
        if not sentences:
            return None

        combined = AudioSegment.empty()
        silence = AudioSegment.silent(duration=max(0, int(float(pause_seconds) * 1000)))
        speed_match = re.search(r"([+-]?\d+(?:\.\d+)?)%", str(rate or "+0%"))
        speed_percent = float(speed_match.group(1)) if speed_match else 0.0
        speed_factor = max(0.5, min(2.0, 1.0 + speed_percent / 100.0))
        timeline = []
        current_time = 0.0

        for index, sentence in enumerate(sentences):
            tts = gTTS(text=sentence, lang=language)
            sentence_fp = io.BytesIO()
            tts.write_to_fp(sentence_fp)
            sentence_fp.seek(0)
            sentence_audio = AudioSegment.from_file(sentence_fp, format="mp3")

            if speed_factor != 1.0:
                sentence_audio = sentence_audio._spawn(
                    sentence_audio.raw_data,
                    overrides={"frame_rate": int(sentence_audio.frame_rate * speed_factor)},
                ).set_frame_rate(sentence_audio.frame_rate)

            start_time = current_time
            combined += sentence_audio
            sentence_duration = sentence_audio.duration_seconds
            current_time += sentence_duration
            timeline.append({"text": sentence, "start": start_time, "end": current_time})

            if index < len(sentences) - 1 and pause_seconds > 0:
                combined += silence
                current_time += silence.duration_seconds

        output_fp = io.BytesIO()
        combined.export(output_fp, format="mp3")
        output_fp.seek(0)
        return output_fp, timeline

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
if "source_text" not in st.session_state:
    st.session_state.source_text = ""

text_input = st.text_area(
    "请输入你想要转换的文本：",
    placeholder="在此粘贴阅读或口语文本...",
    height=380,
    key="source_text",
)

if st.button("🔍 识别重复句与单句", use_container_width=True):
    if st.session_state.source_text.strip():
        analysis = analyze_sentences(st.session_state.source_text)
        st.session_state.analysis_result = analysis
    else:
        st.warning("请先输入文本")

if "analysis_result" in st.session_state:
    result = st.session_state.analysis_result
    st.subheader("文本识别结果")
    st.write(f"总句数：**{len(result['sentences'])}**")
    st.write(f"重复句组数：**{len(result['repeated_groups'])}**")
    st.write(f"重复句出现总次数：**{result['repeated_occurrences']}**")
    st.write(f"仅出现一次的句子：**{result['singleton_count']}**")
    st.write(f"连续重复 5 句或以上的段落：**{len(result['five_plus_runs'])}**")

    if result["repeated_groups"]:
        st.markdown("**重复句明细**")
        for group in result["repeated_groups"]:
            st.write(f"• 出现 {group['count']} 次：{group['sentence']}")
    if result["five_plus_runs"]:
        st.markdown("**连续 5 句以上重复**")
        for run in result["five_plus_runs"]:
            st.write(f"• 第 {run['start']}–{run['end']} 句连续相同，共 {run['count']} 句：{run['sentence']}")
    if result["singleton_count"]:
        st.caption("单句指：按忽略大小写、标点和多余空格后的文本内容，只出现一次的句子。")

def apply_grouping():
    """Button callback runs before widgets are recreated, so updating the text_area state is safe."""
    current_text = st.session_state.get("source_text", "")
    if current_text.strip():
        grouped_text = group_similar_sentences(current_text)
        st.session_state.source_text = grouped_text
        st.session_state.analysis_result = analyze_sentences(grouped_text)
        st.session_state.grouping_message = "已将内容按句子首次出现的顺序归组；相同句子已排列在一起。"
    else:
        st.session_state.grouping_message = "请先输入文本"

st.button(
    "🧩 自动将相同/相似句归组排列",
    use_container_width=True,
    on_click=apply_grouping,
)

if st.session_state.get("grouping_message"):
    st.info(st.session_state.grouping_message)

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
                audio_result = generate_audio(
                    text_input, "en", current_speed, pause_seconds
                )
                if audio_result:
                    audio_fp, subtitle_timeline = audio_result
                    audio_bytes = audio_fp.getvalue()
                    render_audio_with_scrolling_subtitles(audio_bytes, subtitle_timeline)
                    with st.spinner("正在制作同步字幕 MP4（可能需要一些时间）..."):
                        try:
                            mp4_fp = create_subtitle_mp4(audio_bytes, subtitle_timeline, "fr")
                            st.download_button(
                                "🎬 下载同步字幕 MP4",
                                data=mp4_fp.getvalue(),
                                file_name="PTE_FR_subtitles.mp4",
                                mime="video/mp4",
                                key="mp4_fr",
                                help="视频画面按句切换字幕，不需要另存 LRC。",
                            )
                        except Exception as e:
                            st.error(f"MP4 生成失败：{e}")
                    with st.spinner("正在制作同步字幕 MP4（可能需要一些时间）..."):
                        try:
                            mp4_fp = create_subtitle_mp4(audio_bytes, subtitle_timeline, "en")
                            st.download_button(
                                "🎬 下载同步字幕 MP4",
                                data=mp4_fp.getvalue(),
                                file_name="PTE_EN_subtitles.mp4",
                                mime="video/mp4",
                                key="mp4_en",
                                help="视频画面按句切换字幕，不需要另存 LRC。",
                            )
                        except Exception as e:
                            st.error(f"MP4 生成失败：{e}")
                    st.download_button(
                        "📥 下载 MP3",
                        data=audio_bytes,
                        file_name="PTE_EN.mp3",
                        mime="audio/mp3",
                        key="dl_en",
                    )
                    lrc_bytes = timeline_to_lrc(subtitle_timeline).encode("utf-8-sig")
                    st.download_button(
                        "📄 下载同步字幕 (LRC)",
                        data=lrc_bytes,
                        file_name="PTE_EN.lrc",
                        mime="text/plain",
                        key="lrc_en",
                        help="与 MP3 同名保存；支持 LRC 歌词的播放器可按时间显示当前句。",
                    )
                    package_fp = create_audio_subtitle_zip(audio_bytes, subtitle_timeline, "PTE_EN.mp3")
                    st.download_button(
                        "📦 下载 MP3 + 同步字幕套装 (ZIP)",
                        data=package_fp.getvalue(),
                        file_name="PTE_EN_with_subtitles.zip",
                        mime="application/zip",
                        key="bundle_en_old",
                        help="包含 MP3、同名 LRC 字幕和手机播放说明。",
                    )
                    package_fp = create_audio_subtitle_zip(audio_bytes, subtitle_timeline, "PTE_EN.mp3")
                    st.download_button(
                        "📦 下载 MP3 + 同步字幕套装 (ZIP)",
                        data=package_fp.getvalue(),
                        file_name="PTE_EN_with_subtitles.zip",
                        mime="application/zip",
                        key="bundle_en",
                        help="包含 MP3、同名 LRC 字幕和手机播放说明。",
                    )
        else:
            st.warning("请先输入文本")

with col2:
    if st.button("生成法语 (FR)", use_container_width=True):
        if text_input.strip():
            with st.spinner("正在合成法语..."):
                audio_result = generate_audio(
                    text_input, "fr", current_speed, pause_seconds
                )
                if audio_result:
                    audio_fp, subtitle_timeline = audio_result
                    audio_bytes = audio_fp.getvalue()
                    render_audio_with_scrolling_subtitles(audio_bytes, subtitle_timeline)
                    st.download_button(
                        "📥 下载 MP3",
                        data=audio_bytes,
                        file_name="PTE_FR.mp3",
                        mime="audio/mp3",
                        key="dl_fr",
                    )
                    lrc_bytes = timeline_to_lrc(subtitle_timeline).encode("utf-8-sig")
                    st.download_button(
                        "📄 下载同步字幕 (LRC)",
                        data=lrc_bytes,
                        file_name="PTE_FR.lrc",
                        mime="text/plain",
                        key="lrc_fr",
                        help="与 MP3 同名保存；支持 LRC 歌词的播放器可按时间显示当前句。",
                    )
        else:
            st.warning("请先输入文本")
