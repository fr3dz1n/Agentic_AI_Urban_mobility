#!/usr/bin/env python3
"""Check that the local Ollama server can run gemma4:e2b."""

import json
import time
import urllib.error
import urllib.request


OLLAMA_URL = "http://localhost:11434"
MODEL = "gemma4:e2b"


def post_json(endpoint, payload, timeout=600):
    request = urllib.request.Request(
        f"{OLLAMA_URL}{endpoint}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def main():
    print(f"Checking Ollama at {OLLAMA_URL}...")
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5) as response:
            installed_models = json.load(response).get("models", [])
    except (urllib.error.URLError, TimeoutError) as error:
        print("Could not reach Ollama. Start the Ollama app and try again.")
        print(f"Details: {error}")
        return 1

    if not any(model.get("name") == MODEL for model in installed_models):
        print(f"{MODEL} is not downloaded yet.")
        print(f"Download it first with: ollama pull {MODEL}")
        return 1

    print(f"Found {MODEL}. Sending a short test prompt; first startup may take a while...")
    started = time.monotonic()
    try:
        result = post_json(
            "/api/generate",
            {
                "model": MODEL,
                "prompt": "In one short sentence, say hello and confirm you are running.",
                "stream": False,
                "think": False,
                "options": {"num_predict": 80},
            },
        )
    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        print(f"Ollama returned an error (HTTP {error.code}): {details}")
        return 1
    except (urllib.error.URLError, TimeoutError) as error:
        print(f"The request to {MODEL} failed: {error}")
        return 1

    elapsed = time.monotonic() - started
    answer = result.get("response", "").strip()
    if not answer:
        print("Ollama responded, but did not return any generated text.")
        return 1

    print(f"\nSuccess: {MODEL} ran on this Mac.")
    print(f"Time: {elapsed:.1f} seconds")
    print(f"Model reply: {answer}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
