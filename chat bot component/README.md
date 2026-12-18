# Well-being chatbot

V0 uses a short role prompt and asks for brief, conversational replies in plain text. V1 uses the six approved responsibilities, conversation behavior and non-clinical boundaries. V0 and V1 handle each message independently. V2 adds in-session conversation history and interactive study planning to the V1 prompt. All versions use Cloudflare Workers AI, with an extra request when V2 updates its summary. [Workers AI model](https://developers.cloudflare.com/workers-ai/models/gpt-oss-20b/)

## Run locally

From this folder, install the Python dependencies.

```powershell
python -m pip install -r requirements.txt
```

Fill in `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in `.env`. The token needs permission to run Workers AI inference. If `.env` is missing, copy `.env.example` first. `CLOUDFLARE_MODEL` defaults to `@cf/openai/gpt-oss-20b`. [Cloudflare API setup](https://developers.cloudflare.com/workers-ai/get-started/rest-api/)

```powershell
python chat.py --version v0
python chat.py --version v1
python chat.py --version v2
```

`python chat.py` starts V1. Enter one student message per line. Use `/quit` or Ctrl+C to exit.

After updating the code, exit and restart any open chatbot session. If Cloudflare returns an empty reply, the error includes the finish reason and completion token count when available.

~~V2 keeps up to 10 raw messages in the current terminal session, counting both student messages and replies. When a new message arrives and the window is full, Cloudflare extracts new facts and corrections from the oldest six messages. The CLI merges those updates into a running summary and keeps the four newest messages word for word. Restart V2 to begin a fresh conversation~~



V2 adds in-session conversation history and interactive study planning to the V1 prompt. It keeps up to 48 raw messages by default (`--window N` changes this). When a new message arrives and the window is full, Cloudflare extracts new facts and corrections from the oldest six messages, the CLI merges them into a running summary, and those six messages are dropped. Below the window size, V2 makes one request per message. Use `--no-summary` to drop the oldest messages without summarizing them, which gives the baseline for comparing the two. The CLI prints the session length in messages when it exits. Restart V2 to begin a fresh conversation.

`prompts/v2.txt` adds V2 instructions to `prompts/v1.txt`. `prompts/v2_summary.txt` guides the summary updates.

`prompts/v2.txt` adds V2 instructions to `prompts/v1.txt`. `prompts/v2_summary.txt` guides the summary updates. The [experiment log](evaluation/experiment_log.md) records the V0 through V2 trials.
