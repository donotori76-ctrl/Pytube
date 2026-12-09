import threading
from kivy.clock import Clock
from youtube_api import get_video_details, get_trending

def load_video_meta_async(player_screen, video_id):
    """Фоновый поток сбора расширенной инфы о ролике."""
    from recommendations import PlayerVideoCard

    def bg_worker():
        info = get_video_details(video_id)
        similar_videos = get_trending()

        if info and player_screen.video_id == video_id:
            def update_ui(dt):
                player_screen.lbl_title.text = info["title"]
                player_screen.lbl_meta.text = info["views_and_date"]
                player_screen.lbl_likes_count.text = f"[+] Лайки: {info['likes_count']}"
                player_screen.comments_section.set_total_count(info.get("comments_total"))
                
                if player_screen.active_tab == "comments":
                    player_screen.btn_comments.text = "Показать похожие видео"
                else:
                    player_screen.btn_comments.text = "Открыть комментарии видео"
                    
                player_screen.channel_block.update_channel(
                    info["author"], info["subscribers"], info["author_img"], video_id
                )
                
                player_screen.similar_layout.clear_widgets()
                for v in similar_videos[:8]:
                    card = PlayerVideoCard(video_data=v)
                    player_screen.similar_layout.add_widget(card)
            Clock.schedule_once(update_ui)
        else:
            def fallback_ui(dt):
                if player_screen.video_id == video_id:
                    player_screen.lbl_meta.text = "Просмотры временно недоступны"
                    player_screen.lbl_likes_count.text = "[+] Лайки: 0"
                    player_screen.similar_layout.clear_widgets()
                    for v in similar_videos[:8]:
                        card = PlayerVideoCard(video_data=v)
                        player_screen.similar_layout.add_widget(card)
            Clock.schedule_once(fallback_ui)

    threading.Thread(target=bg_worker, daemon=True).start()

def toggle_tab_logic(player_screen):
    """Логика безопасного переключения вкладок контента."""
    if player_screen.active_tab == "similar":
        player_screen.active_tab = "comments"
        player_screen.lbl_tab_title.text = "ОБСУЖДЕНИЕ РОЛИКА"
        player_screen.btn_comments.text = "Показать похожие видео"
        
        player_screen.container.remove_widget(player_screen.similar_layout)
        player_screen.container.add_widget(player_screen.comments_section)
        
        player_screen.comments_section.load_comments_async(player_screen.video_id)
    else:
        player_screen.active_tab = "similar"
        player_screen.lbl_tab_title.text = "ПОХОЖИЕ ВИДЕО"
        player_screen.btn_comments.text = "Открыть комментарии видео"
        
        player_screen.container.remove_widget(player_screen.comments_section)
        player_screen.container.add_widget(player_screen.similar_layout)
