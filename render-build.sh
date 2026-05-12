#!/bin/bash

# Install FFmpeg
apt-get update
apt-get install -y ffmpeg

# Install Python packages
pip install --upgrade pip
pip install -r requirements.txt --break-system-packages