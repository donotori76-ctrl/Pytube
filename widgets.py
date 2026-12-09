import threading
import requests
import time
import json
import os
from io import BytesIO
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.image import Image
from kivy.uix.button import Button
from kivy.clock import Clock
from kivy.app import App
from kivy.core.image import Image as CoreImage
from kivy.graphics import Color, Rectangle
from servers import HEADERS


# ---------- локальные подписки ----------
def _subscriptions_path():
    """Путь в user_data_dir (Android/Windows); cwd — только до запуска Kivy App."""
    try:
        app = App.get_running_app()
        if app is not None and getattr(app, "user_data_dir", None):
            os.makedirs(app.user_data_dir, exist_ok=True)
            return os.path.join(app.user_data_dir, "subscriptions.json")
    except Exception:
        pass
    return os.path.join(os.getcwd(), "subscriptions.json")


def _read_subscriptions():
    path = _subscriptions_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _write_subscriptions(data):
    path = _subscriptions_path()
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def is_subscribed(author_id):
    if not author_id:
        return False
    return str(author_id) in _read_subscriptions()


def toggle_subscription(author_id, name, subs="", avatar_url=""):
    if not author_id:
        return False
    author_id = str(author_id)
    data = _read_subscriptions()
    if author_id in data:
        del data[author_id]
        subscribed = False
    else:
        data[author_id] = {
            "author_id": author_id,
            "name": name or "Неизвестный канал",
            "subs": subs or "",
            "avatar_url": avatar_url or "",
        }
        subscribed = True
    _write_subscriptions(data)
    return subscribed


def get_all_subscriptions():
    return list(_read_subscriptions().values())


def update_subscription_avatar(author_id, avatar_url):
    """Сохраняет найденный URL аватарки в локальной записи подписки."""
    if not author_id or not avatar_url:
        return False
    data = _read_subscriptions()
    key = str(author_id)
    if key not in data:
        return False
    if data[key].get("avatar_url") == avatar_url:
        return True
    data[key]["avatar_url"] = avatar_url
    _write_subscriptions(data)
    return True

class ScrollLoadGuard:
    """Детектор подгрузки у нижнего края: пиксели, направление и cooldown."""

    def __init__(self, px_threshold=450, cooldown=1.0):
        self.px_threshold = float(px_threshold)
        self.cooldown = float(cooldown)
        self._last_scroll_y = None
        self._last_trigger_time = 0.0

    def reset(self, scroll=None):
        """Сбрасывает направление; при переданном ScrollView синхронизирует позицию."""
        self._last_scroll_y = float(scroll.scroll_y) if scroll is not None else None
        self._last_trigger_time = 0.0

    def sync(self, scroll):
        """Обновляет точку отсчёта без проверки и без запуска кулдауна."""
        if scroll is None:
            self._last_scroll_y = None
        else:
            self._last_scroll_y = float(scroll.scroll_y)

    def should_trigger(self, scroll):
        """True только при движении вниз в пределах px_threshold от дна."""
        if scroll is None or not scroll.children:
            self._last_scroll_y = None
            return False

        current_y = float(scroll.scroll_y)
        previous_y = self._last_scroll_y
        self._last_scroll_y = current_y

        # Первый замер только задаёт точку отсчёта; стояние и прокрутка вверх не подходят.
        if previous_y is None or current_y >= previous_y - 1e-6:
            return False

        content = scroll.children[0]
        rng = max(float(content.height) - float(scroll.height), 0.0)
        if rng <= 0.0:
            return False

        remaining_px = current_y * rng
        if remaining_px > self.px_threshold:
            return False

        now = time.monotonic()
        if now - self._last_trigger_time < self.cooldown:
            return False

        self._last_trigger_time = now
        return True


# ---------- помощники для сохранения позиции прокрутки при дозагрузке ----------
def get_scroll_top_offset(scroll):
    """Расстояние (px) от верха контента до верхней границы видимой области."""
    if not scroll.children:
        return 0.0
    content = scroll.children[0]
    return max(0.0, (1.0 - scroll.scroll_y) * max(content.height - scroll.height, 0.0))


