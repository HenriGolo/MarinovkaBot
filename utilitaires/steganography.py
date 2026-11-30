import copy

from PIL import Image

"""
Adapté de https://www.geeksforgeeks.org/computer-networks/image-steganography-in-cryptography/
"""


class SteganoError(Exception):
    pass


def hide_text(image: Image.Image, secret_text) -> Image.Image:
    # Create a copy of the image to avoid modifying the original
    image = copy.deepcopy(image)

    # Convert the secret text to binary
    binary_secret_text = ''.join(format(ord(char), '08b') for char in f'{len(secret_text)}&{secret_text}')

    # Check if the image can accommodate the secret text
    image_capacity = image.width * image.height * 3
    if len(binary_secret_text) > image_capacity:
        raise SteganoError("Image does not have sufficient capacity to hide the secret text.")

    # Hide the secret text in the image
    pixels = image.load()
    index = 0
    for i in range(image.width):
        for j in range(image.height):
            r, g, b = pixels[i, j]

            # Modify the least significant bit of each color channel
            if index < len(binary_secret_text):
                r = (r & 0xFE) | int(binary_secret_text[index])
                index += 1
            if index < len(binary_secret_text):
                g = (g & 0xFE) | int(binary_secret_text[index])
                index += 1
            if index < len(binary_secret_text):
                b = (b & 0xFE) | int(binary_secret_text[index])
                index += 1

            pixels[i, j] = (r, g, b)

    return image


def extract_text(image: Image.Image) -> str:
    # Extract the secret text from the image
    pixels = image.load()
    binary_secret_text = ""
    for i in range(image.width):
        for j in range(image.height):
            r, g, b = pixels[i, j]

            # Extract the least significant bit of each color channel
            binary_secret_text += str(r & 1)
            binary_secret_text += str(g & 1)
            binary_secret_text += str(b & 1)

    # Convert the binary text to ASCII
    secret_text = ""
    for i in range(0, len(binary_secret_text), 8):
        char = chr(int(binary_secret_text[i:i + 8], 2))
        secret_text += char

    # Extract the length of the original text
    text_length, text = secret_text.split('&', 1)
    # Return the original text without the length prefix
    return text[:int(text_length)]
