from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.slider import Slider
from kivy.clock import Clock
from kivy.graphics import Color, Rectangle

class PlaybackOverlay(BoxLayout):
    """
    Изолированный полупрозрачный слой управления перемоткой поверх видео.
    Сам считает время и автоматически скрывается через 3.5 секунды бездействия.
    """
    def __init__(self, video_widget, **kwargs):
        super().__init__(**kwargs)
        self.video = video_widget
        self.orientation = 'vertical'
        self.size_hint = (1, None)
        self.height = 55
        self.pos_hint = {'x': 0, 'y': 0}
        self.padding = (8, 0, 8, 2)
        self.spacing = 2
        self.opacity = 1

        with self.canvas.before:
            Color(0, 0, 0, 0.5)  # Затемнение подложки таймлайна
            self.bg_rect = Rectangle(size=self.size, pos=self.pos)
        self.bind(size=self._update_rect, pos=self._update_rect)

        # Текст таймера (00:00 / 00:00)
        self.lbl_time = Label(text="00:00 / 00:00", font_size='11sp', color=(1, 1, 1, 0.9), halign='left', size_hint_y=None, height=14)
        self.lbl_time.bind(width=lambda idx, w: setattr(self.lbl_time, 'text_size', (w, None)))
        
        # Ползунок перемотки
        self.slider = Slider(min=0, max=100, value=0, size_hint_y=None, height=22, background_width=12)
        self.slider.bind(on_touch_up=self._on_slider_touch_up)
        self.slider.bind(on_touch_down=self.reset_hide_timer)

        self.add_widget(self.lbl_time)
        self.add_widget(self.slider)

        Clock.schedule_interval(self._update_progress, 0.5)

    def _update_rect(self, instance, value):
        self.bg_rect.size = instance.size
        self.bg_rect.pos = instance.pos

    def _format_time(self, seconds):
        mins = int(seconds) // 60
        secs = int(seconds) % 60
        return f"{mins:02d}:{secs:02d}"

    def _update_progress(self, dt):
        if self.video.duration > 0 and self.video.state == 'play':
            self.slider.max = self.video.duration
            self.slider.value = self.video.position
            cur = self._format_time(self.video.position)
            total = self._format_time(self.video.duration)
            self.lbl_time.text = f"{cur} / {total}"

    def reset_hide_timer(self, *args):
        self.opacity = 1
        Clock.unschedule(self._hide_overlay)
        Clock.schedule_once(self._hide_overlay, 3.5)

    def _hide_overlay(self, dt):
        if self.video.state == 'play':
            self.opacity = 0

    def _on_slider_touch_up(self, instance, touch):
        if instance.collide_point(*touch.pos):
            if self.video.duration > 0:
                self.video.seek(self.slider.value / self.video.duration)
                self.reset_hide_timer()
            return True
        return False

    def clear(self):
        self.slider.value = 0
        self.lbl_time.text = "00:00 / 00:00"
        self.opacity = 1
        Clock.unschedule(self._hide_overlay)
