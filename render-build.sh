#!/bin/bash

# Install FFmpeg (Render's environment handles permissions automatically)
apt-get update && apt-get install -y ffmpeg

# Install Python dependencies
pip install --upgrade pip
pip install -r requirements.txt