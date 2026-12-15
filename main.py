import os
import json
import requests
from datetime import datetime, timezone, timedelta

CLIENT_ID = os.environ["YAHOO_CLIENT_ID"]
CLIENT_SECRET = os.environ["YAHOO_CLIENT_SECRET"]
REFRESH_TOKEN = os.environ["YAHOO_REFRESH_TOKEN"]
LEAGUE_ID = os.environ["LEAGUE_ID"]
MY_TEAM_ID = str(os.environ["MY_TEAM_ID"])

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
    # Yahoo 回傳的 team 陣列順序不固定（team_stats / team_points 可能互換位置），
    # 所以用找的，不用固定索引，避免權限通了之後又卡 KeyError。
    parts = team_node["team"]
    info_list = next((p for p in parts if isinstance(p, list)), [])
    stats_list = []
    for part in parts:
        if isinstance(part, dict) and "team_stats" in part:
            stats_list = part["team_stats"].get("stats", [])
            break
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

    # 1. 抓取本週對戰 (含詳細錯誤印出)
    # 診斷：列出這個 Token 能看到的聯盟
    diag = requests.get(
        "https://fantasysports.yahooapis.com/fantasy/v2/users;use_login=1/games;game_keys=nba/leagues?format=json",
        headers=headers,
    )
    print("診斷 users/leagues 狀態：", diag.status_code)
    print("診斷 users/leagues 內容：", diag.text[:2000])

    sb_res = requests.get(f"{base_url}/scoreboard?format=json", headers=headers)
    if sb_res.status_code != 200:
        print("Yahoo 詳細錯誤內容：", sb_res.text)
    sb_res.raise_for_status()

    sb_data = sb_res.json()["fantasy_content"]["league"][1]["scoreboard"]
    week = sb_data.get("week", "?")
    matchups = sb_data["0"]["matchups"]

    my_matchup = None
    seen_team_ids = []
    for k, v in matchups.items():
        if k == "count":
            continue
        teams_node = v["matchup"]["0"]["teams"]
        t1 = parse_team(teams_node["0"])
        t2 = parse_team(teams_node["1"])
        seen_team_ids += [t1["id"], t2["id"]]
        if t1["id"] == MY_TEAM_ID:
            my_matchup = {"week": week, "me": t1, "opp": t2}
            break
        elif t2["id"] == MY_TEAM_ID:
            my_matchup = {"week": week, "me": t2, "opp": t1}
            break
    if my_matchup is None:
        # 多半是 MY_TEAM_ID secret 填錯格式（例如填了完整 team_key），
        # 印出聯盟裡實際的 team_id 方便對照，不含任何密鑰。
        print(f"找不到 MY_TEAM_ID={MY_TEAM_ID} 的對戰，聯盟 team_id 有：{seen_team_ids}")

    # 2. 抓取聯盟前 15 名可用球員
    fa_res = requests.get(f"{base_url}/players;status=A;sort=AR;count=15?format=json", headers=headers)
    if fa_res.status_code != 200:
        print("Yahoo 詳細錯誤內容（自由球員）：", fa_res.text)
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

    # 3. 輸出 JSON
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
