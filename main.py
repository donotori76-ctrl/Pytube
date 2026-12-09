import threading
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

from servers import init_active_server, get_current_base_url
from youtube_api import get_trending, search_videos, get_stream_url
from thumbnails import load_proxy_thumbnail
from player import PyTubePlayerScreen
from channel_screen import PyTubeChannelScreen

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

class MainScreen(Screen):
    pass

class PyTubeApp(App):
    def build(self):
        self.title = "PyTube"
        self.sm = ScreenManager()
        self.current_query = ""

        main_screen = MainScreen(name='main_screen')
        main_layout = BoxLayout(orientation='vertical', padding=5, spacing=5)

        header = BoxLayout(size_hint_y=None, height=50, spacing=6)
        logo = Button(text="PyTube", font_size='16sp', bold=True, color=(1, 0.2, 0.2, 1), size_hint_x=0.25, background_color=(0, 0, 0, 0))
        logo.bind(on_press=self.reset_to_trending)
        
        self.search_input = TextInput(hint_text="Поиск...", text_validate_unfocus=False, multiline=False, background_color=(0.25, 0.25, 0.25, 1), foreground_color=(1, 1, 1, 1), hint_text_color=(0.6, 0.6, 0.6, 1), size_hint_x=0.55, height=40, pos_hint={'center_y': 0.5})
        self.search_input.bind(on_text_validate=self.perform_search)
        
        btn_search = Button(text="Найти", size_hint_x=0.2, height=40, pos_hint={'center_y': 0.5}, background_color=(0.35, 0.35, 0.35, 1))
        btn_search.bind(on_press=self.perform_search)
        
        header.add_widget(logo)
        header.add_widget(self.search_input)
        header.add_widget(btn_search)
        main_layout.add_widget(header)

        self.scroll = ScrollView(do_scroll_x=False, do_scroll_y=True)
        self.feed_layout = BoxLayout(orientation='vertical', size_hint_y=None, spacing=15)
        self.feed_layout.bind(minimum_height=self.feed_layout.setter('height'))
        
        self.scroll.add_widget(self.feed_layout)
        main_layout.add_widget(self.scroll)
        main_screen.add_widget(main_layout)

        self.btn_more_videos = Button(text="Показать ещё видео...", font_size='14sp', size_hint_y=None, height=50, background_color=(0.2, 0.2, 0.2, 1), color=(1, 1, 1, 1))
        self.btn_more_videos.bind(on_press=self.load_more_videos)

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
                    if instance.collide_point(*touch.pos) and instance.lbl_author.text:
                        # ИСПРАВЛЕНО: Принудительно выключаем видеопоток, чтобы он не играл на фоне канала
                        self.player_screen.close_player()
                        
                        self.channel_screen.open_channel_data(
                            instance.lbl_author.text.replace(instance.lbl_author.text[0] + "  ", ""), 
                            instance.lbl_subs.text.replace("• ", ""), 
                            instance.avatar.texture
                        )
                        self.sm.current = 'channel_screen'
                        return True
                    return False
                block.bind(on_touch_down=on_block_touch)
                block._linked = True

    def load_feed(self, api_func, *args, append=False):
        old_height = self.feed_layout.height if append else 0
        def worker():
            try: videos = api_func(*args) if args else api_func()
            except Exception: videos = []
                
            def update_ui(dt):
                if not append:
                    self.feed_layout.clear_widgets()
                    self.scroll.scroll_y = 1.0 
                if self.btn_more_videos.parent:
                    self.feed_layout.remove_widget(self.btn_more_videos)

                if not videos and not append:
                    self.feed_layout.add_widget(Label(text="Лента пуста.", color=(0.6, 0.6, 0.6, 1), size_hint_y=None, height=50))
                else:
                    for v in videos:
                        card = VideoCard(video_data=v)
                        self.feed_layout.add_widget(card)
                    self.feed_layout.add_widget(self.btn_more_videos)
                    
                    if append and old_height > 0:
                        Clock.schedule_once(lambda dt_s: setattr(self.scroll, 'scroll_y', max(0.0, 1.0 - (old_height / self.feed_layout.height))), 0.05)
            Clock.schedule_once(update_ui)
        threading.Thread(target=worker, daemon=True).start()

    def perform_search(self, instance):
        self.current_query = self.search_input.text.strip()
        self.feed_layout.clear_widgets()
        self.feed_layout.add_widget(Label(text="Поиск...", color=(1, 1, 1, 1), size_hint_y=None, height=50))
        if self.current_query:
            self.load_feed(search_videos, self.current_query, append=False)
        else:
            self.load_feed(get_trending, append=False)

    def load_more_videos(self, instance):
        if self.current_query:
            self.load_feed(search_videos, self.current_query, append=True)
        else:
            self.load_feed(get_trending, append=True)

    def reset_to_trending(self, instance):
        self.search_input.text = ""
        self.current_query = ""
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
