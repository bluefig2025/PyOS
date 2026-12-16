"""PS/2 packet and scan-code processing in a private user address space."""

from uapi import rpc
from pyinput import Input, EVENT_FIELDS
from drivers.keyboard import Keyboard


def main():
    keyboard = Keyboard()
    result = None
    while True:
        cmd, args = rpc("event", result)
        if cmd == "console":
            result = keyboard.feed(args[0])
        elif cmd == "reset":
            decoder = Input(*args)
            keyboard = Keyboard()
            result = None
        elif cmd == "batch":
            raw, now, speed = args
            decoder.mouse.speed = speed
            events = []
            for byte in raw:
                for event in decoder.decode(byte, now):
                    events.append(tuple(getattr(event, key) for key in EVENT_FIELDS))
            result = events, decoder.mouse.errors
