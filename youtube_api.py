import html
import random
import re
from urllib.parse import urlparse, urlunparse
import requests
from servers import get_current_base_url, HEADERS

def get_trending():
    topics = ["майнкрафт", "игры", "музыка", "новости", "обзор", "прохождение", "юмор", "технологии", "кино", "наука"]
    random_topic = random.choice(topics)
    videos = search_videos(random_topic)
    if videos:
        random.shuffle(videos)
        return videos
    return []

def search_videos(query):
    base_url = get_current_base_url()
    try:
        r = requests.get(f"{base_url}/api/v1/search", params={"q": query}, headers=HEADERS, verify=False, timeout=5)
        if r.status_code == 200:
            return parse_invidious_videos(r.json())
    except Exception:
        pass
    return []

def parse_invidious_videos(data):
    results = []
    if not isinstance(data, list):
        return results
    for item in data:
        if item.get("type") == "video" or "videoId" in item:
            seconds = item.get("lengthSeconds", 0)
            mins = seconds // 60
            secs = seconds % 60
            duration_str = f"{mins:02d}:{secs:02d} мин" if seconds else "--:-- мин"

            results.append({
                "id": item.get("videoId"),
                "title": item.get("title", "Без названия"),
                "author": item.get("author", "Неизвестный автор"),
                "duration": duration_str
            })
    return results

def get_stream_url(video_id):
    base_url = get_current_base_url()
    try:
        r = requests.get(f"{base_url}/api/v1/videos/{video_id}", headers=HEADERS, verify=False, timeout=5)
        if r.status_code == 200:
            res_data = r.json()
            streams = res_data.get("formatStreams", [])
            target_stream = None
            for s in streams:
                if str(s.get("itag")) == "18":
                    target_stream = s
                    break
            if not target_stream and streams:
                target_stream = streams[0]
            if target_stream and target_stream.get("url"):
                raw_url = target_stream.get("url")
                parsed_raw = urlparse(raw_url)
                parsed_srv = urlparse(base_url)
                return urlunparse(parsed_raw._replace(scheme=parsed_srv.scheme, netloc=parsed_srv.netloc))
    except Exception:
        pass
    return None

def get_video_details(video_id):
    base_url = get_current_base_url()
    try:
        r = requests.get(f"{base_url}/api/v1/videos/{video_id}", headers=HEADERS, verify=False, timeout=4)
        if r.status_code == 200:
            d = r.json()
            
            # 1. Форматирование просмотров
            views = d.get("viewCount", 0)
            views_str = f"{views / 1000000:.1f} млн" if views >= 1000000 else f"{views / 1000:.1f} тыс." if views >= 1000 else str(views)

            # 2. Форматирование лайков
            likes = d.get("likeCount", 0)
            likes_str = f"[+] Лайки: {likes / 1000000:.1f} млн" if likes >= 1000000 else f"[+] Лайки: {likes / 1000:.1f} тыс." if likes >= 1000 else f"[+] Лайки: {likes}"

            # 3. ИСПРАВЛЕНО: Умный сбор подписчиков из разных вариаций ключей Invidious API
            subs_raw = d.get("authorSubCountText", "")
            if not subs_raw:
                subs_num = d.get("authorSubCount", 0) or d.get("subCount", 0)
                if subs_num >= 1000000:
                    subs_raw = f"{subs_num / 1000000:.1f} млн"
                elif subs_num >= 1000:
                    subs_raw = f"{subs_num / 1000:.1f} тыс."
                elif subs_num > 0:
                    subs_raw = str(subs_num)
                else:
                    subs_raw = "инфо скрыто"
            
            # Чистим лишние слова из ответа, если сервер прислал "подписчиков" строкой
            subs_clean = str(subs_raw).lower().replace("подписчиков", "").replace("subscribers", "").strip()

            author_img = ""
            author_thumbnails = d.get("authorThumbnails", [])
            if author_thumbnails:
                img_path = author_thumbnails[0].get("url", "")
                if "ggpht.com" in img_path or "googleusercontent.com" in img_path:
                    author_img = f"{base_url}/ggpht" + img_path.split("com")[-1]
                else:
                    author_img = img_path if img_path.startswith("http") else f"{base_url}{img_path}"

            return {
                "title": d.get("title", "Без названия"),
                "views_and_date": f"{views_str} просмотров • {d.get('publishedText', 'Неизвестно')}",
                "author": d.get("author", "Неизвестный автор"),
                "author_img": author_img,
                "subscribers": f"{subs_clean} подп.",
                "likes_count": f"{likes / 1000000:.1f} млн" if likes >= 1000000 else f"{likes / 1000:.1f} тыс." if likes >= 1000 else str(likes),
                "comments_count": f"Комментарии ({d.get('commentCount', 0)})",
                "comments_total": d.get("commentCount")
            }
    except Exception:
        pass
    return None

_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")

def clean_comment_text(raw):
    """Убирает HTML из комментария: <br> -> \n, остальные теги удаляются, сущности декодируются."""
    if not raw:
        return ""
    text = _BR_RE.sub("\n", str(raw))
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    return text.strip()

def get_video_comments(video_id, continuation=None):
    """
    Возвращает кортеж (comments, next_continuation, error_message).
    error_message is None  -> запрос удался (пустой список = комментариев реально нет).
    error_message не None  -> ошибка/таймаут сервера.
    """
    base_url = get_current_base_url()
    params = {}
    if continuation:
        params["continuation"] = continuation
    try:
        r = requests.get(
            f"{base_url}/api/v1/comments/{video_id}",
            params=params, headers=HEADERS, verify=False, timeout=10
        )
        if r.status_code != 200:
            return [], None, f"Сервер вернул код {r.status_code}"
        data = r.json()
        comments = []
        for c in data.get("comments", []):
            comments.append({
                "author": c.get("author", "Аноним"),
                "text": clean_comment_text(c.get("content", "")),
                "published": c.get("publishedText", "")
            })
        return comments, (data.get("continuation") or None), None
    except requests.exceptions.Timeout:
        return [], None, "Сервер не ответил вовремя (таймаут)"
    except Exception as e:
        return [], None, f"Ошибка загрузки: {type(e).__name__}"
