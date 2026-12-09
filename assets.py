import base64
from io import BytesIO
from kivy.core.image import Image as CoreImage

# Встроенные ультра-легкие PNG иконки пальцев в Base64 (белые силуэты)
LIKE_ICON_B64 = b'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAABmJLR0QA/wD/AP+gvaeTAAAAbklEQVRIi2NgGAWjYBSMglEwCkbBSAMw9U8DEnwAm0g9wMzMzEAd8R9E+gA2gXqAmZkZ6gIsg8gC7O78T6SXYIdg99p/Ir0EOwQDw38ivQQ7BIsH/0H8wYgXMFALfKTeZ6NgFIyCUTAKRsEoGDoAALp9E9g64X77AAAAAElFTkSuQmCC'
DISLIKE_ICON_B64 = b'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAABmJLR0QA/wD/AP+gvaeTAAAAb0lEQVRIi2NgGAWjYBSMglEwCkbBSAMw9U8DEnwAm0g9wMzMzEAd8R9E+gA2gXqAmZkZ6gIsg8gC7O78T6SXYIdg99p/Ir0EOwQDw38ivQQ7BIsH/0H8wYgXMFALfKTeZ6NgFIyCUTAKRsEoGDoAALvdE9hVfkhXAAAAAElFTkSuQmCC'

def get_embedded_texture(b64_data):
    """Преобразует строку Base64 в нативную текстуру изображения Kivy."""
    try:
        img_bytes = base64.b64decode(b64_data)
        return CoreImage(BytesIO(img_bytes), ext='png').texture
    except Exception:
        return None
