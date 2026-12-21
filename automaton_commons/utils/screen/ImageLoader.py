"""ImageLoader: loads images from the game's .img folder."""

from __future__ import annotations

import os
import struct

from automaton_commons.screen.capture.LibScreen import GetGameClientOrigin
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

# @host: the game's .img folder, assigned by the game's main.
IMAGE_DIR = None

PNG_SIGNATURE = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])


class ImageLoader:

    # Get full path to an image
    @staticmethod
    def Get(name: str) -> str:
        if not name:
            raise RuntimeError("Image name cannot be blank")

        path = os.path.join(IMAGE_DIR, name)
        if not os.path.exists(path):
            Logger.Log("ImageLoader.Get - Image not found: " + path, LogLevel.WARN)
            raise RuntimeError("Image not found: " + path)
        return path

    @staticmethod
    def GetSize(path: str) -> dict:
        with open(path, "rb") as file:
            sig = file.read(8)
            # Verify PNG signature
            if sig != PNG_SIGNATURE:
                raise RuntimeError("Not a valid PNG file")
            # Read width/height from bytes 16-23, big-endian
            file.seek(16)
            width, height = struct.unpack(">II", file.read(8))
        return {"width": width, "height": height}

    # Usage: ImageLoader.capture_image(203, 71, 60, 60, IMAGE_DIR + "\\characters\\capture.png")
    @staticmethod
    def CaptureImage(x: int, y: int, w: int, h: int, outputPath: str) -> None:
        from PySide6.QtGui import QGuiApplication

        stem, ext = os.path.splitext(outputPath)
        resolvedPath = outputPath
        n = 1
        while os.path.exists(resolvedPath):
            resolvedPath = f"{stem}_{n}{ext}"
            n += 1

        origin = GetGameClientOrigin()
        absX = origin[0] + x
        absY = origin[1] + y
        screen = QGuiApplication.primaryScreen()
        screen.grabWindow(0, absX, absY, w, h).save(resolvedPath, "PNG")
        Logger.Log("CaptureImage saved: " + resolvedPath, LogLevel.DEBUG)
