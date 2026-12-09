from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.slider import Slider
from kivy.clock import Clock
from kivy.graphics import Color, Rectangle


class _SeekSlider(Slider):
    """Slider with explicit handling for a grabbed seek gesture."""

    def __init__(self, overlay, **kwargs):
        super().__init__(**kwargs)
        self.overlay = overlay

    def on_touch_down(self, touch):
        handled = super().on_touch_down(touch)
        if (not self.disabled and self.overlay.opacity > 0.1
                and self.collide_point(*touch.pos) and self.overlay.video.duration > 0):
            self.overlay._on_slider_touch_down(self, touch)
            return True
        return handled

    def on_touch_move(self, touch):
        if touch.grab_current is self:
            super().on_touch_move(touch)
            self.overlay._on_slider_touch_move(self, touch)
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            super().on_touch_up(touch)
            self.overlay._on_slider_touch_up(self, touch)
            return True
        return super().on_touch_up(touch)


class PlaybackOverlay(BoxLayout):
    """Полупрозрачная панель прогресса; скрытием управляет player_state.py."""

    def __init__(self, video_widget, reset_timer_callback=None, **kwargs):
        super().__init__(**kwargs)
        self.video = video_widget
        self.reset_timer_callback = reset_timer_callback
        self.is_dragging = False
        self.orientation = "vertical"
        self.size_hint = (1, None)
        self.height = 55
        self.pos_hint = {"x": 0, "y": 0}
        self.padding = (8, 0, 8, 2)
        self.spacing = 2
        self.opacity = 1
        self.bind(opacity=self._on_opacity)

        with self.canvas.before:
            Color(0, 0, 0, 0.5)
            self.bg_rect = Rectangle(size=self.size, pos=self.pos)
        self.bind(size=self._update_rect, pos=self._update_rect)

        self.lbl_time = Label(text="00:00 / 00:00", font_size="11sp",
                              color=(1, 1, 1, 0.9), halign="left",
                              size_hint_y=None, height=14)
        self.lbl_time.bind(width=lambda idx, w: setattr(self.lbl_time, "text_size", (w, None)))
        self.slider = _SeekSlider(self, min=0, max=100, value=0,
                                  size_hint_y=None, height=22, background_width=12)
        self.add_widget(self.lbl_time)
        self.add_widget(self.slider)
        Clock.schedule_interval(self._update_progress, 0.5)

    def _on_opacity(self, instance, value):
        self.disabled = value < 0.1

    def _update_rect(self, instance, value):
        self.bg_rect.size = instance.size
        self.bg_rect.pos = instance.pos

    @staticmethod
    def _format_time(seconds):
        seconds = max(0, int(seconds))
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    def _set_preview_time(self, seconds):
        duration = max(0.0, self.video.duration)
        seconds = max(0.0, min(float(seconds), duration))
        self.lbl_time.text = f"{self._format_time(seconds)} / {self._format_time(duration)}"

    def _update_progress(self, dt):
        if self.is_dragging:
            return
        if self.video.duration > 0 and self.video.state == "play":
            self.slider.max = self.video.duration
            self.slider.value = self.video.position
            self._set_preview_time(self.video.position)

    def _reset_shared_timer(self):
        if self.reset_timer_callback:
            self.reset_timer_callback()

    def _on_slider_touch_down(self, instance, touch):
        if self.disabled or self.opacity <= 0.1 or self.video.duration <= 0:
            return
        self.is_dragging = True
        touch.grab(instance)
        self._set_preview_time(self.slider.value)
        self._reset_shared_timer()

    def _on_slider_touch_move(self, instance, touch):
        if touch.grab_current is not instance:
            return
        fraction = (touch.x - instance.x) / max(1.0, instance.width)
        fraction = max(0.0, min(1.0, fraction))
        self._set_preview_time(fraction * self.video.duration)
        self._reset_shared_timer()

    def _on_slider_touch_up(self, instance, touch):
        if touch.grab_current is not instance:
            return
        touch.ungrab(instance)
        self.is_dragging = False
        if self.video.duration > 0:
            position = max(0.0, min(1.0, self.slider.value / self.video.duration))
            self.video.seek(position)
            self._set_preview_time(self.slider.value)
        self._reset_shared_timer()

    def clear(self):
        self.is_dragging = False
        self.slider.value = 0
        self.lbl_time.text = "00:00 / 00:00"
        self.opacity = 1
