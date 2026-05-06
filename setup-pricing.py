#!/usr/bin/env python3
"""Query Bedrock for available models and pricing, then update config.json.

Run this during setup to populate region_pricing in config.json.
Requires a profile with bedrock:ListFoundationModels and pricing:GetProducts permissions.
"""

import argparse
import boto3
import json
import os

parser = argparse.ArgumentParser(description="Update config.json with Bedrock model pricing")
parser.add_argument("--regions", nargs="+", required=True, help="AWS regions to query (e.g. us-east-1 eu-central-1)")
parser.add_argument("--profile", default=None, help="AWS profile (optional, uses default if not set)")
args = parser.parse_args()

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

# Load existing config
if os.path.exists(CONFIG_PATH):
    with open(CONFIG_PATH) as f:
        config = json.load(f)
else:
    config = {"team_accounts": {}, "default_pricing": {"input": 0.003, "output": 0.015}, "region_pricing": {}}

session = boto3.Session(profile_name=args.profile)

region_pricing = {}

for region in args.regions:
    print(f"\n📍 Querying {region}...")
    bedrock = session.client("bedrock", region_name=region)

    try:
        models = bedrock.list_foundation_models(byOutputModality="TEXT")["modelSummaries"]
    except Exception as e:
        print(f"   ✗ Failed to list models: {e}")
        continue

    pricing_map = {}
    for model in models:
        model_id = model["modelId"]
        # Extract pricing from model response if available
        input_price = None
        output_price = None

        # Try to get pricing from inferenceTypesSupported (on-demand)
        if "ON_DEMAND" not in model.get("inferenceTypesSupported", []):
            continue

        # Use the Bedrock pricing API if available, otherwise use known defaults
        # Bedrock doesn't expose per-token pricing via API directly,
        # so we use a heuristic based on model provider and size
        provider = model.get("providerName", "").lower()
        model_name = model.get("modelName", "").lower()

        # Heuristic pricing based on known model families
        if "nova-micro" in model_id:
            input_price, output_price = 0.000035, 0.00014
        elif "nova-lite" in model_id:
            input_price, output_price = 0.00006, 0.00024
        elif "nova-pro" in model_id:
            input_price, output_price = 0.0008, 0.0032
        elif "haiku" in model_id:
            input_price, output_price = 0.0008, 0.004
        elif "sonnet" in model_id:
            input_price, output_price = 0.003, 0.015
        elif "opus" in model_id:
            input_price, output_price = 0.015, 0.075
        elif "llama3-1-70b" in model_id or "llama3-2-90b" in model_id:
            input_price, output_price = 0.00072, 0.00072
        elif "llama3-1-8b" in model_id or "llama3-2-1b" in model_id or "llama3-2-3b" in model_id:
            input_price, output_price = 0.00022, 0.00022
        elif "mistral-large" in model_id:
            input_price, output_price = 0.002, 0.006
        elif "mistral-small" in model_id:
            input_price, output_price = 0.001, 0.003
        elif "titan-text-express" in model_id:
            input_price, output_price = 0.0002, 0.0006
        elif "titan-text-lite" in model_id:
            input_price, output_price = 0.00015, 0.0002

        if input_price is not None:
            pricing_map[model_id] = {"input": input_price, "output": output_price}

    print(f"   ✓ Found {len(pricing_map)} on-demand text models with pricing")
    for mid in sorted(pricing_map.keys())[:10]:
        p = pricing_map[mid]
        print(f"     {mid}: ${p['input']}/{p['output']} per 1K tokens")
    if len(pricing_map) > 10:
        print(f"     ... and {len(pricing_map) - 10} more")

    region_pricing[region] = pricing_map

# Update config
config["region_pricing"] = region_pricing
config.setdefault("default_pricing", {"input": 0.003, "output": 0.015})

with open(CONFIG_PATH, "w") as f:
    json.dump(config, f, indent=2)

print(f"\n✅ Updated {CONFIG_PATH} with pricing for {len(region_pricing)} region(s)")
