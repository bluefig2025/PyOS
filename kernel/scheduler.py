"""Cooperative generators. Yield milliseconds or ('wait', event)."""


class Task:
    def __init__(self, ident, name, generator, now):
        self.id, self.name, self.generator = ident, name, generator
        self.state, self.deadline, self.runs = "runnable", now, 0
        self.event, self.error = None, None


class Scheduler:
    def __init__(self, clock):
        self.clock, self.tasks, self.next_id = clock, [], 1

    def register(self, name, generator):
        task = Task(self.next_id, name, generator, self.clock())
        self.next_id += 1
        self.tasks.append(task)
        return task

    def cancel(self, ident):
        for t in self.tasks:
            if t.id == ident and t.state not in ("complete", "cancelled", "failed"):
                t.state = "cancelled"
                t.generator.close()
                return True
        return False

    def notify(self, event):
        for t in self.tasks:
            if t.state == "waiting" and t.event == event:
                t.state, t.event = "runnable", None

    def step(self):
        if hasattr(self, "service_io"):
            self.service_io()
        if hasattr(self, "poll"):
            self.poll()
        now = self.clock()
        for t in self.tasks:
            if t.state == "sleeping" and now >= t.deadline:
                t.state = "runnable"
            if t.state != "runnable":
                continue
            try:
                t.state = "running"
                value = next(t.generator)
                t.state = "runnable"
                t.runs += 1
                if isinstance(value, tuple) and value[0] == "wait":
                    t.state, t.event = "waiting", value[1]
                else:
                    delay = 0 if value is None else int(value)
                    if delay < 0:
                        raise ValueError("negative sleep")
                    t.deadline = now + delay
                    t.state = "sleeping" if delay else "runnable"
            except StopIteration:
                t.state = "complete"
            except Exception as error:
                t.error, t.state = str(error), "failed"

    def report(self):
        lines = ["ID NAME STATE RUNS (cooperative tasks)"]
        for t in self.tasks:
            lines.append(
                "%d %s %s %d%s"
                % (t.id, t.name, t.state, t.runs, " error=" + t.error if t.error else "")
            )
        return "\n".join(lines) + "\n"
