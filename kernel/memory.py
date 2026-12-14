"""Higher-level allocation budgets; PyHAL owns physical allocation."""
class Budget:
    def __init__(self, maximum):
        if maximum < 0:
            raise ValueError("negative budget")
        self.maximum, self.used = maximum, 0

    def reserve(self, amount):
        if amount < 0:
            raise ValueError("negative reservation")
        if amount > self.maximum - self.used:
            raise MemoryError("budget exhausted")
        self.used += amount

    def release(self, amount):
        if amount < 0 or amount > self.used:
            raise ValueError("invalid release")
        self.used -= amount
