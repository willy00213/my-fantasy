import base64
import json
import os
from datetime import datetime, timezone

import requests

CLIENT_ID = os.environ["YAHOO_CLIENT_ID"]
CLIENT_SECRET = os.environ["YAHOO_CLIENT_SECRET"]
REFRESH_TOKEN = os.environ["YAHOO_REFRESH_TOKEN"]
LEAGUE_ID = os.environ["LEAGUE_ID"]
MY_TEAM_ID = os.environ.get("MY_TEAM_ID", "")

LEAGUE_KEY = f"nba.l.{LEAGUE_ID}"


def refresh_access_token() -> str:
    basic = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    resp = requests.post(
        "https://api.login.yahoo.com/oauth2/get_token",
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={
            "grant_type": "refresh_token",
            "redirect_uri": "oob",
            "refresh_token": REFRESH_TOKEN,
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def yahoo_get(token: str, path: str) -> dict:
    resp = requests.get(
        f"https://fantasysports.yahooapis.com/fantasy/v2/{path}",
        headers={"Authorization": f"Bearer {token}"},
        params={"format": "json"},
        timeout=30,
    )
    if not resp.ok:
        print(f"Yahoo API {resp.status_code} for {path}: {resp.text[:500]}")
    resp.raise_for_status()
    return resp.json()


def flatten(value):
    if isinstance(value, list):
        merged = {}
        for item in value:
            if isinstance(item, dict):
                merged.update(flatten(item))
        return merged
    return value if isinstance(value, dict) else {}


def parse_team(raw_team):
    team = flatten(raw_team[0]) if isinstance(raw_team, list) else {}
    stats = {}
    team_stats = flatten(raw_team[1] if len(raw_team) > 1 else {}).get("team_stats", {})
    for entry in team_stats.get("stats", []):
        stat = entry.get("stat", {})
        stats[str(stat.get("stat_id"))] = stat.get("value")
    return {
        "team_id": str(team.get("team_id", "")),
        "name": team.get("name", ""),
        "is_my_team": str(team.get("team_id", "")) == MY_TEAM_ID,
        "stats": stats,
    }


def parse_scoreboard(data: dict):
    league = flatten(data["fantasy_content"]["league"][0])
    scoreboard = flatten(data["fantasy_content"]["league"][1]).get("scoreboard", {})
    matchups = []
    raw = scoreboard.get("0", {}).get("matchups", {})
    for key, value in raw.items():
        if key == "count":
            continue
        matchup = value.get("matchup", {})
        teams = matchup.get("0", {}).get("teams", {})
        parsed = [parse_team(teams[k]["team"]) for k in teams if k != "count"]
        matchups.append({"week": matchup.get("week"), "teams": parsed})
    return {"league_name": league.get("name", ""), "matchups": matchups}


def parse_free_agents(data: dict):
    players = flatten(data["fantasy_content"]["league"][1]).get("players", {})
    result = []
    for key, value in players.items():
        if key == "count":
            continue
        player = flatten(value["player"][0])
        name = flatten(player.get("name", {})).get("full", "")
        result.append({
            "player_id": str(player.get("player_id", "")),
            "name": name,
            "position": player.get("display_position", ""),
            "team": player.get("editorial_team_abbr", ""),
            "status": player.get("status", ""),
        })
    return result[:15]


def main():
    token = refresh_access_token()
    scoreboard = yahoo_get(token, f"league/{LEAGUE_KEY}/scoreboard")
    free_agents = yahoo_get(
        token, f"league/{LEAGUE_KEY}/players;status=FA;sort=AR;count=15"
    )
    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scoreboard": parse_scoreboard(scoreboard),
        "free_agents": parse_free_agents(free_agents),
    }
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print("data.json updated")


if __name__ == "__main__":
    main()
