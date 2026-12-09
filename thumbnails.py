import threading
from io import BytesIO
import requests
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from servers import get_current_base_url, HEADERS

def load_proxy_thumbnail(video_id, kivy_image_widget):
    def worker():
        base_url = get_current_base_url()
        url = f"{base_url}/vi/{video_id}/mqdefault.jpg"
        try:
            r = requests.get(url, headers=HEADERS, verify=False, timeout=7)
            if r.status_code == 200:
                data = BytesIO(r.content)
                ext = url.split('.')[-1]
                if ext not in ['jpg', 'jpeg', 'png']:
                    ext = 'jpg'
                
                def update_ui(dt):
                    try:
                        core_img = CoreImage(data, ext=ext)
                        kivy_image_widget.texture = core_img.texture
                    except Exception:
                        pass
                Clock.schedule_once(update_ui)
        except Exception:
            pass

    threading.Thread(target=worker, daemon=True).start()
