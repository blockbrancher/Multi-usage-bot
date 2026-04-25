"""MessageHandler — registers every Kurigram message / callback handler."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from pyrogram import Client, enums, filters
from pyrogram.types import CallbackQuery, Message

from .config import BotConfig
from .processor import MediaProcessor
from .progress import ProgressTracker
from .session import SessionState, UserSession
from .ui import UIManager

if TYPE_CHECKING:
    from .bot import BotApp

logger = logging.getLogger(__name__)

# Pre-compiled pattern for validating time input (H:MM:SS / MM:SS / SS).
_TIME_RE = re.compile(
    r"^\d{1,2}(?::\d{1,2}){0,2}(?:\.\d+)?$",
)


class MessageHandler:
    """Centralised handler registry.

    Instead of scattering ``@client.on_message`` decorators across files,
    this class registers every handler in its :meth:`register` method,
    keeping all routing logic in one place.
    """

    def __init__(self, bot_app: BotApp) -> None:
        self._app = bot_app
        self._client: Client = bot_app.client
        self._sessions: UserSession = bot_app.sessions
        self._tracker: ProgressTracker = bot_app.tracker
        self._processor: MediaProcessor = bot_app.processor
        self._user_settings: dict[int, dict] = {}

    # ── public ────────────────────────────────────────────────────────

    def register(self) -> None:
        """Attach all handlers to the underlying Kurigram client."""
        c = self._client

        c.on_message(filters.command("start"))(self._cmd_start)
        c.on_message(filters.command("help"))(self._cmd_help)
        c.on_message(filters.command("settings"))(self._cmd_settings)
        c.on_message(
            filters.video | filters.audio | filters.document,
        )(self._on_media)
        c.on_message(filters.text & ~filters.command(["start", "help", "settings"]))(
            self._on_text,
        )

        c.on_callback_query(filters.regex(r"^act_"))(self._cb_action)
        c.on_callback_query(filters.regex(r"^set_"))(self._cb_settings)
        c.on_callback_query(filters.regex(r"^trim_"))(self._cb_trimmer)
        c.on_callback_query(filters.regex(r"^prog_"))(self._cb_progress)
        c.on_callback_query(filters.regex(r"^cdl_"))(self._cb_cancel)
        c.on_callback_query(filters.regex(r"^smap_"))(self._cb_stream_map)

    # ── command handlers ──────────────────────────────────────────────

    async def _cmd_start(self, _client: Client, message: Message) -> None:
        await message.reply_text(
            UIManager.start_text(),
            parse_mode=enums.ParseMode.MARKDOWN,
        )

    async def _cmd_help(self, _client: Client, message: Message) -> None:
        await message.reply_text(
            UIManager.help_text(),
            parse_mode=enums.ParseMode.MARKDOWN,
        )

    async def _cmd_settings(self, _client: Client, message: Message) -> None:
        uid = message.from_user.id
        s = self._get_settings(uid)
        await message.reply_text(
            "⚙️ **Bot Settings**",
            reply_markup=UIManager.settings_menu(**s),
            parse_mode=enums.ParseMode.MARKDOWN,
        )

    # ── media reception ───────────────────────────────────────────────

    async def _on_media(self, _client: Client, message: Message) -> None:
        uid = message.from_user.id
        media = message.video or message.audio or message.document
        if media is None:
            return

        file_name = getattr(media, "file_name", None) or "media_file"
        duration = getattr(media, "duration", None)

        await self._sessions.set_state(
            uid,
            SessionState.IDLE,
            media_message_id=message.id,
            media_file_id=media.file_id,
            media_file_name=file_name,
            media_duration=float(duration) if duration else None,
            chat_id=message.chat.id,
        )

        await message.reply_text(
            f"📂 **{file_name}**\n\nChoose an action:",
            reply_markup=UIManager.main_action_menu(),
            parse_mode=enums.ParseMode.MARKDOWN,
        )

    # ── free-text input (trimmer time values, rename, etc.) ───────────

    async def _on_text(self, _client: Client, message: Message) -> None:
        uid = message.from_user.id
        session = await self._sessions.get(uid)
        text = message.text.strip()

        if session.state == SessionState.WAITING_TRIM_START:
            await self._handle_trim_start_input(message, session, text)
        elif session.state == SessionState.WAITING_TRIM_END:
            await self._handle_trim_end_input(message, session, text)
        elif session.state == SessionState.WAITING_TRIM_DURATION:
            await self._handle_trim_duration_input(message, session, text)
        elif session.state == SessionState.WAITING_RENAME:
            await self._handle_rename_input(message, session, text)

    # ── callback: main actions ────────────────────────────────────────

    async def _cb_action(self, _client: Client, cq: CallbackQuery) -> None:
        uid = cq.from_user.id
        data = cq.data
        session = await self._sessions.get(uid)

        if session.media_file_id is None:
            await cq.answer("No media file. Send one first.", show_alert=True)
            return

        action_map = {
            "act_thumb": self._action_thumbnail,
            "act_caption": self._action_stub,
            "act_meta": self._action_stub,
            "act_stream_map": self._action_stream_map,
            "act_stream_rm": self._action_stream_rm,
            "act_stream_ex": self._action_stream_ex,
            "act_trim": self._action_trim,
            "act_merge": self._action_stub,
            "act_rm_audio": self._action_remove_audio,
            "act_merge_av": self._action_stub,
            "act_audio_conv": self._action_audio_convert,
            "act_split": self._action_split,
            "act_ss": self._action_screenshots,
            "act_manual_ss": self._action_stub,
            "act_sample": self._action_sample,
            "act_v2a": self._action_video_to_audio,
            "act_optimize": self._action_optimize,
            "act_sub_merge": self._action_stub,
            "act_vid_conv": self._action_video_convert,
            "act_rename": self._action_rename,
            "act_info": self._action_info,
            "act_archive": self._action_stub,
            "act_cancel": self._action_cancel,
        }

        handler = action_map.get(data, self._action_stub)
        await cq.answer()
        try:
            await handler(cq, session)
        except Exception:
            logger.exception("Error handling action %s", data)
            await cq.message.reply_text("❌ An error occurred. Please try again.")

    # ── callback: settings ────────────────────────────────────────────

    async def _cb_settings(self, _client: Client, cq: CallbackQuery) -> None:
        uid = cq.from_user.id
        data = cq.data

        if data == "set_close":
            await cq.message.delete()
            await cq.answer()
            return

        s = self._get_settings(uid)

        if data == "set_spoiler":
            s["spoiler"] = not s["spoiler"]
        elif data == "set_split":
            cycle = ["2GB", "4GB", "1GB"]
            idx = (cycle.index(s["split_size"]) + 1) % len(cycle) if s["split_size"] in cycle else 0
            s["split_size"] = cycle[idx]
        elif data == "set_url":
            cycle = ["Default", "Direct", "Stream"]
            idx = (cycle.index(s["url_mode"]) + 1) % len(cycle) if s["url_mode"] in cycle else 0
            s["url_mode"] = cycle[idx]
        elif data == "set_ytdl":
            cycle = ["mp4", "mkv", "webm", "best"]
            idx = (cycle.index(s["ytdl_filter"]) + 1) % len(cycle) if s["ytdl_filter"] in cycle else 0
            s["ytdl_filter"] = cycle[idx]

        self._user_settings[uid] = s
        await cq.message.edit_reply_markup(
            reply_markup=UIManager.settings_menu(**s),
        )
        await cq.answer()

    # ── callback: trimmer ─────────────────────────────────────────────

    async def _cb_trimmer(self, _client: Client, cq: CallbackQuery) -> None:
        uid = cq.from_user.id
        data = cq.data
        session = await self._sessions.get(uid)

        if data == "trim_cancel":
            await self._sessions.set_state(uid, SessionState.IDLE)
            await cq.message.edit_text("Trimming cancelled.")
            await cq.answer()
            return

        if data in ("trim_1", "trim_2"):
            mode = 1 if data == "trim_1" else 2
            dur_str = MediaProcessor.format_duration(
                session.media_duration or 0,
            )
            await self._sessions.set_state(
                uid,
                SessionState.WAITING_TRIM_START,
                trim_mode=mode,
                status_message_id=cq.message.id,
            )
            if mode == 1:
                text = UIManager.trimmer_ask_start(dur_str)
            else:
                text = UIManager.trimmer_ask_duration(dur_str)
            await cq.message.edit_text(text, parse_mode=enums.ParseMode.MARKDOWN)
            await cq.answer()
            return

        if data == "trim_rename":
            await self._sessions.set_state(uid, SessionState.WAITING_RENAME)
            await cq.message.edit_text("Send me the new file name:")
            await cq.answer()
            return

        if data == "trim_confirm":
            await cq.answer()
            await self._execute_trim(cq.message, session, uid)
            return

    # ── callback: progress popup ──────────────────────────────────────

    async def _cb_progress(self, _client: Client, cq: CallbackQuery) -> None:
        task_id = cq.data.removeprefix("prog_")
        task = await self._tracker.get(task_id)
        if task is None:
            await cq.answer("No active task.", show_alert=True)
            return
        text = UIManager.progress_alert_text(task)
        if len(text.encode("utf-8")) > 200:
            text = text.encode("utf-8")[:197].decode("utf-8", "ignore") + "…"
        await cq.answer(text, show_alert=True)

    # ── callback: cancel download ─────────────────────────────────────

    async def _cb_cancel(self, _client: Client, cq: CallbackQuery) -> None:
        task_id = cq.data.removeprefix("cdl_")
        cancelled = await self._tracker.cancel(task_id)
        if cancelled:
            await cq.answer("Task cancelled.", show_alert=True)
            await cq.message.edit_text("❌ Cancelled.")
            self._auto_delete(cq.message)
        else:
            await cq.answer("No active task to cancel.", show_alert=True)

    # ── callback: stream mapper ─────────────────────────────────────

    async def _cb_stream_map(self, _client: Client, cq: CallbackQuery) -> None:
        uid = cq.from_user.id
        session = await self._sessions.get(uid)
        extra = session.extra

        smap_id = extra.get("smap_id", "")
        if not cq.data.startswith(f"smap_{smap_id}_"):
            await cq.answer("Session expired.", show_alert=True)
            return

        suffix = cq.data[len(f"smap_{smap_id}_"):]
        streams: list[dict] = extra.get("smap_streams", [])
        order: list[int] = extra.get("smap_order", [])
        dl_path: str = extra.get("smap_dl_path", "")

        if suffix == "cancel":
            await cq.answer("Cancelled.", show_alert=True)
            await cq.message.edit_text("❌ Cancelled.")
            self._auto_delete(cq.message)
            self._processor.cleanup(dl_path)
            await self._sessions.update(uid, extra={})
            return

        if suffix == "upload":
            if not order:
                await cq.answer("Select at least one stream first.", show_alert=True)
                return
            remaining = [i for i in range(len(streams)) if i not in order]
            final_order = order + remaining
            await cq.answer()

            await cq.message.edit_text(
                UIManager.stream_mapper_confirm_text(
                    [streams[i] for i in final_order],
                ),
                parse_mode=enums.ParseMode.MARKDOWN,
            )

            out_path = self._processor.work_path(
                f"{smap_id}_mapped{Path(session.media_file_name or 'v.mkv').suffix}",
            )
            try:
                await self._processor.remap_streams(dl_path, out_path, final_order)

                upload_id = self._new_task_id()
                await self._tracker.create(upload_id, uid, "Uploading")
                await cq.message.edit_text(
                    UIManager.progress_message_text("Uploading"),
                    reply_markup=UIManager.progress_buttons(upload_id),
                )
                await self._client.send_video(
                    cq.message.chat.id,
                    out_path,
                    caption=f"🎥 Remapped: {session.media_file_name}",
                    progress=self._tracker.make_progress_callback(upload_id),
                )
                await self._tracker.remove(upload_id)
                await cq.message.edit_text("✅ Stream mapping complete!")
                self._auto_delete(cq.message)
            except Exception as exc:
                logger.exception("stream remap failed")
                await cq.message.edit_text(f"❌ Remap failed: {exc}")
                self._auto_delete(cq.message)
            finally:
                self._processor.cleanup(dl_path, out_path)
                await self._sessions.update(uid, extra={})
            return

        try:
            idx = int(suffix)
        except ValueError:
            await cq.answer("Invalid selection.", show_alert=True)
            return

        if idx in order:
            await cq.answer("Stream already selected.", show_alert=True)
            return

        order.append(idx)
        extra["smap_order"] = order
        await self._sessions.update(uid, extra=extra)

        remaining = [s for i, s in enumerate(streams) if i not in order]
        if remaining:
            step = "video" if len(order) == 1 else "audio"
            await cq.message.edit_text(
                UIManager.stream_mapper_text(streams, step=step),
                reply_markup=UIManager.stream_mapper_buttons(streams, smap_id),
                parse_mode=enums.ParseMode.MARKDOWN,
            )
        await cq.answer()

    # ══════════════════════════════════════════════════════════════════
    # Action implementations
    # ══════════════════════════════════════════════════════════════════

    async def _action_stub(
        self, cq: CallbackQuery, _session: SessionState,
    ) -> None:
        await cq.message.reply_text(
            "🚧 This feature is under development.",
        )

    # ── thumbnail ─────────────────────────────────────────────────────

    async def _action_thumbnail(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        uid = cq.from_user.id
        task_id = self._new_task_id()
        dl_path = self._processor.work_path(f"{task_id}_src")

        status = await cq.message.reply_text(
            UIManager.progress_message_text("Downloading"),
            reply_markup=UIManager.progress_buttons(task_id),
        )

        try:
            await self._tracker.create(task_id, uid, "Downloading")
            dl_path = await self._client.download_media(
                session.media_file_id,
                file_name=dl_path,
                progress=self._tracker.make_progress_callback(task_id),
            )
            await self._tracker.remove(task_id)

            thumb_path = self._processor.work_path(f"{task_id}_thumb.jpg")
            await self._processor.extract_thumbnail(dl_path, thumb_path)
            await status.edit_text("🖼 Here's your thumbnail:")
            await self._client.send_photo(cq.message.chat.id, thumb_path)
            self._auto_delete(status)
        except asyncio.CancelledError:
            await status.edit_text("❌ Cancelled.")
            self._auto_delete(status)
        except Exception as exc:
            logger.exception("thumbnail extraction failed")
            await status.edit_text(f"❌ Failed: {exc}")
            self._auto_delete(status)
        finally:
            self._processor.cleanup(
                dl_path, self._processor.work_path(f"{task_id}_thumb.jpg"),
            )

    # ── video trimmer (step 1: mode selection) ────────────────────────

    async def _action_trim(
        self, cq: CallbackQuery, _session: SessionState,
    ) -> None:
        await cq.message.reply_text(
            UIManager.trimmer_mode_text(),
            reply_markup=UIManager.trimmer_mode_menu(),
            parse_mode=enums.ParseMode.MARKDOWN,
        )

    # ── remove audio ──────────────────────────────────────────────────

    async def _action_remove_audio(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        await self._one_step_ffmpeg(
            cq, session, "remove_audio",
            out_suffix="_noaudio.mp4",
            done_text="🔇 Audio removed!",
        )

    # ── audio converter ───────────────────────────────────────────────

    async def _action_audio_convert(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        await self._one_step_ffmpeg(
            cq, session, "convert_audio",
            out_suffix="_converted.mp3",
            done_text="🎵 Audio converted!",
            send_audio=True,
        )

    # ── video to audio ────────────────────────────────────────────────

    async def _action_video_to_audio(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        await self._one_step_ffmpeg(
            cq, session, "extract_audio",
            out_suffix="_audio.mp3",
            done_text="🎵 Audio extracted from video!",
            send_audio=True,
            extra_kwargs={"codec": "libmp3lame"},
        )

    # ── video optimizer ───────────────────────────────────────────────

    async def _action_optimize(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        await self._one_step_ffmpeg(
            cq, session, "optimize_video",
            out_suffix="_optimized.mp4",
            done_text="🎥 Video optimised!",
        )

    # ── video converter ───────────────────────────────────────────────

    async def _action_video_convert(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        await self._one_step_ffmpeg(
            cq, session, "convert_video",
            out_suffix="_converted.mp4",
            done_text="🎥 Video converted!",
        )

    # ── screenshots ───────────────────────────────────────────────────

    async def _action_screenshots(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        uid = cq.from_user.id
        task_id = self._new_task_id()
        dl_path = self._processor.work_path(f"{task_id}_src")
        ss_dir = self._processor.work_path(f"{task_id}_ss")

        status = await cq.message.reply_text(
            UIManager.progress_message_text("Downloading"),
            reply_markup=UIManager.progress_buttons(task_id),
        )
        try:
            await self._tracker.create(task_id, uid, "Downloading")
            dl_path = await self._client.download_media(
                session.media_file_id,
                file_name=dl_path,
                progress=self._tracker.make_progress_callback(task_id),
            )
            await self._tracker.remove(task_id)

            await status.edit_text("🖼 Generating screenshots…")
            shots = await self._processor.generate_screenshots(dl_path, ss_dir)

            for shot in shots:
                await self._client.send_photo(cq.message.chat.id, shot)
            await status.edit_text(f"🖼 {len(shots)} screenshots generated!")
            self._auto_delete(status)
        except asyncio.CancelledError:
            await status.edit_text("❌ Cancelled.")
            self._auto_delete(status)
        except Exception as exc:
            logger.exception("screenshot generation failed")
            await status.edit_text(f"❌ Failed: {exc}")
            self._auto_delete(status)
        finally:
            self._processor.cleanup(dl_path, ss_dir)

    # ── generate sample ───────────────────────────────────────────────

    async def _action_sample(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        await self._one_step_ffmpeg(
            cq, session, "generate_sample",
            out_suffix="_sample.mp4",
            done_text="🎥 Sample generated!",
            extra_kwargs={"duration": BotConfig.SAMPLE_DURATION},
        )

    # ── split ─────────────────────────────────────────────────────────

    async def _action_split(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        uid = cq.from_user.id
        task_id = self._new_task_id()
        dl_path = self._processor.work_path(f"{task_id}_src")
        split_dir = self._processor.work_path(f"{task_id}_split")

        status = await cq.message.reply_text(
            UIManager.progress_message_text("Downloading"),
            reply_markup=UIManager.progress_buttons(task_id),
        )
        try:
            await self._tracker.create(task_id, uid, "Downloading")
            dl_path = await self._client.download_media(
                session.media_file_id,
                file_name=dl_path,
                progress=self._tracker.make_progress_callback(task_id),
            )
            await self._tracker.remove(task_id)

            await status.edit_text("✂️ Splitting video…")
            parts = await self._processor.split_video(dl_path, split_dir)

            for i, part in enumerate(parts, 1):
                upload_id = self._new_task_id()
                await self._tracker.create(upload_id, uid, "Uploading")
                await self._client.send_video(
                    cq.message.chat.id,
                    part,
                    caption=f"Part {i}/{len(parts)}",
                    progress=self._tracker.make_progress_callback(upload_id),
                )
                await self._tracker.remove(upload_id)
            await status.edit_text(f"🎥 Split into {len(parts)} parts!")
            self._auto_delete(status)
        except asyncio.CancelledError:
            await status.edit_text("❌ Cancelled.")
            self._auto_delete(status)
        except Exception as exc:
            logger.exception("split failed")
            await status.edit_text(f"❌ Failed: {exc}")
            self._auto_delete(status)
        finally:
            self._processor.cleanup(dl_path, split_dir)

    # ── media info ────────────────────────────────────────────────────

    async def _action_info(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        uid = cq.from_user.id
        task_id = self._new_task_id()
        dl_path = self._processor.work_path(f"{task_id}_src")

        status = await cq.message.reply_text(
            UIManager.progress_message_text("Downloading"),
            reply_markup=UIManager.progress_buttons(task_id),
        )
        try:
            await self._tracker.create(task_id, uid, "Downloading")
            dl_path = await self._client.download_media(
                session.media_file_id,
                file_name=dl_path,
                progress=self._tracker.make_progress_callback(task_id),
            )
            await self._tracker.remove(task_id)

            info_text = await self._processor.get_media_info(dl_path)
            await status.edit_text(
                info_text, parse_mode=enums.ParseMode.MARKDOWN,
            )
            self._auto_delete(status, delay=15.0)
        except asyncio.CancelledError:
            await status.edit_text("❌ Cancelled.")
            self._auto_delete(status)
        except Exception as exc:
            logger.exception("media info failed")
            await status.edit_text(f"❌ Failed: {exc}")
            self._auto_delete(status)
        finally:
            self._processor.cleanup(dl_path)

    # ── stream map / remove / extract ─────────────────────────────────

    async def _action_stream_map(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        uid = cq.from_user.id
        task_id = self._new_task_id()
        dl_path = self._processor.work_path(f"{task_id}_src")

        status = await cq.message.reply_text(
            UIManager.progress_message_text("Downloading"),
            reply_markup=UIManager.progress_buttons(task_id),
        )
        try:
            await self._tracker.create(task_id, uid, "Downloading")
            dl_path = await self._client.download_media(
                session.media_file_id,
                file_name=dl_path,
                progress=self._tracker.make_progress_callback(task_id),
            )
            await self._tracker.remove(task_id)

            streams = await self._processor.get_stream_info(dl_path)
            smap_id = self._new_task_id()
            await self._sessions.update(
                uid,
                extra={
                    "smap_id": smap_id,
                    "smap_dl_path": str(dl_path),
                    "smap_streams": streams,
                    "smap_order": [],
                },
            )
            await status.edit_text(
                UIManager.stream_mapper_text(streams, step="audio"),
                reply_markup=UIManager.stream_mapper_buttons(streams, smap_id),
                parse_mode=enums.ParseMode.MARKDOWN,
            )
        except asyncio.CancelledError:
            await status.edit_text("❌ Cancelled.")
            self._auto_delete(status)
            self._processor.cleanup(dl_path)
        except Exception as exc:
            logger.exception("stream map download failed")
            await status.edit_text(f"❌ Failed: {exc}")
            self._auto_delete(status)
            self._processor.cleanup(dl_path)

    async def _action_stream_rm(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        await self._stream_action(cq, session, "remove")

    async def _action_stream_ex(
        self, cq: CallbackQuery, session: SessionState,
    ) -> None:
        await self._stream_action(cq, session, "extract")

    async def _stream_action(
        self,
        cq: CallbackQuery,
        session: SessionState,
        mode: str,
    ) -> None:
        uid = cq.from_user.id
        task_id = self._new_task_id()
        dl_path = self._processor.work_path(f"{task_id}_src")

        status = await cq.message.reply_text(
            UIManager.progress_message_text("Downloading"),
            reply_markup=UIManager.progress_buttons(task_id),
        )
        try:
            await self._tracker.create(task_id, uid, "Downloading")
            dl_path = await self._client.download_media(
                session.media_file_id,
                file_name=dl_path,
                progress=self._tracker.make_progress_callback(task_id),
            )
            await self._tracker.remove(task_id)

            streams = await self._processor.get_stream_info(dl_path)
            stream_text = "\n".join(
                f"  #{i}: {s.get('codec_type', '?')} — {s.get('codec_name', '?')}"
                for i, s in enumerate(streams)
            )
            await status.edit_text(
                f"**Streams found:**\n{stream_text}\n\n"
                f"_(Mode: {mode} — full interactive selection coming soon)_",
                parse_mode=enums.ParseMode.MARKDOWN,
            )
            self._auto_delete(status, delay=15.0)
        except asyncio.CancelledError:
            await status.edit_text("❌ Cancelled.")
            self._auto_delete(status)
        except Exception as exc:
            logger.exception("stream action failed")
            await status.edit_text(f"❌ Failed: {exc}")
            self._auto_delete(status)
        finally:
            self._processor.cleanup(dl_path)

    # ── rename ────────────────────────────────────────────────────────

    async def _action_rename(
        self, cq: CallbackQuery, _session: SessionState,
    ) -> None:
        uid = cq.from_user.id
        await self._sessions.set_state(uid, SessionState.WAITING_RENAME)
        await cq.message.reply_text("✏️ Send me the new file name:")

    # ── cancel ────────────────────────────────────────────────────────

    async def _action_cancel(
        self, cq: CallbackQuery, _session: SessionState,
    ) -> None:
        uid = cq.from_user.id
        await self._sessions.clear(uid)
        await cq.message.edit_text("❌ Cancelled.")
        self._auto_delete(cq.message)

    # ══════════════════════════════════════════════════════════════════
    # Trimmer text-input handlers
    # ══════════════════════════════════════════════════════════════════

    async def _handle_trim_start_input(
        self, message: Message, session: SessionState, text: str,
    ) -> None:
        uid = message.from_user.id
        if not _TIME_RE.match(text):
            await message.reply_text("❌ Invalid format. Use H:MM:SS or MM:SS.")
            return

        dur_str = MediaProcessor.format_duration(session.media_duration or 0)

        if session.trim_mode == 1:
            await self._sessions.set_state(
                uid, SessionState.WAITING_TRIM_END, trim_start=text,
            )
            reply_text = UIManager.trimmer_ask_end(dur_str, text)
        else:
            await self._sessions.set_state(
                uid, SessionState.WAITING_TRIM_DURATION, trim_start=text,
            )
            reply_text = UIManager.trimmer_ask_duration(dur_str, text)

        await message.reply_text(reply_text, parse_mode=enums.ParseMode.MARKDOWN)
        self._auto_delete(message, delay=2.0)

    async def _handle_trim_end_input(
        self, message: Message, session: SessionState, text: str,
    ) -> None:
        uid = message.from_user.id
        if not _TIME_RE.match(text):
            await message.reply_text("❌ Invalid format. Use H:MM:SS or MM:SS.")
            return

        await self._sessions.update(uid, trim_end=text)
        dur_str = MediaProcessor.format_duration(session.media_duration or 0)
        await message.reply_text(
            f"Total Video duration: {dur_str}\n\n"
            f"Start Time: {session.trim_start}\n"
            f"End Time: {text}\n\n"
            "✅ Ready to trim. Confirm below:",
            reply_markup=UIManager.trimmer_confirm_buttons(),
            parse_mode=enums.ParseMode.MARKDOWN,
        )
        self._auto_delete(message, delay=2.0)

    async def _handle_trim_duration_input(
        self, message: Message, session: SessionState, text: str,
    ) -> None:
        uid = message.from_user.id
        if not _TIME_RE.match(text):
            await message.reply_text("❌ Invalid format. Use H:MM:SS or MM:SS.")
            return

        await self._sessions.update(uid, trim_duration=text)
        dur_str = MediaProcessor.format_duration(session.media_duration or 0)
        await message.reply_text(
            f"Total Video duration: {dur_str}\n\n"
            f"Start Time: {session.trim_start}\n"
            f"Duration: {text}\n\n"
            "✅ Ready to trim. Confirm below:",
            reply_markup=UIManager.trimmer_confirm_buttons(),
            parse_mode=enums.ParseMode.MARKDOWN,
        )
        self._auto_delete(message, delay=2.0)

    async def _handle_rename_input(
        self, message: Message, session: SessionState, text: str,
    ) -> None:
        uid = message.from_user.id
        old_ext = Path(session.media_file_name or "file").suffix
        new_name = text if text.endswith(old_ext) else text + old_ext
        await self._sessions.update(uid, media_file_name=new_name)
        await self._sessions.set_state(uid, SessionState.IDLE)
        reply = await message.reply_text(f"✏️ File will be named: **{new_name}**")
        self._auto_delete(message, reply, delay=3.0)

    # ══════════════════════════════════════════════════════════════════
    # Trim execution
    # ══════════════════════════════════════════════════════════════════

    async def _execute_trim(
        self, status_msg: Message, session: SessionState, uid: int,
    ) -> None:
        task_id = self._new_task_id()
        dl_path = self._processor.work_path(f"{task_id}_src")
        out_path = self._processor.work_path(
            f"{task_id}_trimmed{Path(session.media_file_name or 'v.mp4').suffix}",
        )

        await status_msg.edit_text(
            UIManager.progress_message_text("Downloading"),
            reply_markup=UIManager.progress_buttons(task_id),
        )

        try:
            # download
            await self._tracker.create(task_id, uid, "Downloading")
            dl_path = await self._client.download_media(
                session.media_file_id,
                file_name=dl_path,
                progress=self._tracker.make_progress_callback(task_id),
            )
            await self._tracker.remove(task_id)

            # trim
            await status_msg.edit_text("✂️ Trimming…")
            if session.trim_mode == 1:
                await self._processor.trim_video(
                    dl_path, out_path, session.trim_start, session.trim_end,
                )
            else:
                await self._processor.trim_video_by_duration(
                    dl_path, out_path, session.trim_start, session.trim_duration,
                )

            # upload
            upload_id = self._new_task_id()
            await self._tracker.create(upload_id, uid, "Uploading")
            await status_msg.edit_text(
                UIManager.progress_message_text("Uploading"),
                reply_markup=UIManager.progress_buttons(upload_id),
            )
            await self._client.send_video(
                status_msg.chat.id,
                out_path,
                caption=f"✂️ Trimmed: {session.media_file_name}",
                progress=self._tracker.make_progress_callback(upload_id),
            )
            await self._tracker.remove(upload_id)
            await status_msg.edit_text("✅ Trim complete!")
            self._auto_delete(status_msg)
        except asyncio.CancelledError:
            await status_msg.edit_text("❌ Cancelled.")
            self._auto_delete(status_msg)
        except Exception as exc:
            logger.exception("trim failed")
            await status_msg.edit_text(f"❌ Trim failed: {exc}")
            self._auto_delete(status_msg)
        finally:
            self._processor.cleanup(dl_path, out_path)
            await self._sessions.set_state(uid, SessionState.IDLE)

    # ══════════════════════════════════════════════════════════════════
    # Generic one-step FFmpeg action (download → process → upload)
    # ══════════════════════════════════════════════════════════════════

    async def _one_step_ffmpeg(
        self,
        cq: CallbackQuery,
        session: SessionState,
        method_name: str,
        *,
        out_suffix: str,
        done_text: str,
        send_audio: bool = False,
        extra_kwargs: dict | None = None,
    ) -> None:
        uid = cq.from_user.id
        task_id = self._new_task_id()
        dl_path = self._processor.work_path(f"{task_id}_src")
        out_path = self._processor.work_path(f"{task_id}{out_suffix}")

        status = await cq.message.reply_text(
            UIManager.progress_message_text("Downloading"),
            reply_markup=UIManager.progress_buttons(task_id),
        )

        try:
            # download
            await self._tracker.create(task_id, uid, "Downloading")
            dl_path = await self._client.download_media(
                session.media_file_id,
                file_name=dl_path,
                progress=self._tracker.make_progress_callback(task_id),
            )
            await self._tracker.remove(task_id)

            # process
            await status.edit_text(f"⚙️ Processing ({method_name})…")
            fn = getattr(self._processor, method_name)
            kwargs = extra_kwargs or {}
            await fn(dl_path, out_path, **kwargs)

            # upload
            upload_id = self._new_task_id()
            await self._tracker.create(upload_id, uid, "Uploading")
            await status.edit_text(
                UIManager.progress_message_text("Uploading"),
                reply_markup=UIManager.progress_buttons(upload_id),
            )
            if send_audio:
                await self._client.send_audio(
                    cq.message.chat.id,
                    out_path,
                    progress=self._tracker.make_progress_callback(upload_id),
                )
            else:
                await self._client.send_video(
                    cq.message.chat.id,
                    out_path,
                    progress=self._tracker.make_progress_callback(upload_id),
                )
            await self._tracker.remove(upload_id)
            await status.edit_text(done_text)
            self._auto_delete(status)
        except asyncio.CancelledError:
            await status.edit_text("❌ Cancelled.")
            self._auto_delete(status)
        except Exception as exc:
            logger.exception("%s failed", method_name)
            await status.edit_text(f"❌ Failed: {exc}")
            self._auto_delete(status)
        finally:
            self._processor.cleanup(dl_path, out_path)

    # ── helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _auto_delete(*messages: Message, delay: float = 5.0) -> None:
        """Schedule one or more messages for deletion after *delay* seconds."""
        async def _delete() -> None:
            await asyncio.sleep(delay)
            for msg in messages:
                try:
                    await msg.delete()
                except Exception:
                    pass
        asyncio.get_running_loop().create_task(_delete())

    def _get_settings(self, uid: int) -> dict:
        return self._user_settings.setdefault(
            uid,
            {
                "spoiler": True,
                "split_size": BotConfig.SPLIT_SIZE,
                "url_mode": BotConfig.URL_MODE,
                "ytdl_filter": BotConfig.YTDL_FILTER,
            },
        )

    @staticmethod
    def _new_task_id() -> str:
        return uuid.uuid4().hex[:12]
