from kivy.clock import Clock

def handle_update_bg(player_screen, instance, value):
    """Обновление размеров черного фонового прямоугольника."""
    player_screen.bg_rect.size = instance.size
    player_screen.bg_rect.pos = instance.pos

def handle_fullscreen_logic(player_screen):
    """Логика изменения размеров видеоокна при переключении режима Экран."""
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
    """Логика тапа по видеоокну для мгновенного вызова интерфейса управления."""
    if instance.collide_point(*touch.pos):
        player_screen._reset_all_timers()
        return True
    return False

def reset_timers_logic(player_screen):
    """
    ИСПРАВЛЕНО: Синхронно и мгновенно проявляет ВСЕ элементы управления 
    (и полосу перемотки, и центральную кнопку) при первом же тапе по экрану.
    """
    player_screen.ui_overlay.opacity = 1
    player_screen.center_controls.opacity = 1
    
    # Сбрасываем и заводим заново таймер автоскрытия на 3.5 секунды
    Clock.unschedule(player_screen._hide_video_widgets)
    Clock.schedule_once(player_screen._hide_video_widgets, 3.5)

def hide_widgets_logic(player_screen):
    """Синхронное скрытие элементов управления в режиме воспроизведения."""
    if player_screen.video.state == 'play':
        player_screen.ui_overlay.opacity = 0
        player_screen.center_controls.opacity = 0
