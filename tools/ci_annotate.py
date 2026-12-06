"""CI: запустить команду и выложить её вывод одной аннотацией (видно на GitHub без входа)."""
import subprocess
import sys

import os
r = subprocess.run([sys.executable] + sys.argv[1:], capture_output=True, text=True, encoding="utf-8", errors="replace",
                   env=dict(os.environ, PYTHONIOENCODING="utf-8"))
out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()[-6000:]
kind = "error" if r.returncode else "notice"
line = f"::{kind} title={' '.join(sys.argv[1:])[:60]}::" + out.replace("%", "%25").replace("\r", "").replace("\n", "%0A") + "\n"
sys.stdout.buffer.write(line.encode("utf-8", "replace")); sys.stdout.flush()
sys.exit(r.returncode)