def restore_scroll_top_offset(scroll, top_offset, on_done=None):
    """Удерживает прежнюю позицию прокрутки при изменении высоты контента."""
    if not scroll.children:
        if on_done:
            Clock.schedule_once(lambda dt: on_done(), 0.35)
        return

    content = scroll.children[0]

    def apply():
        if not scroll.children or scroll.children[0] is not content:
            return

        rng = max(content.height - scroll.height, 0.0)
        if rng > 0:
            scroll.scroll_y = max(0.0, min(1.0, 1.0 - top_offset / rng))

        # Сбрасываем инерцию, чтобы ScrollView не продолжал движение
        # после программного восстановления позиции.
        effect_y = getattr(scroll, "effect_y", None)
        if effect_y is not None and hasattr(effect_y, "velocity"):
            effect_y.velocity = 0

    def _on_height(instance, value):
        # Kivy вызывает это при пересчёте высоты, до следующей отрисовки.
        apply()

    def finish(dt):
        content.unbind(height=_on_height)
        if on_done:
            on_done()

    content.bind(height=_on_height)
    apply()
    Clock.schedule_once(finish, 0.35)


class ChannelBlock(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'horizontal'
        self.size_hint_y = None
        self.height = 40
        self.spacing = 10
        self.video_id = None
        self.author_id = ""
        self.author_name = ""
        self.avatar_url = ""

        # Аватарка на базе BoxLayout с тёмной подложкой по умолчанию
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

        self.btn_subscribe = Button(text="Подписаться", font_size='10sp', size_hint_x=None,
                                    width=105, height=32, background_normal='',
                                    background_color=(0.9, 0.12, 0.12, 1))
        self.btn_subscribe.bind(on_release=self._toggle_subscription)

        info_box.add_widget(self.lbl_author)
        info_box.add_widget(self.lbl_subs)

        self.add_widget(self.avatar_container)
        self.add_widget(info_box)
        self.add_widget(self.btn_subscribe)

    def _refresh_subscription_button(self):
        subscribed = is_subscribed(self.author_id)
        self.btn_subscribe.text = "Вы подписаны" if subscribed else "Подписаться"
        self.btn_subscribe.background_color = (0.28, 0.28, 0.28, 1) if subscribed else (0.9, 0.12, 0.12, 1)
        self.btn_subscribe.disabled = not bool(self.author_id)

    def _toggle_subscription(self, *_):
        if not self.author_id:
            return
        toggle_subscription(
            self.author_id,
            self.author_name,
            self.lbl_subs.text.replace("• ", ""),
            self.avatar_url,
        )
        self._refresh_subscription_button()

    def _update_rect_pos(self, instance, value):
        self.avatar_rect.pos = (instance.x, instance.y + 2)
        self.avatar_rect.size = (instance.width, instance.height - 4)

    def on_touch_down(self, touch):
        # Кнопка подписки должна обработать касание сама; не даём событию
        # всплыть до обработчика, который открывает страницу канала.
        if (hasattr(self, "btn_subscribe")
                and self.btn_subscribe.collide_point(*touch.pos)):
            self.btn_subscribe.on_touch_down(touch)
            return True
        return super().on_touch_down(touch)

    def update_channel(self, author_name, subs_text, img_url, current_video_id, author_id=None):
        # author_id необязателен: если не передан, берём из кэша get_video_details
        # или оставляем прежний (при повторном вызове для того же видео).
        if not author_id:
            try:
                from youtube_api import get_cached_author_id
                author_id = get_cached_author_id(current_video_id)
            except Exception:
                author_id = ""
            if not author_id and self.video_id == current_video_id:
                author_id = self.author_id

        self.video_id = current_video_id
        self.author_id = author_id or ""
        self.author_name = author_name
        self.avatar_url = img_url or ""
        self.lbl_author.text = author_name
        self.lbl_subs.text = f"• {subs_text}" if subs_text else ""
        self._refresh_subscription_button()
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

    def __init__(self, scroll_view=None, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'vertical'
        self.size_hint_y = None
        self.spacing = 10
        self.bind(minimum_height=self.setter('height'))

        self.scroll_view = scroll_view   # root_scroll плеера (для автоподгрузки)
        self.video_id = None
        self.total_count = None
        self.next_continuation = None
        self._generation = 0          # номер текущей сессии загрузки (доп. защита от гонок)
        self._first_load_failed = False
        self._next_failed = False     # ошибка подгрузки следующей страницы (ждём «Повторить»)
        self._loading = False
        self._scroll_load_guard = ScrollLoadGuard(px_threshold=450, cooldown=1.0)

        self.lbl_header = Label(text=self.HEADER_BASE, font_size='13sp', bold=True, color=(1, 0.7, 0.2, 1),
                                halign='left', size_hint_y=None, height=25)
        self.lbl_header.bind(width=lambda idx, w: setattr(self.lbl_header, 'text_size', (w, None)))
        self.add_widget(self.lbl_header)

        self.list_layout = BoxLayout(orientation='vertical', size_hint_y=None, spacing=8)
        self.list_layout.bind(minimum_height=self.list_layout.setter('height'))
        self.add_widget(self.list_layout)

        # Кнопка нужна ТОЛЬКО для повтора после ошибки сети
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

        if self.scroll_view is not None:
            self.scroll_view.bind(scroll_y=self._on_scroll)

    # ---------- автоподгрузка ----------
    def _on_scroll(self, scroll, value):
        # Callback остаётся привязанным и тогда, когда вкладка комментариев скрыта.
        # В таком случае только синхронизируем позицию, не расходуя cooldown.
        if (self.parent is None or self._loading or self._first_load_failed
                or self._next_failed or not self.next_continuation):
            self._scroll_load_guard.sync(scroll)
            return

        if self._scroll_load_guard.should_trigger(scroll):
            self._load_next_page()

    # ---------- заголовок / счётчик ----------
    def set_total_count(self, count):
        self.total_count = count
        if count is None:
            self.lbl_header.text = self.HEADER_BASE
        else:
            self.lbl_header.text = f"{self.HEADER_BASE} ({count})"

    # ---------- кнопка «Повторить» / индикатор ----------
    def _detach_button(self):
        if self.btn_retry.parent:
            self.btn_retry.parent.remove_widget(self.btn_retry)

    def _attach_retry(self, text="Повторить"):
        self._detach_button()
        self.btn_retry.text = text
        self.list_layout.add_widget(self.btn_retry)  # всегда последним (внизу списка)

    def _show_loading(self):
        if not self.lbl_loading.parent:
            self.list_layout.add_widget(self.lbl_loading)

    def _hide_loading(self):
        if self.lbl_loading.parent:
            self.lbl_loading.parent.remove_widget(self.lbl_loading)

    def _on_retry_pressed(self, *args):
        if self._loading:
            return
        if self._first_load_failed:
            self._start_load(self.video_id)
        else:
            self._next_failed = False
            self._load_next_page()

    # ---------- загрузка ----------
    def load_comments_async(self, video_id):
        self._start_load(video_id)

    def _start_load(self, video_id):
        self._generation += 1
        self.video_id = video_id
        self._scroll_load_guard.reset(self.scroll_view)
        self.next_continuation = None
        self._first_load_failed = False
        self._next_failed = False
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
                    self._attach_retry("Повторить")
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
        self._detach_button()
        self._show_loading()

        target_id = self.video_id
        gen = self._generation
        token = self.next_continuation

        from youtube_api import get_video_comments

        def worker():
            comments, cont, err = get_video_comments(target_id, continuation=token)

            def apply_data_ui(dt):
                if self.video_id != target_id or self._generation != gen:
                    return
                self._hide_loading()
                if err:
                    # токен сохраняем, чтобы можно было повторить
                    self._loading = False
                    self._next_failed = True
                    self._attach_retry(f"Ошибка: {err}. Повторить")
                    return
                self._append_comments(comments, cont, keep_scroll=True)

            Clock.schedule_once(apply_data_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _append_comments(self, comments, continuation, keep_scroll=False):
        top_offset = None
        if keep_scroll and self.scroll_view is not None:
            top_offset = get_scroll_top_offset(self.scroll_view)

        self._detach_button()
        for c in comments:
            self.list_layout.add_widget(CommentRow(c["author"], c["text"], c["published"]))
        self.next_continuation = continuation

        if top_offset is not None:
            # флаг _loading держим до восстановления позиции, иначе смена высоты
            # мгновенно снова даст scroll_y <= порога и запустит лишнюю загрузку
            gen = self._generation

            def release():
                if self._generation == gen:
                    self._loading = False

            self._loading = True
            restore_scroll_top_offset(self.scroll_view, top_offset, on_done=release)
        else:
            self._loading = False
