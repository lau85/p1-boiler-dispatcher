import time


class ChangeLogger:
    # Prints a line when it differs from the last printed one, or when the same line was last printed
    # repeat_interval seconds ago or more.
    def __init__(self, repeat_interval=30):
        self.repeat_interval = repeat_interval
        self.last_line = None
        self.last_time = None

    def log(self, line):
        now = time.monotonic()
        if line == self.last_line and now - self.last_time < self.repeat_interval:
            return
        print(line)
        self.last_line = line
        self.last_time = now
