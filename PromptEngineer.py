"""PromptBridge: a small interactive CLI for local image workflows."""
import json
import re
import requests
from comfy_api import build_workflow, validate_models, generate_image, stop_generation, free_memory
from settings import BASE, load_config, load_registry, lm_headers, check_response


def find_loras(prompt, registry):
    found = []
    for category in ("characters", "styles"):
        for item in registry[category]:
            if any(re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", prompt, re.IGNORECASE)
                   for alias in item["aliases"] if alias):
                found.append(item)
    return found


def request_prompts(prompt, found, config):
    system_prompt = (BASE / "system_prompt.txt").read_text(encoding="utf-8-sig")
    payload = {
        "model": config["lm_model"], "temperature": config.get("temperature", 0.3),
        "max_tokens": config.get("max_tokens", 8192), "stream": False,
        "messages": [{"role": "system", "content": system_prompt},
                     {"role": "user", "content": "Registry data:\n" + json.dumps(found, ensure_ascii=False) + "\n\nUser request:\n" + prompt}],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "prompts", "strict": True, "schema": {"type": "object",
                "properties": {"positive": {"type": "string"}, "negative": {"type": "string"}},
                "required": ["positive", "negative"], "additionalProperties": False}}},
    }
    if config.get("reasoning_effort") is not None:
        payload["reasoning_effort"] = config["reasoning_effort"]
    response = check_response(requests.post(config["lm_url"] + "/v1/chat/completions",
                                           headers=lm_headers(), json=payload, timeout=300))
    result = response.json()
    choice = result["choices"][0]
    print("Tokens:", result.get("usage"), "| finish:", choice.get("finish_reason"))
    if choice.get("finish_reason") == "length":
        raise ValueError("LLM token limit reached. Check model thinking settings and max_tokens.")
    content = choice["message"].get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("LLM returned an empty response.")
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as error:
        raise ValueError(f"LLM returned invalid JSON: {error}") from error
    if not isinstance(parsed, dict) or not all(isinstance(parsed.get(k), str) for k in ("positive", "negative")):
        raise ValueError("Expected JSON with positive and negative strings.")
    tags = [tag for item in found for tag in item.get("triggers", [])] + parsed["positive"].split(",")
    clean = {}
    for tag in tags:
        tag = tag.strip()
        if tag:
            clean.setdefault(tag.casefold(), tag)
    return ", ".join(clean.values()), parsed["negative"]


def unload_model(config):
    if not config.get("unload_lm_model", True):
        return
    check_response(requests.post(config["lm_url"] + "/api/v1/models/unload", headers=lm_headers(),
                                 json={"instance_id": config.get("lm_instance_id") or config["lm_model"]}, timeout=60))
    print("LLM unloaded.")


def ask_count():
    while True:
        value = input("Images [1]: ").strip()
        try:
            count = int(value or "1")
            if 1 <= count <= 1000:
                return count
        except ValueError:
            pass
        print("Enter an integer from 1 to 1000.")


def generate_prompt(prompt, config):
    registry = load_registry()
    found = find_loras(prompt, registry)
    # Fail early on incompatible selections or missing model files.
    validate_models(build_workflow("", "", found, registry, config), config)
    free_memory(config)
    print("Generating prompt...", flush=True)
    positive, negative = request_prompts(prompt, found, config)
    print("\nPOSITIVE:\n" + positive + "\n\nNEGATIVE:\n" + negative)
    if input("\nGenerate images? (y/n): ").strip().lower() == "y":
        count = ask_count()
        unload_model(config)
        generate_image(positive, negative, found, registry, count, config)


def main():
    print("PromptBridge v0.1.0 | stop = clear/interrupt queue | exit = quit CLI")
    while True:
        try:
            prompt = input("\nDescription / Описание: ").strip()
            if prompt.lower() == "exit":
                break
            if not prompt:
                continue
            config = load_config()
            if prompt.lower() == "stop":
                stop_generation(config)
            else:
                generate_prompt(prompt, config)
        except EOFError:
            break
        except KeyboardInterrupt:
            print("\nRequest interrupted locally. Use stop to cancel queued jobs.")
        except (requests.RequestException, OSError, ValueError, KeyError, RuntimeError) as error:
            print("Error:", error)


if __name__ == "__main__":
    main()
