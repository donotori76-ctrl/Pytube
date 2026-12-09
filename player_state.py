from kivy.clock import Clock


def handle_update_bg(player_screen, instance, value):
    """Обновляет размеры фонового прямоугольника."""
    player_screen.bg_rect.size = instance.size
    player_screen.bg_rect.pos = instance.pos


def handle_fullscreen_logic(player_screen):
    """Переключает высоту видеоокна."""
    if not player_screen.is_fullscreen:
        player_screen.is_fullscreen = True
        player_screen.video_box.height = 400
        player_screen.btn_fs.text = "[x] Сжать"
    else:
        player_screen.is_fullscreen = False
        player_screen.video_box.height = 200
        player_screen.btn_fs.text = "[ ] Экран"
    player_screen._reset_all_timers()


def handle_video_touch_logic(player_screen, instance, touch):
    """Тап по видео показывает UI; двойной тап перематывает на десять секунд."""
    if not instance.collide_point(*touch.pos):
        return False

    overlay = player_screen.ui_overlay
    if overlay.opacity > 0.1 and overlay.collide_point(*touch.pos):
        return False

    if getattr(touch, "is_double_tap", False):
        midpoint = instance.x + instance.width / 2.0
        delta = -10 if touch.x < midpoint else 10
        duration = max(0.0, player_screen.video.duration)
        if duration > 0:
            target = max(0.0, min(duration, player_screen.video.position + delta))
            player_screen.video.seek(target / duration)
        player_screen._reset_all_timers()
        return True

    player_screen._reset_all_timers()
    return True


def reset_timers_logic(player_screen):
    """Показывает оба оверлея и перезапускает общий таймер скрытия."""
    player_screen.ui_overlay.opacity = 1
    player_screen.center_controls.opacity = 1
    Clock.unschedule(player_screen._hide_video_widgets)
    Clock.schedule_once(player_screen._hide_video_widgets, 3.5)


def hide_widgets_logic(player_screen):
    """Не скрывает элементы управления, пока пользователь тянет таймлайн."""
    if player_screen.video.state != "play":
        return
    if getattr(player_screen.ui_overlay, "is_dragging", False):
        Clock.unschedule(player_screen._hide_video_widgets)
        Clock.schedule_once(player_screen._hide_video_widgets, 0.25)
        return
    player_screen.ui_overlay.opacity = 0
    player_screen.center_controls.opacity = 0
