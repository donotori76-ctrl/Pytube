import html
import random
import re
from urllib.parse import urlparse, urlunparse
import requests
from servers import get_current_base_url, HEADERS

# video_id -> author_id. Заполняется в get_video_details, чтобы ChannelBlock мог узнать
# ID канала, даже если вызывающий код (player_logic) его явно не передал.
_AUTHOR_ID_CACHE = {}


def get_cached_author_id(video_id):
    return _AUTHOR_ID_CACHE.get(video_id, "")


def get_trending():
    topics = ["майнкрафт", "игры", "музыка", "новости", "обзор", "прохождение", "юмор", "технологии", "кино", "наука"]
    random_topic = random.choice(topics)
    videos = search_videos(random_topic) or []

    # Примерно в половине обновлений подмешиваем ролики одного из каналов,
    # на которые пользователь подписан. Импорт локальный, чтобы избежать
    # циклической зависимости widgets -> youtube_api.
    if random.random() < 0.5:
        try:
            from widgets import get_all_subscriptions
            subscriptions = get_all_subscriptions()
            valid_subscriptions = [
                sub for sub in subscriptions
                if isinstance(sub, dict) and sub.get("author_id")
            ]
            if valid_subscriptions:
                subscription = random.choice(valid_subscriptions)
                author_id = str(subscription.get("author_id"))
                subscribed_videos = []
                try:
                    details = get_channel_details(author_id)
                    subscribed_videos = details.get("videos", []) or []
                except Exception:
                    subscribed_videos = []

                # Если канал недоступен через endpoint каналов, пробуем поиск.
                if not subscribed_videos:
                    author_name = (subscription.get("name") or "").strip()
                    if author_name:
                        subscribed_videos = search_videos(author_name)

                for video in subscribed_videos:
                    video.setdefault("author", subscription.get("name") or "Подписанный канал")
                    video.setdefault("author_id", author_id)

                # Вставляем 3–4 ролика (или сколько доступно) в общий пул.
                if subscribed_videos:
                    random.shuffle(subscribed_videos)
                    videos.extend(subscribed_videos[:random.randint(3, 4)])
        except Exception:
            # Подписки не должны ломать загрузку главной ленты.
            pass

    # Убираем дубликаты по video id, сохраняя первый экземпляр.
    unique = []
    seen = set()
    for video in videos:
        video_id = str(video.get("id") or "")
        if video_id and video_id not in seen:
            seen.add(video_id)
            unique.append(video)
    random.shuffle(unique)
    return unique


