import os
import re
import tempfile
import uuid
import textwrap
from typing import List, Tuple
from pydub import AudioSegment
from openai import OpenAI

# Simple chunking by characters (won't cut words thanks to break_long_words=False)
def chunk_text(text: str, max_chars: int = 3000) -> List[str]:
    return textwrap.wrap(text, width=max_chars, break_long_words=False, break_on_hyphens=False)


def sanitize_filename(s: str, max_len: int = 50) -> str:
    s = s.strip()
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"[^A-Za-z0-9_\-]", "", s)
    return (s or "chapter")[:max_len]


def split_book_into_chapters(text: str, sep_regex: str) -> List[Tuple[str, str]]:
    pattern = re.compile(sep_regex)
    matches = list(pattern.finditer(text))
    if not matches:
        # No separators matched: return whole book as single chapter
        return [("Chapter_1", text.strip())]

    chapters = []
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        # Prefer first capture group as title when provided, otherwise the full match
        title = m.group(1).strip() if m.groups() and m.group(1) else m.group(0).strip()
        content = text[start:end].strip()
        chapters.append((title or f"Chapter_{i+1}", content))
    return chapters


def preview_chapters(chapters: List[Tuple[str, str]]):
    print("Preview of detected chapter titles:\n")
    for title, _ in chapters[1:]:
        print(f" - {title}")
        print("...")

    # Ask user to confirm before proceeding when running interactively
    import sys
    if sys.stdin.isatty():
        ans = input("Want to continue? y/n: ").strip().lower()
        if ans not in ("y", "yes"):
            print("Aborted by user.")
            raise SystemExit(1)
    else:
        print("Non-interactive session: proceeding.")


def text_to_chapter_mp3s(
    book_text: str,
    out_dir: str,
    separator_regex: str,
    *,
    model: str = "gpt-4o-mini-tts",
    voice: str = "alloy",
    chunk_size: int = 3000,
):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Set OPENAI_API_KEY environment variable")

    client = OpenAI(api_key=api_key)
    chapters = split_book_into_chapters(book_text, separator_regex)
    # Preview first few chapters so user can confirm the split looks correct
    preview_chapters(chapters)

    os.makedirs(out_dir, exist_ok=True)
    pad = len(str(len(chapters)))

    for idx, (title, content) in enumerate(chapters, start=1):
        safe_title = sanitize_filename(title)
        out_filename = f"{idx:0{pad}d}_{safe_title}.mp3"
        out_path = os.path.join(out_dir, out_filename)
        print(f"Rendering chapter {idx}/{len(chapters)} -> {out_path}")

        # chunk chapter content if it's large
        chunks = chunk_text(content, max_chars=chunk_size)
        parts = []
        try:
            for chunk in chunks:
                tmp_raw = os.path.join(tempfile.gettempdir(), f"tts_chunk_{uuid.uuid4().hex}.bin")
                tmp_mp3 = os.path.join(tempfile.gettempdir(), f"tts_chunk_{uuid.uuid4().hex}.mp3")
                # Use streaming response to write raw audio bytes to tmp_raw (no 'format' kwarg)
                with client.audio.speech.with_streaming_response.create(
                    model=model,
                    voice=voice,
                    input=chunk,
                ) as resp:
                    resp.stream_to_file(tmp_raw)
                    content_type = None
                    try:
                        content_type = resp.headers.get("content-type")
                    except Exception:
                        pass

                # If the response already is mp3, rename; otherwise convert to mp3 with pydub
                try:
                    if content_type and "mpeg" in content_type:
                        os.replace(tmp_raw, tmp_mp3)
                    else:
                        # let pydub/ffmpeg detect format from file contents
                        seg = AudioSegment.from_file(tmp_raw)
                        seg.export(tmp_mp3, format="mp3")
                        os.remove(tmp_raw)
                except Exception:
                    # fallback: keep raw file but try to read it as audio (pydub may still work)
                    seg = AudioSegment.from_file(tmp_raw)
                    seg.export(tmp_mp3, format="mp3")
                    try:
                        os.remove(tmp_raw)
                    except Exception:
                        pass

                parts.append(tmp_mp3)

            # Concatenate with pydub
            combined = None
            for p in parts:
                seg = AudioSegment.from_file(p, format="mp3")
                combined = seg if combined is None else combined + seg

            if combined is None:
                raise RuntimeError("No audio generated for chapter: " + title)

            combined.export(out_path, format="mp3")
        finally:
            for p in parts:
                try:
                    os.remove(p)
                except Exception:
                    pass


