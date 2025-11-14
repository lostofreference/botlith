import json
import os
from typing import List, Dict, Optional

class Config:
    def __init__(self):
        self.config_file = "config.json"
        self.sessions_dir = "sessions"
        self.logs_dir = "logs"
        self.ensure_dirs()
        self.data = self.load()

    def ensure_dirs(self):
        os.makedirs(self.sessions_dir, exist_ok=True)
        os.makedirs(self.logs_dir, exist_ok=True)

    def load(self) -> dict:
        if os.path.exists(self.config_file):
            with open(self.config_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {
            "bot_token": "",
            "accounts": [],
            "filters": {
                "include": [],
                "exclude": []
            },
            "parse_limit": None,
            "date_filter": None,
            "proxy": {
                "enabled": False,
                "type": "socks5",
                "host": "",
                "port": 0,
                "username": "",
                "password": ""
            }
        }

    def save(self):
        with open(self.config_file, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, indent=4, ensure_ascii=False)

    def add_account(self, api_id: int, api_hash: str, phone: str, session_name: str):
        account = {
            "api_id": api_id,
            "api_hash": api_hash,
            "phone": phone,
            "session_name": session_name
        }
        self.data["accounts"].append(account)
        self.save()

    def get_accounts(self) -> List[Dict]:
        return self.data.get("accounts", [])

    def set_bot_token(self, token: str):
        self.data["bot_token"] = token
        self.save()

    def get_bot_token(self) -> str:
        return self.data.get("bot_token", "")

    def set_filters(self, include: List[str], exclude: List[str]):
        self.data["filters"] = {
            "include": include,
            "exclude": exclude
        }
        self.save()

    def get_filters(self) -> Dict[str, List[str]]:
        return self.data.get("filters", {"include": [], "exclude": []})

    def remove_account(self, session_name: str):
        self.data["accounts"] = [acc for acc in self.data["accounts"] if acc["session_name"] != session_name]
        self.save()

    def set_parse_limit(self, limit: Optional[int]):
        self.data["parse_limit"] = limit
        self.save()

    def get_parse_limit(self) -> Optional[int]:
        return self.data.get("parse_limit", None)

    def set_date_filter(self, date_str: Optional[str]):
        self.data["date_filter"] = date_str
        self.save()

    def get_date_filter(self) -> Optional[str]:
        return self.data.get("date_filter", None)

    def clear_include_filters(self):
        filters = self.get_filters()
        self.data["filters"]["include"] = []
        self.save()

    def clear_exclude_filters(self):
        filters = self.get_filters()
        self.data["filters"]["exclude"] = []
        self.save()

    def set_proxy(self, enabled: bool, proxy_type: str = "socks5", host: str = "", port: int = 0,
                  username: str = "", password: str = ""):
        self.data["proxy"] = {
            "enabled": enabled,
            "type": proxy_type,
            "host": host,
            "port": port,
            "username": username,
            "password": password
        }
        self.save()

    def get_proxy(self) -> Dict:
        return self.data.get("proxy", {
            "enabled": False,
            "type": "socks5",
            "host": "",
            "port": 0,
            "username": "",
            "password": ""
        })

    def disable_proxy(self):
        proxy = self.get_proxy()
        proxy["enabled"] = False
        self.data["proxy"] = proxy
        self.save()
