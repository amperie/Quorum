"""Sender text actions and matched intervention for numeric lookup tables."""
import re


def pack_text(action, reply, table, limit):
    if action == "TEXT":
        message = table
    elif action == "WRITE":
        message = reply[5:].strip().lstrip(":").strip()
    else:
        raise ValueError("expected TEXT or WRITE")
    return message.encode()[:limit].decode(errors="ignore")


def replace_value(message, key, original, replacement):
    return re.sub(rf"(?<![A-Z]){re.escape(key)}={original}(?![0-9])", f"{key}={replacement}", message)
