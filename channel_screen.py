import threading
import requests
from io import BytesIO
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.image import Image
from kivy.uix.button import Button
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.graphics import Color, Rectangle
from kivy.uix.screenmanager import Screen
from kivy.app import App

from servers import HEADERS
from youtube_api import search_videos, get_channel_details
from thumbnails import load_proxy_thumbnail
from widgets import (get_scroll_top_offset, restore_scroll_top_offset, ScrollLoadGuard,
                      is_subscribed, toggle_subscription)


def _sniff_ext(url, raw):
    """Определяет формат картинки по сигнатуре (у URL googleusercontent нет расширения)."""
    if raw[:4] == b'\x89PNG':
        return 'png'
    if raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
        return 'webp'
    if raw[:3] == b'\xff\xd8\xff':
        return 'jpg'
    low = url.lower()
    if '.png' in low:
        return 'png'
    if '.webp' in low:
        return 'webp'
    return 'jpg'


class ChannelVideoRow(BoxLayout):
    def __init__(self, video_data, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'horizontal'
        self.size_hint_y = None
        self.height = 95
        self.spacing = 10
        self.padding = (5, 5, 5, 5)
        self.video_data = video_data

        self.thumb = Image(source='', allow_stretch=True, keep_ratio=False, size_hint_x=None, width=140)
        load_proxy_thumbnail(video_data['id'], self.thumb)
        self.add_widget(self.thumb)

        meta = BoxLayout(orientation='vertical', spacing=2)
        self.lbl_title = Label(text=video_data['title'], font_size='13sp', bold=True, color=(1, 1, 1, 1), halign='left', valign='top', shorten=True, shorten_from='right')
        self.lbl_title.bind(width=lambda idx, w: setattr(self.lbl_title, 'text_size', (w, None)))

        self.lbl_views = Label(text=f"{video_data.get('duration', '--:-- мин')} • Видео автора", font_size='11sp', color=(0.6, 0.6, 0.6, 1), halign='left')
        self.lbl_views.bind(width=lambda idx, w: setattr(self.lbl_views, 'text_size', (w, None)))

        meta.add_widget(self.lbl_title)
        meta.add_widget(self.lbl_views)
        self.add_widget(meta)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            app = App.get_running_app()
            if hasattr(app, 'on_video_selected'):
                app.on_video_selected(self.video_data)
            return True
        return super().on_touch_down(touch)


class PyTubeChannelScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.author_name = ""
        self.author_id = ""
        self.avatar_url = ""
        self.next_continuation = None
        self._gen = 0                  # номер сессии открытия канала (защита от гонок)
        self._is_loading = False
        self._first_failed = False
        self._next_failed = False
        self._seen_ids = set()
        self._scroll_load_guard = ScrollLoadGuard(px_threshold=450, cooldown=1.0)

        self.scroll = ScrollView(do_scroll_x=False, do_scroll_y=True)
        self.container = BoxLayout(orientation='vertical', size_hint_y=None, spacing=10)
        self.container.bind(minimum_height=self.container.setter('height'))

        with self.container.canvas.before:
            Color(0.08, 0.08, 0.08, 1)
            self.bg_rect = Rectangle(size=self.container.size, pos=self.container.pos)
        self.container.bind(size=self._update_bg, pos=self._update_bg)

        btn_back = Button(text="[<] Назад к главной ленте", font_size='12sp', size_hint_y=None, height=35, background_color=(0.2, 0.2, 0.2, 1))
        btn_back.bind(on_press=self.go_back)
        self.container.add_widget(btn_back)

        # Баннер: тёмная подложка + картинка поверх
        self.banner_box = BoxLayout(size_hint_y=None, height=75)
        with self.banner_box.canvas.before:
            Color(0.14, 0.14, 0.14, 1)
            self.banner_rect = Rectangle(size=self.banner_box.size, pos=self.banner_box.pos)
        self.banner_box.bind(size=self._update_banner_geo, pos=self._update_banner_geo)
        self.banner = Image(allow_stretch=True, keep_ratio=False, opacity=0)
        self.banner_box.add_widget(self.banner)
        self.container.add_widget(self.banner_box)

        # Инфо автора
        self.info_layout = BoxLayout(orientation='horizontal', size_hint_y=None, height=70, padding=(10, 0, 10, 0), spacing=12)

        self.avatar_box = BoxLayout(size_hint_x=None, width=65)
        with self.avatar_box.canvas.before:
            Color(0.12, 0.12, 0.12, 1)
            self.avatar_rect = Rectangle(size=(65, 65), pos=self.avatar_box.pos)
        self.avatar_box.bind(pos=self._update_avatar_geo, size=self._update_avatar_geo)

        self.avatar = Image(allow_stretch=True, keep_ratio=False, opacity=0)
        self.avatar_box.add_widget(self.avatar)

        text_box = BoxLayout(orientation='vertical', spacing=2, pos_hint={'center_y': 0.5})
        self.lbl_channel_name = Label(text="", font_size='15sp', bold=True, color=(1, 1, 1, 1), halign='left')
        self.lbl_channel_name.bind(width=lambda idx, w: setattr(self.lbl_channel_name, 'text_size', (w, None)))

        self.lbl_subs_count = Label(text="", font_size='12sp', color=(0.6, 0.6, 0.6, 1), halign='left')
        self.lbl_subs_count.bind(width=lambda idx, w: setattr(self.lbl_subs_count, 'text_size', (w, None)))

        self.lbl_desc = Label(text="", font_size='11sp', color=(0.5, 0.5, 0.5, 1), halign='left', shorten=True)
        self.lbl_desc.bind(width=lambda idx, w: setattr(self.lbl_desc, 'text_size', (w, None)))

        text_box.add_widget(self.lbl_channel_name)
        text_box.add_widget(self.lbl_subs_count)
        text_box.add_widget(self.lbl_desc)

        self.btn_subscribe = Button(text="Подписаться", font_size='10sp', size_hint_x=None,
                                    width=105, height=34, background_normal='',
                                    background_color=(0.9, 0.12, 0.12, 1))
        self.btn_subscribe.bind(on_release=self._toggle_subscription)
        self.info_layout.add_widget(self.avatar_box)
        self.info_layout.add_widget(text_box)
        self.info_layout.add_widget(self.btn_subscribe)
        self.container.add_widget(self.info_layout)

        self.container.add_widget(Label(text="ЗАГРУЖЕННЫЕ ВИДЕО", font_size='12sp', bold=True, color=(0.4, 0.7, 1, 1), size_hint_y=None, height=20, halign='left'))

        self.videos_layout = BoxLayout(orientation='vertical', size_hint_y=None, spacing=8)
        self.videos_layout.bind(minimum_height=self.videos_layout.setter('height'))
        self.container.add_widget(self.videos_layout)

        # Кнопка только для повтора после ошибки сети
        self.btn_retry = Button(
            text="Повторить", font_size='13sp', size_hint_y=None, height=45,
            background_color=(0.2, 0.2, 0.2, 1), color=(0.4, 0.7, 1, 1)
        )
        self.btn_retry.bind(on_press=self._on_retry_pressed)

        self.lbl_loading = Label(
            text="Загрузка...", font_size='13sp', bold=True,
            color=(0.4, 0.7, 1, 1), size_hint_y=None, height=36,
            halign='center', valign='middle',
        )

        self.scroll.add_widget(self.container)
        self.scroll.bind(scroll_y=self._on_scroll)
        self.add_widget(self.scroll)

    def _refresh_subscription_button(self):
        subscribed = is_subscribed(self.author_id)
        self.btn_subscribe.text = "Вы подписаны" if subscribed else "Подписаться"
        self.btn_subscribe.background_color = (0.28, 0.28, 0.28, 1) if subscribed else (0.9, 0.12, 0.12, 1)
        self.btn_subscribe.disabled = not bool(self.author_id)

    def _toggle_subscription(self, *_):
        if not self.author_id:
            return
        avatar_url = getattr(self, "avatar_url", "")
        toggle_subscription(self.author_id, self.author_name, self.lbl_subs_count.text, avatar_url)
        self._refresh_subscription_button()

    # ---------- геометрия ----------
    def _update_bg(self, instance, value):
        self.bg_rect.size = instance.size
        self.bg_rect.pos = instance.pos

    def _update_banner_geo(self, instance, value):
        self.banner_rect.size = instance.size
        self.banner_rect.pos = instance.pos

    def _update_avatar_geo(self, instance, value):
        self.avatar_rect.pos = instance.pos
        self.avatar_rect.size = instance.size

    # ---------- открытие канала ----------
    def open_channel_data(self, name, subs, avatar_texture, author_id="", avatar_url=""):
        self._gen += 1
        self.author_name = name
        self.author_id = author_id or ""
        self.next_continuation = None
        self._is_loading = False
        self._first_failed = False
        self._next_failed = False
        self._seen_ids = set()
        self._scroll_load_guard.reset(self.scroll)

        self.lbl_channel_name.text = name
        self.lbl_subs_count.text = subs
        self.avatar_url = avatar_url or ""
        self._refresh_subscription_button()
        self.lbl_desc.text = "Загрузка описания..." if self.author_id else ""
        self.avatar.texture = avatar_texture
        self.avatar.opacity = 1 if avatar_texture else 0
        self.banner.texture = None
        self.banner.opacity = 0

        self._detach_retry()
        self.videos_layout.clear_widgets()
        self.scroll.scroll_y = 1.0
        self._load_first()

    @staticmethod
    def _subs_unknown(text):
        t = (text or "").strip().lower()
        return (not t) or "скрыто" in t or t.startswith("подписчики")

    # ---------- первая страница ----------
    def _load_first(self):
        self._is_loading = True
        self._first_failed = False
        self._next_failed = False
        self._detach_retry()
        self.videos_layout.clear_widgets()
        self.videos_layout.add_widget(Label(text="Загрузка роликов автора...", color=(0.6, 0.6, 0.6, 1), size_hint_y=None, height=40))

        gen = self._gen
        author_id = self.author_id
        name = self.author_name

        def worker():
            if author_id:
                details = get_channel_details(author_id)
            else:
                # ID канала неизвестен -> запасной вариант: поиск по имени (без подгрузки)
                vids = search_videos(name)
                details = {"banner_url": "", "description": "", "subscribers": "", "videos": vids,
                           "continuation": None, "error": None if vids else "Видео не найдены"}

            def update_ui(dt):
                if gen != self._gen:
                    return
                self._is_loading = False
                self.videos_layout.clear_widgets()

                if author_id:
                    thumbs = details.get("authorThumbnails") or details.get("author_thumbnails") or []
                    if isinstance(thumbs, list) and thumbs:
                        self.avatar_url = (thumbs[-1].get("url") or "") if isinstance(thumbs[-1], dict) else ""
                        if self.avatar_url:
                            self._download_channel_avatar(self.avatar_url, gen)
                    desc = " ".join((details.get("description") or "").split())
                    self.lbl_desc.text = (desc[:200] + "…") if len(desc) > 200 else (desc or "Описание отсутствует")
                if details.get("subscribers") and self._subs_unknown(self.lbl_subs_count.text):
                    self.lbl_subs_count.text = details["subscribers"]
                elif self.lbl_subs_count.text.strip().lower().startswith("подписчики"):
                    self.lbl_subs_count.text = ""

                added = self._add_videos(details.get("videos", []))
                self.next_continuation = details.get("continuation")
                if not added:
                    if details.get("error"):
                        self._first_failed = True
                        self.videos_layout.add_widget(Label(
                            text=f"Не удалось загрузить видео:\n{details['error']}", font_size='12sp',
                            color=(1, 0.5, 0.5, 1), halign='center', size_hint_y=None, height=45))
                        self._attach_retry()
                    else:
                        self.videos_layout.add_widget(Label(text="У канала нет видео.", color=(0.5, 0.5, 0.5, 1), size_hint_y=None, height=40))

            Clock.schedule_once(update_ui)

            if details.get("banner_url"):
                self._download_banner(details["banner_url"], gen)

        threading.Thread(target=worker, daemon=True).start()

    # ---------- подгрузка (continuation) ----------
    def _on_scroll(self, scroll, value):
        if (self._is_loading or self._first_failed or self._next_failed
                or not self.next_continuation or not self.author_id):
            self._scroll_load_guard.sync(scroll)
            return

        if self._scroll_load_guard.should_trigger(scroll):
            self._load_next()

    def _load_next(self):
        if self._is_loading or not self.next_continuation:
            return
        self._is_loading = True
        self._next_failed = False
        self._detach_retry()
        if not self.lbl_loading.parent:
            self.videos_layout.add_widget(self.lbl_loading)

        gen = self._gen
        token = self.next_continuation
        author_id = self.author_id

        def worker():
            details = get_channel_details(author_id, continuation=token)

            def update_ui(dt):
                if gen != self._gen:
                    return
                if self.lbl_loading.parent:
                    self.lbl_loading.parent.remove_widget(self.lbl_loading)

                if details.get("error") and not details.get("videos"):
                    # токен сохраняем для повтора
                    self._is_loading = False
                    self._next_failed = True
                    self._attach_retry(f"Ошибка: {details['error']}. Повторить")
                    return

                top_offset = get_scroll_top_offset(self.scroll)
                self._add_videos(details.get("videos", []))
                self.next_continuation = details.get("continuation")

                def release():
                    if gen == self._gen:
                        self._is_loading = False

                # флаг загрузки держим до восстановления позиции прокрутки
                restore_scroll_top_offset(self.scroll, top_offset, on_done=release)

            Clock.schedule_once(update_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _add_videos(self, videos):
        added = 0
        for v in videos:
            vid = v.get("id")
            if not vid or vid in self._seen_ids:
                continue
            self._seen_ids.add(vid)
            self.videos_layout.add_widget(ChannelVideoRow(video_data=v))
            added += 1
        return added

    # ---------- кнопка «Повторить» ----------
    def _attach_retry(self, text="Повторить"):
        self._detach_retry()
        self.btn_retry.text = text
        self.videos_layout.add_widget(self.btn_retry)

    def _detach_retry(self):
        if self.btn_retry.parent:
            self.btn_retry.parent.remove_widget(self.btn_retry)

    def _on_retry_pressed(self, *args):
        if self._is_loading:
            return
        if self._first_failed:
            self._load_first()
        else:
            self._next_failed = False
            self._load_next()

    def _download_channel_avatar(self, url, gen):
        def worker():
            try:
                response = requests.get(url, headers=HEADERS, verify=False, timeout=7)
                response.raise_for_status()
                raw = response.content
                ext = _sniff_ext(url, raw)
                def apply_texture(dt):
                    if gen != self._gen:
                        return
                    try:
                        self.avatar.texture = CoreImage(BytesIO(raw), ext=ext).texture
                        self.avatar.opacity = 1
                    except Exception:
                        pass
                Clock.schedule_once(apply_texture)
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()

    # ---------- баннер ----------
    def _download_banner(self, url, gen):
        try:
            r = requests.get(url, headers=HEADERS, verify=False, timeout=6)
            if r.status_code != 200 or gen != self._gen:
                return
            raw = r.content
            ext = _sniff_ext(url, raw)

            def apply_texture(dt):
                if gen != self._gen:
                    return
                try:
                    self.banner.texture = CoreImage(BytesIO(raw), ext=ext).texture
                    self.banner.opacity = 1
                except Exception:
                    pass

            Clock.schedule_once(apply_texture)
        except Exception:
            pass

    def go_back(self, instance):
        app = App.get_running_app()
        if hasattr(app, 'sm'):
            app.sm.current = 'main_screen'
