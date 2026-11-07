"""Execute native-loop and sampler fan-out examples on an isolated core server."""

import argparse
import asyncio
import copy
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
import aiohttp


def request(base, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(error.read().decode()) from error


def execute(base, graph):
    queued = request(base, "/prompt", {"prompt": graph, "client_id": "bubba-integration"})
    prompt_id = queued["prompt_id"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        history = request(base, "/history/" + prompt_id)
        if prompt_id in history:
            result = history[prompt_id]
            assert result["status"]["status_str"] == "success", result["status"]
            return result
        time.sleep(0.2)
    raise TimeoutError(f"Prompt {prompt_id} did not finish within 60 seconds")


async def check_cancel(base, graph):
    graph = copy.deepcopy(graph)
    graph["1"]["inputs"]["mode.max_iteration"] = 142
    graph["1"]["inputs"]["cache_iterations"] = False
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(base.replace("http", "ws", 1) + "/ws?clientId=bubba-integration") as ws:
            queued = request(base, "/prompt", {"prompt": graph, "client_id": "bubba-integration"})
            prompt_id = queued["prompt_id"]
            interrupted = False
            saw_execution = False
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                message = await ws.receive(timeout=30)
                if message.type != aiohttp.WSMsgType.TEXT:
                    continue
                event = json.loads(message.data)
                if event.get("data", {}).get("prompt_id") != prompt_id:
                    continue
                if event["type"] == "executing" and not interrupted:
                    saw_execution = True
                    # Target this test's job only, never another queued/running workflow.
                    async with session.post(base + "/interrupt", json={"prompt_id": prompt_id}) as response:
                        assert response.status == 200
                    interrupted = True
                if event["type"] == "execution_interrupted":
                    assert saw_execution
                    print("PASS native loop execution events and targeted cancellation")
                    return
                if event["type"] in {"execution_success", "execution_error"}:
                    raise AssertionError(event)
            raise TimeoutError("Native loop cancellation did not complete")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8190")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    fanout = json.loads((root / "examples" / "sampler_fanout.api.json").read_text())
    result = execute(args.url, fanout)
    for node_id, expected in zip(("3", "4", "5", "6", "7"), ("24", "6.5", "euler", "simple", "0.75")):
        assert result["outputs"][node_id]["text"] == [expected], result["outputs"]
    print("PASS sampler fan-out: linked INT/FLOAT/COMBO controls preserve all five values")
    for name in ("native_seed_sweep", "native_pixel_iterations"):
        graph = json.loads((root / "examples" / f"{name}.api.json").read_text())
        result = execute(args.url, graph)
        if name == "native_seed_sweep":
            assert result["outputs"]["4"]["text"] == ["Seed: 42", "Seed: 43", "Seed: 44"], result["outputs"]
        else:
            assert len(result["outputs"]["6"]["images"]) == 3, result["outputs"]
        print(f"PASS {name}: native loop execution and accumulation")
    seed_graph = json.loads((root / "examples" / "native_seed_sweep.api.json").read_text())
    seed_graph["1"]["inputs"]["cache_iterations"] = True
    first = execute(args.url, seed_graph)
    second = execute(args.url, seed_graph)
    assert first["outputs"] == second["outputs"]
    assert second["outputs"]["4"]["text"] == ["Seed: 42", "Seed: 43", "Seed: 44"]
    print("PASS repeated native loop with iteration cache enabled")
    asyncio.run(check_cancel(args.url, seed_graph))


if __name__ == "__main__":
    main()
