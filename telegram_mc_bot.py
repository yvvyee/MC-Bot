#!/usr/bin/env python3
import os
import sys
import json
import time
import logging
import subprocess
import requests

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("telegram_bot.log"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("telegram_mc_bot")

CONFIG_PATH = "bot_config.json"

# In-memory user state tracking (for stateful menus like world selection and command categories)
user_states = {}

# Set of standard Minecraft/plugin command words for direct routing
MC_COMMAND_WORDS = {
    "about", "advancement", "attribute", "ban", "ban-ip", "banlist", "bossbar", 
    "clear", "clone", "damage", "data", "datapack", "debug", "defaultgamemode", 
    "deop", "dialog", "difficulty", "effect", "enchant", "execute", "experience", 
    "fetchprofile", "fill", "fillbiome", "floodgate", "forceload", "function", 
    "fwhitelist", "gamemode", "gamerule", "geyser", "geyser-spigot", "give", 
    "help", "item", "jfr", "kick", "kill", "linkaccount", "list", "locate", 
    "loot", "me", "msg", "op", "pardon", "pardon-ip", "particle", "perf", 
    "place", "playsound", "random", "recipe", "reload", "restart", "return", 
    "ride", "rotate", "save-all", "save-off", "save-on", "say", "schedule", 
    "scoreboard", "seed", "setblock", "setidletimeout", "setworldspawn", 
    "spark", "spawnpoint", "spectate", "spigot", "spreadplayers", "stop", 
    "stopsound", "stopwatch", "summon", "swing", "tag", "team", "teammsg", 
    "teleport", "tell", "tellraw", "test", "tick", "time", "timings", 
    "title", "tm", "tp", "tps", "transfer", "trigger", "unlinkaccount", 
    "ver", "version", "w", "waypoint", "weather", "whitelist", "worldborder", "xp",
    "pl", "plugins", "mspt"
}

def load_config():
    if not os.path.exists(CONFIG_PATH):
        logger.error(f"Config file {CONFIG_PATH} not found!")
        return None
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        return None

def setup_env_and_config():
    config = load_config()
    if not config:
        return None
    
    # Configure custom SCREENDIR for screen processes (essential under systemd)
    cwd = config.get("working_directory", os.getcwd())
    screendir = os.path.join(cwd, ".screen")
    try:
        if not os.path.exists(screendir):
            os.makedirs(screendir)
        os.chmod(screendir, 0o700) # Screen requires strict 0700 permission
        os.environ["SCREENDIR"] = screendir
        logger.info(f"Configured private SCREENDIR at: {screendir}")
    except Exception as e:
        logger.error(f"Failed to configure custom SCREENDIR: {e}")
        
    return config

def is_server_running(session_name):
    try:
        result = subprocess.run(["screen", "-list"], capture_output=True, text=True)
        return session_name in result.stdout
    except Exception as e:
        logger.error(f"Error checking screen list: {e}")
        return False

def get_world_directories(config):
    cwd = config.get("working_directory", os.getcwd())
    world_dir = os.path.join(cwd, "world")
    if not os.path.exists(world_dir) or not os.path.isdir(world_dir):
        logger.warning(f"world/ directory not found or not a directory at: {world_dir}")
        return []
    
    try:
        dirs = []
        for name in os.listdir(world_dir):
            if name.startswith("."):
                continue
            path = os.path.join(world_dir, name)
            if os.path.isdir(path):
                dirs.append(name)
        return sorted(dirs)
    except Exception as e:
        logger.error(f"Error scanning world directories: {e}")
        return []

def update_level_name(config, world_name):
    cwd = config.get("working_directory", os.getcwd())
    properties_path = os.path.join(cwd, "server.properties")
    if not os.path.exists(properties_path):
        return False, f"server.properties file not found at: {properties_path}"
    
    try:
        lines = []
        with open(properties_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
            
        updated = False
        new_level_name_line = f"level-name=world/{world_name}\n"
        for i, line in enumerate(lines):
            if line.strip().startswith("level-name="):
                lines[i] = new_level_name_line
                updated = True
                break
                
        if not updated:
            lines.append(new_level_name_line)
            
        with open(properties_path, "w", encoding="utf-8") as f:
            f.writelines(lines)
            
        logger.info(f"Updated server.properties level-name to world/{world_name}")
        return True, f"Successfully updated world to '{world_name}'."
    except Exception as e:
        logger.error(f"Error updating server.properties: {e}")
        return False, f"Error updating properties file: {e}"

def start_mc_server(config):
    session_name = config.get("screen_session_name", "mc_server")
    start_cmd = config.get("start_command", "./start.command")
    cwd = config.get("working_directory", os.getcwd())
    log_path = os.path.join(cwd, "logs", "latest.log")

    if is_server_running(session_name):
        return False, "Server is already running."

    initial_size = 0
    initial_inode = 0
    if os.path.exists(log_path):
        try:
            stat_info = os.stat(log_path)
            initial_size = stat_info.st_size
            initial_inode = stat_info.st_ino
        except Exception:
            pass

    try:
        full_cmd_path = os.path.join(cwd, start_cmd) if not os.path.isabs(start_cmd) else start_cmd
        if not os.path.exists(full_cmd_path):
            return False, f"Start script not found at: {full_cmd_path}"
        
        if not os.access(full_cmd_path, os.X_OK):
            os.chmod(full_cmd_path, 0o755)
            logger.info(f"Made start script executable: {full_cmd_path}")

        logger.info(f"Starting server with command: screen -S {session_name} -d -m {start_cmd} in {cwd}")
        subprocess.Popen(
            ["screen", "-S", session_name, "-d", "-m", start_cmd],
            cwd=cwd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            preexec_fn=os.setpgrp
        )
        
        # Wait and monitor logs/latest.log for "Done" message
        max_timeout = 180  # 3 minutes max wait
        start_time = time.time()
        
        # First wait 3 seconds to let screen session initialize
        time.sleep(3)
        if not is_server_running(session_name):
            return False, "Server screen session terminated immediately after startup."
            
        logger.info("Monitoring logs/latest.log for server startup completion...")
        while time.time() - start_time < max_timeout:
            time.sleep(2)
            
            # If screen session died, server crashed
            if not is_server_running(session_name):
                err_msg = ""
                if os.path.exists(log_path):
                    with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                        f.seek(initial_size)
                        lines = f.readlines()
                        err_msg = "\n".join([line.strip() for line in lines[-5:]])
                return False, f"Server crashed during startup.\n*Recent Logs:*\n`{err_msg}`"
                
            # Read new log content
            if os.path.exists(log_path):
                try:
                    stat_info = os.stat(log_path)
                    current_size = stat_info.st_size
                    current_inode = stat_info.st_ino
                    
                    # Detect log rotation (inode change) or truncation (size reduction)
                    if current_inode != initial_inode or current_size < initial_size:
                        logger.info("Log file rotation or truncation detected. Resetting offset to 0.")
                        initial_size = 0
                        initial_inode = current_inode
                        
                    with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                        f.seek(initial_size)
                        new_content = f.read()
                        initial_size = f.tell()
                        
                        for line in new_content.splitlines():
                            if "Done (" in line and "For help, type" in line:
                                done_msg = line.split("INFO]:", 1)[1].strip() if "INFO]:" in line else line.strip()
                                return True, f"Server startup completed! ({done_msg})"
                except Exception as e:
                    logger.error(f"Error reading log file while polling startup: {e}")
                    
        return True, "Server start command sent, but startup completion was not detected within 3 minutes."
    except Exception as e:
        logger.error(f"Exception starting server: {e}")
        return False, f"Error starting server: {e}"

def send_console_command(config, mc_command):
    session_name = config.get("screen_session_name", "mc_server")
    if not is_server_running(session_name):
        return False, "Server is not running."

    try:
        logger.info(f"Sending command to server: {mc_command}")
        cmd = ["screen", "-S", session_name, "-p", "0", "-X", "stuff", f"{mc_command}\r"]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            return True, f"Command '{mc_command}' sent successfully."
        else:
            return False, f"Failed to send command. screen output: {result.stderr or result.stdout}"
    except Exception as e:
        logger.error(f"Exception sending command: {e}")
        return False, f"Error sending command: {e}"

def send_command_and_capture_output(config, mc_command, wait_time=1.0):
    session_name = config.get("screen_session_name", "mc_server")
    cwd = config.get("working_directory", os.getcwd())
    log_path = os.path.join(cwd, "logs", "latest.log")
    
    if not is_server_running(session_name):
        return False, "Server is not running."
        
    initial_size = 0
    if os.path.exists(log_path):
        initial_size = os.path.getsize(log_path)
        
    success, msg = send_console_command(config, mc_command)
    if not success:
        return False, msg
        
    time.sleep(wait_time)
    
    output_lines = []
    if os.path.exists(log_path):
        try:
            with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                f.seek(initial_size)
                new_content = f.read()
                for line in new_content.splitlines():
                    if "INFO]:" in line:
                        parts = line.split("INFO]:", 1)
                        log_msg = parts[1].strip()
                        output_lines.append(log_msg)
                    elif "WARN]:" in line:
                        parts = line.split("WARN]:", 1)
                        output_lines.append(f"⚠️ {parts[1].strip()}")
                    elif "ERROR]:" in line:
                        parts = line.split("ERROR]:", 1)
                        output_lines.append(f"❌ {parts[1].strip()}")
        except Exception as e:
            logger.error(f"Error reading log file: {e}")
            return True, "Command sent, but failed to capture response logs."
            
    if output_lines:
        return True, "\n".join(output_lines)
    else:
        return True, "Command sent, but no response was captured in logs."

def stop_mc_server(config):
    session_name = config.get("screen_session_name", "mc_server")
    if not is_server_running(session_name):
        return False, "Server is not running."

    success, msg = send_console_command(config, "stop")
    if not success:
        return False, msg

    logger.info("Sent stop command. Waiting for screen session to terminate...")
    max_wait = 30
    for i in range(max_wait):
        time.sleep(1)
        if not is_server_running(session_name):
            return True, f"Server stopped gracefully (took {i+1}s)."
            
    return True, "Stop command sent, but screen session is still running (might take longer to save world)."

def parse_online_players(list_output):
    for line in list_output.splitlines():
        if "players online:" in line:
            parts = line.split("players online:", 1)
            player_list_str = parts[1].strip()
            if not player_list_str:
                return []
            players = [p.strip() for p in player_list_str.split(",") if p.strip()]
            return players
    return []

# --- Keyboard Markup Providers ---

def get_control_keyboard():
    return {
        "keyboard": [
            [{"text": "🟢 서버 시작"}, {"text": "🔴 서버 종료"}],
            [{"text": "ℹ️ 상태 확인"}, {"text": "📝 명령어 목록"}],
            [{"text": "💻 도움말"}]
        ],
        "resize_keyboard": True,
        "one_time_keyboard": False
    }

def get_category_keyboard():
    return {
        "keyboard": [
            [{"text": "🎮 Gamemode 메뉴"}, {"text": "⚪ Whitelist 메뉴"}],
            [{"text": "👑 OP 관리 메뉴"}, {"text": "⚙️ 서버 유틸 메뉴"}],
            [{"text": "⬅️ 메인 메뉴"}]
        ],
        "resize_keyboard": True,
        "one_time_keyboard": False
    }

def get_players_keyboard(players):
    keyboard_buttons = []
    row = []
    for player in players:
        row.append({"text": f"👤 {player}"})
        if len(row) == 2:
            keyboard_buttons.append(row)
            row = []
    if row:
        keyboard_buttons.append(row)
    keyboard_buttons.append([{"text": "⬅️ 명령어 목록"}])
    return {
        "keyboard": keyboard_buttons,
        "resize_keyboard": True,
        "one_time_keyboard": True
    }

def get_gamemode_selection_keyboard():
    return {
        "keyboard": [
            [{"text": "⚔️ 서바이벌 (survival)"}, {"text": "🎨 크리에이티브 (creative)"}],
            [{"text": "🏃 모험 (adventure)"}, {"text": "👁️ 관전자 (spectator)"}],
            [{"text": "⬅️ 뒤로가기"}]
        ],
        "resize_keyboard": True,
        "one_time_keyboard": True
    }

def get_whitelist_keyboard():
    return {
        "keyboard": [
            [{"text": "/whitelist list"}, {"text": "/whitelist reload"}],
            [{"text": "⬅️ 명령어 목록"}]
        ],
        "resize_keyboard": True,
        "one_time_keyboard": False
    }

def get_op_keyboard():
    return {
        "keyboard": [
            [{"text": "⬅️ 명령어 목록"}]
        ],
        "resize_keyboard": True,
        "one_time_keyboard": False
    }

def get_utility_keyboard():
    return {
        "keyboard": [
            [{"text": "/tps"}, {"text": "/plugins"}],
            [{"text": "/save-all"}, {"text": "/list"}],
            [{"text": "⬅️ 명령어 목록"}]
        ],
        "resize_keyboard": True,
        "one_time_keyboard": False
    }

def get_world_selection_keyboard(worlds):
    keyboard_buttons = []
    for world in worlds:
        keyboard_buttons.append([{"text": f"🗺️ {world}"}])
    keyboard_buttons.append([{"text": "⬅️ 메인 메뉴"}])
    return {
        "keyboard": keyboard_buttons,
        "resize_keyboard": True,
        "one_time_keyboard": True
    }

# --- Message Handler ---

def handle_telegram_message(config, message):
    global user_states
    text = message.get("text", "").strip()
    chat_id = message["chat"]["id"]
    user_id = message.get("from", {}).get("id")
    username = message.get("from", {}).get("username", "Unknown")

    allowed_users = config.get("allowed_user_ids", [])
    if user_id not in allowed_users:
        logger.warning(f"Unauthorized access attempt by User ID {user_id} (@{username})")
        send_reply(config, chat_id, "❌ Unauthorized access. You do not have permission to control this server.")
        return

    if not text:
        return

    logger.info(f"Received input '{text}' from User ID {user_id} (@{username})")

    state_info = user_states.get(user_id, {})
    current_state = state_info.get("state")

    # 1. World Selection state
    if current_state == "SELECTING_WORLD":
        worlds = state_info.get("worlds", [])
        if text == "⬅️ 메인 메뉴":
            user_states.pop(user_id, None)
            send_reply(config, chat_id, "🔙 월드 선택이 취소되었습니다. 메인 메뉴로 돌아갑니다.", reply_markup=get_control_keyboard())
            return
            
        elif text.startswith("🗺️"):
            selected_world = text[len("🗺️"):].strip()
            if selected_world in worlds:
                user_states.pop(user_id, None)
                send_reply(config, chat_id, f"⚙️ server.properties의 level-name을 'world/{selected_world}'(으)로 업데이트 중...", reply_markup=get_control_keyboard())
                
                updated, update_msg = update_level_name(config, selected_world)
                if not updated:
                    send_reply(config, chat_id, f"❌ properties 파일 변경 실패: {update_msg}", reply_markup=get_control_keyboard())
                    return
                    
                send_reply(config, chat_id, f"⏳ 마인크래프트 서버 가동 중 (월드: {selected_world})... 완제품이 준비될 때까지 대기합니다.", reply_markup=get_control_keyboard())
                success, msg = start_mc_server(config)
                if success:
                    send_reply(config, chat_id, f"✅ {msg}", reply_markup=get_control_keyboard())
                else:
                    send_reply(config, chat_id, f"❌ Failed to start server: {msg}", reply_markup=get_control_keyboard())
                return
            else:
                send_reply(config, chat_id, "⚠️ 올바른 월드를 선택해 주세요.", reply_markup=get_world_selection_keyboard(worlds))
                return
        else:
            send_reply(config, chat_id, "⚠️ 올바른 월드를 선택해 주세요.", reply_markup=get_world_selection_keyboard(worlds))
            return

    # 2. Gamemode Player Selection state
    elif current_state == "SELECTING_GAMEMODE_PLAYER":
        if text == "⬅️ 명령어 목록":
            user_states[user_id] = {"state": "VIEWING_COMMAND_CATEGORIES"}
            send_reply(config, chat_id, "📝 *실행할 명령어 카테고리를 선택하세요:*", parse_mode="Markdown", reply_markup=get_category_keyboard())
            return
            
        elif text.startswith("👤"):
            selected_player = text[len("👤"):].strip()
            players = state_info.get("players", [])
            if selected_player in players:
                user_states[user_id] = {
                    "state": "SELECTING_GAMEMODE_MODE",
                    "player": selected_player,
                    "players": players
                }
                send_reply(
                    config,
                    chat_id,
                    f"🎮 *플레이어 '{selected_player}'의 게임모드를 선택하세요:*",
                    parse_mode="Markdown",
                    reply_markup=get_gamemode_selection_keyboard()
                )
                return
            else:
                send_reply(config, chat_id, "⚠️ 올바른 플레이어를 선택해 주세요.", reply_markup=get_players_keyboard(players))
                return
        else:
            send_reply(config, chat_id, "⚠️ 올바른 플레이어를 선택해 주세요.", reply_markup=get_players_keyboard(state_info.get("players", [])))
            return

    # 3. Gamemode Selection state
    elif current_state == "SELECTING_GAMEMODE_MODE":
        if text == "⬅️ 뒤로가기":
            players = state_info.get("players", [])
            user_states[user_id] = {
                "state": "SELECTING_GAMEMODE_PLAYER",
                "players": players
            }
            send_reply(
                config, 
                chat_id, 
                "👤 *게임모드를 변경할 플레이어를 선택하세요:*", 
                parse_mode="Markdown",
                reply_markup=get_players_keyboard(players)
            )
            return
            
        mode_map = {
            "⚔️ 서바이벌 (survival)": "survival",
            "🎨 크리에이티브 (creative)": "creative",
            "🏃 모험 (adventure)": "adventure",
            "👁️ 관전자 (spectator)": "spectator"
        }
        mode_keyword = mode_map.get(text)
        if mode_keyword:
            selected_player = state_info.get("player")
            cmd = f"gamemode {mode_keyword} {selected_player}"
            
            user_states[user_id] = {"state": "VIEWING_COMMAND_CATEGORIES"}
            send_reply(config, chat_id, f"⚙️ 플레이어 '{selected_player}'의 모드를 '{mode_keyword}'(으)로 변경 중...", reply_markup=get_category_keyboard())
            
            success, response_msg = send_command_and_capture_output(config, cmd)
            if success:
                send_reply(config, chat_id, f"💻 *Console Response:*\n{response_msg}", parse_mode="Markdown", reply_markup=get_category_keyboard())
            else:
                send_reply(config, chat_id, f"❌ Failed to execute command: {response_msg}", reply_markup=get_category_keyboard())
            return
        else:
            send_reply(config, chat_id, "⚠️ 올바른 게임모드를 선택해 주세요.", reply_markup=get_gamemode_selection_keyboard())
            return

    # 4. Command Categories menu transitions
    if text == "📝 명령어 목록" or text == "⬅️ 명령어 목록":
        user_states[user_id] = {"state": "VIEWING_COMMAND_CATEGORIES"}
        send_reply(config, chat_id, "📝 *실행할 명령어 카테고리를 선택하세요:*", parse_mode="Markdown", reply_markup=get_category_keyboard())
        return

    elif text == "🎮 Gamemode 메뉴" and current_state == "VIEWING_COMMAND_CATEGORIES":
        success, response_msg = send_command_and_capture_output(config, "list")
        if not success:
            send_reply(config, chat_id, f"❌ 플레이어 목록을 가져오지 못했습니다: {response_msg}", reply_markup=get_category_keyboard())
            return
            
        players = parse_online_players(response_msg)
        if not players:
            send_reply(config, chat_id, "❌ 현재 서버에 접속 중인 플레이어가 없습니다. 게임모드를 변경할 플레이어가 온라인 상태여야 합니다.", reply_markup=get_category_keyboard())
            return
            
        user_states[user_id] = {
            "state": "SELECTING_GAMEMODE_PLAYER",
            "players": players
        }
        send_reply(
            config, 
            chat_id, 
            "👤 *게임모드를 변경할 플레이어를 선택하세요:*", 
            parse_mode="Markdown",
            reply_markup=get_players_keyboard(players)
        )
        return

    elif text == "⚪ Whitelist 메뉴" and current_state == "VIEWING_COMMAND_CATEGORIES":
        user_states[user_id] = {"state": "VIEWING_WHITELIST"}
        send_reply(config, chat_id, "⚪ *화이트리스트 명령어 목록*:\n유저 추가/삭제는 대화창에 직접 입력해 주세요.\n(예: `/whitelist add 닉네임` 또는 `/whitelist remove 닉네임`)", parse_mode="Markdown", reply_markup=get_whitelist_keyboard())
        return

    elif text == "👑 OP 관리 메뉴" and current_state == "VIEWING_COMMAND_CATEGORIES":
        user_states[user_id] = {"state": "VIEWING_OP"}
        send_reply(config, chat_id, "👑 *OP 권한 관리 안내*:\n이 기능은 매개변수가 필요합니다. 대화창에 명령어를 직접 입력해 주세요.\n(예: `/op 닉네임` 또는 `/deop 닉네임`)", parse_mode="Markdown", reply_markup=get_op_keyboard())
        return

    elif text == "⚙️ 서버 유틸 메뉴" and current_state == "VIEWING_COMMAND_CATEGORIES":
        user_states[user_id] = {"state": "VIEWING_UTILITY"}
        send_reply(config, chat_id, "⚙️ *서버 유틸리티 명령어 목록*:\n버튼을 누르면 명령어가 바로 실행되고 결과가 출력됩니다.", parse_mode="Markdown", reply_markup=get_utility_keyboard())
        return

    elif text == "⬅️ 메인 메뉴":
        user_states.pop(user_id, None)
        send_reply(config, chat_id, "🔙 메인 메뉴로 돌아갑니다.", reply_markup=get_control_keyboard())
        return

    # Normal Command Router
    if text == "🟢 서버 시작" or text.startswith("/start_server"):
        if is_server_running(config.get("screen_session_name", "mc_server")):
            send_reply(config, chat_id, "ℹ️ Server is already running.", reply_markup=get_control_keyboard())
            return

        worlds = get_world_directories(config)
        if not worlds:
            logger.info("No world directories found under world/. Starting with current settings.")
            send_reply(config, chat_id, "⏳ 커스텀 월드 폴더가 발견되지 않았습니다. 현재 설정된 월드로 서버를 시작합니다...", reply_markup=get_control_keyboard())
            success, msg = start_mc_server(config)
            if success:
                send_reply(config, chat_id, f"✅ {msg}", reply_markup=get_control_keyboard())
            else:
                send_reply(config, chat_id, f"❌ Failed to start server: {msg}", reply_markup=get_control_keyboard())
            return

        user_states[user_id] = {
            "state": "SELECTING_WORLD",
            "worlds": worlds
        }
        send_reply(
            config, 
            chat_id, 
            "🗺️ *실행할 월드를 선택해주세요:*\n아래 목록 중 하나를 누르면 해당 월드로 설정이 변경된 후 서버가 시작됩니다.",
            parse_mode="Markdown",
            reply_markup=get_world_selection_keyboard(worlds)
        )

    elif text == "🔴 서버 종료" or text.startswith("/stop_server") or text == "/stop":
        send_reply(config, chat_id, "⏳ Sending stop command to Minecraft server...", reply_markup=get_control_keyboard())
        success, msg = stop_mc_server(config)
        if success:
            send_reply(config, chat_id, f"🛑 {msg}", reply_markup=get_control_keyboard())
        else:
            send_reply(config, chat_id, f"❌ Failed to stop server: {msg}", reply_markup=get_control_keyboard())

    elif text == "ℹ️ 상태 확인" or text.startswith("/status"):
        session_name = config.get("screen_session_name", "mc_server")
        running = is_server_running(session_name)
        status_text = "🟢 Running (screen session active)" if running else "🔴 Stopped"
        send_reply(config, chat_id, f"ℹ️ Server Status: {status_text}", reply_markup=get_control_keyboard())

    elif text.startswith("/cmd"):
        parts = text.split(maxsplit=1)
        mc_command = parts[1] if len(parts) > 1 else ""
        if not mc_command:
            send_reply(config, chat_id, "⚠️ Please specify a command to run on Minecraft console. Example: `/cmd say Hello`", reply_markup=get_control_keyboard())
            return

        success, response_msg = send_command_and_capture_output(config, mc_command)
        if success:
            send_reply(config, chat_id, f"💻 *Console Response:*\n{response_msg}", parse_mode="Markdown", reply_markup=get_control_keyboard())
        else:
            send_reply(config, chat_id, f"❌ Failed to send command: {response_msg}", reply_markup=get_control_keyboard())

    elif text == "💻 도움말" or text.startswith("/help") or text == "/start":
        help_msg = (
            "🤖 *Minecraft Server Control Bot Panel*\n\n"
            "You can use the keyboard buttons below or type any command directly:\n\n"
            "👉 `🟢 서버 시작` - Start the Minecraft server\n"
            "👉 `🔴 서버 종료` - Stop the Minecraft server gracefully\n"
            "👉 `ℹ️ 상태 확인` - Check if the server is running\n"
            "👉 `📝 명령어 목록` - Open slash commands list buttons menu\n"
            "👉 `💻 도움말` - Show this help message\n\n"
            "💡 *Tip*: You can also type any Minecraft command directly (e.g. `/gamemode creative` or `op name`) to run it on console and get the response back!"
        )
        send_reply(config, chat_id, help_msg, parse_mode="Markdown", reply_markup=get_control_keyboard())
        
    else:
        # Check if the text matches a standard Minecraft console command or starts with "/"
        words = text.split()
        first_word = words[0].lower() if words else ""
        
        # Clean prefix emojis if present
        clean_first_word = first_word
        if clean_first_word.startswith("📡"):
            clean_first_word = clean_first_word[1:].strip()
        elif clean_first_word.startswith("🗺️"):
            clean_first_word = clean_first_word[2:].strip()
            
        is_mc_cmd = False
        clean_command = text
        
        if text.startswith("/"):
            clean_command = text[1:]
            is_mc_cmd = True
        elif clean_first_word in MC_COMMAND_WORDS or ":" in clean_first_word:
            is_mc_cmd = True
            
        if is_mc_cmd:
            # Select appropriate keyboard to preserve the current state context
            kbd = get_control_keyboard()
            if current_state == "SELECTING_GAMEMODE_PLAYER":
                kbd = get_players_keyboard(state_info.get("players", []))
            elif current_state == "SELECTING_GAMEMODE_MODE":
                kbd = get_gamemode_selection_keyboard()
            elif current_state == "VIEWING_WHITELIST":
                kbd = get_whitelist_keyboard()
            elif current_state == "VIEWING_OP":
                kbd = get_op_keyboard()
            elif current_state == "VIEWING_UTILITY":
                kbd = get_utility_keyboard()
                
            success, response_msg = send_command_and_capture_output(config, clean_command)
            if success:
                send_reply(config, chat_id, f"💻 *Console Response:*\n{response_msg}", parse_mode="Markdown", reply_markup=kbd)
            else:
                send_reply(config, chat_id, f"❌ Failed to execute command: {response_msg}", reply_markup=kbd)
        else:
            send_reply(config, chat_id, "❓ Unknown command. Please use the button panel below or type `/help` for assistance.", reply_markup=get_control_keyboard())

def send_reply(config, chat_id, text, parse_mode=None, reply_markup=None):
    token = config.get("telegram_token")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode
    if reply_markup:
        payload["reply_markup"] = reply_markup
        
    try:
        response = requests.post(url, json=payload, timeout=10)
        if response.status_code != 200:
            logger.error(f"Failed to send Telegram message: Status {response.status_code}, Response {response.text}")
    except Exception as e:
        logger.error(f"Exception sending message: {e}")

def run_bot():
    config = setup_env_and_config()
    if not config:
        logger.critical("Could not load configuration. Exiting.")
        sys.exit(1)

    token = config.get("telegram_token")
    if not token or token == "YOUR_TELEGRAM_BOT_TOKEN":
        logger.critical("Please set your Telegram Bot Token in bot_config.json!")
        sys.exit(1)

    logger.info("Starting Telegram Minecraft Control Bot...")
    offset = 0
    
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    
    while True:
        try:
            params = {"offset": offset, "timeout": 30}
            response = requests.get(url, params=params, timeout=35)
            
            if response.status_code == 200:
                data = response.json()
                if data.get("ok"):
                    for update in data.get("result", []):
                        offset = update["update_id"] + 1
                        if "message" in update:
                            handle_telegram_message(config, update["message"])
            elif response.status_code == 401:
                logger.critical("Unauthorized! Invalid Telegram Token.")
                time.sleep(10)
            else:
                logger.error(f"Error getting updates: {response.status_code} - {response.text}")
                time.sleep(5)
                
        except requests.exceptions.RequestException as e:
            logger.warning(f"Network error in polling: {e}")
            time.sleep(5)
        except Exception as e:
            logger.error(f"Unexpected error in loop: {e}")
            time.sleep(5)

if __name__ == "__main__":
    run_bot()
