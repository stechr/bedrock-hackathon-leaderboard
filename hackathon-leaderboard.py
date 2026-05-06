#!/usr/bin/env python3
"""Hackathon Leaderboard — near-real-time Bedrock cost tracking via CloudWatch.

Uses CloudWatch metrics (InputTokenCount, OutputTokenCount) × model pricing.
~5 minute data delay — much better than Cost Explorer's 24h.

Usage:
  python hackathon-leaderboard.py --region us-east-1 --start 2026-05-06
  python hackathon-leaderboard.py --region eu-central-1 --start 2026-05-06 --interval 30 --port 8080

Open http://localhost:8080
"""

import argparse
import json
import threading
import time
from datetime import datetime, timezone
from http.server import HTTPServer, SimpleHTTPRequestHandler
import boto3

# === CONFIGURATION: loaded from config.json ===
import os
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
with open(CONFIG_PATH) as f:
    _config = json.load(f)

TEAM_ACCOUNTS = _config["team_accounts"]
DEFAULT_PRICING = _config["default_pricing"]
REGION_PRICING = _config["region_pricing"]
# ===============================================

latest_data = {"teams": [], "totals": {}, "last_updated": "never", "period": {}}
model_pricing = {}  # populated at startup: {region: {model_id: {input, output}}}


def get_bedrock_cost(profile, regions, start_time, end_time):
    """Query CloudWatch for Bedrock token usage across all regions and calculate cost."""
    total_cost = 0.0
    model_breakdown = {}
    total_invocations = 0

    for region in regions:
        pricing = model_pricing.get(region, model_pricing.get("us-east-1", {}))
        session = boto3.Session(profile_name=profile)
        cw = session.client("cloudwatch", region_name=region)

        metrics = cw.list_metrics(Namespace="AWS/Bedrock", MetricName="InputTokenCount")
        models = set()
        for m in metrics.get("Metrics", []):
            for dim in m.get("Dimensions", []):
                if dim["Name"] == "ModelId":
                    models.add(dim["Value"])

        for model_id in models:
            p = pricing.get(model_id, DEFAULT_PRICING)
            dimensions = [{"Name": "ModelId", "Value": model_id}]

            resp = cw.get_metric_statistics(
                Namespace="AWS/Bedrock", MetricName="InputTokenCount",
                Dimensions=dimensions, StartTime=start_time, EndTime=end_time,
                Period=86400, Statistics=["Sum"],
            )
            input_tokens = sum(dp["Sum"] for dp in resp.get("Datapoints", []))

            resp = cw.get_metric_statistics(
                Namespace="AWS/Bedrock", MetricName="OutputTokenCount",
                Dimensions=dimensions, StartTime=start_time, EndTime=end_time,
                Period=86400, Statistics=["Sum"],
            )
            output_tokens = sum(dp["Sum"] for dp in resp.get("Datapoints", []))

            cost = (input_tokens / 1000 * p["input"]) + (output_tokens / 1000 * p["output"])
            total_cost += cost

            if input_tokens > 0 or output_tokens > 0:
                key = f"{model_id} ({region})"
                model_breakdown[key] = {
                    "input_tokens": int(input_tokens),
                    "output_tokens": int(output_tokens),
                    "cost_usd": round(cost, 4),
                }

        resp = cw.get_metric_statistics(
            Namespace="AWS/Bedrock", MetricName="Invocations",
            StartTime=start_time, EndTime=end_time,
            Period=86400, Statistics=["Sum"], Dimensions=[],
        )
        total_invocations += int(sum(dp["Sum"] for dp in resp.get("Datapoints", [])))

    return {
        "bedrock_usd": round(total_cost, 4),
        "invocations": total_invocations,
        "models": model_breakdown,
    }


