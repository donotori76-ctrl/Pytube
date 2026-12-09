from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.image import Image
from kivy.app import App
from thumbnails import load_proxy_thumbnail

class PlayerVideoCard(BoxLayout):
    """Компонент маленькой карточки похожего видео для ленты плеера."""
    def __init__(self, video_data, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'horizontal'
        self.size_hint_y = None
        self.height = 90
        self.spacing = 10
        self.padding = 5
        self.video_data = video_data

        # Превью слева
        self.thumb = Image(source='', allow_stretch=True, keep_ratio=False, size_hint_x=None, width=120)
        load_proxy_thumbnail(video_data['id'], self.thumb)
        self.add_widget(self.thumb)

        # Текстовые метаданные справа
        meta = BoxLayout(orientation='vertical', spacing=2)
        self.title = Label(
            text=video_data['title'], font_size='12sp', color=(1, 1, 1, 1), 
            halign='left', valign='top', shorten=True, shorten_from='right'
        )
        self.title.bind(width=lambda idx, w: setattr(self.title, 'text_size', (w, None)))
        
        self.author = Label(
            text=video_data['author'], font_size='11sp', color=(0.6, 0.6, 0.6, 1), 
            halign='left', valign='middle'
        )
        self.author.bind(width=lambda idx, w: setattr(self.author, 'text_size', (w, None)))
        
        meta.add_widget(self.title)
        meta.add_widget(self.author)
        self.add_widget(meta)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            app = App.get_running_app()
            if hasattr(app, 'on_video_selected'):
                app.on_video_selected(self.video_data)
            return True
        return super().on_touch_down(touch)
