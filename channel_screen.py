import threading
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.image import Image
from kivy.uix.button import Button
from kivy.clock import Clock
from kivy.graphics import Color, Rectangle
from kivy.uix.screenmanager import Screen
from kivy.app import App

from youtube_api import search_videos
from thumbnails import load_proxy_thumbnail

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

        # Тёмный баннер
        self.banner_box = BoxLayout(size_hint_y=None, height=75)
        with self.banner_box.canvas.before:
            Color(0.14, 0.14, 0.14, 1)
            self.banner_rect = Rectangle(size=self.banner_box.size, pos=self.banner_box.pos)
        self.banner_box.bind(size=self._update_banner_geo, pos=self._update_banner_geo)
        self.container.add_widget(self.banner_box)

        # 2. Инфо автора
        self.info_layout = BoxLayout(orientation='horizontal', size_hint_y=None, height=70, padding=(10, 0, 10, 0), spacing=12)
        
        # ИСПРАВЛЕНО: Аватарка канала теперь тоже в BoxLayout с тёмной подложкой Canvas (прощай, белый макет!)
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
        
        self.lbl_desc = Label(text="Официальный канал автора контента...", font_size='11sp', color=(0.5, 0.5, 0.5, 1), halign='left', shorten=True)
        self.lbl_desc.bind(width=lambda idx, w: setattr(self.lbl_desc, 'text_size', (w, None)))

        text_box.add_widget(self.lbl_channel_name)
        text_box.add_widget(self.lbl_subs_count)
        text_box.add_widget(self.lbl_desc)
        
        self.info_layout.add_widget(self.avatar_box)
        self.info_layout.add_widget(text_box)
        self.container.add_widget(self.info_layout)

        self.container.add_widget(Label(text="ЗАГРУЖЕННЫЕ ВИДЕО", font_size='12sp', bold=True, color=(0.4, 0.7, 1, 1), size_hint_y=None, height=20, halign='left'))

        self.videos_layout = BoxLayout(orientation='vertical', size_hint_y=None, spacing=8)
        self.videos_layout.bind(minimum_height=self.videos_layout.setter('height'))
        self.container.add_widget(self.videos_layout)

        self.btn_more_channel_videos = Button(
            text="Показать ещё видео автора...", font_size='14sp', size_hint_y=None, height=50,
            background_color=(0.2, 0.2, 0.2, 1), color=(1, 1, 1, 1)
        )
        self.btn_more_channel_videos.bind(on_press=self.load_more_channel_chunk)

        self.scroll.add_widget(self.container)
        self.add_widget(self.scroll)

    def _update_bg(self, instance, value):
        self.bg_rect.size = instance.size
        self.bg_rect.pos = instance.pos

    def _update_banner_geo(self, instance, value):
        self.banner_rect.size = instance.size
        self.banner_rect.pos = instance.pos

    def _update_avatar_geo(self, instance, value):
        self.avatar_rect.pos = instance.pos
        self.avatar_rect.size = instance.size

    def open_channel_data(self, name, subs, avatar_texture):
        self.author_name = name
        self.lbl_channel_name.text = name
        self.lbl_subs_count.text = subs
        self.avatar.texture = avatar_texture
        self.avatar.opacity = 1 if avatar_texture else 0
        
        self.videos_layout.clear_widgets()
        if self.btn_more_channel_videos.parent:
            self.container.remove_widget(self.btn_more_channel_videos)
            
        self.videos_layout.add_widget(Label(text="Загрузка роликов автора...", color=(0.6,0.6,0.6,1), size_hint_y=None, height=40))

        def worker():
            data = search_videos(name)
            def update_ui(dt):
                self.videos_layout.clear_widgets()
                if data:
                    for v in data[:10]:
                        row = ChannelVideoRow(video_data=v)
                        self.videos_layout.add_widget(row)
                    self.container.add_widget(self.btn_more_channel_videos)
                else:
                    self.videos_layout.add_widget(Label(text="Не удалось загрузить видео.", color=(0.5,0.5,0.5,1)))
            Clock.schedule_once(update_ui)
        threading.Thread(target=worker, daemon=True).start()

    def load_more_channel_chunk(self, instance):
        old_height = self.container.height
        if self.btn_more_channel_videos.parent:
            self.container.remove_widget(self.btn_more_channel_videos)

        def worker():
            data = search_videos(self.author_name)
            def update_ui(dt):
                if data:
                    for v in data[2:12]:
                        row = ChannelVideoRow(video_data=v)
                        self.videos_layout.add_widget(row)
                    self.container.add_widget(self.btn_more_channel_videos)
                    Clock.schedule_once(lambda dt_s: setattr(self.scroll, 'scroll_y', max(0.0, 1.0 - (old_height / self.container.height))), 0.05)
            Clock.schedule_once(update_ui)
        threading.Thread(target=worker, daemon=True).start()

    def go_back(self, instance):
        app = App.get_running_app()
        if hasattr(app, 'sm'):
            app.sm.current = 'main_screen'