def poll_costs(start_str, interval, regions):
    global latest_data

    while True:
        start_time = datetime.strptime(start_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end_time = datetime.now(timezone.utc)
        results = []

        for account_id, info in TEAM_ACCOUNTS.items():
            try:
                costs = get_bedrock_cost(info["profile"], regions, start_time, end_time)
            except Exception as e:
                costs = {"bedrock_usd": 0, "invocations": 0, "models": {}, "error": str(e)}
            results.append({"account_id": account_id, "team": info["name"], **costs})

        results.sort(key=lambda r: r["bedrock_usd"], reverse=True)
        grand_total = sum(r["bedrock_usd"] for r in results)
        total_invocations = sum(r["invocations"] for r in results)

        latest_data = {
            "teams": results,
            "totals": {"bedrock_usd": round(grand_total, 4), "invocations": total_invocations},
            "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "period": {"start": start_str, "end": end_time.strftime("%Y-%m-%d %H:%M")},
            "region": ", ".join(regions),
        }
        print(f"[{latest_data['last_updated']}] Refreshed — bedrock: ${grand_total:.4f}, invocations: {total_invocations}")
        time.sleep(interval)


DASHBOARD_HTML = """<!DOCTYPE html>
<html><head>
<meta charset="utf-8">
<title>Hackathon Leaderboard</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #0f172a; color: #e2e8f0; min-height: 100vh; padding: 2rem; }
  h1 { text-align: center; font-size: 2.5rem; margin-bottom: 0.5rem; background: linear-gradient(135deg, #f59e0b, #ef4444); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .subtitle { text-align: center; color: #64748b; margin-bottom: 2rem; font-size: 0.9rem; }
  .totals { display: flex; justify-content: center; gap: 2rem; margin-bottom: 2rem; }
  .total-card { background: #1e293b; border-radius: 12px; padding: 1.2rem 2rem; text-align: center; }
  .total-card .label { font-size: 0.8rem; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.05em; }
  .total-card .value { font-size: 2rem; font-weight: 700; color: #f59e0b; }
  table { width: 100%; max-width: 1000px; margin: 0 auto; border-collapse: collapse; }
  th { padding: 0.8rem 1rem; text-align: left; color: #94a3b8; font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.05em; border-bottom: 1px solid #334155; }
  td { padding: 1rem; border-bottom: 1px solid #1e293b; }
  tr:hover td { background: #1e293b; }
  .rank { font-size: 1.5rem; font-weight: 700; width: 3rem; text-align: center; }
  .rank-1 { color: #f59e0b; }
  .rank-2 { color: #94a3b8; }
  .rank-3 { color: #b45309; }
  .team-name { font-weight: 600; font-size: 1.1rem; }
  .cost { font-family: 'JetBrains Mono', monospace; font-size: 1.1rem; }
  .invocations { font-family: 'JetBrains Mono', monospace; color: #94a3b8; }
  .bar-cell { width: 30%; }
  .bar { height: 24px; border-radius: 4px; background: linear-gradient(90deg, #f59e0b, #ef4444); transition: width 0.5s ease; }
  .models { font-size: 0.7rem; color: #64748b; margin-top: 4px; }
  .footer { text-align: center; margin-top: 2rem; color: #475569; font-size: 0.8rem; }
  .live-dot { display: inline-block; width: 8px; height: 8px; background: #22c55e; border-radius: 50%; margin-right: 6px; animation: pulse 2s infinite; }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.3; } }
</style>
</head><body>
<h1>🏆 Hackathon Leaderboard</h1>
<div class="subtitle"><span class="live-dot"></span>Near real-time Bedrock costs (~5 min delay) • Auto-refreshes every 10s</div>
<div class="totals">
  <div class="total-card"><div class="label">Total Bedrock Spend</div><div class="value" id="grand-total">$0.00</div></div>
  <div class="total-card"><div class="label">Total Invocations</div><div class="value" id="grand-invocations">0</div></div>
</div>
<table>
  <thead><tr><th>Rank</th><th>Team</th><th>Bedrock Cost</th><th>Invocations</th><th>Region(s)</th><th>Models</th><th>Usage</th></tr></thead>
  <tbody id="leaderboard"></tbody>
</table>
<div class="footer">Last updated: <span id="updated">never</span> • Region: <span id="region"></span> • Period: <span id="period"></span></div>
<script>
async function refresh() {
  try {
    const resp = await fetch('/api/costs');
    const data = await resp.json();
    document.getElementById('grand-total').textContent = '$' + data.totals.bedrock_usd.toFixed(2);
    document.getElementById('grand-invocations').textContent = data.totals.invocations.toLocaleString();
    document.getElementById('updated').textContent = data.last_updated;
    document.getElementById('region').textContent = data.region || '';
    document.getElementById('period').textContent = data.period.start + ' → ' + data.period.end;
    const maxCost = Math.max(...data.teams.map(t => t.bedrock_usd), 0.001);
    const tbody = document.getElementById('leaderboard');
    tbody.innerHTML = data.teams.map((t, i) => {
      const rankClass = i < 3 ? ' rank-' + (i+1) : '';
      const trophy = i === 0 ? ' 🥇' : i === 1 ? ' 🥈' : i === 2 ? ' 🥉' : '';
      const barWidth = (t.bedrock_usd / maxCost * 100).toFixed(1);
      const models = [...new Set(Object.keys(t.models || {}).map(m => m.replace(/\s*\([^)]+\)/, '').split('.').pop().split(':')[0]))].join(', ');
      const regions = [...new Set(Object.keys(t.models || {}).map(m => { const p = m.match(/\(([^)]+)\)/); return p ? p[1] : ''; }).filter(Boolean))].join(', ');
      return `<tr>
        <td class="rank${rankClass}">${i+1}</td>
        <td class="team-name">${t.team}${trophy}</td>
        <td class="cost">$${t.bedrock_usd.toFixed(4)}</td>
        <td class="invocations">${t.invocations.toLocaleString()}</td>
        <td class="models">${regions || '—'}</td>
        <td class="models">${models || '—'}</td>
        <td class="bar-cell"><div class="bar" style="width:${barWidth}%"></div></td>
      </tr>`;
    }).join('');
  } catch(e) { console.error(e); }
}
refresh();
setInterval(refresh, 10000);
</script>
</body></html>"""


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/costs":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps(latest_data).encode())
        elif self.path == "/" or self.path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(DASHBOARD_HTML.encode())
        else:
            self.send_error(404)

    def log_message(self, format, *args):
        pass


def main():
    global model_pricing

    parser = argparse.ArgumentParser(description="Hackathon Leaderboard — Bedrock cost tracking")
    parser.add_argument("--regions", nargs="+", required=True, help="AWS regions to scan (e.g. us-east-1 eu-central-1)")
    parser.add_argument("--port", type=int, default=8080, help="HTTP server port (default: 8080)")
    parser.add_argument("--interval", type=int, default=60, help="Poll interval in seconds (default: 60)")
    parser.add_argument("--start", default=datetime.now().strftime("%Y-%m-%d"), help="Hackathon start date YYYY-MM-DD (default: today)")
    args = parser.parse_args()

    # Build pricing lookup: region -> {model_id -> pricing}
    for region in args.regions:
        if region in REGION_PRICING:
            model_pricing[region] = REGION_PRICING[region]
        else:
            print(f"⚠️  No pricing table for region '{region}'. Using us-east-1 pricing as fallback.")
            model_pricing[region] = REGION_PRICING["us-east-1"]

    t = threading.Thread(target=poll_costs, args=(args.start, args.interval, args.regions), daemon=True)
    t.start()

    server = HTTPServer(("0.0.0.0", args.port), Handler)
    print(f"\n🏆 Hackathon Leaderboard running at http://localhost:{args.port}")
    print(f"   Regions: {', '.join(args.regions)}")
    print(f"   Polling CloudWatch every {args.interval}s | Start: {args.start}")
    print(f"   Teams: {len(TEAM_ACCOUNTS)}")
    print(f"   Data source: CloudWatch Bedrock metrics (~5 min delay)")
    print(f"   Press Ctrl+C to stop\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutdown.")


if __name__ == "__main__":
    main()
