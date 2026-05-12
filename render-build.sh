#!/bin/bash

# Install Python 3.11
apt-get update
apt-get install -y software-properties-common
add-apt-repository -y ppa:deadsnakes/ppa
apt-get install -y python3.11 python3.11-venv python3.11-dev

# Create virtual environment with Python 3.11
python3.11 -m venv .venv
source .venv/bin/activate

# Install FFmpeg
apt-get install -y ffmpeg

# Upgrade pip and install dependencies
pip install --upgrade pip
pip install -r requirements.txt

# Run the bot
python3.11 wingsformyself.py