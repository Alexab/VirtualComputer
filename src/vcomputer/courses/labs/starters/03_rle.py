def encode_runs(values):
    # TODO: запишите пары в плоский список, например [3, 0, 1, 5].
    return []


def decode_runs(encoded):
    # TODO: разверните пары обратно в список значений.
    return []


def round_trip(values):
    encoded = encode_runs(values)
    return [encoded, decode_runs(encoded)]


if __name__ == "__main__":
    print("Код и восстановленные пиксели", round_trip([7, 7, 0]))
