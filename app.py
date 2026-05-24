import json
import os
import random
import uuid
from pathlib import Path
from typing import Optional

from flask import Flask, jsonify, request, send_from_directory

BASE_DIR = Path(__file__).parent.resolve()
GAME_DATA_PATH = BASE_DIR / "data" / "game.json"
STATIC_DIR = BASE_DIR / "static"

app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")


def load_game_data():
    with open(GAME_DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


GAME_DATA = load_game_data()


ACTIVE_GAMES: dict[str, dict] = {}


def new_game_state() -> dict:
    data = GAME_DATA
    start = data["meta"]["start_room"]
    items_in_rooms = {rid: list(room.get("items", [])) for rid, room in data["rooms"].items()}
    return {
        "current_room": start,
        "inventory": [],
        "items_in_rooms": items_in_rooms,
        "visited": set(),
        "unlocked": set(),
        "ended": False,
    }


def snapshot(state: dict) -> dict:
    items_db = GAME_DATA["items"]
    return {
        "current_room": state["current_room"],
        "inventory": [items_db[i]["name"] for i in state["inventory"]],
        "room_items": [items_db[i]["name"] for i in state["items_in_rooms"].get(state["current_room"], [])],
        "ended": state["ended"],
    }


def describe_room(state: dict) -> str:
    room = GAME_DATA["rooms"][state["current_room"]]
    lines = [f"【{room['name']}】", room["description"]]

    items_here = state["items_in_rooms"].get(state["current_room"], [])
    if items_here:
        names = "、".join(GAME_DATA["items"][i]["name"] for i in items_here)
        lines.append(f"地上散落着：{names}。")
    else:
        lines.append("这里没有可见的物品。")

    exits = room.get("exits", {})
    if exits:
        dir_names = {
            "north": "北", "south": "南", "east": "东", "west": "西",
            "up": "上", "down": "下",
        }
        shown = []
        for d, v in exits.items():
            label = dir_names.get(d, d)
            if isinstance(v, dict) and v.get("locked"):
                label += "(锁)"
            shown.append(label)
        lines.append(f"可见的方向：{'、'.join(shown)}。")

    return "\n".join(lines)


def random_ambient_event(state: dict) -> Optional[str]:
    ambient = GAME_DATA.get("ambient_events", {})
    if not ambient:
        return None
    probability = float(ambient.get("probability", 0.5))
    if random.random() > probability:
        return None
    room_id = state["current_room"]
    pool = list(ambient.get("global", []))
    pool.extend(ambient.get("by_room", {}).get(room_id, []))
    if not pool:
        return None
    return random.choice(pool)


def find_item_by_name(state: dict, name: str, from_room: bool = True):
    name = name.strip().lower()
    if from_room:
        pool = state["items_in_rooms"].get(state["current_room"], [])
    else:
        pool = state["inventory"]
    for item_id in pool:
        item = GAME_DATA["items"][item_id]
        if item_id.lower() == name or item["name"] == name or name in [a.lower() for a in item.get("aliases", [])]:
            return item_id
    return None


def normalize_direction(word: str):
    w = word.strip().lower()
    for key, aliases in GAME_DATA["directions"].items():
        if w in [a.lower() for a in aliases]:
            return key
    for key, aliases in GAME_DATA["directions"].items():
        for a in aliases:
            if w.startswith(a.lower()) and w != a.lower():
                return key
    return None


def normalize_action(word: str):
    w = word.strip().lower()
    for key, aliases in GAME_DATA["vocabulary"].items():
        if w in [a.lower() for a in aliases]:
            return key
    return None


def tokenize(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []
    tokens = []
    for chunk in text.replace(",", " ").replace("，", " ").split():
        tokens.append(chunk)
    return tokens


def process_command(state: dict, raw: str) -> dict:
    tokens = tokenize(raw)
    if not tokens:
        return {"ok": False, "message": "请输入指令。", **snapshot(state), "scene": describe_room(state)}

    first = tokens[0]
    rest = tokens[1:]

    action = normalize_action(first)

    if action is None:
        direction = normalize_direction(first)
        if direction:
            return move(state, direction)
        return {"ok": False, "message": f"我不明白“{raw}”的意思。试试“help”查看指令。", **snapshot(state), "scene": describe_room(state)}

    if action == "help":
        help_text = (
            "可用指令示例：\n"
            "  - 移动：往北走 / 向东 / go north\n"
            "  - 拾取：拿 钥匙 / take 火把\n"
            "  - 丢弃：丢 钥匙 / drop torch\n"
            "  - 查看：看 / look\n"
            "  - 背包：物品 / inventory\n"
            "  - 使用：用 钥匙 / unlock door"
        )
        return {"ok": True, "message": help_text, **snapshot(state), "scene": describe_room(state)}

    if action == "look":
        return {"ok": True, "message": "你仔细打量四周。", **snapshot(state), "scene": describe_room(state)}

    if action == "inventory":
        if not state["inventory"]:
            return {"ok": True, "message": "你的背包空空如也。", **snapshot(state), "scene": describe_room(state)}
        names = "、".join(GAME_DATA["items"][i]["name"] for i in state["inventory"])
        return {"ok": True, "message": f"你带着：{names}。", **snapshot(state), "scene": describe_room(state)}

    if action == "move":
        for tok in rest:
            d = normalize_direction(tok)
            if d:
                return move(state, d)
        d = normalize_direction(first)
        if d:
            return move(state, d)
        return {"ok": False, "message": "要往哪个方向走？例如：往北走。", **snapshot(state), "scene": describe_room(state)}

    if action == "take":
        item_name = " ".join(rest)
        if not item_name:
            return {"ok": False, "message": "要拿什么？例如：拿 钥匙。", **snapshot(state), "scene": describe_room(state)}
        item_id = find_item_by_name(state, item_name, from_room=True)
        if item_id is None:
            return {"ok": False, "message": f"这里没有“{item_name}”。", **snapshot(state), "scene": describe_room(state)}
        state["items_in_rooms"][state["current_room"]].remove(item_id)
        state["inventory"].append(item_id)
        return {"ok": True, "message": f"你拾起了{GAME_DATA['items'][item_id]['name']}。", **snapshot(state), "scene": describe_room(state)}

    if action == "drop":
        item_name = " ".join(rest)
        if not item_name:
            return {"ok": False, "message": "要丢什么？", **snapshot(state), "scene": describe_room(state)}
        item_id = find_item_by_name(state, item_name, from_room=False)
        if item_id is None:
            return {"ok": False, "message": f"你没有“{item_name}”。", **snapshot(state), "scene": describe_room(state)}
        state["inventory"].remove(item_id)
        state["items_in_rooms"][state["current_room"]].append(item_id)
        return {"ok": True, "message": f"你放下了{GAME_DATA['items'][item_id]['name']}。", **snapshot(state), "scene": describe_room(state)}

    if action in ("use", "unlock"):
        item_name = " ".join(rest)
        if not item_name:
            return {"ok": False, "message": "要用什么？", **snapshot(state), "scene": describe_room(state)}
        item_id = find_item_by_name(state, item_name, from_room=False)
        if item_id is None:
            return {"ok": False, "message": f"你没有“{item_name}”。", **snapshot(state), "scene": describe_room(state)}
        room = GAME_DATA["rooms"][state["current_room"]]
        for direction, exit_def in room.get("exits", {}).items():
            if isinstance(exit_def, dict) and exit_def.get("locked") and exit_def.get("unlock_with") == item_id:
                exit_key = f"{state['current_room']}:{direction}"
                state["inventory"].remove(item_id)
                state["unlocked"].add(exit_key)
                return {"ok": True, "message": f"你用{GAME_DATA['items'][item_id]['name']}打开了前方的门。", **snapshot(state), "scene": describe_room(state)}
        return {"ok": False, "message": f"{GAME_DATA['items'][item_id]['name']}在这里似乎派不上用场。", **snapshot(state), "scene": describe_room(state)}

    return {"ok": False, "message": f"我不明白“{raw}”的意思。", **snapshot(state), "scene": describe_room(state)}


def move(state: dict, direction: str) -> dict:
    if state["ended"]:
        return {"ok": False, "message": "游戏已经结束。开启新游戏继续冒险。", **snapshot(state), "scene": describe_room(state)}

    room = GAME_DATA["rooms"][state["current_room"]]
    exits = room.get("exits", {})
    if direction not in exits:
        return {"ok": False, "message": "那个方向没有路。", **snapshot(state), "scene": describe_room(state)}

    exit_def = exits[direction]
    if isinstance(exit_def, dict):
        target_room_id = exit_def.get("to")
        locked = exit_def.get("locked", False)
        unlock_with = exit_def.get("unlock_with")
    else:
        target_room_id = exit_def
        locked = False
        unlock_with = None

    if not target_room_id or target_room_id not in GAME_DATA["rooms"]:
        return {"ok": False, "message": "那个方向没有路。", **snapshot(state), "scene": describe_room(state)}

    target_room = GAME_DATA["rooms"][target_room_id]

    exit_key = f"{state['current_room']}:{direction}"

    if locked and exit_key not in state["unlocked"]:
        if unlock_with and unlock_with in state["inventory"]:
            state["inventory"].remove(unlock_with)
            state["unlocked"].add(exit_key)
            state["current_room"] = target_room_id
            state["visited"].add(target_room_id)
            ended = target_room.get("ending", False)
            if ended:
                state["ended"] = True
            return {
                "ok": True,
                "message": f"你用{GAME_DATA['items'][unlock_with]['name']}打开了门，进入{target_room['name']}。" + (" 恭喜，你成功逃出了城堡！" if ended else ""),
                **snapshot(state),
                "scene": describe_room(state),
            }
        return {"ok": False, "message": f"前方被一道门锁住了，你需要合适的钥匙。", **snapshot(state), "scene": describe_room(state)}

    state["current_room"] = target_room_id
    state["visited"].add(target_room_id)
    ended = target_room.get("ending", False)
    if ended:
        state["ended"] = True
    return {
        "ok": True,
        "message": f"你走向{target_room['name']}。" + (" 恭喜，你成功逃出了城堡！" if ended else ""),
        **snapshot(state),
        "scene": describe_room(state),
    }


@app.get("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.get("/api/meta")
def api_meta():
    return jsonify({
        "title": GAME_DATA["meta"]["title"],
        "intro": GAME_DATA["meta"]["intro"],
    })


@app.post("/api/new")
def api_new():
    game_id = uuid.uuid4().hex
    state = new_game_state()
    ACTIVE_GAMES[game_id] = state
    state["visited"].add(state["current_room"])
    return jsonify({
        "game_id": game_id,
        "scene": describe_room(state),
        **snapshot(state),
    })


@app.post("/api/command")
def api_command():
    payload = request.get_json(force=True, silent=True) or {}
    game_id = payload.get("game_id")
    command = (payload.get("command") or "").strip()
    if not game_id or game_id not in ACTIVE_GAMES:
        return jsonify({"ok": False, "message": "游戏未找到，请重新开始。"}), 404
    state = ACTIVE_GAMES[game_id]
    result = process_command(state, command)
    return jsonify(result)


@app.get("/api/state/<game_id>")
def api_state(game_id: str):
    state = ACTIVE_GAMES.get(game_id)
    if not state:
        return jsonify({"ok": False, "message": "游戏未找到"}), 404
    return jsonify({"ok": True, "scene": describe_room(state), **snapshot(state)})


@app.get("/api/ambient/<game_id>")
def api_ambient(game_id: str):
    state = ACTIVE_GAMES.get(game_id)
    if not state:
        return jsonify({"ok": False, "message": "游戏未找到"}), 404
    if state["ended"]:
        return jsonify({"ok": True, "event": None})
    event = random_ambient_event(state)
    return jsonify({"ok": True, "event": event})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
