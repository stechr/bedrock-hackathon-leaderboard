# Hackathon Leaderboard

A self-contained Python script that provides a **near-real-time Bedrock cost leaderboard** for hackathon teams, each with their own AWS account.

![Hackathon Leaderboard Screenshot](screenshot.png)

## How it works

The script polls **CloudWatch Bedrock metrics** (`InputTokenCount`, `OutputTokenCount`) from each team's AWS account, calculates costs using per-model pricing, and serves a live-updating dashboard on a local HTTP server.

**Data delay: ~5 minutes** (much better than Cost Explorer's 24h delay).

## Setup

### 1. Install dependencies

```bash
pip install boto3
```

### 2. Configure team accounts

Edit `config.json` and fill in the `team_accounts` section with each team's AWS account ID, display name, and AWS CLI profile name.

### 3. Generate pricing configuration

Run the setup script to auto-detect available Bedrock models and populate pricing in `config.json`:

```bash
python3 setup-pricing.py --regions us-east-1 eu-central-1 us-west-2
```

This queries each region for available on-demand text models and writes their per-1K-token pricing into `config.json`. Re-run this if new models become available.

> **Note:** The script uses heuristic pricing based on known model families. Verify against https://aws.amazon.com/bedrock/pricing/ if exact numbers are critical.

### 4. Run the leaderboard

```bash
python3 hackathon-leaderboard.py --regions us-east-1 eu-central-1 us-west-2 --start 2026-05-06
```

## Prerequisites

### Local machine

- Python 3.8+
- `boto3` installed (`pip install boto3`)
- AWS CLI configured with profiles for each team account (see Configuration below)

### AWS accounts (each team account)

- **No special setup required** — CloudWatch Bedrock metrics are automatically published when Bedrock is used
- The credentials/profile used must have these IAM permissions:
  - `cloudwatch:ListMetrics`
  - `cloudwatch:GetMetricStatistics`

Example minimal IAM policy:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "cloudwatch:ListMetrics",
        "cloudwatch:GetMetricStatistics",
        "bedrock:ListFoundationModels"
      ],
      "Resource": "*"
    }
  ]
}
```

### Access options

You can configure access to each team's account via:

1. **AWS SSO profiles** — run `aws sso login --profile <team-profile>` for each
2. **IAM roles with credential_process** (e.g., Isengard)
3. **Assume-role** — create a role in each account trusting a central account

## Configuration

Edit the `TEAM_ACCOUNTS` dictionary at the top of `hackathon-leaderboard.py`:

```python
TEAM_ACCOUNTS = {
    "111111111111": {"name": "Team Alpha", "profile": "team-alpha"},
    "222222222222": {"name": "Team Beta", "profile": "team-beta"},
    # ... add all team accounts
}
```

Each entry maps an **AWS account ID** to:
- `name`: Display name for the leaderboard
- `profile`: AWS CLI profile name configured in `~/.aws/config`

## Usage

```bash
# Basic usage (polls every 60s, uses today as start date)
python hackathon-leaderboard.py --region us-east-1

# Custom settings
python hackathon-leaderboard.py --region eu-central-1 --start 2026-05-06 --interval 30 --port 8080
```

Then open http://localhost:8080 in your browser.

### Arguments

| Argument | Default | Description |
|----------|---------|-------------|
| `--region` | *required* | AWS region where Bedrock is used |
| `--port` | 8080 | HTTP server port |
| `--interval` | 60 | Poll interval in seconds |
| `--start` | today | Hackathon start date (YYYY-MM-DD) |

## Testing

### Generate test invocations

The `generate-invocations.py` script creates Bedrock API calls across all configured regions and models to verify the leaderboard is working correctly.

```bash
python3 generate-invocations.py --profile team-alpha --numberinvocations 100
```

This distributes invocations round-robin across all regions defined in `config.json`, using region-appropriate model IDs.

> ⚠️ **DISCLAIMER:** This script makes **real Amazon Bedrock API calls** that **generate real costs** in the associated AWS accounts. Use it only for testing purposes and be aware of the charges incurred. Even with short prompts and `maxTokens=20`, each invocation consumes tokens that are billed at on-demand rates. 100 invocations across the default models will cost approximately $0.05–$0.50 depending on the model mix.

## Limitations

1. **Pricing is region-specific**: The `REGION_PRICING` dictionary at the top of the script contains pre-populated pricing for `us-east-1`, `eu-central-1`, and `us-west-2`. If your hackathon uses a different region, add the pricing or it will fall back to `us-east-1` prices with a warning.

2. **Only Bedrock costs are tracked**: The leaderboard tracks Amazon Bedrock token usage only. Other AWS service costs (Lambda, S3, etc.) are not included.

3. **New models need manual pricing updates**: If teams use a model not in the `MODEL_PRICING` dict for the selected region, it falls back to `DEFAULT_PRICING` (currently set to Claude Sonnet pricing). Update the dict if you know which models teams will use.

4. **CloudWatch metric delay**: Metrics appear in CloudWatch ~5 minutes after API calls. This is much better than Cost Explorer (12-24h) but not truly real-time.

5. **Poll interval vs. API costs**: CloudWatch `GetMetricStatistics` API calls are free for the first 1M requests/month, then $0.01 per 1,000 requests. With 7 teams and 60s interval, you'll make ~10K requests/day — well within free tier.

6. **SSO tokens expire**: If using AWS SSO, tokens expire after a few hours. Re-run `aws sso login --profile <name>` to refresh. The script handles expired tokens gracefully (shows $0 with an error for that team).

## Adding a new region

To add pricing for a new region, either re-run `setup-pricing.py` with the new region included, or manually add an entry in `config.json` under `region_pricing`.

Check current pricing at: https://aws.amazon.com/bedrock/pricing/

---

Built with [Amazon Kiro](https://kiro.dev) 🤖
