from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.video import Video
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.image import Image
from kivy.clock import Clock
from kivy.graphics import Color, Rectangle, Rotate, PushMatrix, PopMatrix
from kivy.uix.screenmanager import Screen
from kivy.uix.relativelayout import RelativeLayout
from kivy.app import App

from servers import get_current_base_url
from widgets import ChannelBlock, CommentsSection
from recommendations import PlayerVideoCard
from player_logic import load_video_meta_async, on_similar_scroll

# Подключаем вынесенные файлы оверлеев
from overlay import PlaybackOverlay
from controls_overlay import VideoControlsOverlay
from player_state import handle_update_bg, handle_fullscreen_logic, handle_video_touch_logic, reset_timers_logic, hide_widgets_logic

class LoadingSpinner(Label):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.text = "O"  
        self.font_size = '28sp'
        self.bold = True
        self.color = (0.4, 0.7, 1, 0.8) 
        self.size_hint = (None, None)
        self.size = (40, 40)
        self.pos_hint = {'center_x': 0.5, 'center_y': 0.5}
        self.angle = 0
        
        with self.canvas.before:
            PushMatrix()
            self.rotate = Rotate(angle=0, origin=self.center)
        with self.canvas.after:
            PopMatrix()
        self.bind(center=self._update_origin)

    def _update_origin(self, instance, value):
        self.rotate.origin = value

    def start(self):
        self.opacity = 1
        Clock.unschedule(self._rotate)
        Clock.schedule_interval(self._rotate, 1 / 30.0)

    def stop(self):
        self.opacity = 0
        Clock.unschedule(self._rotate)

    def _rotate(self, dt):
        self.angle = (self.angle - 15) % 360
        self.rotate.angle = self.angle


class PyTubePlayerScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.video_id = None
        self.current_url = None
        self.fallback_data = {}
        self.active_tab = "similar"
        self.is_fullscreen = False
        self.autoplay_enabled = True
        self._autoplay_event = None

        # Состояние бесконечного списка похожих видео (используется player_logic.py).
        self._seen_similar_ids = set()
        self._similar_loading = False
        self._similar_exhausted = False
        self._similar_generation = 0

        # Watchdog буферизации и состояние отложенного возобновления.
        self._last_video_pos = None
        self._stall_ticks = 0
        self._is_rebuffering = False
        self._user_paused = False
        self._closing = False
        self._rebuffer_event = None

        self.root_scroll = ScrollView(do_scroll_x=False, do_scroll_y=True)
        
        self.container = BoxLayout(orientation='vertical', padding=10, spacing=8, size_hint_y=None)
        self.container.bind(minimum_height=self.container.setter('height'))

        with self.container.canvas.before:
            Color(0.1, 0.1, 0.1, 1)
            self.bg_rect = Rectangle(size=self.container.size, pos=self.container.pos)
        self.container.bind(size=self._update_bg, pos=self._update_bg)

        # 1. ВОЗВРАЩЕНО: Многослойный контейнер видеоокна со всеми оверлеями перемотки и кнопками!
        self.video_box = RelativeLayout(size_hint_y=None, height=210)
        
        self.video = Video(allow_stretch=True, keep_ratio=True, pos_hint={'x': 0, 'y': 0})
        self.video.color = (0, 0, 0, 1)
        self.video.bind(
            texture=self._on_texture_ready,
            state=self._on_video_state,
            eos=self._on_video_eos,
        )
        self.video.volume = 1.0
        self.video_box.add_widget(self.video)

        self.spinner = LoadingSpinner()
        self.video_box.add_widget(self.spinner)

        # Интеграция центральной кнопки Пауза / Мотор
        self.center_controls = VideoControlsOverlay(video_widget=self.video, reset_timer_callback=self._reset_all_timers)
        self.video_box.add_widget(self.center_controls)

        # Интеграция нижней полосы прогресса перемотки
        self.ui_overlay = PlaybackOverlay(video_widget=self.video)
        self.video_box.add_widget(self.ui_overlay)
        
        self.container.add_widget(self.video_box)

        # 2. Панель кнопок управления ниже плеера
        self.controls_bar = BoxLayout(orientation='horizontal', size_hint_y=None, height=35, spacing=8)
        
        self.btn_back_ui = Button(text="[<] Назад", font_size='12sp', size_hint_x=0.22, background_color=(0.3, 0.3, 0.3, 1))
        self.btn_back_ui.bind(on_press=self.close_player)
        self.controls_bar.add_widget(self.btn_back_ui)

        self.btn_fs = Button(text="[ ] Экран", font_size='12sp', size_hint_x=0.22, background_color=(0.2, 0.5, 0.8, 1))
        self.btn_fs.bind(on_press=self.toggle_fullscreen)
        self.controls_bar.add_widget(self.btn_fs)

        self.btn_likes_ui = Button(text="[+] Лайки: 0", font_size='12sp', size_hint_x=0.4, background_color=(0.2, 0.2, 0.2, 1))
        self.lbl_likes_count = self.btn_likes_ui
        self.controls_bar.add_widget(self.btn_likes_ui)

        self.btn_autoplay = Button(
            text="Авто: ВКЛ", font_size='12sp', size_hint_x=0.22,
            background_normal='', background_color=(0.12, 0.38, 0.78, 1),
        )
        self.btn_autoplay.bind(on_press=self.toggle_autoplay)
        self.controls_bar.add_widget(self.btn_autoplay)
        self.container.add_widget(self.controls_bar)

        # 3. Информация
        self.lbl_title = Label(text="Загрузка...", font_size='14sp', bold=True, color=(1, 1, 1, 1), halign='left', valign='top', size_hint_y=None, height=35)
        self.lbl_title.bind(width=lambda idx, w: setattr(self.lbl_title, 'text_size', (w, None)))
        self.container.add_widget(self.lbl_title)

        self.lbl_meta = Label(text="", font_size='11sp', color=(0.6, 0.6, 0.6, 1), halign='left', valign='middle', size_hint_y=None, height=15)
        self.lbl_meta.bind(width=lambda idx, w: setattr(self.lbl_meta, 'text_size', (w, None)))
        self.container.add_widget(self.lbl_meta)

        self.channel_block = ChannelBlock()
        self.container.add_widget(self.channel_block)

        self.btn_comments = Button(text="Открыть комментарии видео", font_size='13sp', size_hint_y=None, height=38, background_color=(0.2, 0.2, 0.2, 1))
        self.btn_comments.bind(on_press=self.trigger_toggle_tab)
        self.container.add_widget(self.btn_comments)

        # 4. Секции контента
        self.lbl_tab_title = Label(text="ПОХОЖИЕ ВИДЕО", font_size='13sp', bold=True, color=(0.4, 0.7, 1, 1), halign='left', size_hint_y=None, height=25)
        self.lbl_tab_title.bind(width=lambda idx, w: setattr(self.lbl_tab_title, 'text_size', (w, None)))
        self.container.add_widget(self.lbl_tab_title)

        self.similar_layout = BoxLayout(orientation='vertical', size_hint_y=None, spacing=10)
        self.similar_layout.bind(minimum_height=self.similar_layout.setter('height'))
        self.container.add_widget(self.similar_layout)

        self.comments_section = CommentsSection(scroll_view=self.root_scroll)
        self.root_scroll.bind(scroll_y=self._on_root_scroll)
        self.video.bind(on_touch_down=self._on_video_touch)
        self.root_scroll.add_widget(self.container)
        self.add_widget(self.root_scroll)

        # Проверяем зависание позиции каждые 350 мс.
        self._watchdog_event = Clock.schedule_interval(
            self._check_buffering_stall, 0.35
        )

    def toggle_autoplay(self, *_):
        self.autoplay_enabled = not self.autoplay_enabled
        self.btn_autoplay.text = "Авто: ВКЛ" if self.autoplay_enabled else "Авто: ВЫКЛ"
        self.btn_autoplay.background_color = (
            (0.12, 0.38, 0.78, 1) if self.autoplay_enabled else (0.32, 0.32, 0.32, 1)
        )
        if not self.autoplay_enabled:
            self._cancel_autoplay()

    def _cancel_autoplay(self):
        if self._autoplay_event is not None:
            self._autoplay_event.cancel()
            self._autoplay_event = None

    def _on_video_eos(self, instance, eos):
        if not eos or not self.autoplay_enabled or self._closing or self.video_id is None:
            return
        self._cancel_autoplay()
        if not self.similar_layout.children:
            return
        next_card = self.similar_layout.children[-1]
        next_data = getattr(next_card, "video_data", None)
        if not next_data:
            return
        self.lbl_title.text = "Следующее видео через 3 сек..."
        expected_id = self.video_id

        def start_next(dt):
            self._autoplay_event = None
            if self._closing or not self.autoplay_enabled or self.video_id != expected_id:
                return
            app = App.get_running_app()
            if app is not None and hasattr(app, "on_video_selected"):
                app.on_video_selected(next_data)

        self._autoplay_event = Clock.schedule_once(start_next, 3.0)

    def _on_root_scroll(self, scroll, value):
        on_similar_scroll(self, value)

    def _cancel_rebuffer(self, restore_volume=True, stop_spinner=True):
        """Отменяет ожидающее автовозобновление и сбрасывает watchdog."""
        if self._rebuffer_event is not None:
            self._rebuffer_event.cancel()
            self._rebuffer_event = None

        self._is_rebuffering = False
        self._stall_ticks = 0
        self._last_video_pos = None

        if restore_volume:
            self.video.volume = 1.0
        if stop_spinner:
            self.spinner.stop()

    def _on_video_state(self, instance, state):
        """Синхронизирует watchdog с ручным управлением паузой/воспроизведением."""
        if self._closing:
            return

        if state == "pause" and not self._is_rebuffering:
            # Пауза установлена пользователем, а не watchdog.
            self._user_paused = True
            self._cancel_rebuffer(restore_volume=True, stop_spinner=True)
        elif state == "play" and self._is_rebuffering:
            # Пользователь вручную возобновил видео во время буферизации.
            self._user_paused = False
            self._cancel_rebuffer(restore_volume=True, stop_spinner=True)

    def _check_buffering_stall(self, dt):
        """Глушит зацикленный аудиобуфер, если позиция видео стоит два тика."""
        if self._closing or self.video_id is None:
            self._last_video_pos = None
            self._stall_ticks = 0
            return

        if self.video.state != "play" or self.video.duration <= 0:
            self._last_video_pos = None
            self._stall_ticks = 0
            return

        if getattr(self.ui_overlay, "is_dragging", False):
            # Не вмешиваемся, пока пользователь перетаскивает ползунок.
            self._last_video_pos = self.video.position
            self._stall_ticks = 0
            return

        pos = self.video.position
        if self._last_video_pos is None:
            self._last_video_pos = pos
            self._stall_ticks = 0
            return

        if abs(pos - self._last_video_pos) < 0.02:
            self._stall_ticks += 1
        else:
            self._stall_ticks = 0

        self._last_video_pos = pos

        if self._stall_ticks >= 2 and not self._is_rebuffering:
            self._stall_ticks = 0
            self._is_rebuffering = True
            self._user_paused = False
            self.video.volume = 0
            self.video.state = "pause"
            self.spinner.start()
            self._rebuffer_event = Clock.schedule_once(
                self._resume_after_rebuffer, 1.8
            )

    def _resume_after_rebuffer(self, dt):
        self._rebuffer_event = None

        # Не запускаем видео, если экран закрыт или пользователь выбрал паузу.
        if (self._closing or self.video_id is None or self._user_paused
                or not self._is_rebuffering):
            self._cancel_rebuffer(restore_volume=True, stop_spinner=True)
            return

        self._is_rebuffering = False
        self._last_video_pos = self.video.position
        self._stall_ticks = 0
        self.video.volume = 1.0
        self.spinner.stop()
        self.video.state = "play"

    def _update_bg(self, instance, value):
        handle_update_bg(self, instance, value)

    def _reset_all_timers(self, *args):
        reset_timers_logic(self)

    def _hide_video_widgets(self, dt):
        hide_widgets_logic(self)

    def _on_video_touch(self, instance, touch):
        return handle_video_touch_logic(self, instance, touch)

    def toggle_fullscreen(self, instance):
        handle_fullscreen_logic(self)

    def _on_texture_ready(self, instance, value):
        if value: 
            self.video.color = (1, 1, 1, 1)
            self.spinner.stop()
            self._reset_all_timers()

    def trigger_toggle_tab(self, instance):
        from player_logic import toggle_tab_logic
        toggle_tab_logic(self)

    def play_video(self, url, video_id, fallback_data=None):
        # Новое видео не должно наследовать таймер или mute предыдущего.
        self._closing = False
        self._user_paused = False
        self._cancel_autoplay()
        self._cancel_rebuffer(restore_volume=True, stop_spinner=False)
        self.video.volume = 1.0

        if not url:
            self._similar_generation += 1
            self._seen_similar_ids = {str(video_id)} if video_id else set()
            self._similar_loading = False
            self._similar_exhausted = False
            self._cancel_autoplay()
            guard = getattr(self, "_similar_scroll_guard", None)
            if guard is not None:
                guard.reset(self.root_scroll)
            self.root_scroll.scroll_y = 1.0
            self.video_id = video_id
            self.current_url = None
            self.video.state = 'stop'
            self.video.source = ''
            self.video.color = (0, 0, 0, 1)
            
            if self.active_tab == "comments":
                self.trigger_toggle_tab(None)

            if fallback_data: self.fallback_data = fallback_data
            
            self.lbl_title.text = self.fallback_data.get('title', "Загрузка информации...")
            self.lbl_meta.text = "Загрузка просмотров..."
            self.channel_block.update_channel(self.fallback_data.get('author', ""), "Подписчики...", None, video_id)
            
            self.lbl_likes_count.text = "[+] Лайки"
            self.btn_comments.text = "Открыть комментарии видео"
            
            self.spinner.start()
            self.ui_overlay.clear()
            self.ui_overlay.opacity = 1
            self.center_controls.opacity = 1

            self.similar_layout.clear_widgets()
            self.comments_section.set_total_count(None)
            load_video_meta_async(self, video_id)
            return

        if url:
            self.current_url = url
            Clock.schedule_once(lambda dt: setattr(self.video, 'source', url) or setattr(self.video, 'state', 'play'), 0.1)

    def close_player(self, *args):
        self._closing = True
        self._cancel_autoplay()
        self._similar_generation += 1
        self._similar_loading = False
        self._user_paused = True
        self._cancel_rebuffer(restore_volume=True, stop_spinner=True)
        self.video.volume = 1.0
        self.video.state = 'stop'
        self.video.source = ''
        self.video.color = (0, 0, 0, 1)
        self.current_url = None
        self.video_id = None
        self.spinner.stop()
        Clock.unschedule(self._hide_video_widgets)
        
        if self.is_fullscreen:
            self.toggle_fullscreen(None)

        app = App.get_running_app()
        if hasattr(app, 'sm'):
            app.sm.current = 'main_screen'
