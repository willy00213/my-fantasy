import os
import json
import requests
from datetime import datetime, timezone, timedelta

CLIENT_ID = os.environ["YAHOO_CLIENT_ID"]
CLIENT_SECRET = os.environ["YAHOO_CLIENT_SECRET"]
REFRESH_TOKEN = os.environ["YAHOO_REFRESH_TOKEN"]
LEAGUE_ID = os.environ["LEAGUE_ID"]
MY_TEAM_ID = str(os.environ["MY_TEAM_ID"])

# Yahoo NBA 9-Cat 標準數據 ID 對照表
STAT_MAP = {
    "5": "FG%", "8": "FT%", "10": "3PTM",
    "12": "PTS", "15": "REB", "16": "AST",
    "17": "ST", "18": "BLK", "19": "TO"
}

def get_access_token():
    res = requests.post(
        "https://api.login.yahoo.com/oauth2/get_token",
        auth=(CLIENT_ID, CLIENT_SECRET),
        data={"grant_type": "refresh_token", "refresh_token": REFRESH_TOKEN}
    )
    res.raise_for_status()
    return res.json()["access_token"]

def parse_team(team_node):
    info_list = team_node["team"][0]
    stats_list = team_node["team"][1]["team_stats"]["stats"]
    t_id, t_name = "", "Unknown"
    for item in info_list:
        if isinstance(item, dict):
            if "team_id" in item:
                t_id = str(item["team_id"])
            if "name" in item:
                t_name = item["name"]
    stats = {}
    for s in stats_list:
        sid = str(s["stat"]["stat_id"])
        if sid in STAT_MAP:
            stats[STAT_MAP[sid]] = s["stat"]["value"]
    return {"id": t_id, "name": t_name, "stats": stats}

def main():
    token = get_access_token()
    headers = {"Authorization": f"Bearer {token}"}
    base_url = f"https://fantasysports.yahooapis.com/fantasy/v2/league/nba.l.{LEAGUE_ID}"

    # 1. 抓取本週對戰 (Scoreboard)
    sb_res = requests.get(f"{base_url}/scoreboard?format=json", headers=headers)
    if sb_res.status_code != 200:
        print("Yahoo 詳細錯誤內容：", sb_res.text)
    sb_res.raise_for_status()
    sb_data = sb_res.json()["fantasy_content"]["league"][1]["scoreboard"]
    week = sb_data.get("week", "?")
    matchups = sb_data["0"]["matchups"]

    my_matchup = None
    for k, v in matchups.items():
        if k == "count":
            continue
        teams_node = v["matchup"]["0"]["teams"]
        t1 = parse_team(teams_node["0"])
        t2 = parse_team(teams_node["1"])
        if t1["id"] == MY_TEAM_ID:
            my_matchup = {"week": week, "me": t1, "opp": t2}
            break
        elif t2["id"] == MY_TEAM_ID:
            my_matchup = {"week": week, "me": t2, "opp": t1}
            break

    # 2. 抓取聯盟前 15 名可用球員 (Free Agents / Waivers，依本季實際排名排序)
    fa_res = requests.get(f"{base_url}/players;status=A;sort=AR;count=15?format=json", headers=headers)
    fa_res.raise_for_status()
    players_node = fa_res.json()["fantasy_content"]["league"][1]["players"]

    waiver_targets = []
    for k, v in players_node.items():
        if k == "count":
            continue
        p_info = v["player"][0]
        p_name, p_team, p_pos, p_status = "", "", "", "健康"
        for item in p_info:
            if isinstance(item, dict):
                if "name" in item:
                    p_name = item["name"]["full"]
                if "editorial_team_abbr" in item:
                    p_team = item["editorial_team_abbr"]
                if "display_position" in item:
                    p_pos = item["display_position"]
                if "status" in item:
                    p_status = item["status"]
        waiver_targets.append({
            "name": p_name, "team": p_team, "pos": p_pos, "status": p_status
        })

    # 3. 輸出台灣時間更新紀錄與數據
    tw_time = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M (台北時間)")
    output = {
        "updated_at": tw_time,
        "matchup": my_matchup,
        "waiver_targets": waiver_targets
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print("data.json 更新成功！")

if __name__ == "__main__":
    main()
