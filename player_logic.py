import threading

from kivy.clock import Clock
from youtube_api import get_video_details, get_trending


def _get_video_id(video_data):
    if not isinstance(video_data, dict):
        return None
    value = (
        video_data.get("videoId")
        or video_data.get("video_id")
        or video_data.get("id")
    )
    if value is None:
        return None
    return str(value)


def _append_similar_videos(player_screen, videos, preserve_scroll=False):
    """Добавляет только новые ролики, не повторяя текущее и уже показанные."""
    from recommendations import PlayerVideoCard
    from widgets import get_scroll_top_offset, restore_scroll_top_offset

    top_offset = None
    if preserve_scroll and player_screen.root_scroll.children:
        top_offset = get_scroll_top_offset(player_screen.root_scroll)

    added = 0
    seen = player_screen._seen_similar_ids

    for video_data in videos or []:
        video_id = _get_video_id(video_data)
        if not video_id:
            continue
        if video_id == str(player_screen.video_id) or video_id in seen:
            continue

        seen.add(video_id)
        card = PlayerVideoCard(video_data=video_data)
        player_screen.similar_layout.add_widget(card)
        added += 1

    if preserve_scroll:
        if added and top_offset is not None:
            generation = player_screen._similar_generation

            def release_loading():
                if player_screen._similar_generation == generation:
                    player_screen._similar_loading = False

            restore_scroll_top_offset(
                player_screen.root_scroll,
                top_offset,
                on_done=release_loading,
            )
        else:
            player_screen._similar_loading = False

    return added


def load_video_meta_async(player_screen, video_id):
    """Фоновый поток сбора расширенной информации и похожих роликов."""
    from widgets import ScrollLoadGuard

    # Новый ролик = новая сессия прокрутки похожих видео.
    if not hasattr(player_screen, "_similar_scroll_guard"):
        player_screen._similar_scroll_guard = ScrollLoadGuard(px_threshold=450, cooldown=1.0)
    player_screen._similar_scroll_guard.reset(getattr(player_screen, "root_scroll", None))
    generation = player_screen._similar_generation

    def bg_worker():
        try:
            info = get_video_details(video_id)
        except Exception:
            info = None

        try:
            similar_videos = get_trending() or []
        except Exception:
            similar_videos = []

        def update_ui(dt):
            if (player_screen.video_id != video_id
                    or player_screen._similar_generation != generation):
                return

            if info:
                player_screen.lbl_title.text = info.get("title", "Без названия")
                player_screen.lbl_meta.text = info.get(
                    "views_and_date", "Информация о просмотрах недоступна"
                )
                player_screen.lbl_likes_count.text = (
                    f"[+] Лайки: {info.get('likes_count', 0)}"
                )
                player_screen.comments_section.set_total_count(
                    info.get("comments_total")
                )

                if player_screen.active_tab == "comments":
                    player_screen.btn_comments.text = "Показать похожие видео"
                else:
                    player_screen.btn_comments.text = "Открыть комментарии видео"

                player_screen.channel_block.update_channel(
                    info.get("author", ""),
                    info.get("subscribers", ""),
                    info.get("author_img"),
                    video_id,
                )
            else:
                player_screen.lbl_meta.text = "Просмотры временно недоступны"
                player_screen.lbl_likes_count.text = "[+] Лайки: 0"

            added = _append_similar_videos(player_screen, similar_videos)
            player_screen._similar_loading = False

        Clock.schedule_once(update_ui)

    threading.Thread(target=bg_worker, daemon=True).start()


def on_similar_scroll(player_screen, value):
    """Подгружает похожие видео при движении вниз в пределах 450 px от дна."""
    from widgets import ScrollLoadGuard

    if not hasattr(player_screen, "_similar_scroll_guard"):
        player_screen._similar_scroll_guard = ScrollLoadGuard(px_threshold=450, cooldown=1.0)

    # Проверяем на каждом событии, даже на вкладке комментариев, чтобы направление
    # было актуальным при переключении вкладок.
    scroll = getattr(player_screen, "root_scroll", None)
    if player_screen.active_tab != "similar":
        player_screen._similar_scroll_guard.sync(scroll)
        return

    if (player_screen._similar_loading or player_screen._similar_exhausted
            or not player_screen.video_id):
        player_screen._similar_scroll_guard.sync(scroll)
        return

    if not player_screen._similar_scroll_guard.should_trigger(scroll):
        return

    player_screen._similar_loading = True
    generation = player_screen._similar_generation
    video_id = player_screen.video_id

    def worker():
        try:
            videos = get_trending() or []
            error = None
        except Exception as exc:
            videos = []
            error = exc

        def apply_results(dt):
            if (player_screen.video_id != video_id
                    or player_screen._similar_generation != generation):
                return

            if error is not None:
                player_screen._similar_loading = False
                return

            added = _append_similar_videos(
                player_screen,
                videos,
                preserve_scroll=True,
            )

            if added == 0:
                # В этой выборке новых ID нет. Разрешаем повторную попытку
                # при следующем движении прокрутки: get_trending() выбирает
                # случайную тему, поэтому следующий вызов может дать другие ролики.
                player_screen._similar_loading = False
            # При успешном добавлении флаг загрузки сбросит helper после
            # восстановления позиции прокрутки.

        Clock.schedule_once(apply_results)

    threading.Thread(target=worker, daemon=True).start()


def toggle_tab_logic(player_screen):
    """Логика безопасного переключения вкладок контента."""
    if player_screen.active_tab == "similar":
        player_screen.active_tab = "comments"
        player_screen.lbl_tab_title.text = "ОБСУЖДЕНИЕ РОЛИКА"
        player_screen.btn_comments.text = "Показать похожие видео"

        player_screen.container.remove_widget(player_screen.similar_layout)
        player_screen.container.add_widget(player_screen.comments_section)

        player_screen.comments_section.load_comments_async(player_screen.video_id)
    else:
        player_screen.active_tab = "similar"
        player_screen.lbl_tab_title.text = "ПОХОЖИЕ ВИДЕО"
        player_screen.btn_comments.text = "Открыть комментарии видео"

        player_screen.container.remove_widget(player_screen.comments_section)
        player_screen.container.add_widget(player_screen.similar_layout)
