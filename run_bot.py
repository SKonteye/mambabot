#!/usr/bin/env python3
"""
Launcher script for the MambaBot 2.0.
This is the main entry point to run the bot.
"""

import sys
import os

# Add src directory to Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

from telegram_claude_bot.bot import start

if __name__ == '__main__':
    start()
