import os
import json
import random
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

CACHE_FILE = "servers_cache.json"
FALLBACK_URL = "http://144.31.189.129/notPipe.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}

# Полный и чистый список серверов из notPipe.json без проблемных инстансов
LOCAL_BACKUP = {
    "invidious": [
        "http://easys-web.de",
        "http://62.63.228.26:31008",
        "http://95.182.97.252:8024",
        "http://dredgy.au",
        "http://eduardomiguel13.pt",
        "http://73.26.148.72:3000",
        "http://37.114.50.170:3000",
        "http://14.225.212.141:3000",
        "http://14.224.215.173:3000",
        "http://81.56.187.76:30077",
        "http://82.67.118.109:3000",
        "http://41.193.14.3:3000",
        "http://160.236.192.102:3000",
        "http://88.210.10.145:3001",
        "http://213.55.216.127:21388",
        "http://82.69.47.60:31008",
        "http://keltechnas.com",
        "http://amishcrabs.pics",
        "http://stappsworld.com",
        "http://justanas.xyz",
        "http://109.66.233.145",
        "http://5.253.247.182:3000",
        "http://dwyu.tw",
        "http://malooma.bzh",
        "http://77.168.217.209:3000",
        "http://tysstech.com",
        "http://95.182.97.252:8024",
        "http://violethair.org",
        "http://spookyhome.ca",
        "http://culturegremlin.club",
        "http://v4l3nt1nvs.ch",
        "http://nyx.im",
        "http://cyrus-ng.com",
        "http://freeddns.org",
        "http://tjvl.dev",
        "http://163.61.72.21:3000",
        "http://110.12.31.135:53000",
        "http://83.195.77.243:8765",
        "http://189.123.35.175:31008",
        "http://185.114.156.216:30001",
        "http://jshe.net",
        "http://synology.me",
        "http://revivemii.xyz"
    ]
}

# МГНОВЕННЫЙ СТАРТ: изначально закрепляем 100% рабочий хост, чтобы не вешать UI-поток
ACTIVE_SERVER = "http://easys-web.de"

def init_active_server():
    global ACTIVE_SERVER
    
    # Спокойно скачиваем свежий JSON в фоне без выполнения тяжелых пинг-тестов
    try:
        r = requests.get(FALLBACK_URL, headers=HEADERS, verify=False, timeout=2)
        if r.status_code == 200:
            servers_data = r.json()
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(servers_data, f, ensure_ascii=False)
            
            inv_list = servers_data.get("invidious", [])
            
            # Удаляем ложный сервер 82.65.13.217, ломавший стриминг ошибок 500
            if "http://82.65.13.217:7601" in inv_list:
                inv_list.remove("http://82.65.13.217:7601")
            
            # Назначаем случайный сервер из свежего списка
            if inv_list:
                ACTIVE_SERVER = random.choice(inv_list).rstrip('/')
                return ACTIVE_SERVER
    except Exception:
        pass

    # Если удаленный JSON недоступен, берем чистый бэкап
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                inv_list = data.get("invidious", LOCAL_BACKUP["invidious"])
                if "http://82.65.13.217:7601" in inv_list:
                    inv_list.remove("http://82.65.13.217:7601")
                ACTIVE_SERVER = random.choice(inv_list).rstrip('/')
                return ACTIVE_SERVER
        except Exception:
            pass

    ACTIVE_SERVER = random.choice(LOCAL_BACKUP["invidious"]).rstrip('/')
    return ACTIVE_SERVER

def get_current_base_url():
    return ACTIVE_SERVER
