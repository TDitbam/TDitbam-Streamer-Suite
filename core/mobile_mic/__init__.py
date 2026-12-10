"""Mobile Microphone module: use an Android phone as a PC microphone.

The module is self-contained. It drives the user's existing ``adb`` and
``scrcpy`` executables (audio only, no video, no control) and never installs
an Android app or a Windows audio driver.
"""
