# SPDX-FileCopyrightText: 2026 Ali Salman and RC MetaStudio contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read and check screenshots used as native verification evidence."""

from PyQt6.QtGui import QImage


def decode_png(payload: bytes, error: str) -> QImage:
    if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(error)
    image = QImage.fromData(payload, "PNG")
    if image.isNull():
        raise ValueError(error)
    return image


def has_pixel_variation(image: QImage, samples: int) -> bool:
    converted = image.convertToFormat(QImage.Format.Format_ARGB32)
    if converted.isNull():
        return False
    first = converted.pixel(0, 0)
    x_step = max(1, converted.width() // samples)
    y_step = max(1, converted.height() // samples)
    return any(
        converted.pixel(x, y) != first
        for y in range(0, converted.height(), y_step)
        for x in range(0, converted.width(), x_step)
    )
