"""Convert media from a replied-to Telegram message."""
import asyncio
from io import BytesIO

from PIL import Image, ImageOps
from telegram import InputFile
from telegram.error import TelegramError

from .message_style import reply_ui


def render_media(data, to_sticker):
    with Image.open(BytesIO(data)) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
    if to_sticker:
        image = ImageOps.contain(image, (512, 512), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (512, 512))
        canvas.paste(image, ((512 - image.width) // 2, (512 - image.height) // 2))
        output = BytesIO()
        canvas.save(output, "WEBP", quality=85)
        return output.getvalue()

    canvas = Image.new("RGB", image.size, "white")
    canvas.paste(image, mask=image.getchannel("A"))
    output = BytesIO()
    canvas.save(output, "JPEG", quality=93)
    return output.getvalue()


async def convert_reply(message, command):
    original = message.reply_to_message
    to_sticker = command == "به استیکر"
    if to_sticker:
        if not original or not original.photo:
            await reply_ui(message, "روی یک عکس ریپلای کن و بنویس «به استیکر».")
            return
        media = original.photo[-1]
    else:
        if not original or not original.sticker:
            await reply_ui(message, "روی یک استیکر ریپلای کن و بنویس «به عکس».")
            return
        media = original.sticker
        if media.is_animated or media.is_video:
            media = media.thumbnail
            if not media:
                await reply_ui(message, "این استیکر پیش‌نمایش ندارد تا به عکس تبدیل شود.")
                return
    try:
        remote = await media.get_file()
        data = await remote.download_as_bytearray()
        result = await asyncio.to_thread(render_media, data, to_sticker)
        if to_sticker:
            await message.reply_sticker(InputFile(result, filename="sticker.webp"), do_quote=True)
        else:
            await message.reply_photo(InputFile(result, filename="photo.jpg"), do_quote=True)
    except (TelegramError, OSError, ValueError, Image.DecompressionBombError):
        await reply_ui(message, "تبدیل انجام نشد. لطفاً دوباره امتحان کن.")
