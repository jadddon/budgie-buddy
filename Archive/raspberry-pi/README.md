# Raspberry Pi Device (Original Prototype)

This directory contains the original Raspberry Pi implementation of Budgie Buddy, which ran on a Pi Zero 2 W with an I2S microphone and ST7789 display.

## Hardware

- Raspberry Pi Zero 2 W
- INMP441 I2S MEMS Microphone
- Waveshare 2" ST7789VW Display (240x320)
- Originally housed in a plush budgie toy

## Key Files

- `device.py` - Main inference loop
- `inference.py` - Model loading and prediction
- `display.py` - ST7789 display driver
- `render_faces.py` - Emoji rendering to display

## Note

This implementation has been superseded by the iOS app, which provides the same functionality without requiring hardware assembly. The Pi code is preserved here for reference.