#!/usr/bin/env python3
import sys
import unittest
import tempfile
import os
import time
from unittest.mock import patch, MagicMock

# Import the bot script functions
import telegram_mc_bot

class TestMinecraftTelegramBot(unittest.TestCase):
    
    def setUp(self):
        self.config = {
            "telegram_token": "TEST_TOKEN",
            "allowed_user_ids": [12345],
            "screen_session_name": "mc_server_test",
            "start_command": "./start.command",
            "working_directory": "/Users/yvvyee/Downloads/MyServer"
        }
        telegram_mc_bot.user_states.clear()
        
    @patch('telegram_mc_bot.subprocess.run')
    def test_is_server_running(self, mock_run):
        mock_result = MagicMock()
        mock_result.stdout = "1234.mc_server_test\t(Detached)"
        mock_run.return_value = mock_result
        self.assertTrue(telegram_mc_bot.is_server_running("mc_server_test"))
        
        mock_result.stdout = "No Sockets found"
        self.assertFalse(telegram_mc_bot.is_server_running("mc_server_test"))

    @patch('telegram_mc_bot.is_server_running')
    @patch('telegram_mc_bot.subprocess.Popen')
    @patch('telegram_mc_bot.os.access')
    @patch('telegram_mc_bot.os.path.exists')
    def test_start_mc_server_already_running(self, mock_exists, mock_access, mock_popen, mock_is_running):
        mock_is_running.return_value = True
        success, msg = telegram_mc_bot.start_mc_server(self.config)
        self.assertFalse(success)
        self.assertEqual(msg, "Server is already running.")

    @patch('telegram_mc_bot.is_server_running')
    @patch('telegram_mc_bot.subprocess.Popen')
    def test_start_mc_server_success(self, mock_popen, mock_is_running):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_config = self.config.copy()
            temp_config["working_directory"] = tmpdir
            
            # Setup dummy start script
            start_script = os.path.join(tmpdir, "start.command")
            with open(start_script, "w") as f:
                f.write("#!/bin/bash\n")
            os.chmod(start_script, 0o755)
            
            # Setup dummy logs
            log_dir = os.path.join(tmpdir, "logs")
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, "latest.log")
            with open(log_file, "w") as f:
                f.write("Server starting...\n")
                
            # Mock behavior: screen starts, then log gets "Done"
            mock_is_running.side_effect = [False, True, True, True]
            
            def mock_sleep(seconds):
                # Write "Done" line to the log
                with open(log_file, "a") as f:
                    f.write("[13:22:06 INFO]: Done (12.34s)! For help, type \"help\"\n")
                return
                
            with patch('time.sleep', side_effect=mock_sleep):
                success, msg = telegram_mc_bot.start_mc_server(temp_config)
                self.assertTrue(success)
                self.assertIn("Server startup completed!", msg)

    @patch('telegram_mc_bot.is_server_running')
    @patch('telegram_mc_bot.subprocess.Popen')
    def test_start_mc_server_rotation(self, mock_popen, mock_is_running):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_config = self.config.copy()
            temp_config["working_directory"] = tmpdir
            
            # Setup dummy start script
            start_script = os.path.join(tmpdir, "start.command")
            with open(start_script, "w") as f:
                f.write("#!/bin/bash\n")
            os.chmod(start_script, 0o755)
            
            # Setup dummy logs with some size
            log_dir = os.path.join(tmpdir, "logs")
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, "latest.log")
            with open(log_file, "w") as f:
                f.write("A lot of old logs...\n" * 100)
                
            mock_is_running.side_effect = [False, True, True, True]
            
            def mock_sleep(seconds):
                if os.path.exists(log_file):
                    os.remove(log_file)
                with open(log_file, "w") as f:
                    f.write("[13:22:06 INFO]: Done (5.5s)! For help, type \"help\"\n")
                return
                
            with patch('time.sleep', side_effect=mock_sleep):
                success, msg = telegram_mc_bot.start_mc_server(temp_config)
                self.assertTrue(success)
                self.assertIn("Server startup completed!", msg)

    @patch('telegram_mc_bot.is_server_running')
    @patch('telegram_mc_bot.subprocess.Popen')
    def test_start_mc_server_crash(self, mock_popen, mock_is_running):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_config = self.config.copy()
            temp_config["working_directory"] = tmpdir
            
            # Setup dummy start script
            start_script = os.path.join(tmpdir, "start.command")
            with open(start_script, "w") as f:
                f.write("#!/bin/bash\n")
            os.chmod(start_script, 0o755)
            
            # Setup dummy logs
            log_dir = os.path.join(tmpdir, "logs")
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, "latest.log")
            with open(log_file, "w") as f:
                f.write("Server starting...\n")
                
            mock_is_running.side_effect = [False, False]
            
            with patch('time.sleep', return_value=None):
                success, msg = telegram_mc_bot.start_mc_server(temp_config)
                self.assertFalse(success)
                self.assertEqual(msg, "Server screen session terminated immediately after startup.")

    @patch('telegram_mc_bot.is_server_running')
    @patch('telegram_mc_bot.subprocess.run')
    def test_send_console_command(self, mock_run, mock_is_running):
        mock_is_running.return_value = False
        success, msg = telegram_mc_bot.send_console_command(self.config, "help")
        self.assertFalse(success)
        
        mock_is_running.return_value = True
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_run.return_value = mock_result
        success, msg = telegram_mc_bot.send_console_command(self.config, "help")
        self.assertTrue(success)
        mock_run.assert_called_with(
            ["screen", "-S", "mc_server_test", "-p", "0", "-X", "stuff", "help\r"],
            capture_output=True, text=True
        )

    @patch('telegram_mc_bot.send_reply')
    def test_unauthorized_user(self, mock_reply):
        unauthorized_message = {
            "text": "/start",
            "chat": {"id": 99999},
            "from": {"id": 88888, "username": "intruder"}
        }
        telegram_mc_bot.handle_telegram_message(self.config, unauthorized_message)
        mock_reply.assert_called_with(self.config, 99999, "❌ Unauthorized access. You do not have permission to control this server.")

    @patch('telegram_mc_bot.send_reply')
    @patch('telegram_mc_bot.stop_mc_server')
    def test_authorized_stop_button(self, mock_stop, mock_reply):
        authorized_message = {
            "text": "🔴 서버 종료",
            "chat": {"id": 11111},
            "from": {"id": 12345, "username": "owner"}
        }
        mock_stop.return_value = (True, "Server stopped gracefully.")
        telegram_mc_bot.handle_telegram_message(self.config, authorized_message)
        
        expected_kbd = telegram_mc_bot.get_control_keyboard()
        mock_reply.assert_any_call(self.config, 11111, "⏳ Sending stop command to Minecraft server...", reply_markup=expected_kbd)
        mock_reply.assert_any_call(self.config, 11111, "🛑 Server stopped gracefully.", reply_markup=expected_kbd)

    @patch('telegram_mc_bot.send_reply')
    @patch('telegram_mc_bot.get_world_directories')
    def test_start_button_with_multiple_worlds(self, mock_get_dirs, mock_reply):
        mock_get_dirs.return_value = ["WorldA", "WorldB"]
        msg = {
            "text": "🟢 서버 시작",
            "chat": {"id": 11111},
            "from": {"id": 12345, "username": "owner"}
        }
        telegram_mc_bot.handle_telegram_message(self.config, msg)
        
        self.assertIn(12345, telegram_mc_bot.user_states)
        self.assertEqual(telegram_mc_bot.user_states[12345]["state"], "SELECTING_WORLD")

    @patch('telegram_mc_bot.send_reply')
    @patch('telegram_mc_bot.update_level_name')
    @patch('telegram_mc_bot.start_mc_server')
    def test_state_selection_confirm(self, mock_start, mock_update, mock_reply):
        telegram_mc_bot.user_states[12345] = {
            "state": "SELECTING_WORLD",
            "worlds": ["WorldA", "WorldB"]
        }
        mock_update.return_value = (True, "Updated successfully")
        mock_start.return_value = (True, "Server started")
        
        msg = {
            "text": "🗺️ WorldA",
            "chat": {"id": 11111},
            "from": {"id": 12345, "username": "owner"}
        }
        telegram_mc_bot.handle_telegram_message(self.config, msg)
        
        self.assertNotIn(12345, telegram_mc_bot.user_states)

    @patch('telegram_mc_bot.send_reply')
    def test_state_selection_cancel(self, mock_reply):
        telegram_mc_bot.user_states[12345] = {
            "state": "SELECTING_WORLD",
            "worlds": ["WorldA", "WorldB"]
        }
        msg = {
            "text": "⬅️ 메인 메뉴",
            "chat": {"id": 11111},
            "from": {"id": 12345, "username": "owner"}
        }
        telegram_mc_bot.handle_telegram_message(self.config, msg)
        
        self.assertNotIn(12345, telegram_mc_bot.user_states)

    def test_update_level_name_file_write(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_prop_path = os.path.join(tmpdir, "server.properties")
            with open(temp_prop_path, "w") as f:
                f.write("difficulty=easy\nlevel-name=world/DefaultWorld\nmax-players=20\n")
            
            temp_config = self.config.copy()
            temp_config["working_directory"] = tmpdir
            
            success, msg = telegram_mc_bot.update_level_name(temp_config, "Tokyo City")
            self.assertTrue(success)

    @patch('telegram_mc_bot.send_reply')
    @patch('telegram_mc_bot.send_command_and_capture_output')
    def test_direct_console_commands(self, mock_cmd, mock_reply):
        mock_cmd.return_value = (True, "Plugins (3): Geyser, floodgate, spark")
        expected_kbd = telegram_mc_bot.get_control_keyboard()

        msg_slash = {
            "text": "/plugins",
            "chat": {"id": 11111},
            "from": {"id": 12345, "username": "owner"}
        }
        telegram_mc_bot.handle_telegram_message(self.config, msg_slash)
        mock_cmd.assert_called_with(self.config, "plugins")

    @patch('telegram_mc_bot.send_reply')
    def test_menu_category_transitions(self, mock_reply):
        msg_list = {
            "text": "📝 명령어 목록", "chat": {"id": 11111}, "from": {"id": 12345}
        }
        telegram_mc_bot.handle_telegram_message(self.config, msg_list)
        self.assertEqual(telegram_mc_bot.user_states[12345]["state"], "VIEWING_COMMAND_CATEGORIES")

    @patch('telegram_mc_bot.send_console_command')
    def test_send_command_and_capture_output(self, mock_send):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_config = self.config.copy()
            temp_config["working_directory"] = tmpdir
            
            os.makedirs(os.path.join(tmpdir, "logs"), exist_ok=True)
            log_filepath = os.path.join(tmpdir, "logs", "latest.log")
            with open(log_filepath, "w") as f:
                f.write("[12:31:00 INFO]: Starting server...\n")
            
            mock_send.return_value = (True, "Command stuffed")
            
            with patch('telegram_mc_bot.is_server_running', return_value=True):
                def side_effect(*args, **kwargs):
                    with open(log_filepath, "a") as f:
                        f.write("[12:31:05 INFO]: Plugins (3): Geyser, floodgate, spark\n")
                    return True, "Success"
                mock_send.side_effect = side_effect
                
                success, output = telegram_mc_bot.send_command_and_capture_output(temp_config, "plugins", wait_time=0.1)
                self.assertTrue(success)
                self.assertEqual(output, "Plugins (3): Geyser, floodgate, spark")

    @patch('telegram_mc_bot.load_config')
    def test_setup_env_and_config(self, mock_load):
        with tempfile.TemporaryDirectory() as tmpdir:
            mock_load.return_value = {
                "working_directory": tmpdir
            }
            config = telegram_mc_bot.setup_env_and_config()
            self.assertIsNotNone(config)
            
            screendir = os.path.join(tmpdir, ".screen")
            self.assertTrue(os.path.exists(screendir))
            self.assertEqual(os.environ["SCREENDIR"], screendir)

    def test_parse_online_players(self):
        output_1 = "[13:40:39] [Server thread/INFO]: There are 1 of a max of 20 players online: leekloud"
        self.assertEqual(telegram_mc_bot.parse_online_players(output_1), ["leekloud"])

        output_2 = "[Server thread/INFO]: There are 2 of a max of 20 players online: leekloud, Player2"
        self.assertEqual(telegram_mc_bot.parse_online_players(output_2), ["leekloud", "Player2"])

        output_3 = "[13:40:39 INFO]: There are 0 of a max of 20 players online:"
        self.assertEqual(telegram_mc_bot.parse_online_players(output_3), [])

        output_4 = "Invalid command response output"
        self.assertEqual(telegram_mc_bot.parse_online_players(output_4), [])

    @patch('telegram_mc_bot.send_reply')
    @patch('telegram_mc_bot.send_command_and_capture_output')
    def test_gamemode_menu_no_players(self, mock_capture, mock_reply):
        telegram_mc_bot.user_states[12345] = {"state": "VIEWING_COMMAND_CATEGORIES"}
        mock_capture.return_value = (True, "There are 0 of a max of 20 players online:")
        
        msg = {
            "text": "🎮 Gamemode 메뉴",
            "chat": {"id": 11111},
            "from": {"id": 12345}
        }
        telegram_mc_bot.handle_telegram_message(self.config, msg)
        
        # State should remain VIEWING_COMMAND_CATEGORIES
        self.assertEqual(telegram_mc_bot.user_states[12345]["state"], "VIEWING_COMMAND_CATEGORIES")
        mock_reply.assert_called_with(
            self.config, 
            11111, 
            "❌ 현재 서버에 접속 중인 플레이어가 없습니다. 게임모드를 변경할 플레이어가 온라인 상태여야 합니다.", 
            reply_markup=telegram_mc_bot.get_category_keyboard()
        )

    @patch('telegram_mc_bot.send_reply')
    @patch('telegram_mc_bot.send_command_and_capture_output')
    def test_gamemode_menu_with_players_flow(self, mock_capture, mock_reply):
        # 1. Click Gamemode Menu
        telegram_mc_bot.user_states[12345] = {"state": "VIEWING_COMMAND_CATEGORIES"}
        mock_capture.return_value = (True, "There are 2 of a max of 20 players online: leekloud, yvvyee")
        
        msg_menu = {"text": "🎮 Gamemode 메뉴", "chat": {"id": 11111}, "from": {"id": 12345}}
        telegram_mc_bot.handle_telegram_message(self.config, msg_menu)
        
        self.assertEqual(telegram_mc_bot.user_states[12345]["state"], "SELECTING_GAMEMODE_PLAYER")
        self.assertEqual(telegram_mc_bot.user_states[12345]["players"], ["leekloud", "yvvyee"])
        
        # 2. Select Player
        msg_player = {"text": "👤 leekloud", "chat": {"id": 11111}, "from": {"id": 12345}}
        telegram_mc_bot.handle_telegram_message(self.config, msg_player)
        
        self.assertEqual(telegram_mc_bot.user_states[12345]["state"], "SELECTING_GAMEMODE_MODE")
        self.assertEqual(telegram_mc_bot.user_states[12345]["player"], "leekloud")
        
        # 3. Select Mode
        mock_capture.return_value = (True, "Set game mode to Creative for leekloud")
        msg_mode = {"text": "🎨 크리에이티브 (creative)", "chat": {"id": 11111}, "from": {"id": 12345}}
        telegram_mc_bot.handle_telegram_message(self.config, msg_mode)
        
        mock_capture.assert_called_with(self.config, "gamemode creative leekloud")
        self.assertEqual(telegram_mc_bot.user_states[12345]["state"], "VIEWING_COMMAND_CATEGORIES")

if __name__ == "__main__":
    unittest.main()