def search_videos(query, page=1):
    base_url = get_current_base_url()
    params = {"q": query}
    if page and page > 1:
        params["page"] = page
    try:
        r = requests.get(f"{base_url}/api/v1/search", params=params, headers=HEADERS, verify=False, timeout=5)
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
            seconds = item.get("lengthSeconds", 0) or 0
            mins = seconds // 60
            secs = seconds % 60
            duration_str = f"{mins:02d}:{secs:02d} мин" if seconds else "--:-- мин"

            results.append({
                "id": item.get("videoId"),
                "title": item.get("title", "Без названия"),
                "author": item.get("author", "Неизвестный автор"),
                "author_id": item.get("authorId", ""),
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


def _proxy_image_url(img_path, base_url):
    """Прогоняет URL картинки через прокси /ggpht (чтобы грузилось без VPN)."""
    if not img_path:
        return ""
    if "ggpht.com" in img_path or "googleusercontent.com" in img_path:
        return f"{base_url}/ggpht" + img_path.partition(".com")[2]
    return img_path if img_path.startswith("http") else f"{base_url}{img_path}"


def _format_count(num):
    """1234 -> '1.2 тыс.', 2500000 -> '2.5 млн', 0/None -> ''."""
    try:
        num = int(num or 0)
    except (TypeError, ValueError):
        return ""
    if num >= 1000000:
        return f"{num / 1000000:.1f} млн"
    if num >= 1000:
        return f"{num / 1000:.1f} тыс."
    return str(num) if num > 0 else ""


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

            # 3. Подписчики из разных вариаций ключей Invidious API
            subs_hidden = False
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
                    subs_hidden = True

            subs_clean = str(subs_raw).lower().replace("подписчиков", "").replace("subscribers", "").strip()
            subscribers_text = subs_clean if subs_hidden else f"{subs_clean} подп."

            author_img = ""
            author_thumbnails = d.get("authorThumbnails", [])
            if author_thumbnails:
                author_img = _proxy_image_url(author_thumbnails[0].get("url", ""), base_url)

            author_id = d.get("authorId", "")
            if author_id:
                if len(_AUTHOR_ID_CACHE) > 300:
                    _AUTHOR_ID_CACHE.clear()
                _AUTHOR_ID_CACHE[video_id] = author_id

            return {
                "title": d.get("title", "Без названия"),
                "views_and_date": f"{views_str} просмотров • {d.get('publishedText', 'Неизвестно')}",
                "author": d.get("author", "Неизвестный автор"),
                "author_id": author_id,
                "author_img": author_img,
                "subscribers": subscribers_text,
                "likes_count": f"{likes / 1000000:.1f} млн" if likes >= 1000000 else f"{likes / 1000:.1f} тыс." if likes >= 1000 else str(likes),
                "comments_count": f"Комментарии ({d.get('commentCount', 0)})",
                "comments_total": d.get("commentCount")
            }
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- канал

def _describe_error(e):
    if isinstance(e, requests.exceptions.Timeout):
        return "Сервер не ответил вовремя (таймаут)"
    return f"Ошибка загрузки: {type(e).__name__}"


def _get_json(url, params=None, timeout=8):
    r = requests.get(url, params=params, headers=HEADERS, verify=False, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"Сервер вернул код {r.status_code}")
    return r.json()


def _pick_banner(banners, base_url):
    """Выбирает баннер шириной ~640-1060px (самый большой из диапазона), иначе ближайший к 850px."""
    if not banners or not isinstance(banners, list):
        return ""
    valid = [b for b in banners if isinstance(b, dict) and b.get("url")]
    if not valid:
        return ""
    in_range = [b for b in valid if 640 <= (b.get("width") or 0) <= 1060]
    if in_range:
        best = max(in_range, key=lambda b: b.get("width") or 0)
    else:
        best = min(valid, key=lambda b: abs((b.get("width") or 0) - 850))
    return _proxy_image_url(best.get("url", ""), base_url)


def get_channel_details(author_id, continuation=None):
    """
    Первая страница (continuation=None): данные канала (баннер, описание, подписчики) + первая порция видео.
    Подгрузка (continuation задан): только следующая порция видео.

    Возвращает dict:
      banner_url, description, subscribers ("" если неизвестно), videos, continuation, error
    error is None -> запрос удался (пустой videos = видео реально нет).
    """
    result = {
        "banner_url": "",
        "description": "",
        "subscribers": "",
        "videos": [],
        "continuation": None,
        "error": None,
    }
    if not author_id:
        result["error"] = "Не удалось определить ID канала"
        return result

    base_url = get_current_base_url()
    channel_error = None
    latest = None

    if not continuation:
        try:
            d = _get_json(f"{base_url}/api/v1/channels/{author_id}")
            result["banner_url"] = _pick_banner(d.get("authorBanners"), base_url)
            result["description"] = (d.get("description") or "").strip()
            subs = _format_count(d.get("subCount") or d.get("authorSubCount"))
            result["subscribers"] = f"{subs} подп." if subs else ""
            latest = d.get("latestVideos")
        except Exception as e:
            channel_error = _describe_error(e)

    videos_error = None
    try:
        params = {"continuation": continuation} if continuation else None
        v = _get_json(f"{base_url}/api/v1/channels/{author_id}/videos", params=params, timeout=10)
        if isinstance(v, dict):
            result["videos"] = parse_invidious_videos(v.get("videos", []))
            result["continuation"] = v.get("continuation") or None
        elif isinstance(v, list):
            result["videos"] = parse_invidious_videos(v)
    except Exception as e:
        videos_error = _describe_error(e)

    if not result["videos"] and not continuation and isinstance(latest, list):
        result["videos"] = parse_invidious_videos(latest)

    if not result["videos"]:
        result["error"] = videos_error or channel_error
    return result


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
