"""
Audio Converter Bot — class-based Telegram media-processing bot.

Modules
-------
bot          – BotApp (pyrofork Client wrapper)
handlers     – MessageHandler (message / callback routing)
ui           – UIManager (inline keyboards & formatted text)
processor    – MediaProcessor (async FFmpeg operations)
progress     – ProgressTracker (real-time download / upload metrics)
session      – UserSession (per-user conversation state machine)
config       – BotConfig (env-var driven settings)
"""
