from PIL import Image, ImageOps

SMALL, LARGE = 1300, 1600


def prepare(image):
    """Fix phone rotation and bring any image to about the page size the system was tested on."""
    image = ImageOps.exif_transpose(image).convert("RGB")
    longest = max(image.size)
    if longest < SMALL:
        k = min(3, SMALL / longest)
        return image.resize((round(image.width * k), round(image.height * k)), Image.LANCZOS)
    image.thumbnail((LARGE, LARGE))
    return image
