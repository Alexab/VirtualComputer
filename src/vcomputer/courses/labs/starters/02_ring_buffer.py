class RingBuffer:
    def __init__(self, capacity):
        self.capacity = capacity
        self.items = [None] * capacity
        self.head = 0
        self.size = 0

    def push(self, value):
        if self.size == self.capacity:
            return False
        tail = (self.head + self.size) % self.capacity
        self.items[tail] = value
        self.size += 1
        return True

    def pop(self):
        if self.size == 0:
            return None
        value = self.items[self.head]
        self.items[self.head] = None
        self.head = (self.head + 1) % self.capacity
        self.size -= 1
        return value


def ring_trace(values, capacity):
    # TODO: при отказе прочитайте один элемент и повторите запись.
    # Верните [результаты всех push, прочитанные значения, пустой pop вернул None].
    return [[], [], False]


if __name__ == "__main__":
    print("Очередь на 2 места", ring_trace([7, 8, 11], 2))
