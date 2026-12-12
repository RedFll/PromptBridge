"""Build the supplied SDXL workflow and manage its ComfyUI queue."""
import random
import requests
from settings import BASE, read_json, load_config, check_response


def build_workflow(positive, negative, found, registry, config):
    workflow = read_json(BASE / "workflow_t2i.json")
    workflow["10"]["inputs"]["text"] = positive
    workflow["11"]["inputs"]["text"] = negative
    workflow["15"]["inputs"]["ckpt_name"] = config["checkpoint"]
    workflow["13"]["inputs"].update(width=config.get("width", 1024),
                                    height=config.get("height", 1024), batch_size=1)
    workflow["12"]["inputs"].update(steps=config.get("steps", 30),
                                    cfg=config.get("cfg", 7),
                                    sampler_name=config.get("sampler", "euler"),
                                    scheduler=config.get("scheduler", "karras"))
    model, clip = ["15", 0], ["15", 1]
    for node_id, category in (("27", "styles"), ("20", "characters")):
        items = [item for item in found if item in registry[category]]
        if len(items) > 1:
            raise ValueError("Only one character LoRA and one style LoRA are supported.")
        if not items:
            del workflow[node_id]
            continue
        item = items[0]
        if not item.get("lora_file"):
            raise ValueError(f"Missing LoRA filename: {item['name']}")
        node = workflow[node_id]["inputs"]
        node.update(lora_name=item["lora_file"], strength_model=item.get("strength", 0.7),
                    strength_clip=item.get("strength", 0.7), model=model, clip=clip)
        model, clip = [node_id, 0], [node_id, 1]
    workflow["12"]["inputs"]["model"] = model
    for node_id in ("10", "11"):
        workflow[node_id]["inputs"]["clip"] = clip
    return workflow


def validate_models(workflow, config):
    for node_type, field, names in (
        ("CheckpointLoaderSimple", "ckpt_name", [workflow["15"]["inputs"]["ckpt_name"]]),
        ("LoraLoader", "lora_name", [node["inputs"]["lora_name"] for node in workflow.values()
                                      if node["class_type"] == "LoraLoader"]),
    ):
        if not names:
            continue
        response = check_response(requests.get(config["comfy_url"] + "/object_info/" + node_type, timeout=15))
        available = response.json()[node_type]["input"]["required"][field][0]
        for name in names:
            if name not in available:
                raise ValueError(f"{field} not found in ComfyUI: {name}. Check the exact filename in /object_info/{node_type}.")


def generate_image(positive, negative, found, registry, count=1, config=None):
    config = config if config is not None else load_config()
    if not isinstance(count, int) or not 1 <= count <= 1000:
        raise ValueError("Image count must be between 1 and 1000.")
    workflow = build_workflow(positive, negative, found, registry, config)
    validate_models(workflow, config)
    # Sample without replacement: distinct seeds within this request.
    seeds = random.SystemRandom().sample(range(2**32), count)
    ids = []
    for index, seed in enumerate(seeds, 1):
        workflow["12"]["inputs"]["seed"] = seed
        try:
            response = check_response(requests.post(config["comfy_url"] + "/prompt",
                                                    json={"prompt": workflow}, timeout=30))
            prompt_id = response.json()["prompt_id"]
        except (requests.RequestException, ValueError, KeyError, RuntimeError) as error:
            raise RuntimeError(f"Queued {len(ids)}/{count} before failure: {error}. A timed-out request may still have been accepted; check ComfyUI before retrying.") from error
        ids.append(prompt_id)
        print(f"Queued {index}/{count} | seed={seed} | id={prompt_id}")
    return ids


def stop_generation(config=None):
    config = config if config is not None else load_config()
    check_response(requests.post(config["comfy_url"] + "/queue", json={"clear": True}, timeout=10))
    check_response(requests.post(config["comfy_url"] + "/interrupt", json={}, timeout=10))
    print("Queue cleared; interruption requested (all jobs on this server).")


def free_memory(config=None):
    config = config if config is not None else load_config()
    queue = check_response(requests.get(config["comfy_url"] + "/queue", timeout=10)).json()
    if queue["queue_running"] or queue["queue_pending"]:
        raise RuntimeError("ComfyUI is busy. Wait for the queue to finish or use stop.")
    if config.get("free_comfy_memory", True):
        check_response(requests.post(config["comfy_url"] + "/free",
                                     json={"unload_models": True, "free_memory": True}, timeout=30))
        print("ComfyUI memory release requested (asynchronous).")
