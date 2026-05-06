#!/usr/bin/env python3
"""Generate Bedrock invocations across 5 models and all configured regions."""

import argparse
import boto3
import json
import os
import random

parser = argparse.ArgumentParser(description="Generate Bedrock invocations")
parser.add_argument("--profile", required=True, help="AWS profile name")
parser.add_argument("--numberinvocations", type=int, default=100, help="Total invocations (default: 100)")
args = parser.parse_args()

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
with open(CONFIG_PATH) as f:
    config = json.load(f)

REGIONS = list(config["region_pricing"].keys())

MODELS_BY_REGION = {
    "us-east-1": [
        "us.anthropic.claude-sonnet-4-6",
        "us.anthropic.claude-haiku-4-5-20251001-v1:0",
        "us.anthropic.claude-opus-4-7",
        "amazon.nova-pro-v1:0",
        "amazon.nova-lite-v1:0",
    ],
    "eu-central-1": [
        "eu.anthropic.claude-sonnet-4-6",
        "eu.anthropic.claude-haiku-4-5-20251001-v1:0",
        "amazon.nova-pro-v1:0",
        "amazon.nova-lite-v1:0",
    ],
    "us-west-2": [
        "us.anthropic.claude-sonnet-4-6",
        "us.anthropic.claude-haiku-4-5-20251001-v1:0",
        "us.anthropic.claude-opus-4-7",
        "amazon.nova-pro-v1:0",
        "amazon.nova-lite-v1:0",
    ],
}

PROMPTS = [
    "What is 2+2?",
    "Say hello in German.",
    "Name a color.",
    "What is the capital of France?",
    "Count to 3.",
]

SESSION = boto3.Session(profile_name=args.profile)
TOTAL = args.numberinvocations

for i in range(TOTAL):
    region = REGIONS[i % len(REGIONS)]
    models = MODELS_BY_REGION.get(region, MODELS_BY_REGION["us-east-1"])
    model_id = models[i % len(models)]
    prompt = random.choice(PROMPTS)

    client = SESSION.client("bedrock-runtime", region_name=region)

    try:
        resp = client.converse(
            modelId=model_id,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": 20},
        )
        output = resp["output"]["message"]["content"][0]["text"]
        print(f"[{i+1}/{TOTAL}] {region:14s} {model_id[:35]:35s} → {output[:40]}")
    except Exception as e:
        print(f"[{i+1}/{TOTAL}] {region:14s} {model_id[:35]:35s} ✗ {e}")
