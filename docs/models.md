# AI and media assignments

The names below come from the team's stack. Set deployment IDs in [backend settings](../apps/backend/.env.example) after confirming availability in the relevant account or local runtime. The [provider files](../apps/backend/marketing_manager/ai/providers/) are integration placeholders.

| Work | Intended model or tool | Setting |
| --- | --- | --- |
| Reasoning, campaign planning, business intelligence | GPT-OSS 120B on Groq | `GROQ_REASONING_MODEL` |
| Brand analysis, copy, humour and replies | Qwen 3.8 27B on Groq | `GROQ_WRITING_MODEL` |
| Rejection analysis | GPT-OSS 20B on Groq | `GROQ_REJECTION_MODEL` |
| Comment classification and sentiment | Qwen 3.5 2B through Ollama | `OLLAMA_CLASSIFIER_MODEL` |
| Text retrieval | EmbeddingGemma 300M | `TEXT_EMBEDDING_MODEL` |
| Visual similarity | SigLIP | `IMAGE_EMBEDDING_MODEL` |
| Image generation | FLUX.2 Klein 4B on Cloudflare | `CLOUDFLARE_QUALITY_MODEL` |
| Fast image drafts | FLUX.1 Schnell on Cloudflare | `CLOUDFLARE_FAST_MODEL` |
| Local fallback | Stable Diffusion 1.5 via stable-diffusion.cpp | `SD_CPP_BINARY`, `SD_MODEL_PATH` |
| Speech | Piper TTS | `PIPER_BINARY`, `PIPER_VOICE_PATH` |
| Video | Remotion and FFmpeg | `FFMPEG_BINARY` |

## Optional Python dependencies

From `apps/backend`, use `uv sync --extra analytics` for scikit-learn topic discovery and OR-Tools scheduling. Use `--extra media` for Pillow and Playwright, or `--extra local` for Ollama and embedding libraries. Combine flags when using multiple groups. Install the Playwright browser, local binaries and model weights separately when those workflows are ready.

Implement Bayesian preference updates under `modules/learning/`. Use `modules/memory/` for multimodal retrieval and keep each embedding space separate in pgvector.
