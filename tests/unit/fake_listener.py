"""Stands in for listen_worker.py: the same protocol with plain Python and no model. FOLDER is a folder for the test.

For a sound it answers its process id, the how manieth sound this is, and the SHA-256 of what it got. A sound whose
first samples spell a word like the ones below makes it misbehave. So do files with these names in FOLDER, at the start.
When its input ends it leaves a file `ended` in FOLDER.
"""

import hashlib
import json
import os
import sys
import time
from pathlib import Path

WORDS = {
    b"DUMB": b'{"text": "no number"}\n',
    b"JUNK": b"what was said\n",
    b"LIST": b'["what was said"]\n',
    b"NULL": b'{"number": NUMBER, "text": null}\n',
    b"LONG": b'{"number": NUMBER, "text": "' + b"x" * 70_000 + b'"}\n',
    b"DEEP": b"[" * 60_000 + b"\n",
    b"HALF": b'{"text": "what was',
    b"MANY": b'{"number": NUMBER, "text": "' + b" many\\n\\twords " * 1000 + b'"}\n',
    b"NONE": b'{"number": NUMBER, "text": " "}\n',
    b"ODD!": b'{"number": NUMBER, "text": "odd \\ud83d text"}\n',
}


def main() -> None:
    folder = Path(sys.argv[1])
    out = sys.stdout.buffer

    def say(data: bytes) -> None:
        out.write(data)
        out.flush()

    if (folder / "no start").exists():
        return
    if (folder / "slow start").exists():
        time.sleep(60)
    say(b"Loading...\n" if (folder / "chatty start").exists() else b'{"ready": true}\n')
    count = 0
    while len(head := sys.stdin.buffer.read(8)) == 8:
        number = int.from_bytes(head[:4], "big")
        sound = sys.stdin.buffer.read(int.from_bytes(head[4:], "big"))
        count += 1
        word = sound[44:48]
        if word == b"DIE!":
            return
        if word == b"HANG":
            time.sleep(60)
        if word == b"HALF":
            say(WORDS[word])
            return
        text = f"{os.getpid()} {count} {hashlib.sha256(sound).hexdigest()}"
        if word == b"KEY?":
            text = str(os.environ.get("GEMINI_API_KEY"))
        if word == b"LATE":
            number -= 1
        line = json.dumps({"number": number, "text": text}).encode() + b"\n"
        say(WORDS[word].replace(b"NUMBER", str(number).encode()) if word in WORDS else line)
        say({b"TWO!": line, b"MORE": b"Loading...\n", b"PART": b"Load", b"LINE": b"\n"}.get(word, b""))
    (folder / "ended").touch()


main()
