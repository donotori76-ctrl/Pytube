import threading
import requests
from io import BytesIO
from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.image import Image
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.uix.dropdown import DropDown
from kivy.uix.anchorlayout import AnchorLayout
from kivy.core.image import Image as CoreImage
from kivy.graphics import Color, Rectangle

from servers import init_active_server, get_current_base_url, HEADERS
from youtube_api import get_trending, search_videos, get_stream_url, get_channel_details
from thumbnails import load_proxy_thumbnail
from player import PyTubePlayerScreen
from channel_screen import PyTubeChannelScreen
from widgets import (get_scroll_top_offset, restore_scroll_top_offset, ScrollLoadGuard,
                      get_all_subscriptions, update_subscription_avatar)

Window.clearcolor = (0.05, 0.05, 0.05, 1)
Window.size = (400, 700)

class VideoCard(BoxLayout):
    def __init__(self, video_data, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'vertical'
        self.size_hint_y = None
        self.height = 275
        self.padding = 10
        self.spacing = 5
        self.video_data = video_data

        self.thumb = Image(source='', allow_stretch=True, keep_ratio=False, size_hint_y=None, height=180)
        load_proxy_thumbnail(video_data['id'], self.thumb)
        self.add_widget(self.thumb)

        meta = BoxLayout(orientation='vertical', spacing=2)
        title = Label(text=video_data['title'], font_size='14sp', color=(1, 1, 1, 1), halign='left', valign='top', shorten=True, shorten_from='right')
        title.bind(width=lambda idx, w: setattr(title, 'text_size', (w, None)))
        
        author = Label(text=video_data['author'], font_size='12sp', color=(0.6, 0.6, 0.6, 1), halign='left', valign='middle')
        author.bind(width=lambda idx, w: setattr(author, 'text_size', (w, None)))

        duration = Label(text=video_data.get('duration', '--:-- мин'), font_size='11sp', color=(0.4, 0.7, 1, 1), halign='left', valign='middle')
        duration.bind(width=lambda idx, w: setattr(duration, 'text_size', (w, None)))
        
        meta.add_widget(title)
        meta.add_widget(author)
        meta.add_widget(duration)
        self.add_widget(meta)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            app = App.get_running_app()
            if hasattr(app, 'on_video_selected'):
                app.on_video_selected(self.video_data)
            return True
        return super().on_touch_down(touch)

class SubscriptionChannelCard(BoxLayout):
    """Карточка канала из локального списка подписок."""

    def __init__(self, subscription, **kwargs):
        super().__init__(**kwargs)
        self.subscription = subscription or {}
        self.author_id = str(self.subscription.get("author_id") or "")
        self.channel_name = self.subscription.get("name") or "Неизвестный канал"
        self.subs_text = self.subscription.get("subs") or ""
        self.avatar_url = self.subscription.get("avatar_url") or ""
        self.orientation = "horizontal"
        self.size_hint_y = None
        self.height = 68
        self.padding = (9, 7)
        self.spacing = 10

        self.avatar_box = BoxLayout(size_hint=(None, None), size=(50, 50))
        with self.avatar_box.canvas.before:
            Color(0.12, 0.12, 0.12, 1)
            self._avatar_bg = Rectangle(pos=self.avatar_box.pos, size=self.avatar_box.size)
        self.avatar_box.bind(pos=self._sync_avatar_bg, size=self._sync_avatar_bg)
        self.avatar = Image(allow_stretch=True, keep_ratio=False, opacity=0)
        self.avatar_box.add_widget(self.avatar)
        self.add_widget(self.avatar_box)

        details = BoxLayout(orientation="vertical", spacing=1)
        self.name_label = Label(
            text=self.channel_name, bold=True, font_size="14sp",
            color=(1, 1, 1, 1), halign="left", valign="bottom",
            shorten=True, shorten_from="right",
        )
        self.name_label.bind(size=lambda w, s: setattr(w, "text_size", s))
        self.subs_label = Label(
            text=self.subs_text or "Количество подписчиков неизвестно",
            font_size="11sp", color=(0.62, 0.62, 0.62, 1),
            halign="left", valign="top",
        )
        self.subs_label.bind(size=lambda w, s: setattr(w, "text_size", s))
        details.add_widget(self.name_label)
        details.add_widget(self.subs_label)
        self.add_widget(details)

        self.unsubscribe_button = Button(
            text="Вы подписаны", size_hint=(None, None), size=(112, 38),
            font_size="10sp", background_normal="",
            background_color=(0.28, 0.28, 0.28, 1),
        )
        self.unsubscribe_button.bind(on_release=self._unsubscribe)
        self.add_widget(self.unsubscribe_button)

        if self.avatar_url:
            threading.Thread(target=self._load_avatar, daemon=True).start()
        elif self.author_id:
            threading.Thread(target=self._resolve_avatar_url, daemon=True).start()

    def _sync_avatar_bg(self, *_):
        self._avatar_bg.pos = self.avatar_box.pos
        self._avatar_bg.size = self.avatar_box.size

    def _load_avatar(self):
        try:
            response = requests.get(self.avatar_url, headers=HEADERS, timeout=7, verify=False)
            response.raise_for_status()
            lower_url = self.avatar_url.lower().split("?", 1)[0]
            ext = "webp" if ".webp" in lower_url else ("png" if ".png" in lower_url else "jpg")
            texture = CoreImage(BytesIO(response.content), ext=ext).texture
            def apply_texture(dt):
                self.avatar.texture = texture
                self.avatar.opacity = 1
            Clock.schedule_once(apply_texture)
        except Exception:
            pass

    def _resolve_avatar_url(self):
        """Если URL не сохранён, получает authorThumbnails из Invidious API."""
        try:
            base = get_current_base_url().rstrip("/")
            response = requests.get(
                f"{base}/api/v1/channels/{self.author_id}",
                headers=HEADERS, timeout=8, verify=False,
            )
            response.raise_for_status()
            payload = response.json()
            thumbnails = payload.get("authorThumbnails") or []
            if not thumbnails:
                return
            chosen = thumbnails[-1]
            url = chosen.get("url", "") if isinstance(chosen, dict) else ""
            if not url:
                return
            self.avatar_url = url
            self.subscription["avatar_url"] = url
            update_subscription_avatar(self.author_id, url)
            self._load_avatar()
        except Exception:
            pass

    def _unsubscribe(self, *_):
        from widgets import toggle_subscription
        if self.author_id:
            toggle_subscription(
                self.author_id, self.channel_name, self.subs_text, self.avatar_url
            )
        app = App.get_running_app()
        if app and hasattr(app, "remove_subscription_card"):
            app.remove_subscription_card(self)

    def on_touch_down(self, touch):
        if self.unsubscribe_button.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        if self.collide_point(*touch.pos):
            app = App.get_running_app()
            if app and self.author_id:
                app.channel_screen.open_channel_data(
                    self.channel_name, self.subs_text, self.avatar.texture, self.author_id,
                    self.avatar_url,
                )
                app.sm.current = "channel_screen"
            return True
        return super().on_touch_down(touch)


class MainScreen(Screen):
    pass

class PyTubeApp(App):
    def build(self):
        self.title = "PyTube"
        self.sm = ScreenManager()
        self.current_query = ""
        self._feed_mode = "home"

        # Состояние бесконечной ленты
        self._is_loading_feed = False
        self._feed_gen = 0            # номер текущей «сессии» ленты (отсекает устаревшие ответы)
        self._seen_ids = set()        # id уже показанных видео (фильтр дубликатов)
        self._search_page = 1         # текущая страница поиска
        self._feed_exhausted = False  # у поиска закончились новые результаты
        self._feed_scroll_guard = ScrollLoadGuard(px_threshold=450, cooldown=1.0)
        self._feed_loading_label = Label(
            text="Загрузка...", font_size="14sp", bold=True,
            color=(0.4, 0.7, 1, 1), size_hint_y=None, height=40,
            halign="center", valign="middle",
        )

        main_screen = MainScreen(name='main_screen')
        main_layout = BoxLayout(orientation='vertical', padding=5, spacing=5)

        header = BoxLayout(size_hint_y=None, height=50, spacing=6)
        logo = Button(text="PyTube", font_size='16sp', bold=True, color=(1, 0.2, 0.2, 1), size_hint_x=0.25, background_color=(0, 0, 0, 0))
        logo.bind(on_press=self.reset_to_trending)
        
        self.search_input = TextInput(hint_text="Поиск...", text_validate_unfocus=False, multiline=False, background_color=(0.25, 0.25, 0.25, 1), foreground_color=(1, 1, 1, 1), hint_text_color=(0.6, 0.6, 0.6, 1), size_hint_x=0.55, height=40, pos_hint={'center_y': 0.5})
        self.search_input.bind(on_text_validate=self.perform_search)
        
        btn_search = Button(text="Найти", size_hint_x=0.16, height=40, pos_hint={'center_y': 0.5}, background_color=(0.35, 0.35, 0.35, 1))
        btn_search.bind(on_press=self.perform_search)

        self.menu_dropdown = DropDown(auto_width=False, width=150)
        for item_text, callback in (("Главная", self.reset_to_trending), ("Подписки", self.show_subscriptions)):
            item = Button(text=item_text, size_hint_y=None, height=42, background_color=(0.18, 0.18, 0.18, 1))
            item.bind(on_release=lambda btn, cb=callback: (self.menu_dropdown.dismiss(), cb(btn)))
            self.menu_dropdown.add_widget(item)
        btn_menu = Button(text="...", size_hint_x=0.10, height=40, font_size='16sp', bold=True, background_color=(0.25, 0.25, 0.25, 1))
        btn_menu.bind(on_release=self.menu_dropdown.open)

        header.add_widget(logo)
        header.add_widget(self.search_input)
        header.add_widget(btn_search)
        header.add_widget(btn_menu)
        main_layout.add_widget(header)

        self.scroll = ScrollView(do_scroll_x=False, do_scroll_y=True)
        self.feed_layout = BoxLayout(orientation='vertical', size_hint_y=None, spacing=15)
        self.feed_layout.bind(minimum_height=self.feed_layout.setter('height'))
        
        self.scroll.add_widget(self.feed_layout)
        self.scroll.bind(scroll_y=self._on_feed_scroll)
        main_layout.add_widget(self.scroll)
        main_screen.add_widget(main_layout)

        self.player_screen = PyTubePlayerScreen(name='player_screen')
        self.channel_screen = PyTubeChannelScreen(name='channel_screen')
        
        self.sm.add_widget(main_screen)
        self.sm.add_widget(self.player_screen)
        self.sm.add_widget(self.channel_screen)

        Clock.schedule_interval(self._link_channel_click, 0.5)

        threading.Thread(target=self._bg_init, daemon=True).start()
        return self.sm

    def _bg_init(self):
        init_active_server()
        Clock.schedule_once(lambda dt: self.load_feed(get_trending, append=False), 0.1)

    def _link_channel_click(self, dt):
        if hasattr(self, 'player_screen') and hasattr(self.player_screen, 'channel_block'):
            block = self.player_screen.channel_block
            if not hasattr(block, '_linked'):
                def on_block_touch(instance, touch):
                    if instance.collide_point(*touch.pos) and instance.author_name:
                        # Принудительно выключаем видеопоток, чтобы он не играл на фоне канала
                        self.player_screen.close_player()
                        
                        self.channel_screen.open_channel_data(
                            instance.author_name,
                            instance.lbl_subs.text.replace("• ", ""),
                            instance.avatar.texture,
                            instance.author_id,
                            getattr(instance, "avatar_url", ""),
                        )
                        self.sm.current = 'channel_screen'
                        return True
                    return False
                block.bind(on_touch_down=on_block_touch)
                block._linked = True
                return False  # блок привязан -> снимаем таймер с Clock

    # ---------------------------------------------------------- лента
    def _on_feed_scroll(self, scroll, value):
        """Подгружает ленту при движении вниз в пределах 450 px от дна."""
        if (self._is_loading_feed or self._feed_exhausted or not self._seen_ids
                or self.feed_layout.height <= self.scroll.height
                or self.sm.current != 'main_screen' or self._feed_mode != 'home'):
            self._feed_scroll_guard.sync(scroll)
            return

        if self._feed_scroll_guard.should_trigger(scroll):
            self.load_more_videos(None)

    def load_feed(self, api_func, *args, append=False, page=None):
        if append:
            gen = self._feed_gen
        else:
            self._feed_gen += 1
            gen = self._feed_gen
            self._feed_scroll_guard.reset(self.scroll)
            self._seen_ids = set()
            self._feed_exhausted = False
            if self._feed_loading_label.parent is self.feed_layout:
                self.feed_layout.remove_widget(self._feed_loading_label)
        self._is_loading_feed = True
        if append:
            if self._feed_loading_label.parent is None:
                self.feed_layout.add_widget(self._feed_loading_label)

        def worker():
            try: videos = api_func(*args) if args else api_func()
            except Exception: videos = []
                
            def update_ui(dt):
                if gen != self._feed_gen:
                    return  # пришёл устаревший ответ (пользователь уже начал новый поиск)

                # Убираем индикатор до вставки карточек, чтобы он оставался последним во время запроса.
                if self._feed_loading_label.parent is self.feed_layout:
                    self.feed_layout.remove_widget(self._feed_loading_label)

                # Фильтр дубликатов по id
                fresh = []
                for v in videos:
                    vid = v.get('id')
                    if vid and vid not in self._seen_ids:
                        self._seen_ids.add(vid)
                        fresh.append(v)

                if not append:
                    self.feed_layout.clear_widgets()
                    self.scroll.scroll_y = 1.0
                    if not fresh:
                        self.feed_layout.add_widget(Label(text="Лента пуста.", color=(0.6, 0.6, 0.6, 1), size_hint_y=None, height=50))
                    else:
                        for v in fresh:
                            self.feed_layout.add_widget(VideoCard(video_data=v))
                    self._is_loading_feed = False
                    return

                # append: новых видео нет
                if not fresh:
                    if self.current_query:
                        self._feed_exhausted = True  # страницы поиска кончились
                    self._is_loading_feed = False
                    return

                top_offset = get_scroll_top_offset(self.scroll)
                for v in fresh:
                    self.feed_layout.add_widget(VideoCard(video_data=v))
                if page is not None:
                    self._search_page = page

                def release():
                    if gen == self._feed_gen:
                        self._is_loading_feed = False

                # флаг загрузки держим до восстановления позиции, чтобы не словить повторный триггер
                restore_scroll_top_offset(self.scroll, top_offset, on_done=release)
            Clock.schedule_once(update_ui)
        threading.Thread(target=worker, daemon=True).start()

    def perform_search(self, instance):
        self._feed_mode = "home"
        self.current_query = self.search_input.text.strip()
        self._search_page = 1
        self.feed_layout.clear_widgets()
        self.feed_layout.add_widget(Label(text="Поиск...", color=(1, 1, 1, 1), size_hint_y=None, height=50))
        if self.current_query:
            self.load_feed(search_videos, self.current_query, append=False)
        else:
            self.load_feed(get_trending, append=False)

    def load_more_videos(self, instance):
        if self._is_loading_feed:
            return
        if self.current_query:
            next_page = self._search_page + 1
            self.load_feed(search_videos, self.current_query, next_page, append=True, page=next_page)
        else:
            self.load_feed(get_trending, append=True)

    def _show_subscriptions_empty(self):
        self.feed_layout.clear_widgets()
        holder = AnchorLayout(
            anchor_x="center", anchor_y="center",
            size_hint_y=None, height=max(self.scroll.height, 240),
        )
        holder.add_widget(Label(
            text="Тут пока что пусто. Подпишитесь, и заходите на аккаунт!",
            color=(0.72, 0.72, 0.72, 1), halign="center", valign="middle",
            text_size=(self.scroll.width * 0.85, None),
            size_hint=(0.85, None), height=70,
        ))
        self.feed_layout.add_widget(holder)

    def remove_subscription_card(self, card):
        if card.parent is self.feed_layout:
            self.feed_layout.remove_widget(card)
        if not any(isinstance(child, SubscriptionChannelCard)
                   for child in self.feed_layout.children):
            self._show_subscriptions_empty()

    def show_subscriptions(self, instance=None):
        self._feed_mode = "subscriptions"
        self.current_query = ""
        self._feed_gen += 1
        self._is_loading_feed = False
        self._feed_exhausted = True
        self._seen_ids = set()
        self.feed_layout.clear_widgets()

        subscriptions = get_all_subscriptions()
        if not subscriptions:
            self._show_subscriptions_empty()
            self.scroll.scroll_y = 1.0
            return

        for subscription in subscriptions:
            self.feed_layout.add_widget(SubscriptionChannelCard(subscription))
        self.scroll.scroll_y = 1.0

    def reset_to_trending(self, instance):
        self._feed_mode = "home"
        self.search_input.text = ""
        self.current_query = ""
        self._search_page = 1
        self.feed_layout.clear_widgets()
        self.feed_layout.add_widget(Label(text="Загрузка...", color=(1, 1, 1, 1), size_hint_y=None, height=50))
        self.load_feed(get_trending, append=False)

    def on_video_selected(self, video_data):
        self.sm.current = 'player_screen'
        self.player_screen.play_video("", video_data['id'], fallback_data=video_data)
        def worker():
            try: stream_url = get_stream_url(video_data['id'])
            except Exception: stream_url = None
            Clock.schedule_once(lambda dt: self.player_screen.play_video(stream_url, video_data['id']), 0.05)
        threading.Thread(target=worker, daemon=True).start()

if __name__ == '__main__':
    PyTubeApp().run()
