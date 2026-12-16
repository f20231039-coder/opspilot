"""Week 0 smoke test: which models can this machine's keys actually use?

    uv run python scripts/llm_smoke.py            # list models, call the configured roles
    uv run python scripts/llm_smoke.py --probe    # also try candidate Gemini ids (free-tier check)

Prints model names, latency and token usage only; never prints keys.
"""

import argparse
import os
import time

from dotenv import load_dotenv

from opspilot.common import llm
from opspilot.common.config import get_settings

PROBE = ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite",
         "gemini-3.1-flash-lite", "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-flash-latest",
         "gemini-flash-lite-latest", "gemma-4-31b-it"]


def list_gemini() -> list[str]:
    from google import genai

    client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    return sorted(m.name.removeprefix("models/") for m in client.models.list()
                  if "generateContent" in (m.supported_actions or []))


def list_bedrock(region: str) -> list[str]:
    import boto3

    out = boto3.client("bedrock", region_name=region).list_foundation_models(
        byOutputModality="TEXT", byInferenceType="ON_DEMAND")["modelSummaries"]
    return sorted(m["modelId"] for m in out)


def call(model_id: str) -> str:
    from langchain.chat_models import init_chat_model

    started = time.time()
    try:
        msg = init_chat_model(model_id, temperature=0, max_retries=0, timeout=30).invoke("Reply with exactly: ok")
    except Exception as exc:  # noqa: BLE001 - report any provider error as a line
        text = str(exc).replace("\n", " ")
        return f"FAIL {type(exc).__name__}: {text[:140]}"
    usage = msg.usage_metadata or {}
    return f"ok {time.time() - started:.1f}s in={usage.get('input_tokens')} out={usage.get('output_tokens')}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", action="store_true", help="try candidate Gemini models")
    args = parser.parse_args()
    load_dotenv()
    settings = get_settings()
    if os.environ.get("GOOGLE_API_KEY"):
        print(f"Gemini: {len(list_gemini())} chat models listed")
    if os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get("AWS_REGION"):
        try:
            print(f"Bedrock {os.environ['AWS_REGION']}: {len(list_bedrock(os.environ['AWS_REGION']))} models listed")
        except Exception as exc:  # noqa: BLE001
            print(f"Bedrock listing failed: {type(exc).__name__}")
    for role in ("small", "strong", "fallback", "judge"):
        model_id = getattr(settings.models, role)
        print(f"{role:9s} {model_id or '-':45s} {call(model_id) if model_id else 'not configured'}")
    if args.probe:
        for name in PROBE:
            print(f"probe     {'google_genai:' + name:45s} {call('google_genai:' + name)}")
            time.sleep(2)
    _ = llm  # roles above use the same ids get_chat_model would build


if __name__ == "__main__":
    main()
