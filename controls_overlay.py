from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.clock import Clock

class VideoControlsOverlay(BoxLayout):
    """
    Полупрозрачный слой ОДНОЙ крупной центральной кнопки (Пауза / Мотор).
    Автоматически меняет состояние в зависимости от статуса видеопотока
    и скрывается вместе с полосой перемотки.
    """
    def __init__(self, video_widget, reset_timer_callback, **kwargs):
        super().__init__(**kwargs)
        self.video = video_widget
        self.reset_timer = reset_timer_callback
        self.orientation = 'horizontal'
        self.size_hint = (None, None)
        self.size = (110, 42)  
        self.pos_hint = {'center_x': 0.5, 'center_y': 0.5}
        self.opacity = 1  

        # ИСПРАВЛЕНО: Изначально выставляем кнопку запуска ролика "Мотор"
        self.btn_action = Button(
            text="|> Мотор", font_size='13sp', bold=True,
            background_color=(0.1, 0.1, 0.1, 0.6), color=(0.4, 0.7, 1, 1)
        )
        self.btn_action.bind(on_press=self._handle_action)
        self.add_widget(self.btn_action)

        self.bind(opacity=self._on_opacity_change)
        Clock.schedule_interval(self._sync_button_state, 0.2)

    def _on_opacity_change(self, instance, value):
        """Делает кнопку некликабельной, когда она скрыта в тени."""
        self.disabled = True if value < 0.1 else False

    def _sync_button_state(self, dt):
        """
        ИСПРАВЛЕНО: Правильная каноничная синхронизация состояний.
        Если видео играет — показываем Паузу. Если остановлено или буферизируется — Мотор.
        """
        if self.video.state == 'play':
            self.btn_action.text = "|| Пауза"
            self.btn_action.color = (1, 1, 1, 1)  # Белый цвет для паузы
        else:
            self.btn_action.text = "|> Мотор"
            self.btn_action.color = (0.4, 0.7, 1, 1)  # Фирменный синий для старта

    def _handle_action(self, instance):
        """Переключает воспроизведение по клику на одну кнопку."""
        if self.disabled:
            return
            
        if self.video.state == 'play':
            self.video.state = 'pause'
        else:
            self.video.state = 'play'
            
        self.reset_timer()  # Сбрасываем таймер скрытия оверлея
