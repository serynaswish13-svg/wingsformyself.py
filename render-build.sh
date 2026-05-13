#!/bin/bash

# Update and install FFmpeg
apt-get update
apt-get install -y ffmpeg

# Install Python packages with force flag
pip install --upgrade pip
pip install -r requirements.txt --break-system-packages

# Verify FFmpeg installation
ffmpeg -version || echo "FFmpeg not found!"