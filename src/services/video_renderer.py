"""
Video renderer service for compositing captions onto videos using Playwright and FFmpeg.
"""
import os
import json
import tempfile
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Callable
from playwright.async_api import async_playwright, Page, Browser
import asyncio

# Set Playwright browsers path if not already set
PLAYWRIGHT_BROWSERS_PATH = os.getenv(
    "PLAYWRIGHT_BROWSERS_PATH", "/app/.playwright-browsers")
if PLAYWRIGHT_BROWSERS_PATH:
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = PLAYWRIGHT_BROWSERS_PATH


class VideoRenderer:
    """Service for rendering videos with animated captions."""

    def __init__(self, supabase_client, template_path: Optional[str] = None):
        """
        Initialize the video renderer.

        Args:
            supabase_client: Supabase client instance
            template_path: Path to caption template HTML file
        """
        self.supabase_client = supabase_client
        self.template_path = template_path or os.path.join(
            os.path.dirname(__file__), "caption_template.html"
        )

    async def generate_caption_video(
        self,
        transcript_data: Dict,
        caption_settings: Dict,
        output_path: Path,
        video_duration: float,
        video_width: int = 1920,
        video_height: int = 1080,
        fps: int = 30,
        progress_callback: Optional[Callable[[str, int], None]] = None,
    ) -> str:
        """
        Generate a video of animated captions using Playwright screen recording.
        This is MUCH faster than generating individual overlay images.

        Args:
            transcript_data: Transcription JSON data (WhisperX format)
            caption_settings: Caption styling settings
            output_path: Path to save the caption video
            video_duration: Duration of the video in seconds
            video_width: Video width in pixels
            video_height: Video height in pixels
            fps: Frames per second for the caption video

        Returns:
            Path to the generated caption video file
        """
        temp_frames_dir = output_path.parent / "caption_frames"
        temp_frames_dir.mkdir(exist_ok=True)

        # Report initial progress
        if progress_callback:
            progress_callback("Initializing caption renderer", 30)

        async with async_playwright() as p:
            # Ensure Playwright uses the correct browser path
            browser_path = None
            if PLAYWRIGHT_BROWSERS_PATH:
                browsers_dir = Path(PLAYWRIGHT_BROWSERS_PATH)
                chromium_dirs = list(browsers_dir.glob(
                    "chromium_headless_shell-*"))
                if chromium_dirs:
                    chromium_dir = chromium_dirs[0]
                    headless_shell = chromium_dir / "chrome-linux" / "headless_shell"
                    if headless_shell.exists():
                        browser_path = str(headless_shell)
                        print(f"Using Playwright browser at: {browser_path}")

            browser = await p.chromium.launch(
                headless=True,
                executable_path=browser_path if browser_path else None
            )
            page = await browser.new_page()

            # Capture console messages for debugging
            console_messages = []
            page.on("console", lambda msg: console_messages.append(
                f"{msg.type}: {msg.text}"))
            page_errors = []
            page.on("pageerror", lambda error: page_errors.append(str(error)))

            # Set viewport to match video resolution
            await page.set_viewport_size({"width": video_width, "height": video_height})

            # Load template HTML
            template_content = self._load_template()

            # Embed transcript and settings in HTML as script variables
            transcript_json = json.dumps(transcript_data).replace(
                "</script>", "<\\/script>")
            settings_json = json.dumps(caption_settings).replace(
                "</script>", "<\\/script>")

            # Inject data before the Vue app script
            html_content = template_content.replace(
                "<script>",
                f"<script>\nwindow.transcriptData = {transcript_json};\nwindow.captionSettings = {settings_json};\n",
                1
            )

            await page.set_content(html_content)
            await page.wait_for_timeout(1000)

            # Verify Vue app loaded
            vue_loaded = await page.evaluate("() => typeof Vue !== 'undefined'")
            print(f"Vue loaded: {vue_loaded}")

            if not vue_loaded:
                raise RuntimeError("Vue failed to load in caption template")

            # Wait for captions element
            await page.wait_for_selector(".animated-captions", state="attached", timeout=30000)
            print("✓ .animated-captions element found")

            # Record caption animation by capturing frames at regular intervals
            frame_count = int(video_duration * fps)
            frame_interval = 1.0 / fps

            print(
                f"Recording {frame_count} frames at {fps} FPS for {video_duration:.2f}s video")

            for frame_idx in range(frame_count):
                current_time = frame_idx * frame_interval

                # Update captions to current time
                try:
                    await page.evaluate(f"window.updateCaptionTime({current_time})")
                    await page.wait_for_timeout(50)  # Short wait for render
                except Exception as e:
                    print(
                        f"Warning: Failed to update caption at time {current_time:.2f}s: {e}")

                # Capture frame of caption area only
                frame_path = temp_frames_dir / f"frame_{frame_idx:06d}.png"
                try:
                    await page.locator(".animated-captions").screenshot(
                        path=str(frame_path),
                        type="png",
                        omit_background=True
                    )
                except Exception as e:
                    print(f"Warning: Failed to capture frame {frame_idx}: {e}")
                    continue

                # Progress reporting every 5%
                if frame_idx % max(1, frame_count // 20) == 0:
                    # Map frame progress from 30% to 50%
                    frame_progress = int((frame_idx / frame_count) * 100)
                    # Scale to 20% range (30-50%)
                    overall_progress = 30 + int(frame_progress * 0.2)
                    progress_msg = f"Recording captions: {frame_progress}% ({frame_idx}/{frame_count} frames)"
                    print(
                        f"Caption recording progress: {frame_progress}% ({frame_idx}/{frame_count} frames)")
                    if progress_callback:
                        progress_callback(progress_msg, overall_progress)

            await browser.close()

        # Convert frames to video using FFmpeg
        print(f"Converting {frame_count} frames to video...")
        caption_video_path = str(output_path)

        # Create video from frames with alpha channel support
        # Use MOV container with PNG codec to preserve transparency
        ffmpeg_cmd = [
            "ffmpeg",
            "-framerate", str(fps),
            "-i", str(temp_frames_dir / "frame_%06d.png"),
            "-c:v", "png",  # PNG codec preserves alpha channel
            "-pix_fmt", "rgba",  # RGBA for transparency
            "-t", str(video_duration),
            "-y",
            caption_video_path
        ]

        result = subprocess.run(
            ffmpeg_cmd, capture_output=True, text=True, check=False)

        if result.returncode != 0:
            print(f"FFmpeg frame-to-video failed: {result.stderr}")
            raise RuntimeError(
                f"Failed to create caption video: {result.stderr}")

        print(f"✓ Caption video created: {caption_video_path}")

        # Clean up frames
        import shutil
        shutil.rmtree(temp_frames_dir, ignore_errors=True)

        return caption_video_path

    def build_ffmpeg_filter(
        self,
        overlay_metadata: List[Dict],
        video_width: int = 1920,
        video_height: int = 1080,
        bottom_offset: int = 50,
    ) -> str:
        """
        Build FFmpeg filter graph for overlaying captions.

        Args:
            overlay_metadata: List of overlay metadata dicts
            video_width: Video width
            video_height: Video height
            bottom_offset: Pixels from bottom for caption placement

        Returns:
            FFmpeg filter graph string
        """
        if not overlay_metadata:
            return "[0:v] setsar=1 [v_final]"

        # Start with video stream
        filter_parts = ["[0:v] setsar=1 [video]"]

        # Calculate overlay position (centered horizontally, offset from bottom)
        # overlay_x = (W - w) / 2  (centered)
        # overlay_y = H - bottom_offset - h  (from bottom)
        overlay_x = f"(W-w)/2"
        overlay_y = f"H-{bottom_offset}-h"

        # Chain overlays sequentially
        prev_label = "video"
        for idx, overlay in enumerate(overlay_metadata):
            input_idx = idx + 1  # FFmpeg input indices start at 1
            next_label = f"v{idx + 1}" if idx < len(
                overlay_metadata) - 1 else "v_final"

            start_time = overlay["start"]
            end_time = overlay["end"]

            filter_parts.append(
                f"[{prev_label}][{input_idx}:v] "
                f"overlay={overlay_x}:{overlay_y}:"
                f"enable='between(t,{start_time},{end_time})' "
                f"[{next_label}]"
            )

            prev_label = next_label

        return "; ".join(filter_parts)

    async def render_video(
        self,
        video_storage_path: str,
        transcript_data: Dict,
        caption_settings: Dict,
        output_storage_path: str,
        job_id: str,
        progress_callback=None,
    ) -> str:
        """
        Render video with captions and upload to storage.

        Args:
            video_storage_path: Path to video in Supabase Storage
            transcript_data: Transcription JSON data
            caption_settings: Caption styling settings
            output_storage_path: Path to save exported video in storage
            job_id: Job ID for tracking
            progress_callback: Optional callback for progress updates

        Returns:
            Path to uploaded video in storage
        """
        temp_dir = Path(tempfile.mkdtemp(prefix=f"video_export_{job_id}_"))

        try:
            # Step 1: Download video from storage
            if progress_callback:
                progress_callback("Downloading video", 10)

            video_data = self.supabase_client.storage.from_("videos").download(
                video_storage_path
            )

            input_video_path = temp_dir / "input_video.mp4"
            with open(input_video_path, "wb") as f:
                f.write(video_data)

            # Step 2: Get video dimensions
            if progress_callback:
                progress_callback("Analyzing video", 20)

            video_info = self._get_video_info(input_video_path)
            video_width = video_info.get("width", 1920)
            video_height = video_info.get("height", 1080)

            # Step 3: Generate caption video
            if progress_callback:
                progress_callback("Generating caption video", 30)

            # Use .mov extension for better alpha support with PNG codec
            caption_video_path = temp_dir / "captions.mov"

            # Get video duration for caption generation
            # Default to 60s if not found
            video_duration = video_info.get("duration", 60.0)

            await self.generate_caption_video(
                transcript_data=transcript_data,
                caption_settings=caption_settings,
                output_path=caption_video_path,
                video_duration=video_duration,
                video_width=video_width,
                video_height=video_height,
                fps=30,  # 30 FPS for smooth animations
                progress_callback=progress_callback,
            )

            if progress_callback:
                progress_callback("Caption video generated", 50)

            # Step 4: Overlay caption video onto original video
            if progress_callback:
                progress_callback("Compositing captions onto video", 60)

            output_video_path = temp_dir / "output_video.mp4"

            # Get bottom offset from settings (default 50px from bottom)
            bottom_offset = caption_settings.get("bottomOffset", 50)

            # Calculate overlay position: centered horizontally, offset from bottom
            overlay_position = f"(W-w)/2:H-h-{bottom_offset}"

            # FFmpeg command with proper transparency and positioning
            ffmpeg_cmd = [
                "ffmpeg",
                "-i", str(input_video_path),  # Base video
                # Caption video (MOV with PNG alpha)
                "-i", str(caption_video_path),
                "-filter_complex",
                # Overlay at calculated position.
                # format=auto ensures it handles the alpha channel correctly from the input
                f"[0:v][1:v]overlay={overlay_position}:format=auto",
                "-c:v", "libx264",
                "-crf", "23",  # Good quality
                "-preset", "medium",  # Faster encoding
                "-pix_fmt", "yuv420p",
                "-c:a", "copy",  # Copy audio without re-encoding
                "-y",  # Overwrite output file
                str(output_video_path),
            ]

            print(
                f"Overlaying captions at bottom-center (offset: {bottom_offset}px)...")

            print(f"Starting FFmpeg composition with single caption video overlay...")
            print(f"Input video: {input_video_path}")
            print(f"Caption video: {caption_video_path}")
            print(f"Output video: {output_video_path}")

            process = subprocess.Popen(
                ffmpeg_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

            stdout, stderr = process.communicate()

            if process.returncode != 0:
                error_msg = stderr.decode("utf-8", errors="ignore")
                raise RuntimeError(f"FFmpeg failed: {error_msg}")

            if progress_callback:
                progress_callback("Video composition complete", 80)

            if progress_callback:
                progress_callback("Uploading exported video", 90)

            # Step 6: Upload to storage
            with open(output_video_path, "rb") as f:
                upload_response = self.supabase_client.storage.from_("exported-videos").upload(
                    output_storage_path,
                    f,
                    {"content-type": "video/mp4"}
                )

            # Extract path from response
            if hasattr(upload_response, "json"):
                upload_data = upload_response.json()
            elif hasattr(upload_response, "dict"):
                upload_data = upload_response.dict()
            elif isinstance(upload_response, dict):
                upload_data = upload_response
            else:
                upload_data = {"path": output_storage_path}

            if progress_callback:
                progress_callback("Export complete", 100)

            return upload_data.get("path", output_storage_path)

        finally:
            # Cleanup temporary files
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _parse_transcript(self, transcript_data: Dict, caption_settings: Dict) -> List[Dict]:
        """
        Parse WhisperX transcript into line chunks.

        Args:
            transcript_data: WhisperX format transcript
            caption_settings: Settings for chunking

        Returns:
            List of line dicts with start, end, words
        """
        segments = transcript_data.get("segments", [])
        out = []
        buf = []
        buf_start = None
        char_total = 0

        max_chars_per_group = caption_settings.get("maxCharsPerGroup", 24)
        max_line_seconds = caption_settings.get("maxLineSeconds", 6.0)
        sentence_breaks = caption_settings.get("sentenceBreaks", True)

        def flush():
            nonlocal buf, buf_start, char_total
            if not buf or buf_start is None:
                return
            last = buf[-1]
            out.append({"start": buf_start, "end": last["end"], "words": buf})
            buf = []
            buf_start = None
            char_total = 0

        for segment in segments:
            if not segment.get("words") or not isinstance(segment["words"], list):
                continue

            for word_item in segment["words"]:
                word_text = word_item.get("word", "").strip()
                start = word_item.get("start")
                end = word_item.get("end")

                if not word_text or start is None or end is None:
                    continue

                cap = max(4, max_chars_per_group)
                add_chars = (1 if char_total > 0 else 0) + len(word_text)

                if char_total > 0 and char_total + add_chars > cap:
                    flush()

                if not buf:
                    buf_start = start

                buf.append({"text": word_text, "start": start, "end": end})
                char_total += add_chars

                if sentence_breaks and word_text and word_text[-1] in ".?!":
                    flush()

                if buf_start is not None and end - buf_start > max_line_seconds:
                    flush()

        flush()
        return out

    def _load_template(self) -> str:
        """Load caption template HTML."""
        with open(self.template_path, "r", encoding="utf-8") as f:
            return f.read()

    def _get_video_info(self, video_path: Path) -> Dict:
        """
        Get video dimensions and duration using ffprobe.

        Args:
            video_path: Path to video file

        Returns:
            Dict with width, height, and duration
        """
        cmd = [
            "ffprobe",
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height,duration",
            "-show_entries", "format=duration",
            "-of", "json",
            str(video_path),
        ]

        result = subprocess.run(
            cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            # Default fallback
            return {"width": 1920, "height": 1080, "duration": 60.0}

        try:
            data = json.loads(result.stdout)
            stream = data.get("streams", [{}])[0]
            format_info = data.get("format", {})

            # Try to get duration from stream first, then format
            duration = stream.get("duration")
            if not duration:
                duration = format_info.get("duration")
            duration = float(duration) if duration else 60.0

            return {
                "width": stream.get("width", 1920),
                "height": stream.get("height", 1080),
                "duration": duration,
            }
        except (json.JSONDecodeError, KeyError, IndexError, ValueError):
            return {"width": 1920, "height": 1080, "duration": 60.0}
