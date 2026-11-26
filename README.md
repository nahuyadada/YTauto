# Know-It-Owl — automated trivia Shorts / Reels

Professor Hoot, a smug owl in a mortarboard, hosts a 4-question trivia quiz twice a day.
Each run renders one vertical video (1080×1920) and posts it to YouTube Shorts, Instagram Reels and Facebook Reels.

## Pipeline
1. `python -m ytauto today` gives today's theme (rotates by weekday), the difficulty (noon = normal, 7 pm = hard) and recent questions to avoid.
2. Claude, running as a scheduled task, writes a quiz JSON in `quizzes/` (format in `ytauto/quiz.py`).
3. `python -m ytauto check quizzes/<file>.json` validates it and rejects repeated questions.
4. `python -m ytauto render quizzes/<file>.json [--engine kokoro|fish]` produces the MP4 with voice, music and SFX.
5. Publishing to YouTube, Instagram and Facebook comes next.

## Setup
```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
```
Kokoro model files download automatically to `.cache/` on first use.
The Fish.audio key is injected by the cloud environment's network proxy, so no env var is needed.

Everything is generated in code: the owl, the graphics, the music and the SFX.
Font: Fredoka (SIL OFL, `assets/fonts/OFL-Fredoka.txt`).
