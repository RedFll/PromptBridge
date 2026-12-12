# PromptBridge
It was made cause I got tired of slow working UI in both comfy and llm-std, I'm using 1 Lora for character and 1 for style, thus this repository and code dedicated to work with 1 Base model, 1 character Lora and 1 style Lora. If you're planning to use multiple styles, this is not for you.

A lightweight Python CLI that connects a local language model in LM Studio to ComfyUI. Describe an image in English or Russian, review the generated positive and negative prompts, and queue multiple images using distinct random seeds.

**Version:** 0.1.0 · Text-to-image · SDXL workflow

## Features

- Structured JSON prompt generation via LM Studio's OpenAI-compatible API.
- Case-insensitive character and style alias matching using a local LoRA registry.
- Dynamic LoRA connections: up to one character and one style, or neither.
- Preflight checks for exact checkpoint and LoRA filenames against ComfyUI.
- One prompt request, multiple sequential image jobs with distinct seeds within a batch.
- Optional model-memory release between LLM inference and image generation.
- Interactive CLI; no additional graphical interface.

## Prerequisites

- Python 3.9 or newer (Python 3.11 recommended).
- [LM Studio](https://lmstudio.ai/) with a downloaded chat model supporting structured JSON output. Native model unloading requires LM Studio 0.4+; disable it if unavailable.
- [ComfyUI](https://github.com/Comfy-Org/ComfyUI) with a working SDXL-compatible checkpoint, and compatible LoRAs if needed.
- Enough system memory and GPU memory for the selected models. This project does not install either server or download model weights.

## Setup

From the repository directory on Windows (PowerShell):

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item config.example.json config.json
Copy-Item lora_registry.example.json lora_registry.json
```

On Linux/macOS use `python3 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`, and `cp` instead of `Copy-Item`.

Edit `config.json`:

| Setting | Purpose |
| --- | --- |
| `lm_url`, `comfy_url` | Local HTTP base URLs; default ports 1234 and 8188. |
| `lm_model` | Exact model identifier exposed by LM Studio (`GET /v1/models`). |
| `lm_instance_id` | Optional actual loaded instance identifier for unload; defaults to `lm_model`. |
| `checkpoint` | Exact ComfyUI checkpoint filename, including any subfolder. |
| `width`, `height`, `steps`, `cfg`, `sampler`, `scheduler` | Generation settings. Start with 1024 × 1024 for SDXL. |
| `max_tokens`, `temperature`, `reasoning_effort` | LLM settings. `null` omits reasoning effort; support depends on your model and server. |
| `unload_lm_model`, `free_comfy_memory` | Optional memory-management requests. |
| `launch` | Optional service startup configuration (see below). |

Enable LM Studio's local server and just-in-time model loading (or load the model manually). If authentication is enabled, set `LM_API_TOKEN` in your environment. Keep API servers bound to localhost; do not expose them to the internet.

Start ComfyUI normally, then launch the CLI:

```powershell
.\.venv\Scripts\python.exe PromptEngineer.py
```

Or double-click `Start.bat` on Windows. With default configuration it connects to already running servers.

## Example

```text
Description / Описание: a quiet forest, sunlight through the trees
Generating prompt...
POSITIVE:
...
NEGATIVE:
...
Generate images? (y/n): y
Images [1]: 4
LLM unloaded.
Queued 1/4 | seed=... | id=...
Queued 2/4 | seed=... | id=...
Queued 3/4 | seed=... | id=...
Queued 4/4 | seed=... | id=...
```

ComfyUI runs the queued jobs one at a time. The workflow always uses `batch_size=1`; it does not render a parallel GPU batch. Seeds are unique within a single request, but images can still look similar with the same prompt and models. Files are saved by ComfyUI to its configured output folder. PromptBridge does not wait for the jobs to finish or report completed renders.

Commands at the description prompt:

- `stop`: clears **all** pending jobs and requests interruption of the current ComfyUI job. Use only with a dedicated local server.
- `exit`: exits the CLI without cancelling queued jobs or stopping services.

A new description is rejected while ComfyUI is busy, to avoid conflicting memory usage. The CLI can queue 1–1000 jobs per request; start with a small number.

## LoRA registry

`lora_registry.example.json` contains fictional entries to illustrate the schema. Replace them with your actual models, or use empty `characters` and `styles` arrays for generation without LoRAs. The local `lora_registry.json` takes precedence and is excluded from Git.

```json
{
  "characters": [
    {
      "name": "Example Character",
      "aliases": ["example character"],
      "triggers": ["example_character"],
      "appearance": ["brown hair", "green eyes"],
      "outfit": ["blue jacket"],
      "lora_file": "example-character.safetensors",
      "strength": 0.9,
      "base_model": "SDXL",
      "source": ""
    }
  ],
  "styles": []
}
```

Mandatory triggers are prepended to the LLM's positive tags. Appearance and outfit are reference data, not hard-coded additions; the model is instructed to respect user-requested changes. Avoid overlapping aliases. `base_model` and `source` are informational; actual compatibility is your responsibility. Check third-party model terms before distributing any models or generated assets.

## Optional automatic startup on Windows

To start the services via `Start.bat`, set `launch.start_lm` to `true` (requires `lms` on PATH) and configure `launch.comfy_command` as an argument array. For example, for a standalone ComfyUI installation:

```json
{
  "start_lm": true,
  "comfy_command": ["C:/ComfyUI/venv/Scripts/python.exe", "C:/ComfyUI/main.py", "--listen", "127.0.0.1", "--port", "8188"],
  "comfy_cwd": "C:/ComfyUI"
}
```

For ComfyUI Desktop, use the Python executable and command arguments appropriate to your installation, including extra model paths if needed. Environment variables such as `%APPDATA%` are expanded. The launcher records the process it starts in an ignored state file. `Stop.bat` stops services recorded as launched by PromptBridge; it does not intentionally stop services that were already running. If you manually replace a service started by this launcher, clear the stale launcher state before running Stop.bat. Stopping a managed server interrupts its work. Run only one launcher instance at a time. If startup fails after one service has started, use `Stop.bat` to clean it up. The launcher uses `psutil` for process tracking.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| LoRA/checkpoint not found | Compare exact filenames against `/object_info/LoraLoader` or `/object_info/CheckpointLoaderSimple` on ComfyUI. |
| Empty or truncated JSON | Disable thinking in the model's settings if supported, adjust context and token limits, and use a model with reliable structured output. |
| Unload fails | Verify `lm_instance_id`, API authentication, and LM Studio version; disable unloading only if sufficient memory is available. |
| Connection refused | Start the relevant server and verify the configured port. |
| Out of memory | Reduce resolution or use smaller models; memory release is asynchronous and not guaranteed. |
| Partial queue submission | Check ComfyUI before retrying; timed-out requests may still have been accepted. |

## Development

```bash
python -m unittest discover -s tests -v
```

Tests mock HTTP requests and do not require running models. Windows launch scripts and actual GPU inference require local integration testing. The bundled workflow uses fixed node IDs: 7 (save), 10/11 (prompts), 12 (sampler), 13 (latent), 14 (decode), 15 (checkpoint), 20 (character), 27 (style). Custom workflow changes may require corresponding Python updates.

API references: [LM Studio REST API](https://lmstudio.ai/docs/developer/rest), [model unloading](https://lmstudio.ai/docs/developer/rest/unload), [ComfyUI server routes](https://docs.comfy.org/development/comfyui-server/comms_routes).

## License

Licensed under the [MIT License](LICENSE). Third-party models are not included.
