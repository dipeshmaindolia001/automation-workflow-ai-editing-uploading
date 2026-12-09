# MenTool End-to-End Video Automation Pipeline

Automated pipeline for generating, rendering, and publishing 9:16 vertical short-form videos (**YouTube Shorts** & **Instagram Reels**) for **MenTool**.

---

## Directory Architecture

| Role | Path | Notes |
| :--- | :--- | :--- |
| **Automation Project Root** | `D:\Automation Workflow` | Holds the master orchestrator script, config, and upload scripts. |
| **AI Editing Workspace** | `D:\Ai-editing` | Primary editing workspace containing starters, raw assets, and brand kit. |
| **Raw Source Assets** | `D:\Ai-editing\raw-videos\project-7` | Raw footage/assets for Project 7 (project files in `D:\Ai-editing\projects\project-7`). |
| **Rendering Setup** | `D:\Ai-editing\projects\remotion-starter` & `D:\Ai-editing\projects\hyperframes-starter` | Remotion / HyperFrames templates used with FFmpeg and MoviePy. |
| **Rendered MenTool Output** | `D:\export\mentool` | **Target export folder.** Every rendered MenTool 9:16 video must be saved here automatically. |

---

## End-to-End Workflow Execution Flow

```text
[1. Local Master Script]
   │  Triggers AI (Antigravity / LLM) to generate:
   │   • Video Topic & Hook
   │   • Spoken / Caption Script
   │   • YouTube Shorts Title & Description
   │   • Instagram Reels Caption & Hashtags
   ▼
[2. Video Rendering Engine]
   │  Passes generated metadata + raw assets (D:\Ai-editing\raw-videos\project-7)
   │  to FFmpeg + MoviePy + Remotion / HyperFrames setup.
   │  Outputs 1080x1920 (9:16) vertical MP4 automatically to:
   │   • D:\export\mentool\<video_name>.mp4
   ▼
[3. Automated Publishing]
   ├──► YouTube Data API v3 (OAuth 2.0)
   │     Uploads MP4 directly as a YouTube Short with generated title & description.
   └──► Instagram Graph API
         1. Temporarily hosts the rendered MP4 to obtain a public HTTPS URL.
         2. Creates a Reels media container (`media_type=REELS`).
         3. Polls container status until `FINISHED` and publishes to Instagram.
```

---

## Local Skills & Quality Toolchain (`D:\Ai-editing`)

The pipeline leverages the skills and utility scripts already installed in `D:\Ai-editing` for higher video, audio, and caption quality:

| Category | Skill / Script | Location | Purpose |
| :--- | :--- | :--- | :--- |
| **Video & Motion** | `hyperframes`, `hyperframes-cli`, `hyperframes-registry` | `D:\Ai-editing\.agents\skills\` | HTML-to-video rendering, transitions, kinetic typography, overlays |
| **Remotion** | `remotion-best-practices`, `remotion-captions`, `remotion-render` | `D:\Ai-editing\projects\remotion-starter\.agents\skills\` | React-based 9:16 templates & animated word-level captions |
| **Captions & Transcription** | `transcribe.py` (`faster-whisper`) | `D:\Ai-editing\skills\transcribe.py` | Local `.srt` / `.vtt` / `.transcript.json` generation |
| **Audio, SFX & Mixing** | `media-use`, `real-sound`, `earshot`, `media_fetch.py` | `D:\Ai-editing\.agents\skills\` & `D:\Ai-editing\skills\media_fetch.py` | Voiceover/music mixing, SFX design, royalty-free audio fetching |
| **Visual Style & QA** | `style-66-animated-styles`, `style-sampling`, `watch` | `D:\Ai-editing\.agents\skills\` | Proven short-form visual styles and frame-by-frame QA |

---

## Planned Project Structure (`D:\Automation Workflow`)

```text
D:\Automation Workflow\
├── README.md                  # This documentation
├── .env                       # API keys, OAuth credentials, and folder paths (git-ignored)
├── requirements.txt           # Python dependencies (moviepy, google-api-python-client, requests, etc.)
├── master_pipeline.py         # Local master script orchestrating Steps 1 → 2 → 3
├── render_video.py            # FFmpeg / MoviePy / Remotion-HyperFrames 9:16 render wrapper
└── uploaders/
    ├── youtube_uploader.py    # YouTube Data API v3 Shorts uploader
    └── instagram_uploader.py  # Temporary HTTPS host + Instagram Graph API Reels publisher
```

---

## Prerequisites

1. **Python 3.10+** & **Node.js 18+** (for Remotion / HyperFrames).
2. **FFmpeg** installed and available on system `PATH`.
3. **YouTube Data API v3**:
   - Google Cloud project with YouTube Data API v3 enabled.
   - OAuth 2.0 `client_secrets.json` and refresh token.
4. **Instagram Graph API**:
   - Instagram Professional (Business/Creator) account linked to a Facebook Page.
   - Meta App with `instagram_basic`, `instagram_content_publish`, and `pages_read_engagement` permissions + long-lived access token.
   - Temporary public HTTPS hosting via **Cloudflare Quick Tunnel** (`cloudflared tunnel --url ...`) serving `D:\export\mentool` during upload so Meta's servers can fetch the `.mp4` with zero cloud storage accounts.

---

## Setup Roadmap

- **Step 1:** Configure `D:\Automation Workflow` environment, `.env` paths, and `master_pipeline.py` (AI trigger & structured JSON output).
- **Step 2:** Configure `render_video.py` to pull from `D:\Ai-editing\raw-videos\project-7`, render 9:16 via Remotion/HyperFrames + FFmpeg/MoviePy, and auto-save to `D:\export\mentool`.
- **Step 3:** Connect `youtube_uploader.py` (YouTube Data API v3) and `instagram_uploader.py` (temporary HTTPS hosting + Instagram Graph API).
