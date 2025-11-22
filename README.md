# Book Audio Converter 📚

Convert a plain-text book (.txt) into an audiobook: a folder of MP3 files (one MP3 per chapter).

### Features
- Split a .txt book into chapters using a regex separator.
- Convert each chapter to speech using OpenAI TTS (client uses the OpenAI package).
- Produce one `.mp3` file per chapter in a specified output folder.
- Options for voice, chunking long chapters, and safe filename generation.

### Requirements
- Python 3.9+
- ffmpeg (required by pydub)
- Python packages:
  - openai
  - pydub
  - regex (optional)
Install:
```bash
pip install openai pydub regex
sudo apt install ffmpeg    # Debian/Ubuntu
```
Set your API key:
```bash
export OPENAI_API_KEY="sk-..."
```

### Usage
- Provide one input text file and a regex that matches chapter headers.
- If `--out-dir` is omitted the script will prompt for an audiobook directory name and create a sanitized folder under `./audio_books/{name}` (non-interactive runs fall back to a timestamped name).

### Example:
```bash
python tts_long_to_mp3.py book.txt \
  --separator '(?m)^CHAPTER [A-Z]+\n' \
  --out-dir ./audiobook_mp3s \
  --voice alloy \
  --chunk 3000
```

#### CLI flags
- input: path to text file (or `-` to read stdin)
- --separator / -s: regex used to split the book (use `(?m)` for multiline mode)
- --out-dir / -d: output directory (if omitted the script prompts and writes to ./audio_books/{name})
- --voice: TTS voice name (default: alloy)
- --model: TTS model (default: gpt-4o-mini-tts)
- --chunk: max characters per TTS chunk (default: 3000)

#### Regex examples
- `(?m)^Chapter\s+\d+` — "Chapter 1" style
- `(?m)^\d+\.\s+` — "1. Introduction"
- `(?m)^CHAPTER\s+[IVXLC]+` — Roman numerals
- `(?m)^\s*\n+([A-Z][^\n]+)\n` — blank-line + title

#### Output
- Filenames are sanitized and zero-padded to preserve ordering, e.g.:
  - `0001_Chapter_1_Title.mp3`
  - `0002_Chapter_2_Title.mp3`

### License
MIT License

---
Enjoy converting books to audio 🎧