def choose_separator(book_text: str, separator_list: List[str]) -> str:
    """
    Show each regex with the number of chapters it produces, let the user pick one.
    Returns chosen_separator
    """
    import sys
    import re

    results = []
    for sep in separator_list:
        try:
            chapters = split_book_into_chapters(book_text, sep)
            cnt = len(chapters)
        except re.error:
            cnt = 0
        results.append((sep, cnt))

    for i, (sep, cnt) in enumerate(results, start=1):
        print(f'{i}. "{sep}"'.ljust(60) + f" ({cnt})")

    # Choose interactively or auto-select the best (max count) in non-interactive contexts
    if sys.stdin.isatty():
        while True:
            try:
                choice = input(f"Pick (1-{len(results)}): ").strip()
                idx = int(choice) - 1
                if 0 <= idx < len(results):
                    break
            except Exception:
                pass
            print("Invalid choice, try again.")
    else:
        # pick the separator with the most chapters (fallback to first on ties)
        idx = max(range(len(results)), key=lambda i: results[i][1]) if results else 0
        print(f"Non-interactive session: auto-selected option {idx+1}")

    chosen_sep = results[idx][0]
    return chosen_sep


def ask_output_dir(parent: str = os.path.join(".", "audio_books")) -> str:
    """
    Prompt the user for a directory name for the audiobook, validate it and
    return the full path under ./audio_books/{name}. Uses os.path.join so the
    returned path is OS-independent.
    """
    os.makedirs(parent, exist_ok=True)
    while True:
        try:
            name = input("Enter audiobook directory name (e.g. master_and_margarita): ").strip()
        except EOFError:
            # Non-interactive or input closed -> fallback to default timestamped name
            name = f"audiobook_{uuid.uuid4().hex[:8]}"
            print(f"No input available, using '{name}'")
        if not name:
            print("Name cannot be empty. Try again.")
            continue
        # Reject path traversal or explicit separators
        if ".." in name or any(sep in name for sep in (os.path.sep, os.path.altsep) if sep):
            print("Invalid name: do not include path separators or '..'. Try again.")
            continue
        # Allow letters, digits, spaces, hyphens and underscores; convert spaces -> underscore
        cleaned = re.sub(r"[^\w\s\-]", "", name)
        cleaned = re.sub(r"\s+", "_", cleaned).strip("_")
        if not cleaned:
            print("Name invalid after sanitization. Try another name.")
            continue
        return os.path.join(".", "audio_books", cleaned)


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Convert a .txt book into an audiobook: a folder of MP3 files (one per chapter)."
    )
    parser.add_argument("input", help="Path to text file to convert (or '-' to read stdin)")
    parser.add_argument("--separator", "-s", default=None, help="Regex matching chapter separators.")
    parser.add_argument("--out-dir", "-d", default=None, help="Output directory for chapter MP3s")
    parser.add_argument("--voice", default="alloy", help="TTS voice name")
    parser.add_argument("--model", default="gpt-4o-mini-tts", help="TTS model name")
    parser.add_argument("--chunk", type=int, default=3000, help="Max characters per TTS chunk")
    args = parser.parse_args()

    if args.input == "-":
        book_text = sys.stdin.read()
    else:
        with open(args.input, "r", encoding="utf-8") as f:
            book_text = f.read()

    if args.out_dir is None:
        args.out_dir = ask_output_dir()

    if args.separator is None:
        separator_list = [
            r"(?m)^Chapter\s+\d{0,55}",
            r"(?m)^CHAPTER\s+\w{0,55}",
            r"(?m)^Section\s+\d{0,55}",
            r"(?m)^PART\s+\w{0,55}",
            r"(?m)^CHAPTER [A-Z]+\n", # All-caps titles without numbering
            r"(?m)^\s*\n+([A-Z][^\n]+)\n" ,  # All-caps titles
            r"(?m)^CHAPTER\s+[IVXLC]+",  # Roman numerals
            r"(?m)^\d+\.\s.{0,55}\n",  # numbered sections
        ]
        chosen_separator = choose_separator(book_text, separator_list)
        print(f'Using separator: "{chosen_separator}"')
        args.separator = chosen_separator

    text_to_chapter_mp3s(
        book_text,
        args.out_dir,
        args.separator,
        model=args.model,
        voice=args.voice,
        chunk_size=args.chunk,
    )
    print(f"Wrote chapters to {args.out_dir}")