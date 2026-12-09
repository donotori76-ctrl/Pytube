import threading
import requests
from io import BytesIO
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.image import Image
from kivy.uix.button import Button
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.graphics import Color, Rectangle
from servers import HEADERS

class ChannelBlock(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'horizontal'
        self.size_hint_y = None
        self.height = 40
        self.spacing = 10
        self.video_id = None

        # ИСПРАВЛЕНО: Аватарка теперь на базе BoxLayout с тёмной подложкой по умолчанию (никакого белого цвета!)
        self.avatar_container = BoxLayout(size_hint_x=None, width=35)
        with self.avatar_container.canvas.before:
            Color(0.12, 0.12, 0.12, 1)
            self.avatar_rect = Rectangle(size=(35, 35), pos=self.avatar_container.pos)
        self.avatar_container.bind(pos=self._update_rect_pos, size=self._update_rect_pos)

        self.avatar = Image(allow_stretch=True, keep_ratio=False, opacity=0)
        self.avatar_container.add_widget(self.avatar)
        
        info_box = BoxLayout(orientation='horizontal', spacing=5, pos_hint={'center_y': 0.5})
        self.lbl_author = Label(text="", font_size='13sp', bold=True, color=(1, 1, 1, 1), halign='left', size_hint_x=None)
        self.lbl_author.bind(texture_size=lambda instance, val: setattr(instance, 'width', val[0]))
        
        self.lbl_subs = Label(text="", font_size='12sp', color=(0.6, 0.6, 0.6, 1), halign='left')
        self.lbl_subs.bind(width=lambda idx, w: setattr(self.lbl_subs, 'text_size', (w, None)))
        
        info_box.add_widget(self.lbl_author)
        info_box.add_widget(self.lbl_subs)
        
        self.add_widget(self.avatar_container)
        self.add_widget(info_box)

    def _update_rect_pos(self, instance, value):
        self.avatar_rect.pos = (instance.x, instance.y + 2)
        self.avatar_rect.size = (instance.width, instance.height - 4)

    def update_channel(self, author_name, subs_text, img_url, current_video_id):
        self.video_id = current_video_id
        self.lbl_author.text = author_name
        self.lbl_subs.text = f"• {subs_text}" if subs_text else ""
        self.avatar.texture = None
        self.avatar.opacity = 0

        if img_url and "videoplayback" not in img_url and len(img_url) < 500:
            threading.Thread(target=self._download_avatar, args=(img_url, current_video_id), daemon=True).start()

    def _download_avatar(self, url, target_id):
        try:
            ext = 'png' if '.png' in url.lower() else 'jpg'
            if '.webp' in url.lower(): ext = 'webp'
            r = requests.get(url, headers=HEADERS, verify=False, timeout=3)
            if r.status_code == 200 and self.video_id == target_id:
                data = BytesIO(r.content)
                def apply_texture(dt):
                    try:
                        core_img = CoreImage(data, ext=ext)
                        self.avatar.texture = core_img.texture
                        self.avatar.opacity = 1
                    except Exception:
                        pass
                Clock.schedule_once(apply_texture)
        except Exception:
            pass


class CommentRow(BoxLayout):
    def __init__(self, author, text, published, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'vertical'
        self.size_hint_y = None
        self.spacing = 2
        self.padding = (5, 5, 5, 5)
        self.bind(minimum_height=self.setter('height'))

        header = Label(text=f"{author} • {published}", font_size='11sp', bold=True, color=(0.4, 0.7, 1, 1),
                       halign='left', valign='middle', size_hint_y=None, height=15)
        header.bind(width=lambda inst, w: setattr(inst, 'text_size', (w, None)))

        self.content = Label(text=text, font_size='12sp', color=(1, 1, 1, 1),
                             halign='left', valign='top', size_hint_y=None, height=20)
        self.content.bind(width=self._on_content_width)
        self.content.bind(texture_size=self._on_content_texture)

        self.add_widget(header)
        self.add_widget(self.content)

    def _on_content_width(self, inst, w):
        # Ширина изменилась -> перенос строк меняется -> пересчитываем текстуру и высоту
        if w <= 1:
            return
        inst.text_size = (w, None)
        inst.texture_update()
        inst.height = max(20, inst.texture_size[1])

    def _on_content_texture(self, inst, size):
        inst.height = max(20, size[1])


class CommentsSection(BoxLayout):
    HEADER_BASE = "ОБСУЖДЕНИЕ РОЛИКА"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'vertical'
        self.size_hint_y = None
        self.spacing = 10
        self.bind(minimum_height=self.setter('height'))

        self.video_id = None
        self.total_count = None
        self.next_continuation = None
        self._generation = 0          # номер текущей сессии загрузки (доп. защита от гонок)
        self._first_load_failed = False
        self._loading = False

        self.lbl_header = Label(text=self.HEADER_BASE, font_size='13sp', bold=True, color=(1, 0.7, 0.2, 1),
                                halign='left', size_hint_y=None, height=25)
        self.lbl_header.bind(width=lambda idx, w: setattr(self.lbl_header, 'text_size', (w, None)))
        self.add_widget(self.lbl_header)

        self.list_layout = BoxLayout(orientation='vertical', size_hint_y=None, spacing=8)
        self.list_layout.bind(minimum_height=self.list_layout.setter('height'))
        self.add_widget(self.list_layout)

        self.btn_load_more = Button(
            text="Показать ещё", font_size='13sp', size_hint_y=None, height=45,
            background_color=(0.2, 0.2, 0.2, 1), color=(0.4, 0.7, 1, 1)
        )
        self.btn_load_more.bind(on_press=self._on_more_pressed)

    # ---------- заголовок / счётчик ----------
    def set_total_count(self, count):
        self.total_count = count
        if count is None:
            self.lbl_header.text = self.HEADER_BASE
        else:
            self.lbl_header.text = f"{self.HEADER_BASE} ({count})"

    # ---------- кнопка ----------
    def _detach_button(self):
        if self.btn_load_more.parent:
            self.btn_load_more.parent.remove_widget(self.btn_load_more)

    def _attach_button(self, text="Показать ещё"):
        self._detach_button()
        self.btn_load_more.disabled = False
        self.btn_load_more.text = text
        self.list_layout.add_widget(self.btn_load_more)  # всегда последним (внизу списка)

    def _on_more_pressed(self, *args):
        if self._loading:
            return
        if self._first_load_failed:
            self._start_load(self.video_id)
        else:
            self._load_next_page()

    # ---------- загрузка ----------
    def load_comments_async(self, video_id):
        self._start_load(video_id)

    def _start_load(self, video_id):
        self._generation += 1
        self.video_id = video_id
        self.next_continuation = None
        self._first_load_failed = False
        self._loading = True
        self._detach_button()
        self.list_layout.clear_widgets()

        target_id = self.video_id
        gen = self._generation

        from youtube_api import get_video_comments

        def worker():
            comments, cont, err = get_video_comments(target_id)

            def apply_data_ui(dt):
                if self.video_id != target_id or self._generation != gen:
                    return
                self._loading = False
                if err:
                    self._first_load_failed = True
                    self.list_layout.add_widget(Label(
                        text=f"Не удалось загрузить комментарии:\n{err}", font_size='12sp',
                        color=(1, 0.5, 0.5, 1), halign='center', size_hint_y=None, height=45))
                    self._attach_button("Повторить")
                    return
                if not comments:
                    self.list_layout.add_widget(Label(
                        text="Комментарии отсутствуют.", font_size='12sp',
                        color=(0.5, 0.5, 0.5, 1), size_hint_y=None, height=30))
                    return
                self._append_comments(comments, cont)

            Clock.schedule_once(apply_data_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _load_next_page(self):
        if not self.next_continuation or self._loading:
            return
        self._loading = True
        self.btn_load_more.disabled = True
        self.btn_load_more.text = "Загрузка..."

        target_id = self.video_id
        gen = self._generation
        token = self.next_continuation

        from youtube_api import get_video_comments

        def worker():
            comments, cont, err = get_video_comments(target_id, continuation=token)

            def apply_data_ui(dt):
                if self.video_id != target_id or self._generation != gen:
                    return
                self._loading = False
                if err:
                    # токен сохраняем, чтобы можно было повторить
                    self._attach_button(f"Ошибка: {err}. Повторить")
                    return
                self._append_comments(comments, cont)

            Clock.schedule_once(apply_data_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _append_comments(self, comments, continuation):
        self._detach_button()
        for c in comments:
            self.list_layout.add_widget(CommentRow(c["author"], c["text"], c["published"]))
        self.next_continuation = continuation
        if continuation:
            self._attach_button("Показать ещё")
