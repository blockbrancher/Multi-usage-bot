"""UIManager — all inline keyboards, formatted text and popup alerts."""

from __future__ import annotations

from typing import Optional

from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .progress import ProgressTracker, TaskProgress


class UIManager:
    """Generates every piece of user-facing text and button grid.

    All methods are intentionally **static / class-level** so the handler
    layer can call them without instantiation overhead.
    """

    BOT_NAME: str = "Audio Converter Bot"

    # ── Main Action Menu ──────────────────────────────────────────────

    @staticmethod
    def main_action_menu() -> InlineKeyboardMarkup:
        """Return the full callback grid shown after a media file is sent."""
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "🖼 Thumbnail Extractor", callback_data="act_thumb",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "✏️ Caption And Buttons Editor",
                        callback_data="act_caption",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "🎥 Metadata Editor", callback_data="act_meta",
                    ),
                    InlineKeyboardButton(
                        "🎥 Stream Mapper", callback_data="act_stream_map",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "🎵 Stream Remover", callback_data="act_stream_rm",
                    ),
                    InlineKeyboardButton(
                        "🎵 Stream Extractor", callback_data="act_stream_ex",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "✂️ Video Trimmer", callback_data="act_trim",
                    ),
                    InlineKeyboardButton(
                        "➕ Video Merger", callback_data="act_merge",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "🔇 Remove Audio", callback_data="act_rm_audio",
                    ),
                    InlineKeyboardButton(
                        "Merge 🎥 And 🎵", callback_data="act_merge_av",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "🎵 Audio Converter", callback_data="act_audio_conv",
                    ),
                    InlineKeyboardButton(
                        "🎥 Videos Splitter", callback_data="act_split",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "🖼 Screenshots", callback_data="act_ss",
                    ),
                    InlineKeyboardButton(
                        "🖼 Manual Shots", callback_data="act_manual_ss",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "🎥 Generate Sample", callback_data="act_sample",
                    ),
                    InlineKeyboardButton(
                        "🎵 Video To Audio", callback_data="act_v2a",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "🎥 Video Optimizer", callback_data="act_optimize",
                    ),
                    InlineKeyboardButton(
                        "🎥 Subtitle Merger", callback_data="act_sub_merge",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "🎥 Video Converter", callback_data="act_vid_conv",
                    ),
                    InlineKeyboardButton(
                        "✏️ Video Renamer", callback_data="act_rename",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "Media Information", callback_data="act_info",
                    ),
                    InlineKeyboardButton(
                        "📁 Create Archive", callback_data="act_archive",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "Cancel ❌", callback_data="act_cancel",
                    ),
                ],
            ]
        )

    # ── Settings Menu ─────────────────────────────────────────────────

    @staticmethod
    def settings_menu(
        spoiler: bool = True,
        split_size: str = "2GB",
        url_mode: str = "Default",
        ytdl_filter: str = "mp4",
    ) -> InlineKeyboardMarkup:
        spoiler_icon = "✅" if spoiler else "❌"
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        f"{spoiler_icon} Spoiler Covered Video",
                        callback_data="set_spoiler",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        f"📁 File Split Size : {split_size}",
                        callback_data="set_split",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        f"🔗 Url Upload Mode : {url_mode}",
                        callback_data="set_url",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        f"YTDL Filter : {ytdl_filter}",
                        callback_data="set_ytdl",
                    ),
                ],
                [
                    InlineKeyboardButton("Close", callback_data="set_close"),
                ],
            ]
        )

    # ── Progress UI ───────────────────────────────────────────────────

    @staticmethod
    def progress_buttons(task_id: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "Progress ⚡️", callback_data=f"prog_{task_id}",
                    ),
                    InlineKeyboardButton(
                        "Cancel ❌", callback_data=f"cdl_{task_id}",
                    ),
                ],
            ]
        )

    @staticmethod
    def progress_message_text(action: str) -> str:
        return f"Your Media file is {action}...."

    @staticmethod
    def progress_alert_text(task: TaskProgress) -> str:
        """Format the native popup shown when the user taps *Progress ⚡️*."""
        filled = int(task.percentage / 10)
        empty = 10 - filled
        bar = "■" * filled + "□" * empty
        dc_label = f"DC{task.dc_id}" if task.dc_id else "DC5"
        current_str = ProgressTracker.format_bytes(task.current)
        total_str = ProgressTracker.format_bytes(task.total)
        speed_str = ProgressTracker.format_bytes(int(task.speed)) + "/s"
        eta_str = ProgressTracker.format_eta(task.eta)
        return (
            f"{UIManager.BOT_NAME}\n"
            f"{task.action}.... from {dc_label}\n\n"
            f"[{bar}] {task.percentage:.2f}%\n\n"
            f"➪ {current_str} Of {total_str}\n"
            f"➪ Speed : {speed_str}\n"
            f"➪ Time Left : {eta_str}\n"
        )

    # ── Stream Mapper UI ────────────────────────────────────────────────

    @staticmethod
    def stream_mapper_text(
        streams: list[dict],
        step: str = "audio",
    ) -> str:
        label = "Audio" if step == "audio" else "Video"
        return (
            "**Note:** For convenience in keyboard, Title will show upto "
            "10 Characters. But in reality, That will full existing length.\n\n"
            "Streams | CodecName | Language | Title\n\n"
            "Selected stream will become the first stream in the file.\n"
            f"**Now Select the {label} Stream to Map as First** 👇"
        )

    @staticmethod
    def stream_mapper_buttons(
        streams: list[dict],
        task_id: str,
    ) -> InlineKeyboardMarkup:
        rows: list[list[InlineKeyboardButton]] = []
        for i, s in enumerate(streams):
            codec_type = (s.get("codec_type") or "?").capitalize()
            codec_name = (s.get("codec_name") or "?").upper()
            lang = s.get("tags", {}).get("language") or "None"
            title = s.get("tags", {}).get("title") or "None"
            if len(title) > 10:
                title = title[:10]
            label = f"•{i} - {codec_type} - {codec_name} - {lang} - {title}"
            rows.append([
                InlineKeyboardButton(label, callback_data=f"smap_{task_id}_{i}"),
            ])
        rows.append([
            InlineKeyboardButton("Cancel Process", callback_data=f"smap_{task_id}_cancel"),
            InlineKeyboardButton("Upload Video", callback_data=f"smap_{task_id}_upload"),
        ])
        return InlineKeyboardMarkup(rows)

    @staticmethod
    def stream_mapper_confirm_text(stream_order: list[dict]) -> str:
        lines = ["**Stream mapping order:**\n"]
        for i, s in enumerate(stream_order):
            codec_type = (s.get("codec_type") or "?").capitalize()
            codec_name = (s.get("codec_name") or "?").upper()
            lang = s.get("tags", {}).get("language") or "None"
            title = s.get("tags", {}).get("title") or "None"
            lines.append(f"  {i}. {codec_type} - {codec_name} - {lang} - {title}")
        lines.append("\nProcessing time depends on file size. So please wait...")
        return "\n".join(lines)

    # ── Trimmer UI ────────────────────────────────────────────────────

    @staticmethod
    def trimmer_mode_menu() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("Trimmer 1", callback_data="trim_1"),
                    InlineKeyboardButton("Trimmer 2", callback_data="trim_2"),
                ],
                [
                    InlineKeyboardButton(
                        "Cancel", callback_data="trim_cancel",
                    ),
                ],
            ]
        )

    @staticmethod
    def trimmer_mode_text() -> str:
        return (
            "**Choose Trimming Mode:**\n\n"
            "**Trimmer 1** : For Start Time to EndTime\n"
            "  (Example 👉 Start 0:01:00, End 0:10:00)\n\n"
            "**Trimmer 2** : Trimmed Duration From Start Time\n"
            "  (Example 👉 Start 0:05:00, Duration 0:10:00)\n"
        )

    @staticmethod
    def trimmer_ask_start(
        duration_str: str,
        start: Optional[str] = None,
        end: Optional[str] = None,
    ) -> str:
        s = start or "........."
        e = end or "........."
        return (
            f"Total Video duration: {duration_str}\n\n"
            f"Start Time: {s}\n"
            f"End Time: {e}\n\n"
            "* Send me Start Time of video"
        )

    @staticmethod
    def trimmer_ask_end(duration_str: str, start: str) -> str:
        return (
            f"Total Video duration: {duration_str}\n\n"
            f"Start Time: {start}\n"
            "End Time: .........\n\n"
            "* Send me End Time of video"
        )

    @staticmethod
    def trimmer_ask_duration(
        duration_str: str,
        start: Optional[str] = None,
    ) -> str:
        s = start or "........."
        return (
            f"Total Video duration: {duration_str}\n\n"
            f"Start Time: {s}\n"
            "Duration: .........\n\n"
            "* Send me Duration from start"
        )

    @staticmethod
    def trimmer_confirm_buttons() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "✅ Rename File", callback_data="trim_rename",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "✅ Start Trimming", callback_data="trim_confirm",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        "Cancel", callback_data="trim_cancel",
                    ),
                ],
            ]
        )

    # ── Start / Help ──────────────────────────────────────────────────

    @staticmethod
    def start_text() -> str:
        return (
            f"👋 **Welcome to {UIManager.BOT_NAME}!**\n\n"
            "Send me a media file (video / audio) and I'll show you "
            "all the things I can do with it.\n\n"
            "**Commands:**\n"
            "/start — Start the bot\n"
            "/settings — Bot settings\n"
            "/help — Show help"
        )

    @staticmethod
    def help_text() -> str:
        return (
            f"📖 **{UIManager.BOT_NAME} Help**\n\n"
            "1. Send me any video or audio file\n"
            "2. Choose an action from the menu\n"
            "3. Follow the prompts\n\n"
            "**Available Actions:**\n"
            "• 🖼 Extract thumbnails & screenshots\n"
            "• ✂️ Trim, split, and merge videos\n"
            "• 🎵 Convert and extract audio\n"
            "• 🎥 Convert, optimise, and rename videos\n"
            "• 📁 Create archives\n"
            "• And more!"
        )
